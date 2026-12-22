#!/usr/bin/env python3
"""Handover KPIs (Layer B) and per-interval logs (Layer A) of one run_sweep.py result folder.

  python3 kpi.py results/<YYYYMMDD>_w3_handover [--layer-a-seeds 1-3]

Writes <run>/kpi.csv (one row per run), <run>/kpi_summary.md (medians per scenario entry x scheduler) and
<run>/layer_a/ts_<profile>_<scenario>_<sched>_seed<k>.csv for the given seeds.

Windows come from events.csv (app time, plan/w3-remaining-plan.md Task 2): t_ev event, bad_end end of the bad
period of P0, t_rec recovery, t_end end of the observation. A completed run is cut at fct_s. A bin of the time
series covers (t - interval, t]; a link event at t acts from the next bin on.
  stall_dur_s        time in (t_ev, t_end] with application rate < 10% of its mean in the 1 s before t_ev
  min_thr_mbps       lowest application rate of one bin in (t_ev, t_ev + 4]
  switch_time_s      t_ev -> start of the first 0.5 s with P1 receive rate >= 80% of the normal P1 link rate
  reentry_time_s     t_rec -> start of the first 0.5 s with P0 + P1 receive rate >= 80% of the 1 s before t_ev
  bad_path_tx_ratio  P0 share of the bytes sent in (t_ev, bad_end]
  retrans_ratio      retransmitted / sent QUIC packets, whole run
reentry_time_s and switch_time_s use path (IP) rates: they can be short while the application is still stalled
(head-of-line blocking), so read them together with stall_dur_s.
Not reached or not measurable = empty (never 0); kpi_note says why when it is a property of the run.
"""
import argparse
from pathlib import Path

import numpy as np
import pandas as pd

from run_sweep import SCHEDULERS, parse_seeds

STALL_FRACTION = 0.1
REACH_FRACTION = 0.8
HOLD_S = 0.5
REF_S = 1.0
MIN_THR_S = 4.0
AFTER_S = 4.0        # observation after the recovery
MBB_BAD_S = 5.0      # ho_mbb_emul has no recovery: bad period and observation end 5 s after t_ev
EVENT_LABELS = {"fade_stage0": "fade_recover", "blackout_cut": "blackout_recover", "mbb_p0_degrade": None}

EVENT_KPIS = ["stall_dur_s", "min_thr_mbps", "switch_time_s", "reentry_time_s", "bad_path_tx_ratio"]
ID_COLUMNS = ["scenario", "profile", "ho_scenario", "scheduler", "seed", "status"]
KPI_COLUMNS = ["completed", "fct_s", "avg_thr_mbps"] + EVENT_KPIS + ["retrans_ratio", "p95_pkt_delay_ms",
                                                                    "p99_pkt_delay_ms"]
LAYER_A_COLUMNS = ["time_s", "path_id", "tx_bytes", "rx_bytes", "inst_thr_mbps", "srtt_ms", "cwnd_bytes",
                   "inflight_bytes", "loss_pkts", "retrans_pkts", "subflow_state", "target_ratio", "actual_ratio",
                   "trigger_event"]


def windows(events):
    """events.csv -> {t_ev, bad_end, t_rec, t_end}, or None without a known handover event."""
    at = {r.label: float(r.t_app_s) for r in events.itertuples()}
    for start, recover in EVENT_LABELS.items():
        if start not in at:
            continue
        t_ev = at[start]
        if recover is None:
            return {"t_ev": t_ev, "bad_end": t_ev + MBB_BAD_S, "t_rec": None, "t_end": t_ev + MBB_BAD_S}
        t_rec = at[recover]
        return {"t_ev": t_ev, "bad_end": t_rec, "t_rec": t_rec, "t_end": t_rec + AFTER_S}
    return None


def per_interval(ts):
    """timeseries.csv -> (interval, table indexed by bin number: app rate, rx rate and sent bytes per path)."""
    dt = round(float(np.median(np.diff(np.sort(ts["t_app_s"].unique())))), 6)
    t = ts.assign(bin=(ts["t_app_s"] / dt).round().astype(int))
    out = pd.DataFrame(index=sorted(t["bin"].unique()))
    for k in (0, 1):
        g = t[t["path"].eq(k)].set_index("bin")
        out["rx%d" % k] = g["rx_rate_mbps"]
        out["tx%d" % k] = g["tx_bytes"].diff().fillna(g["tx_bytes"])
    if "app_rx_bytes" in t:
        a = t.drop_duplicates("bin").set_index("bin")["app_rx_bytes"]
        out["app"] = a.diff().fillna(a) * 8 / dt / 1e6
    return dt, out.fillna(0.0)


