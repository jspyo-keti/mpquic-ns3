#!/usr/bin/env python3
"""Handover KPIs (Layer B) and per-interval logs (Layer A) of one run_sweep.py result folder.

  python3 kpi.py results/<YYYYMMDD>_w3_handover [--layer-a-seeds 1-3]

run_sweep.py calls this at the end of every sweep. Column names and order: log_columns.py.
Writes <run>/baseline-handover.csv (one row per run), <run>/kpi_summary.md (medians per scenario entry x scheduler) and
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

end_type / end_detail: how the run ended (end_state); "incomplete" in runs.csv mixes the middle three.
  completed    all data reached the server application
  early_close  connection closed although the application is missing data: nothing in flight, nothing sent any more
  stalled      connection open, application received nothing in the last END_S; end_detail: timer_off = a path has
               unacknowledged data and no loss timer (nothing will resend it; a path that is being closed does
               not count), timer_on = the timer keeps running
  time_limit   application still receiving in the last END_S: too slow for maxSimTime
  crashed      program error;  killed = wall clock limit of run_sweep.py
A stall is the state at the end of the simulation, not a proof that the run would never recover.
"""
import argparse
from pathlib import Path

import numpy as np
import pandas as pd

from log_columns import LAYER_A, LAYER_B, interval, read_events, read_timeseries, timer_off
from run_sweep import SCHEDULERS, parse_seeds

STALL_FRACTION = 0.1
REACH_FRACTION = 0.8
HOLD_S = 0.5
REF_S = 1.0
MIN_THR_S = 4.0
AFTER_S = 4.0        # observation after the recovery
MBB_BAD_S = 5.0      # ho_mbb and ho_mbb_emul have no recovery: bad period and observation end 5 s after t_ev
EVENT_LABELS = {"fade_stage0": "fade_recover", "blackout_cut": "blackout_recover", "mbb_p0_degrade": None}

END_S = 5.0          # state at the end of a run is read from its last 5 s
END_TYPES = ["completed", "early_close", "stalled", "time_limit", "crashed", "killed"]
END_COLUMNS = ["end_type", "end_detail"]
EVENT_KPIS = ["stall_dur_s", "min_thr_mbps", "switch_time_s", "reentry_time_s", "bad_path_tx_ratio"]
ID_COLUMNS = ["scenario", "profile", "ho_scenario", "scheduler", "seed", "status"]
LAYER_B_FILE = "baseline-handover.csv"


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
    dt = interval(ts)
    t = ts.assign(bin=(ts["time_s"] / dt).round().astype(int))
    out = pd.DataFrame(index=sorted(t["bin"].unique()))
    for k in (0, 1):
        g = t[t["path_id"].eq(k)].set_index("bin")
        out["rx%d" % k] = g["inst_thr_mbps"]
        out["tx%d" % k] = g["tx_bytes"]
    if "app_rx_bytes_total" in t:
        a = t.drop_duplicates("bin").set_index("bin")["app_rx_bytes_total"]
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


def end_state(ts, status):
    """(end_type, end_detail) of one run; empty when the time series cannot tell."""
    known = {"ok": "completed", "failed": "crashed", "timeout": "killed"}
    if status in known:
        return known[status], ""
    need = {"inflight_bytes", "alarm_running", "app_rx_bytes_total", "tx_bytes"}
    if status != "incomplete" or ts is None or ts.empty or not need <= set(ts.columns):
        return "", ""
    end = ts["time_s"].max()
    last = ts[ts["time_s"] > end - END_S - 1e-6]          # includes the sample at end - END_S
    app = last["app_rx_bytes_total"]
    if app.max() > app.min():
        return "time_limit", ""
    sent = last.loc[last["time_s"] > end - END_S + 1e-6, "tx_bytes"].sum()
    if sent == 0 and last["inflight_bytes"].max() == 0:
        return "early_close", ""
    off = any(timer_off(g).all() for _, g in last.groupby("path_id"))
    return "stalled", "timer_off" if off else "timer_on"


def compute(ts, events, row):
    """KPIs of one run (runs.csv row as dict); ts/events None = file missing."""
    out = {c: num(row.get(c, np.nan)) for c in LAYER_B}
    notes = []

    def done():
        out["kpi_note"] = "; ".join(notes)
        return out

    if ts is None or ts.empty or events is None:
        notes.append("no time series")
        return done()
    if {"tx_pkts_total", "retrans_pkts_total"} <= set(ts.columns):
        last = ts.groupby("path_id")[["tx_pkts_total", "retrans_pkts_total"]].last().sum()
        if last["tx_pkts_total"] > 0:
            out["retrans_ratio"] = last["retrans_pkts_total"] / last["tx_pkts_total"]
    w = windows(events)
    if w is None:
        if row.get("ho_scenario") != "none":
            notes.append("no KPI window defined for %s" % row.get("ho_scenario"))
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
        notes.append("no app_rx_bytes_total column (run made before 2026-12-22)")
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


