#!/usr/bin/env python3
"""Charts and tables of one run_sweep.py result folder (all seeds together).

  python3 plot_sweep.py results/<YYYYMMDD>_w3-check [--tmax 15]

Writes <run>/plots/:
  01_fct.png            completion time of every seed (dot) and the median (bar); a run that did not
                        complete is an x at the top edge
  02_completed.png      completed runs / all runs, scenario entry x scheduler
  03_rx_bytes.png       bytes the server application received, % of data_size (median bar, seed dots)
  04_last_rx.png        app time of the last byte the application received (when a stalled run stopped)
  05_path_share.png     share of P0 and P1 in the IP bytes at the server, pK / (p0 + p1), median
  06_fct_vs_none.png    fct minus the fct of "none" with the same scheduler and seed (both completed)
  07_stall.png 08_switch.png 09_bad_path.png   KPIs of <run>/baseline-handover.csv (python3 kpi.py <run>), handover
                        entries only; a dot = one seed with a value
  timeseries/<entry>_<variable>.png   one panel per scheduler; line = median over the seeds, band =
                        min..max; P0 solid blue, P1 dashed red; gray = path cut, orange = degraded
  timeline/<entry>.png  every run as one row over time (plot_timeline.py): use this one to see stalls, the
                        median above mixes finished and stalled runs
  summary.csv, summary.md   medians per scenario entry x scheduler
At a given time the median uses only the seeds whose run has not ended yet.
"""
import argparse
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from log_columns import read_events, read_timeseries  # noqa: E402
from plot_style import use_korean_font  # noqa: E402
from plot_timeline import TIMELINE_TMAX, draw_all  # noqa: E402
from plot_timeseries import LW, PATH_COLOR, PATH_STYLE, shade_events  # noqa: E402

ORDER = ["RR", "MinRTT", "BLEST", "ECF", "Peekaboo", "EAT", "MinRTT-multi"]
# same scheduler colors as 1w-2w/summary.py
COLOR = {"RR": "green", "MinRTT": "red", "BLEST": "blue", "ECF": "c", "Peekaboo": "orange",
         "EAT": "purple", "MinRTT-multi": "brown", "FixedRatio": "gray"}
KPI_CHARTS = [("stall_dur_s", "s", "Application stall after the event", "07_stall.png"),
              ("switch_time_s", "s", "Time until P1 carries 80% of its link rate (runs that reach it)", "08_switch.png"),
              ("bad_path_tx_ratio", "P0 share of sent bytes", "Bytes sent on P0 in its bad period", "09_bad_path.png")]
TS_VARS = [("rx_rate", "inst_thr_mbps", 1, "Mb/s", "Received per interval, data direction"),
           ("cwnd", "cwnd_bytes", 1e-3, "KB", "Congestion window"),
           ("inflight", "inflight_bytes", 1e-3, "KB", "Bytes in flight"),
           ("srtt", "srtt_ms", 1, "ms", "SRTT recomputed as EWMA of RTT samples")]
KEY = ["scenario", "scheduler", "seed"]


def ordered(values, order):
    values = list(dict.fromkeys(values))
    return [v for v in order if v in values] + [v for v in values if v not in order]


def load_runs(csv_path):
    """runs.csv -> one row per (scenario, scheduler, seed); a resumed run keeps the last row."""
    d = pd.read_csv(csv_path).drop_duplicates(KEY, keep="last")
    for c in ("completed", "fct_s", "rx_bytes", "last_rx_s", "data_size", "p0_rx_bytes", "p1_rx_bytes"):
        d[c] = pd.to_numeric(d[c], errors="coerce")
    d["done"] = d["completed"].eq(1)
    d["rx_pct"] = 100 * d["rx_bytes"] / d["data_size"]
    d["p0_share"] = 100 * d["p0_rx_bytes"] / (d["p0_rx_bytes"] + d["p1_rx_bytes"])
    base = d[d["ho_scenario"].eq("none") & d["done"]].set_index(["profile", "scheduler", "seed"])["fct_s"]
    idx = pd.MultiIndex.from_frame(d[["profile", "scheduler", "seed"]])
    d["fct_vs_none"] = np.where(d["done"], d["fct_s"] - base.reindex(idx).to_numpy(), np.nan)
    return d


