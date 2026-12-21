#!/usr/bin/env python3
"""Plot timeseries.csv of one mpquic-sched-lab run as a 4-panel PNG.

NetSimulyzer draws every graph line thin and solid, so this script draws the same
variables with thick lines that differ by style: P0 solid, P1 dashed; within a panel
each variable has its own color and marker. Link events (events.csv) are shaded:
gray = path cut, light orange = degraded (loss or rate changed from the start value).

Usage:
  python3 plot_timeseries.py <run_dir> [-o out.png] [--tmax 15]
  (run_dir holds timeseries.csv and events.csv)
"""
import argparse
import os

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import pandas as pd  # noqa: E402

LW = 2.6
PATH_STYLE = {0: "-", 1: "--", 2: ":", 3: "-."}
PATH_MARK = {0: "o", 1: "s", 2: "^", 3: "D"}

PANELS = [
    ("Congestion window / in-flight (KB)",
     [("cwnd_B", "cwnd", "tab:blue", 1e-3), ("inflight_B", "in-flight", "tab:orange", 1e-3)], False),
    ("RTT (ms)",
     [("rtt_last_ms", "RTT sample", "tab:green", 1), ("srtt_ewma_ms", "SRTT (EWMA)", "tab:purple", 1),
      ("srtt_code_ms", "SRTT (code)", "tab:gray", 1)], False),
    ("Retransmitted KB (cum.) / bottleneck drops (pkts, cum.)",
     [("retx_bytes", "retx KB", "tab:red", 1e-3), ("drop_data_pkts", "drops data", "tab:brown", 1),
      ("drop_ack_pkts", "drops ACK", "tab:pink", 1)], True),
    ("TLP count / RTO count / loss alarm running",
     [("tlp_count", "TLP count", "tab:cyan", 1), ("rto_count", "RTO count", "tab:olive", 1),
      ("alarm_running", "alarm running", "black", 1)], True),
]


def shade_events(ax, ev, tmax):
    if ev is None or ev.empty:
        return
    for k, g in ev.groupby("path"):
        g = g.sort_values("t_app_s")
        rows = list(g.itertuples())
        first = rows[0]
        for i, r in enumerate(rows):
            end = rows[i + 1].t_app_s if i + 1 < len(rows) else tmax
            if r.cut == 1:
                ax.axvspan(r.t_app_s, end, color="0.6", alpha=0.25, lw=0)
            elif r.loss != first.loss or r.rate_mbps != first.rate_mbps:
                ax.axvspan(r.t_app_s, end, color="orange", alpha=0.10, lw=0)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("run_dir")
    ap.add_argument("-o", "--out")
    ap.add_argument("--tmax", type=float, default=None, help="x-axis end (app time, s)")
    a = ap.parse_args()
    ts = pd.read_csv(os.path.join(a.run_dir, "timeseries.csv"))
    evp = os.path.join(a.run_dir, "events.csv")
    ev = pd.read_csv(evp) if os.path.exists(evp) else None
    tmax = a.tmax if a.tmax else ts["t_app_s"].max()
    ts = ts[ts["t_app_s"] <= tmax]
    every = max(1, int(round(0.5 / max(1e-9, ts["t_app_s"].diff().median() or 0.1))))

    fig, axes = plt.subplots(len(PANELS), 1, figsize=(15, 13), sharex=True)
    for ax, (title, cols, step) in zip(axes, PANELS):
        shade_events(ax, ev, tmax)
        for k, g in ts.groupby("path"):
            for col, label, color, scale in cols:
                kw = dict(color=color, lw=LW, ls=PATH_STYLE.get(k, "-"), marker=PATH_MARK.get(k, "o"),
                          markevery=every, ms=6, label="P%d %s" % (k, label))
                if step:
                    ax.step(g["t_app_s"], g[col] * scale, where="post", **kw)
                else:
                    ax.plot(g["t_app_s"], g[col] * scale, **kw)
        ax.set_title(title, fontsize=12)
        ax.grid(alpha=0.3)
        ax.legend(fontsize=9, loc="upper left", bbox_to_anchor=(1.01, 1.0), handlelength=4, borderaxespad=0)
    axes[-1].set_xlabel("app time (s)   [gray = path cut, orange = degraded]")
    axes[-1].set_xlim(0, tmax)
    fig.tight_layout()
    out = a.out or os.path.join(a.run_dir, "timeseries.png")
    fig.savefig(out, dpi=110)
    print(out)


if __name__ == "__main__":
    main()