def first_hold(rate, threshold, dt):
    """Start (s after the window start) of the first HOLD_S with rate >= threshold in every bin, else NaN."""
    need = int(round(HOLD_S / dt))
    run = 0
    for i, ok in enumerate(rate.to_numpy() >= threshold):
        run = run + 1 if ok else 0
        if run == need:
            return round((i - need + 1) * dt, 6)
    return np.nan


def num(v):
    return pd.to_numeric(v, errors="coerce")


def compute(ts, events, row):
    """KPIs of one run (runs.csv row as dict); ts/events None = file missing."""
    out = {c: num(row.get(c, np.nan)) for c in KPI_COLUMNS}
    notes = []

    def done():
        out["kpi_note"] = "; ".join(notes)
        return out

    if ts is None or ts.empty or events is None:
        notes.append("no time series")
        return done()
    if {"tx_pkts", "retx_pkts"} <= set(ts.columns):
        last = ts.groupby("path")[["tx_pkts", "retx_pkts"]].last().sum()
        if last["tx_pkts"] > 0:
            out["retrans_ratio"] = last["retx_pkts"] / last["tx_pkts"]
    w = windows(events)
    if w is None:
        return done()

    dt, b = per_interval(ts)
    fct = out["fct_s"] if out["completed"] == 1 else np.inf
    if fct <= w["t_ev"]:
        notes.append("completed before the event")
        return done()
    if b.index[-1] * dt < min(w["t_end"], fct) - dt - 1e-9:
        notes.append("time series ends at %.1f s, before the end of the window" % (b.index[-1] * dt))
        return done()

    def cut(a, z):
        """bins inside (a, z], up to the completion"""
        end = np.asarray(b.index) * dt
        return b[(end > a + 1e-6) & (end <= min(z, fct) + 1e-6)]

    ref, seen = cut(w["t_ev"] - REF_S, w["t_ev"]), cut(w["t_ev"], w["t_end"])
    if "app" in b:
        out["min_thr_mbps"] = cut(w["t_ev"], w["t_ev"] + MIN_THR_S)["app"].min()
        if ref["app"].mean() > 0:
            out["stall_dur_s"] = round((seen["app"] < STALL_FRACTION * ref["app"].mean()).sum() * dt, 6)
        else:
            notes.append("no application data in the 1 s before the event")
    else:
        notes.append("no app_rx_bytes column (run made before 2026-12-22)")
    normal_p1 = events.loc[events["path"].eq(1), "rate_mbps"].max()
    out["switch_time_s"] = first_hold(seen["rx1"], REACH_FRACTION * normal_p1, dt)
    before = (ref["rx0"] + ref["rx1"]).mean()
    if w["t_rec"] is not None and before > 0:
        rec = cut(w["t_rec"], w["t_end"])
        out["reentry_time_s"] = first_hold(rec["rx0"] + rec["rx1"], REACH_FRACTION * before, dt)
    bad = cut(w["t_ev"], w["bad_end"])
    sent = bad["tx0"].sum() + bad["tx1"].sum()
    if sent > 0:
        out["bad_path_tx_ratio"] = bad["tx0"].sum() / sent
    return done()


def layer_a(ts, events):
    """timeseries.csv + events.csv -> Layer A table: bytes and packets per interval, event in its first bin."""
    ts = ts.sort_values(["t_app_s", "path"]).reset_index(drop=True)
    dt = float(np.median(np.diff(np.sort(ts["t_app_s"].unique()))))
    bins = (ts["t_app_s"] / dt).round().astype(int)

    def step(col):
        return ts.groupby("path")[col].diff().fillna(ts[col]).astype("int64")

    tx = step("tx_bytes")
    total = tx.groupby(bins).transform("sum")
    names = {}
    for r in events.itertuples():
        names.setdefault((int(np.floor(r.t_app_s / dt + 1e-6)) + 1, r.path), []).append(r.label)
    target = ts["target_ratio"] if "target_ratio" in ts else pd.Series(-1.0, index=ts.index)
    out = pd.DataFrame({
        "time_s": ts["t_app_s"].round(6), "path_id": ts["path"], "tx_bytes": tx, "rx_bytes": step("rx_bytes"),
        "inst_thr_mbps": ts["rx_rate_mbps"], "srtt_ms": ts["srtt_ewma_ms"], "cwnd_bytes": ts["cwnd_B"],
        "inflight_bytes": ts["inflight_B"], "loss_pkts": step("drop_data_pkts") + step("qdrop_data_pkts"),
        "retrans_pkts": step("retx_pkts"), "subflow_state": ts["subflow_state"],
        "target_ratio": target.where(target >= 0), "actual_ratio": (tx / total.where(total > 0)).round(4),
        "trigger_event": [";".join(names.get((b, p), [])) for b, p in zip(bins, ts["path"])]})
    return out[LAYER_A_COLUMNS]