def summarize(d, entries, scheds):
    rows = []
    for e in entries:
        for s in scheds:
            g = d[d["scenario"].eq(e) & d["scheduler"].eq(s)]
            if g.empty:
                continue
            fct = g.loc[g["done"], "fct_s"]
            rows.append({"scenario": e, "scheduler": s, "runs": len(g), "completed": int(g["done"].sum()),
                         "fct_median_s": fct.median(), "fct_min_s": fct.min(), "fct_max_s": fct.max(),
                         "fct_vs_none_median_s": g["fct_vs_none"].median(),
                         "rx_pct_median": g["rx_pct"].median(), "last_rx_median_s": g["last_rx_s"].median(),
                         "p0_share_median_pct": g["p0_share"].median()})
    return pd.DataFrame(rows)


def grid(d, entries):
    """profile rows x scenario columns -> (figure, {entry: axis})"""
    info = d.drop_duplicates("scenario").set_index("scenario")
    profiles = list(dict.fromkeys(info.loc[entries, "profile"]))
    per = {p: [e for e in entries if info.loc[e, "profile"] == p] for p in profiles}
    ncol = max(len(v) for v in per.values())
    fig, axes = plt.subplots(len(profiles), ncol, figsize=(4.8 * ncol, 4.2 * len(profiles)), squeeze=False)
    out = {}
    for row, p in zip(axes, profiles):
        for ax, e in zip(row, per[p]):
            out[e] = ax
        for ax in row[len(per[p]):]:
            ax.axis("off")
    return fig, out


def bars(d, entries, scheds, col, ylabel, title, path, mark_incomplete=False, zero_line=False):
    fig, axes = grid(d, entries)
    for e, ax in axes.items():
        g = d[d["scenario"].eq(e)]
        for i, s in enumerate(scheds):
            r = g[g["scheduler"].eq(s)].sort_values("seed")
            v = r[col].where(r["done"]) if mark_incomplete else r[col]
            v = v.dropna()
            if len(v):
                ax.bar(i, v.median(), color=COLOR.get(s, "gray"), alpha=0.45, width=0.7)
                ax.scatter(i + np.linspace(-0.2, 0.2, len(v)), v, color=COLOR.get(s, "gray"), s=26,
                           edgecolor="k", linewidth=0.5, zorder=3)
            if mark_incomplete:
                n = int((~r["done"]).sum())
                if n:
                    ax.scatter(i + np.linspace(-0.2, 0.2, n) if n > 1 else [i], [0.96] * n, marker="x",
                               color="k", s=36, transform=ax.get_xaxis_transform(), zorder=4)
        if zero_line:
            ax.axhline(0, color="k", lw=1)
        elif g[col].notna().any():
            ax.set_ylim(0, None)
        if mark_incomplete:
            lo, hi = ax.get_ylim()
            ax.set_ylim(lo, hi * 1.12 if g["done"].any() else 1)
            if not g["done"].any():
                ax.set_yticks([])
                ax.text(0.5, 0.5, "no run completed", transform=ax.transAxes, ha="center")
        ax.set_xticks(range(len(scheds)))
        ax.set_xticklabels(scheds, rotation=40, ha="right")
        ax.set_xlim(-0.6, len(scheds) - 0.4)
        ax.set_title(e, fontsize=11)
        ax.set_ylabel(ylabel)
        ax.grid(axis="y", alpha=0.3)
    fig.suptitle(title)
    fig.tight_layout()
    fig.savefig(path, dpi=120)
    plt.close(fig)


