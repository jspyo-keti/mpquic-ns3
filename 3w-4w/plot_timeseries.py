#!/usr/bin/env python3
"""Plot timeseries.csv of one mpquic-sched-lab run, one chart per variable.

Writes <run_dir>/timeseries/NN_<variable>.png (one PNG per variable, P0 and P1 in each)
and <run_dir>/timeseries.png (all charts on one page). Lines are thick; P0 solid, P1
dashed. Link events from events.csv are shaded: gray = path cut, orange = degraded
(loss or rate changed from the start value).

Usage:
  python3 plot_timeseries.py <run_dir> [--tmax 15]
"""
import argparse
import math
import os

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import pandas as pd  # noqa: E402

from log_columns import read_timeseries  # noqa: E402
from plot_style import use_korean_font  # noqa: E402

LW = 2.6
PATH_COLOR = {0: "tab:blue", 1: "tab:red", 2: "tab:green", 3: "tab:orange"}
PATH_STYLE = {0: "-", 1: "--", 2: ":", 3: "-."}
PATH_MARK = {0: "o", 1: "s", 2: "^", 3: "D"}

# (file name, column, scale, y label, title, step)
VARS = [
    ("tx_bytes", "tx_bytes_total", 1e-6, "MB", "Sent bytes, data direction (cumulative)", False),
    ("rx_bytes", "rx_bytes_total", 1e-6, "MB", "Received bytes, data direction (cumulative)", False),
    ("tx_rate", "tx_rate_mbps", 1, "Mb/s", "Sent per interval, data direction", False),
    ("rx_rate", "inst_thr_mbps", 1, "Mb/s", "Received per interval, data direction", False),
    ("cwnd", "cwnd_bytes", 1e-3, "KB", "Congestion window", False),
    ("inflight", "inflight_bytes", 1e-3, "KB", "Bytes in flight", False),
    ("rtt_sample", "rtt_last_ms", 1, "ms", "RTT sample", False),
    ("srtt_code", "srtt_code_ms", 1, "ms", "SRTT used by the code (integer-division bug)", False),
    ("srtt", "srtt_ms", 1, "ms", "SRTT recomputed as EWMA of RTT samples", False),
    ("srtt_compare", ["srtt_code_ms", "srtt_ms"], 1, "ms", "SRTT: code value (thin) vs EWMA (thick)", False),
    ("retrans_bytes", "retrans_bytes_total", 1e-3, "KB", "Retransmitted STREAM bytes (cumulative)", True),
    ("retrans_frames", "retrans_frames_total", 1, "frames", "Retransmitted STREAM frames (cumulative)", True),
    ("retrans_pkts", "retrans_pkts_total", 1, "packets", "Retransmitted QUIC packets (cumulative; compare with drops)", True),
    ("drops_data", "drop_data_pkts_total", 1, "packets", "Link loss/cut drops, data direction (cumulative)", True),
    ("drops_ack", "drop_ack_pkts_total", 1, "packets", "Link loss/cut drops, ACK direction (cumulative)", True),
    ("qdrops_data", "qdrop_data_pkts_total", 1, "packets", "Queue drops at router A, data direction (cumulative)", True),
    ("qdrops_ack", "qdrop_ack_pkts_total", 1, "packets", "Queue drops at router B, ACK direction (cumulative)", True),
    ("tlp_count", "tlp_count", 1, "count", "TLP count", True),
    ("rto_count", "rto_count", 1, "count", "RTO count", True),
    ("alarm_running", "alarm_running", 1, "1 = running", "Loss-detection alarm running", True),
    ("subflow_state", "subflow_state", 1, "state", "Subflow state (0 Validating, 1 Active, 2 Closing, 3 Closed)",
     True),
]


