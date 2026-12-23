#!/usr/bin/env python3
"""Every run of one scenario as one row over time: application, P0 and P1 receive rate, no averaging over seeds.

  python3 plot_timeline.py results/<sweep folder> [--tmax 20] [--out DIR]

Writes <DIR>/<entry>.png (default <folder>/plots/timeline). Rows: scheduler, seeds from top to bottom. Left: green =
application receives, red = stalled (limit of kpi.py), white = finished. Middle, right: darker = faster, white =
nothing. Text at the right end: how the run ended (kpi.end_state).
"""
import argparse
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from matplotlib.colors import ListedColormap  # noqa: E402

from kpi import end_state, load_runs, per_interval, read_raw  # noqa: E402
from plot_3panel import link_rows, stall_limit  # noqa: E402
from plot_style import C, END_KO, SCENARIO_KO, use_korean_font  # noqa: E402

GAP = 1                  # empty rows between two schedulers
TIMELINE_TMAX = 20.0     # s


def one_run(run_dir, r, bins):
    """(application state 0 finished / 1 receives / 2 stalled, P0 rate, P1 rate, end text, end type, events)"""
    ts, ev = read_raw(run_dir, r)
    state, p0, p1 = (np.full(bins, np.nan) for _ in range(3))
    if ts is None or ts.empty or ev is None:
        return state, p0, p1, END_KO["crashed"], "crashed", ev
    dt, b = per_interval(ts)
    b = b.reindex(range(1, bins + 1))
    kind, detail = end_state(ts, r["status"])
    if "app" in b:                         # not logged before 2026-12-22: left column stays empty
        n = b["app"].notna().to_numpy()
        state[n] = np.where(b["app"][n] < stall_limit(b["app"].dropna(), dt, ev), 2, 1)
    p0, p1 = b["rx0"].to_numpy(), b["rx1"].to_numpy()
    text = END_KO.get((kind + " " + detail).strip(), "미완료")
    if kind == "completed":
        text = "완료 %.1f s" % r["fct_s"]
    if kind == "completed" and "app" in b:
        last = int(np.ceil(r["fct_s"] / dt - 1e-6))
        state[last:] = 0
        if last <= bins:
            state[last - 1] = 1            # the bin of the completion is only partly used
    return state, p0, p1, text, kind, ev


def draw(run_dir, entry, runs, tmax, path):
    dt = 0.1
    bins = int(round(tmax / dt))
    rows, ticks, texts, y, ev = [], [], [], 0, None
    for sched, g in runs.groupby("scheduler", sort=False):
        ticks.append((y + (len(g) - 1) / 2, sched))
        for r in g.sort_values("seed").to_dict("records"):
            *v, text, kind, e = one_run(run_dir, r, bins)
            ev = e if ev is None else ev
            rows.append(v)
            texts.append((y, text, kind))
            y += 1
        rows += [[np.full(bins, np.nan)] * 3] * GAP
        y += GAP
    rows = rows[:-GAP]
    # columns: application, its end text, P0, P1, color bars
    fig = plt.figure(figsize=(20, 1.8 + 0.21 * len(rows)))
    grid = fig.add_gridspec(2, 6, height_ratios=[1.1, len(rows) * 0.21], hspace=0.03, wspace=0.06,
                            width_ratios=[1.25, 0.2, 1, 1, 0.022, 0.022])
    col = [0, 2, 3]
    axes = np.array([[fig.add_subplot(grid[i, c]) for c in col] for i in (0, 1)])
    rate = ev["rate_mbps"].max()
    marks = sorted({t for t in ev["t_app_s"] if 0 < t < tmax})
    for j, title in enumerate(("앱이 데이터를 받는가 (초록 = 받음, 빨강 = 멈춤, 흰색 = 완료 뒤)",
                               "P0 수신 속도", "P1 수신 속도")):
        ax, top = axes[1, j], axes[0, j]
        data = np.array([r[j] for r in rows], dtype=float)
        kw = dict(aspect="auto", interpolation="nearest", extent=(0, tmax, len(rows) - 0.5, -0.5))
        if j == 0:
            ax.imshow(data, cmap=ListedColormap(["w", C["ok"], C["stall"]]), vmin=0, vmax=2, **kw)
            for yy, text, kind in texts:
                ax.text(tmax * 1.01, yy, text, va="center", fontsize=8.5,
                        color="k" if kind == "completed" else C["stall"])
        else:
            im = ax.imshow(data, cmap=["Blues", "Reds"][j - 1], vmin=0, vmax=rate, **kw)
            cb = fig.colorbar(im, cax=fig.add_subplot(grid[1, 3 + j]))
            cb.set_ticks([] if j == 1 else cb.get_ticks())
            if j == 2:
                cb.set_label("Mb/s")
        ax.set_yticks([t for t, _ in ticks] if j == 0 else [])
        if j == 0:
            ax.set_yticklabels([s for _, s in ticks], fontsize=11)
        ax.tick_params(axis="y", length=0)
        ax.set_xlabel("앱 시각 (s)")
        for m in marks:
            ax.axvline(m, color="k", lw=0.9, ls=":")
        for k in (0, 1):
            for a, z, mbps, delay, cut, changed in link_rows(ev, k, tmax):
                top.broken_barh([(a, z - a)], (1.05 - k, 0.9), edgecolor="w", lw=1,
                                facecolor="0.35" if cut else C["degraded"] if changed else "0.9")
                top.text((a + z) / 2, 1.5 - k, "단절" if cut else "%g" % mbps, ha="center", va="center", fontsize=8.5,
                         color="w" if cut else "k")
        top.set_ylim(0, 2)
        top.set_yticks([1.5, 0.5] if j == 0 else [])
        if j == 0:
            top.set_yticklabels(["P0 링크 Mb/s", "P1 링크 Mb/s"], fontsize=9)
        top.tick_params(length=0, labelbottom=False)
        for s in top.spines.values():
            s.set_visible(False)
        top.set_title(title, fontsize=12)
        ax.set_xlim(0, tmax)
        top.set_xlim(0, tmax)
    fig.suptitle("%s: 한 줄이 실행 1회 (스케줄러마다 위에서부터 seed %d~%d)" % (
        SCENARIO_KO.get(entry, entry), runs["seed"].min(), runs["seed"].max()), va="bottom", fontsize=15,
                 y=0.88 + 0.45 / fig.get_figheight())          # above the column titles for any number of rows
    fig.savefig(path, dpi=100, bbox_inches="tight")
    plt.close(fig)


def draw_all(run_dir, out, tmax):
    out.mkdir(parents=True, exist_ok=True)
    runs = load_runs(run_dir)
    n = 0
    for entry, g in runs.groupby("scenario", sort=False):
        if g["status"].isin(["ok", "incomplete"]).any():
            draw(run_dir, entry, g, tmax, out / (entry + ".png"))
            n += 1
    return n


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("run_dir")
    ap.add_argument("--tmax", type=float, default=TIMELINE_TMAX)
    ap.add_argument("--out", help="default <run_dir>/plots/timeline")
    a = ap.parse_args()
    use_korean_font()
    out = Path(a.out) if a.out else Path(a.run_dir) / "plots" / "timeline"
    print("%d charts -> %s" % (draw_all(Path(a.run_dir), out, a.tmax), out))


if __name__ == "__main__":
    main()