def completed_map(t, entries, scheds, path):
    frac = t.assign(f=t["completed"] / t["runs"]).pivot(index="scenario", columns="scheduler", values="f")
    frac = frac.reindex(index=entries, columns=scheds)
    lab = t.assign(x=t["completed"].astype(str) + "/" + t["runs"].astype(str))
    lab = lab.pivot(index="scenario", columns="scheduler", values="x").reindex(index=entries, columns=scheds)
    fig, ax = plt.subplots(figsize=(1.3 * len(scheds) + 3, 0.55 * len(entries) + 1.6))
    ax.imshow(frac.to_numpy(float), cmap="RdYlGn", vmin=0, vmax=1, aspect="auto", alpha=0.75)
    for i in range(len(entries)):
        for j in range(len(scheds)):
            ax.text(j, i, lab.iat[i, j], ha="center", va="center", fontsize=12)
    ax.set_xticks(range(len(scheds)))
    ax.set_xticklabels(scheds)
    ax.set_yticks(range(len(entries)))
    ax.set_yticklabels(entries)
    ax.set_title("Completed runs / all runs")
    fig.tight_layout()
    fig.savefig(path, dpi=120)
    plt.close(fig)


def share_fig(d, entries, scheds, path):
    fig, axes = grid(d, entries)
    for e, ax in axes.items():
        for i, s in enumerate(scheds):
            p0 = d.loc[d["scenario"].eq(e) & d["scheduler"].eq(s), "p0_share"].median()
            ax.bar(i, p0, color=PATH_COLOR[0], width=0.7, label="P0" if i == 0 else None)
            ax.bar(i, 100 - p0, bottom=p0, color=PATH_COLOR[1], width=0.7, label="P1" if i == 0 else None)
            if np.isfinite(p0):
                ax.text(i, p0 / 2, "%.0f" % p0, ha="center", va="center", color="w", fontsize=9)
        ax.set_xticks(range(len(scheds)))
        ax.set_xticklabels(scheds, rotation=40, ha="right")
        ax.set_ylim(0, 100)
        ax.set_ylabel("% of IP bytes")
        ax.set_title(e, fontsize=11)
        ax.legend(loc="lower right", fontsize=9)
    fig.suptitle("Path share of the IP bytes at the server (median over seeds)")
    fig.tight_layout()
    fig.savefig(path, dpi=120)
    plt.close(fig)


def load_ts(raw, entry, sched, seeds):
    parts = []
    for seed in seeds:
        p = raw / ("%s__%s__s%d" % (entry, sched, seed)) / "timeseries.csv"
        if p.exists():
            parts.append(read_timeseries(p).assign(seed=seed))
    if not parts:
        return None
    ts = pd.concat(parts, ignore_index=True)
    ts["t"] = ts["time_s"].round(3)
    return ts


def ts_figs(raw, entry, scheds, seeds, tmax, out):
    data = {s: load_ts(raw, entry, s, seeds) for s in scheds}
    ev = None
    for p in sorted(raw.glob(entry + "__*/events.csv")):
        ev = read_events(p)
        break
    ncol = 2
    nrow = (len(scheds) + 1) // ncol
    for name, col, scale, ylabel, title in TS_VARS:
        fig, axes = plt.subplots(nrow, ncol, figsize=(17, 3.1 * nrow), sharex=True, sharey=True, squeeze=False)
        for ax, s in zip(axes.flat, scheds):
            shade_events(ax, ev, tmax)
            if data[s] is not None:
                for k, g in data[s].groupby("path_id"):
                    q = (g.groupby("t")[col].agg(["median", "min", "max"]) * scale).loc[:tmax]
                    ax.fill_between(q.index, q["min"], q["max"], color=PATH_COLOR.get(k, "k"), alpha=0.15, lw=0)
                    ax.plot(q.index, q["median"], color=PATH_COLOR.get(k, "k"), ls=PATH_STYLE.get(k, "-"), lw=LW,
                            label="P%d" % k)
                ax.legend(loc="upper right", fontsize=9, handlelength=4)
            ax.set_title(s, fontsize=11)
            ax.set_ylabel(ylabel)
            ax.set_xlim(0, tmax)
            ax.set_ylim(0, None)
            ax.grid(alpha=0.3)
        for ax in list(axes.flat)[len(scheds):]:
            ax.axis("off")
        for ax in axes[-1]:
            ax.set_xlabel("app time (s)")
        fig.suptitle("%s: %s   [line = median of %d seeds, band = min..max; gray = path cut, orange = degraded]"
                     % (entry, title, len(seeds)))
        fig.tight_layout()
        fig.savefig(out / ("%s_%s.png" % (entry, name)), dpi=100)
        plt.close(fig)


