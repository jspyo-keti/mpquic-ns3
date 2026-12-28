#!/usr/bin/env python3
"""Figures in the style of wns3-draw-figures (P0 blue, P1 red, English): time series of single runs, KPIs of a sweep.

  python3 plot_paper.py [<results>/raw/<entry>__<scheduler>__s<seed> ...] [--kpi <results>] --out DIR
                        [--metrics thr rtt cwnd inflight rx retx] [--tmax 15]

Time series, one figure per run and metric: <DIR>/timeseries/<metric>/<metric>_<run folder name>.png
  Light gray = link of the named path is weak (degraded), dark gray = cut. Dotted line = last data the server application
  received in a run that did not complete (the paths may still carry data after it).
  The RTT line is broken where no new RTT sample came for more than 1 s.
KPIs, one box per scheduler over the seeds: <DIR>/kpi/<kpi>/<kpi>_<entry>.png (definitions: kpi.py)
  Dots = seeds, "n/N" above a box = seeds that have a value, if not all of them.
"""
import argparse
from multiprocessing import Pool
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import pandas as pd  # noqa: E402
from matplotlib.ticker import MaxNLocator  # noqa: E402

from log_columns import read_events, read_timeseries  # noqa: E402
from plot_3panel import rtt_line  # noqa: E402
from plot_style import C, use_paper_style  # noqa: E402
from plot_sweep import COLOR, ORDER  # noqa: E402

SHADE = {"weak": "0.91", "cut": "0.78"}
# metric: (axis label, column, factor); rtt is drawn by rtt_line
METRICS = {"thr": ("Instantaneous Throughput (Mbps)", "inst_thr_mbps", 1),
           "rtt": ("Smoothed RTT (ms)", None, 1),
           "cwnd": ("Congestion Window (KB)", "cwnd_bytes", 1e-3),
           "inflight": ("Bytes in Flight (KB)", "inflight_bytes", 1e-3),
           "rx": ("Received Bytes (MB)", "rx_bytes_total", 1e-6),
           "retx": ("Retransmitted Packets", "retrans_pkts_total", 1)}
# KPI: (axis label, column of baseline-handover.csv, factor)
KPIS = {"fct": ("Completion Time (s)", "fct_s", 1),
        "stall": ("Application Stall (s)", "stall_dur_s", 1),
        "min_thr": ("Minimum App Throughput (Mbps)", "min_thr_mbps", 1),
        "switch": ("Switch Time to P1 (s)", "switch_time_s", 1),
        "reentry": ("Re-entry Time (s)", "reentry_time_s", 1),
        "bad_path": ("Bytes Sent on Bad Path (%)", "bad_path_tx_ratio", 100),
        "retrans": ("Retransmission Ratio (%)", "retrans_ratio", 100),
        "p95_delay": ("95th Percentile Delay (ms)", "p95_pkt_delay_ms", 1)}
HATCH = dict(zip(ORDER, ["/", "x", "\\", "-", "|", "+", "."]))


def link_spans(ev, tmax):
    """[(start, end, path, "weak" | "cut")]: times at which a link is worse than the best state it has in the run."""
    out = []
    for k, g in ev.groupby("path"):
        g = g.sort_values("t_app_s")
        ends = list(g["t_app_s"])[1:] + [tmax]
        for r, end in zip(g.itertuples(), ends):
            end = min(end, tmax)
            bad = r.rate_mbps < g["rate_mbps"].max() or r.loss > g["loss"].min()
            state = "cut" if r.cut == 1 else "weak" if bad else None
            if state is None or end <= r.t_app_s:
                continue
            if out and out[-1][1:] == (r.t_app_s, k, state):
                out[-1] = (out[-1][0], end, k, state)
            else:
                out.append((r.t_app_s, end, k, state))
    return out


def series(ts, metric):
    """[(label, color, times, values)] of one metric."""
    _, col, factor = METRICS[metric]
    out = []
    for k, g in ts.groupby("path_id"):
        t, v = rtt_line(g) if metric == "rtt" else (g["time_s"], g[col] * factor)
        out.append(("P%d" % k, C["path"][k], t, v))
    if metric == "rx" and "app_rx_bytes_total" in ts:
        a = ts.drop_duplicates("time_s")
        out.append(("App", "k", a["time_s"], a["app_rx_bytes_total"] * factor))
    return out


