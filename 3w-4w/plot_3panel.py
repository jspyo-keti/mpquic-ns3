#!/usr/bin/env python3
"""Three-panel time chart of one run: receive rate, SRTT + cwnd, cumulative received bytes.

  python3 plot_3panel.py <run_dir>/raw/<entry>__<scheduler>__s<seed> [more run folders ...] [--tmax 15] [--out DIR]

Writes panel3.png into each run folder, or <DIR>/<run folder name>.png with --out. P0 solid blue, P1 dashed red;
gray = path cut, orange = degraded. The application rate (black) needs the app_rx_bytes_total column.
"""
import argparse
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import pandas as pd  # noqa: E402

from kpi import per_interval  # noqa: E402
from log_columns import read_timeseries  # noqa: E402
from plot_timeseries import LW, PATH_COLOR, PATH_STYLE, shade_events  # noqa: E402


def draw(run_dir, tmax, path):
    run_dir = Path(run_dir)
    ts = read_timeseries(run_dir / "timeseries.csv")
    ev = pd.read_csv(run_dir / "events.csv")
    tmax = min(tmax, ts["time_s"].max())
    ts = ts[ts["time_s"] <= tmax + 1e-9]
    dt, b = per_interval(ts)
    fig, axes = plt.subplots(3, 1, figsize=(12, 11), sharex=True)
    right = axes[1].twinx()
    for ax in axes:
        shade_events(ax, ev, tmax)
        ax.grid(alpha=0.3)
    for k, g in ts.groupby("path_id"):
        kw = dict(color=PATH_COLOR.get(k, "k"), ls=PATH_STYLE.get(k, "-"))
        axes[0].plot(g["time_s"], g["inst_thr_mbps"], lw=LW, label="P%d received (IP)" % k, **kw)
        axes[1].plot(g["time_s"], g["srtt_ms"], lw=LW, label="P%d SRTT" % k, **kw)
        right.plot(g["time_s"], g["cwnd_bytes"] / 1000, lw=1.2, alpha=0.6, label="P%d cwnd (thin)" % k, **kw)
        axes[2].plot(g["time_s"], g["rx_bytes_total"] / 1e6, lw=LW, label="P%d received (IP)" % k, **kw)
    if "app" in b:
        axes[0].plot(b.index * dt, b["app"], color="k", lw=1.4, label="delivered to the application")
        a = ts.drop_duplicates("time_s")
        axes[2].plot(a["time_s"], a["app_rx_bytes_total"] / 1e6, color="k", lw=1.4, label="delivered to the application")
    axes[0].set_ylabel("Mb/s")
    axes[0].set_title("%s: receive rate per interval (application bursts above the axis are cut off)" % run_dir.name)
    axes[1].set_ylabel("SRTT, EWMA of samples (ms)")
    right.set_ylabel("cwnd (KB)")
    axes[1].set_title("SRTT (thick, left) and congestion window (thin, right)")
    axes[2].set_ylabel("MB")
    axes[2].set_title("Received bytes (cumulative)")
    axes[2].set_xlabel("app time (s)   [gray = path cut, orange = degraded]")
    axes[2].set_xlim(0, tmax)
    for ax in (axes[0], axes[1], right, axes[2]):
        ax.set_ylim(0, None)
    # data held back by head-of-line blocking is delivered at once (> 200 Mb/s): scale by the path rates
    axes[0].set_ylim(0, 1.3 * max(1.0, ts["inst_thr_mbps"].max()))
    h, lab = axes[1].get_legend_handles_labels()
    h2, lab2 = right.get_legend_handles_labels()
    axes[1].legend(h + h2, lab + lab2, loc="upper right", ncol=2, fontsize=9, handlelength=4)
    axes[0].legend(loc="upper right", fontsize=9, handlelength=4)
    axes[2].legend(loc="upper left", fontsize=9, handlelength=4)
    fig.tight_layout()
    fig.savefig(path, dpi=110)
    plt.close(fig)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("run_dirs", nargs="+")
    ap.add_argument("--tmax", type=float, default=15, help="x-axis end (app time, s)")
    ap.add_argument("--out", default=None, help="folder for <run folder name>.png")
    a = ap.parse_args()
    if a.out:
        Path(a.out).mkdir(parents=True, exist_ok=True)
    n = 0
    for d in a.run_dirs:
        if not (Path(d) / "timeseries.csv").exists():
            print("skipped (no timeseries.csv): %s" % d)
            continue
        draw(d, a.tmax, Path(a.out) / (Path(d).resolve().name + ".png") if a.out else Path(d) / "panel3.png")
        n += 1
    print("%d charts" % n)


if __name__ == "__main__":
    main()