def write_md(t, path):
    def f(v, p="%.2f"):
        return "-" if pd.isna(v) else p % v
    lines = ["| scenario | scheduler | completed | fct median (min..max) s | fct - none s | rx % | last rx s | P0 % |",
             "|---|---|---|---|---|---|---|---|"]
    for r in t.itertuples():
        fct = "-" if pd.isna(r.fct_median_s) else "%.2f (%.2f..%.2f)" % (r.fct_median_s, r.fct_min_s, r.fct_max_s)
        lines.append("| %s | %s | %d/%d | %s | %s | %s | %s | %s |" % (
            r.scenario, r.scheduler, r.completed, r.runs, fct, f(r.fct_vs_none_median_s, "%+.2f"),
            f(r.rx_pct_median, "%.1f"), f(r.last_rx_median_s), f(r.p0_share_median_pct, "%.0f")))
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("run_dir")
    ap.add_argument("--tmax", type=float, default=15, help="x-axis end of the time charts (app time, s)")
    a = ap.parse_args()
    use_korean_font()
    run = Path(a.run_dir)
    d = load_runs(run / "runs.csv")
    entries = list(dict.fromkeys(d["scenario"]))
    meta_order = ["%s_%s" % (p, s) for p in ("wifi5g", "drone") for s in ("none", "ho_fade", "ho_blackout",
                                                                          "ho_mbb", "ho_mbb_emul", "ho_long")]
    entries = ordered(sorted(entries), meta_order)
    scheds = ordered(d["scheduler"], ORDER)
    seeds = sorted(d["seed"].unique())
    out = run / "plots"
    (out / "timeseries").mkdir(parents=True, exist_ok=True)

    t = summarize(d, entries, scheds)
    t.to_csv(out / "summary.csv", index=False)
    write_md(t, out / "summary.md")
    n = "%d seeds" % len(seeds)
    bars(d, entries, scheds, "fct_s", "s", "Completion time (bar = median of completed runs, dots = %s, "
         "x = not completed)" % n, out / "01_fct.png", mark_incomplete=True)
    completed_map(t, entries, scheds, out / "02_completed.png")
    bars(d, entries, scheds, "rx_pct", "% of data_size", "Bytes received by the application (bar = median, "
         "dots = %s)" % n, out / "03_rx_bytes.png")
    bars(d, entries, scheds, "last_rx_s", "app time (s)", "Last byte received by the application (bar = median, "
         "dots = %s)" % n, out / "04_last_rx.png")
    share_fig(d, entries, scheds, out / "05_path_share.png")
    fade = [e for e in entries if d.loc[d["scenario"].eq(e) & d["ho_scenario"].ne("none"), "fct_vs_none"].notna().any()]
    if fade:
        bars(d, fade, scheds, "fct_vs_none", "s", "fct - fct(none)\nsame scheduler and seed, both completed",
             out / "06_fct_vs_none.png", zero_line=True)
    if (run / "baseline-handover.csv").exists():
        k = d[KEY + ["profile", "ho_scenario", "done"]].merge(
            pd.read_csv(run / "baseline-handover.csv")[KEY + [c for c, *_ in KPI_CHARTS]], on=KEY, how="left")
        ho = [e for e in entries if not k.loc[k["scenario"].eq(e), "ho_scenario"].eq("none").all()]
        for col, ylabel, title, name in KPI_CHARTS if ho else []:
            bars(k, ho, scheds, col, ylabel, "%s (bar = median, dots = %s)" % (title, n), out / name)
    for e in entries:
        ts_figs(run / "raw", e, scheds, seeds, a.tmax, out / "timeseries")
    draw_all(run, out / "timeline", TIMELINE_TMAX)
    print("%d runs -> %s (%d PNG)" % (len(d), out, len(list(out.rglob("*.png")))))


if __name__ == "__main__":
    main()