def load_runs(run_dir):
    """runs.csv in scenario, scheduler id, seed order (the file is in completion order)."""
    d = pd.read_csv(Path(run_dir) / "runs.csv").drop_duplicates(["scenario", "scheduler", "seed"], keep="last")
    return d.assign(_id=d["scheduler"].map(SCHEDULERS)).sort_values(["scenario", "_id", "seed"]).drop(columns="_id")


def read_raw(run_dir, r):
    raw = Path(run_dir) / "raw" / ("%s__%s__s%d" % (r["scenario"], r["scheduler"], r["seed"]))
    out = []
    for name in ("timeseries.csv", "events.csv"):
        p = raw / name
        try:
            out.append(pd.read_csv(p) if p.exists() else None)
        except pd.errors.EmptyDataError:
            out.append(None)
    return out


def compute_all(run_dir):
    rows = []
    for r in load_runs(run_dir).to_dict("records"):
        ts, ev = read_raw(run_dir, r)
        rows.append({**{c: r.get(c, "") for c in ID_COLUMNS}, **compute(ts, ev, r)})
    return pd.DataFrame(rows)[ID_COLUMNS + KPI_COLUMNS + ["kpi_note"]]


def export_layer_a(run_dir, seeds):
    """Layer A files of the given seeds -> number of files written."""
    out = Path(run_dir) / "layer_a"
    n = 0
    for r in load_runs(run_dir).to_dict("records"):
        if r["seed"] not in seeds:
            continue
        ts, ev = read_raw(run_dir, r)
        if ts is None or ts.empty or ev is None:
            continue
        out.mkdir(exist_ok=True)
        entry = r["scenario"] if str(r["scenario"]).startswith("%s_" % r["profile"]) else "%s_%s" % (
            r["profile"], r["scenario"])
        layer_a(ts, ev).to_csv(out / ("ts_%s_%s_seed%d.csv" % (entry, r["scheduler"], r["seed"])), index=False)
        n += 1
    return n


def write_md(t, path):
    """Median per scenario entry x scheduler; "(n/m)" = runs with a value / all runs."""
    cols = ["fct_s", "stall_dur_s", "min_thr_mbps", "switch_time_s", "reentry_time_s", "bad_path_tx_ratio",
            "retrans_ratio", "p95_pkt_delay_ms", "p99_pkt_delay_ms"]
    lines = ["Median over the seeds that have a value (values / runs).", "",
             "| scenario | scheduler | " + " | ".join(cols) + " |", "|" + "---|" * (len(cols) + 2)]
    for (e, s), g in t.groupby(["scenario", "scheduler"], sort=False):
        cells = []
        for c in cols:
            v = g[c].dropna()
            cells.append("- (0/%d)" % len(g) if v.empty else "%.*f (%d/%d)" % (
                4 if c == "retrans_ratio" else 2, v.median(), len(v), len(g)))
        lines.append("| %s | %s | %s |" % (e, s, " | ".join(cells)))
    Path(path).write_text("\n".join(lines) + "\n", encoding="utf-8")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("run_dir")
    ap.add_argument("--layer-a-seeds", default="1-3", help="seeds with Layer A files (default 1-3)")
    a = ap.parse_args()
    run = Path(a.run_dir)
    t = compute_all(run)
    t.to_csv(run / "kpi.csv", index=False)
    write_md(t, run / "kpi_summary.md")
    n = export_layer_a(run, parse_seeds(a.layer_a_seeds))
    print("%d runs -> %s, %s; %d Layer A files in %s" % (len(t), run / "kpi.csv", run / "kpi_summary.md", n,
                                                       run / "layer_a"))
    for note, c in t.loc[t["kpi_note"].ne(""), "kpi_note"].value_counts().items():
        print("  %4d x %s" % (c, note))


if __name__ == "__main__":
    main()