def draw(run_dir, metrics, tmax, out):
    run_dir = Path(run_dir)
    ts = read_timeseries(run_dir / "timeseries.csv")
    ev = read_events(run_dir / "events.csv")
    s = pd.read_csv(run_dir / "summary.csv").iloc[0]
    done = s["completed"] == 1
    ts = ts[ts["time_s"] <= (min(tmax, s["fct_s"]) if done else tmax) + 1e-9]
    for metric in metrics:
        lines = series(ts, metric)
        top = max([pd.Series(v, dtype=float).max() for *_, v in lines] + ([ev["rate_mbps"].max()] if metric == "thr" else []))
        top = 1.45 * top if top > 0 else 1.0                # room for the labels above the lines
        fig, ax = plt.subplots()
        for a, z, k, state in link_spans(ev, tmax):
            ax.axvspan(a, z, color=SHADE[state], lw=0, zorder=0)
            ax.text((a + z) / 2, top * 0.98, "P%d\n%s" % (k, state), ha="center", va="top", fontsize=18, linespacing=0.95)
        for label, color, t, v in lines:
            ax.plot(t, v, color=color, label=label, marker="o" if metric == "rtt" else None, ms=4)   # single RTT samples
        if not done and s["last_rx_s"] < tmax:
            ax.axvline(s["last_rx_s"], ymax=0.84, color="k", ls=":", lw=3, label="App stops (%.1f s)" % s["last_rx_s"])
        ax.set_xlim(0, tmax)
        ax.xaxis.set_major_locator(MaxNLocator(8, integer=True))
        ax.set_ylim(0, top)
        if metric == "retx":
            ax.yaxis.set_major_locator(MaxNLocator(6, integer=True))
        ax.set_xlabel("Time (s)")
        ax.set_ylabel(METRICS[metric][0])
        ax.legend(loc="lower center", bbox_to_anchor=(0.5, 1.0), ncol=4, columnspacing=1.0, handlelength=1.4)
        path = out / "timeseries" / metric / ("%s_%s.png" % (metric, run_dir.name))
        path.parent.mkdir(parents=True, exist_ok=True)
        fig.savefig(path, dpi=150, bbox_inches="tight")
        plt.close(fig)


def kpi_figs(run_dir, out):
    """One figure per KPI and entry; entries without any value of the KPI are left out. Returns the number of figures."""
    d = pd.read_csv(Path(run_dir) / "baseline-handover.csv")
    n = 0
    for (name, (ylabel, col, factor)) in KPIS.items():
        for entry, g in d.groupby("scenario"):
            if g[col].notna().sum() == 0:
                continue
            scheds = [x for x in ORDER if x in set(g["scheduler"])]
            fig, ax = plt.subplots()
            top = (g[col].max() * factor or 1.0) * 1.18
            for i, sched in enumerate(scheds):
                q = g[g["scheduler"].eq(sched)]
                v = (q[col].dropna() * factor).to_numpy()
                line = dict(color=COLOR[sched], linewidth=3)     # copied below: boxplot changes the dicts it gets
                if len(v):
                    b = ax.boxplot([v], positions=[i], widths=0.7, patch_artist=True, showfliers=False, whis=(0, 100),
                                   boxprops=dict(line), whiskerprops=dict(line), capprops=dict(line),
                                   medianprops=dict(line))
                    b["boxes"][0].set(facecolor="none", hatch=HATCH[sched])
                    ax.plot([i] * len(v), v, "o", color="k", ms=5, zorder=3, clip_on=False)
                if len(v) < len(q):
                    ax.text(i, top * 0.985, "%d/%d" % (len(v), len(q)), ha="center", va="top", fontsize=16)
            ax.set_xlim(-0.6, len(scheds) - 0.4)
            ax.set_ylim(0, top)
            ax.set_xticks(range(len(scheds)))
            ax.set_xticklabels(scheds, fontsize=17, rotation=30, ha="right", rotation_mode="anchor")
            ax.set_ylabel(ylabel)
            path = out / "kpi" / name / ("%s_%s.png" % (name, entry))
            path.parent.mkdir(parents=True, exist_ok=True)
            fig.savefig(path, dpi=150, bbox_inches="tight")
            plt.close(fig)
            n += 1
    return n


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("runs", nargs="*")
    ap.add_argument("--kpi", help="sweep folder with baseline-handover.csv")
    ap.add_argument("--metrics", nargs="+", choices=list(METRICS), default=list(METRICS))
    ap.add_argument("--tmax", type=float, default=15.0)
    ap.add_argument("--jobs", type=int, default=8)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    use_paper_style()
    out = Path(a.out)
    if a.runs:
        with Pool(a.jobs) as pool:
            pool.starmap(draw, [(r, a.metrics, a.tmax, out) for r in a.runs])
        print("%d time series figures -> %s" % (len(a.runs) * len(a.metrics), out / "timeseries"))
    if a.kpi:
        print("%d KPI figures -> %s" % (kpi_figs(a.kpi, out), out / "kpi"))


if __name__ == "__main__":
    main()