def load_runs(run_dir):
    """runs.csv in scenario, scheduler id, seed order (the file is in completion order)."""
    d = pd.read_csv(Path(run_dir) / "runs.csv").drop_duplicates(["scenario", "scheduler", "seed"], keep="last")
    return d.assign(_id=d["scheduler"].map(SCHEDULERS)).sort_values(["scenario", "_id", "seed"]).drop(columns="_id")


def read_raw(run_dir, r):
    raw = Path(run_dir) / "raw" / ("%s__%s__s%d" % (r["scenario"], r["scheduler"], r["seed"]))
    out = []
    for name, read in (("timeseries.csv", read_timeseries), ("events.csv", read_events)):
        p = raw / name
        try:
            out.append(read(p) if p.exists() else None)
        except pd.errors.EmptyDataError:
            out.append(None)
    return out


def compute_all(run_dir):
    rows = []
    for r in load_runs(run_dir).to_dict("records"):
        ts, ev = read_raw(run_dir, r)
        rows.append({**{c: r.get(c, "") for c in ID_COLUMNS}, **dict(zip(END_COLUMNS, end_state(ts, r["status"]))),
                     **compute(ts, ev, r)})
    return pd.DataFrame(rows)[ID_COLUMNS + END_COLUMNS + LAYER_B + ["kpi_note"]]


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
        ts[LAYER_A].to_csv(out / ("ts_%s_%s_seed%d.csv" % (entry, r["scheduler"], r["seed"])), index=False)
        n += 1
    return n


def write_md(t, path):
    """Median per scenario entry x scheduler; "(n/m)" = runs with a value / all runs."""
    cols = ["fct_s", "stall_dur_s", "min_thr_mbps", "switch_time_s", "reentry_time_s", "bad_path_tx_ratio",
            "retrans_ratio", "p95_pkt_delay_ms", "p99_pkt_delay_ms"]
    kind = (t["end_type"] + t["end_detail"].map(lambda d: " " + d if d else "")).replace("", "unknown")
    order = [e for k in END_TYPES for e in ([k + " timer_off", k + " timer_on"] if k == "stalled" else [k])] + ["unknown"]
    order = [k for k in order if kind.eq(k).any()]
    lines = ["How the runs ended (number of runs, all schedulers and seeds).", "",
             "| scenario | runs | " + " | ".join(order) + " |", "|" + "---|" * (len(order) + 2)]
    for e, g in kind.groupby(t["scenario"], sort=False):
        lines.append("| %s | %d | %s |" % (e, len(g), " | ".join(str(int(g.eq(k).sum())) for k in order)))
    lines += ["", "Median over the seeds that have a value (values / runs).", "",
             "| scenario | scheduler | " + " | ".join(cols) + " |", "|" + "---|" * (len(cols) + 2)]
    for (e, s), g in t.groupby(["scenario", "scheduler"], sort=False):
        cells = []
        for c in cols:
            v = g[c].dropna()
            cells.append("- (0/%d)" % len(g) if v.empty else "%.*f (%d/%d)" % (
                4 if c == "retrans_ratio" else 2, v.median(), len(v), len(g)))
        lines.append("| %s | %s | %s |" % (e, s, " | ".join(cells)))
    Path(path).write_text("\n".join(lines) + "\n", encoding="utf-8")


def write_all(run_dir, layer_a_seeds=(1, 2, 3)):
    """Both layers of one result folder -> (Layer B table, number of Layer A files)."""
    run = Path(run_dir)
    t = compute_all(run)
    t.to_csv(run / LAYER_B_FILE, index=False)
    write_md(t, run / "kpi_summary.md")
    return t, export_layer_a(run, layer_a_seeds)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("run_dir")
    ap.add_argument("--layer-a-seeds", default="1-3", help="seeds with Layer A files (default 1-3)")
    a = ap.parse_args()
    run = Path(a.run_dir)
    t, n = write_all(run, parse_seeds(a.layer_a_seeds))
    print("%d runs -> %s, %s; %d Layer A files in %s" % (len(t), run / LAYER_B_FILE, run / "kpi_summary.md", n,
                                                       run / "layer_a"))
    for note, c in t.loc[t["kpi_note"].ne(""), "kpi_note"].value_counts().items():
        print("  %4d x %s" % (c, note))


if __name__ == "__main__":
    main()
