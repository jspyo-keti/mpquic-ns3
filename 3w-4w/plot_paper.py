#!/usr/bin/env python3
"""Receive rate of both paths, one figure per run, in the style of wns3-draw-figures (P0 blue, P1 red, English).

  python3 plot_paper.py <results>/raw/<entry>__<scheduler>__s<seed> [more run folders ...] --out DIR [--tmax 15]

Writes <DIR>/thr_<run folder name>.png. Light gray = link of the named path is weak (degraded), dark gray = cut. Dotted line =
last data the server application received in a run that did not complete (the paths may still carry data after it).
"""
import argparse
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import pandas as pd  # noqa: E402
from matplotlib.ticker import MaxNLocator  # noqa: E402

from log_columns import read_timeseries  # noqa: E402
from plot_style import C, use_paper_style  # noqa: E402

SHADE = {"weak": "0.91", "cut": "0.78"}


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


def draw(run_dir, tmax, path):
    run_dir = Path(run_dir)
    ts = read_timeseries(run_dir / "timeseries.csv")
    ev = pd.read_csv(run_dir / "events.csv")
    s = pd.read_csv(run_dir / "summary.csv").iloc[0]
    done = s["completed"] == 1
    ts = ts[ts["time_s"] <= (min(tmax, s["fct_s"]) if done else tmax) + 1e-9]
    top = ev["rate_mbps"].max() * 1.45                      # room for the labels above the lines
    fig, ax = plt.subplots()
    for a, z, k, state in link_spans(ev, tmax):
        ax.axvspan(a, z, color=SHADE[state], lw=0, zorder=0)
        ax.text((a + z) / 2, top * 0.98, "P%d\n%s" % (k, state), ha="center", va="top", fontsize=18, linespacing=0.95)
    for k, g in ts.groupby("path_id"):
        ax.plot(g["time_s"], g["inst_thr_mbps"], color=C["path"][k], label="P%d" % k)
    if not done and s["last_rx_s"] < tmax:
        ax.axvline(s["last_rx_s"], ymax=0.84, color="k", ls=":", lw=3, label="App stops (%.1f s)" % s["last_rx_s"])
    ax.set_xlim(0, tmax)
    ax.xaxis.set_major_locator(MaxNLocator(8, integer=True))
    ax.set_ylim(0, top)
    ax.set_xlabel("Time (s)")
    ax.set_ylabel("Instantaneous Throughput (Mbps)")
    ax.legend(loc="lower center", bbox_to_anchor=(0.5, 1.0), ncol=3, columnspacing=1.2, handlelength=1.6)
    fig.savefig(path, dpi=150, bbox_inches="tight")
    plt.close(fig)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("runs", nargs="+")
    ap.add_argument("--tmax", type=float, default=15.0)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    use_paper_style()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    for r in a.runs:
        path = out / ("thr_%s.png" % Path(r).name)
        draw(r, a.tmax, path)
        print(path)


if __name__ == "__main__":
    main()