def shade_events(ax, ev, tmax):
    if ev is None or ev.empty:
        return
    for _, g in ev.groupby("path"):
        rows = list(g.sort_values("t_app_s").itertuples())
        first = rows[0]
        for i, r in enumerate(rows):
            end = rows[i + 1].t_app_s if i + 1 < len(rows) else tmax
            if r.cut == 1:
                ax.axvspan(r.t_app_s, end, color="0.6", alpha=0.25, lw=0)
            elif r.loss != first.loss or r.rate_mbps != first.rate_mbps:
                ax.axvspan(r.t_app_s, end, color="orange", alpha=0.10, lw=0)


def draw(ax, ts, ev, tmax, var, every):
    _, col, scale, ylabel, title, step = var
    shade_events(ax, ev, tmax)
    if isinstance(col, list):
        # comparison: first column thin, second thick, same path color
        for k, g in ts.groupby("path_id"):
            for c, lw, lab in ((col[0], 1.2, "code"), (col[1], LW, "EWMA")):
                ax.plot(g["time_s"], g[c] * scale, color=PATH_COLOR.get(k, "k"), lw=lw,
                        ls=PATH_STYLE.get(k, "-"), label="P%d %s" % (k, lab))
    elif col not in ts.columns:
        ax.text(0.5, 0.5, "no column %s" % col, transform=ax.transAxes, ha="center")
    else:
        for k, g in ts.groupby("path_id"):
            kw = dict(color=PATH_COLOR.get(k, "k"), lw=LW, ls=PATH_STYLE.get(k, "-"),
                      marker=PATH_MARK.get(k, "o"), markevery=every, ms=6, label="P%d" % k)
            if step:
                ax.step(g["time_s"], g[col] * scale, where="post", **kw)
            else:
                ax.plot(g["time_s"], g[col] * scale, **kw)
    if col == "subflow_state":
        ax.set_yticks([0, 1, 2, 3])
        ax.set_yticklabels(["Validating", "Active", "Closing", "Closed"])
        ax.set_ylim(-0.3, 3.3)
    ax.set_title(title, fontsize=11)
    ax.set_ylabel(ylabel)
    ax.set_xlim(0, tmax)
    ax.grid(alpha=0.3)
    ax.legend(fontsize=9, loc="best", handlelength=4)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("run_dir")
    ap.add_argument("--tmax", type=float, default=None, help="x-axis end (app time, s)")
    a = ap.parse_args()
    use_korean_font()
    ts = read_timeseries(os.path.join(a.run_dir, "timeseries.csv"))
    evp = os.path.join(a.run_dir, "events.csv")
    ev = pd.read_csv(evp) if os.path.exists(evp) else None
    tmax = a.tmax if a.tmax else ts["time_s"].max()
    ts = ts[ts["time_s"] <= tmax]
    dt = ts["time_s"].diff()
    dt = dt[dt > 0].median() if (dt > 0).any() else 0.1
    every = max(1, int(round(0.5 / dt)))
    xlabel = "app time (s)   [gray = path cut, orange = degraded]"

    out_dir = os.path.join(a.run_dir, "timeseries")
    os.makedirs(out_dir, exist_ok=True)
    for i, var in enumerate(VARS, 1):
        fig, ax = plt.subplots(figsize=(11, 4.2))
        draw(ax, ts, ev, tmax, var, every)
        ax.set_xlabel(xlabel)
        fig.tight_layout()
        fig.savefig(os.path.join(out_dir, "%02d_%s.png" % (i, var[0])), dpi=110)
        plt.close(fig)

    cols = 2
    rows = math.ceil(len(VARS) / cols)
    fig, axes = plt.subplots(rows, cols, figsize=(18, 3.2 * rows), sharex=True)
    for ax, var in zip(axes.flat, VARS):
        draw(ax, ts, ev, tmax, var, every)
    for ax in list(axes.flat)[len(VARS):]:
        ax.axis("off")
    for ax in axes[-1]:
        ax.set_xlabel(xlabel)
    fig.tight_layout()
    overview = os.path.join(a.run_dir, "timeseries.png")
    fig.savefig(overview, dpi=90)
    print("%s (+ %d charts in %s)" % (overview, len(VARS), out_dir))


if __name__ == "__main__":
    main()
