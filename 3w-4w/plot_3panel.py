#!/usr/bin/env python3
"""Time chart of one run in three tiers (task brief 4.3): receive rate, RTT + cwnd, cumulative bytes.

  python3 plot_3panel.py <run_dir>/raw/<entry>__<scheduler>__s<seed> [more run folders ...] [--tmax 15] [--out DIR]

Writes panel3.png into each run folder, or <DIR>/<run folder name>.png with --out. P0 blue, P1 red. On top: state of
both links and whether the application receives data (red = below the stall limit of kpi.py, with the length in s).
  upper   receive rate of each path under its link rate: white space below the line = link not used
  middle  RTT, broken where no new sample came for more than 1 s; thin line = propagation delay both ways;
          cwnd (line) and bytes in flight (dotted); bar at the bottom = data unacknowledged but no loss timer
  lower   bytes that arrived on the paths (area) and bytes the application got (black line)
"""
import argparse
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from matplotlib.ticker import FuncFormatter  # noqa: E402

from kpi import REF_S, STALL_FRACTION, end_state, per_interval, windows  # noqa: E402
from log_columns import read_events, read_timeseries  # noqa: E402
from plot_style import C, END_KO, SCENARIO_KO, use_korean_font  # noqa: E402

MIN_LABEL_S = 0.3        # shorter stalls are drawn without their length
FALLBACK_LIMIT = 1.0     # Mb/s, stall limit without a handover event (example of the brief)
RTT_GAP_S = 1.0          # RTT line is broken when the sample did not change for longer


def link_rows(ev, k, tmax):
    """[(start, end, rate, delay, cut, changed)] of path k."""
    g = ev[ev["path"].eq(k)].sort_values("t_app_s")
    t = [min(x, tmax) for x in g["t_app_s"]] + [tmax]
    first = g.iloc[0]
    return [(t[i], t[i + 1], r.rate_mbps, r.delay_ms, r.cut == 1, r.rate_mbps < first.rate_mbps or r.loss > first.loss)
            for i, r in enumerate(g.itertuples()) if t[i + 1] > t[i]]


def stall_limit(app, dt, ev):
    """Mb/s below which the application counts as stalled: definition of stall_dur_s, else FALLBACK_LIMIT."""
    w = windows(ev)
    if w is None:
        return FALLBACK_LIMIT
    end = np.asarray(app.index) * dt
    ref = app[(end > w["t_ev"] - REF_S + 1e-6) & (end <= w["t_ev"] + 1e-6)].mean()
    return STALL_FRACTION * ref if ref > 0 else FALLBACK_LIMIT


def spans(flag, dt):
    """Consecutive True bins -> [(start s, end s)]; bin i covers ((i - 1) dt, i dt]."""
    out = []
    for i, on in zip(flag.index, flag.to_numpy()):
        if not on:
            continue
        if out and abs(out[-1][1] - (i - 1) * dt) < 1e-6:
            out[-1][1] = i * dt
        else:
            out.append([(i - 1) * dt, i * dt])
    return [tuple(x) for x in out]


def rtt_line(g):
    """(times, SRTT) of the bins with a new RTT sample, with a break after every pause longer than RTT_GAP_S.
    A new sample can equal the last one, then only the SRTT moves."""
    fresh = g[g["rtt_last_ms"].diff().fillna(g["rtt_last_ms"]).ne(0) | g["srtt_ms"].diff().fillna(0).ne(0)]
    t, v = [], []
    for x, y in zip(fresh["time_s"], fresh["srtt_ms"]):
        if t and x - t[-1] > RTT_GAP_S + 1e-6:
            t.append(t[-1])
            v.append(np.nan)
        t.append(x)
        v.append(y)
    return t, v


def status_rows(ax, ev, app, dt, limit, tmax, fct):
    for y, k in ((2, 0), (1, 1)):
        for a, z, rate, delay, cut, changed in link_rows(ev, k, tmax):
            ax.broken_barh([(a, z - a)], (y + 0.08, 0.84), facecolor="0.35" if cut else C["degraded"] if changed else "0.9",
                           edgecolor="w", lw=1)
            wide = (z - a) / tmax > 0.1
            txt = ("단절" if cut else "%g Mb/s · %g ms" % (rate, delay)) if wide else ("단절" if cut else "%g" % rate)
            ax.text((a + z) / 2, y + 0.5, txt, ha="center", va="center", fontsize=9, color="w" if cut else "k")
    end = min(tmax, fct) if fct else tmax
    ax.broken_barh([(0, end)], (0.08, 0.84), facecolor=C["ok"], lw=0)
    for a, z in spans(app < limit, dt):
        if a >= end - dt:                 # after the completion, or the partly used bin of the completion
            continue
        length, z = z - a, min(z, end)    # length of the whole stall, also beyond the right edge
        ax.broken_barh([(a, z - a)], (0.08, 0.84), facecolor=C["stall"], lw=0)
        if length >= MIN_LABEL_S - 1e-6:
            ax.text((a + z) / 2, 0.5, "멈춤 %.1f s" % length if (z - a) / tmax > 0.12 else "%.1f" % length,
                    ha="center", va="center", fontsize=9, color="w")
    if fct and fct < tmax:
        ax.text(fct + 0.05, 0.5, "완료", va="center", fontsize=9)
    ax.set_ylim(0, 3)
    ax.set_yticks([2.5, 1.5, 0.5])
    ax.set_yticklabels(["P0 링크", "P1 링크", "앱 수신"])
    ax.tick_params(length=0, labelbottom=False)
    for s in ax.spines.values():
        s.set_visible(False)


def headline(run_dir, ts):
    """Title: entry, scheduler, seed and how the run ended."""
    name = Path(run_dir).name.split("__")
    text = " · ".join([SCENARIO_KO.get(name[0], name[0])] + name[1:2] + ["seed " + n[1:] for n in name[2:]])
    p = Path(run_dir) / "summary.csv"
    if not p.exists():
        return text, None
    s = pd.read_csv(p).iloc[0]
    done = s["completed"] == 1
    kind = " ".join(end_state(ts, "ok" if done else "incomplete")).strip()
    got = "앱 수신 %.1f / %.0f MB" % (s["rx_bytes"] / 1e6, s["data_size"] / 1e6)
    end = "%.2f s에 완료" % s["fct_s"] if done else "%s, 마지막 앱 수신 %.1f s" % (END_KO.get(kind, "미완료"), s["last_rx_s"])
    return "%s\n%s, %s" % (text, end, got), (float(s["fct_s"]) if done else None)


def draw(run_dir, tmax, path):
    run_dir = Path(run_dir)
    full = read_timeseries(run_dir / "timeseries.csv")
    ev = read_events(run_dir / "events.csv")
    title, fct = headline(run_dir, full)
    tmax = min(tmax, full["time_s"].max())
    ts = full[full["time_s"] <= tmax + 1e-9]
    dt, b = per_interval(full)
    fig, axes = plt.subplots(6, 1, figsize=(13, 13.5), sharex=True,
                             gridspec_kw=dict(height_ratios=[0.95, 1.35, 1.35, 1.5, 1.7, 2.0], hspace=0.13))
    top, rate, rtt, win, cum = axes[0], axes[1:3], axes[3], axes[4], axes[5]
    if "app" in b:
        status_rows(top, ev, b["app"], dt, stall_limit(b["app"], dt, ev), tmax, fct)

    marks = sorted({t for t in ev["t_app_s"] if 0 < t < tmax})
    for ax in axes[1:]:
        ax.grid(alpha=0.25)
        for m in marks:
            ax.axvline(m, color="0.55", lw=0.8, ls=":")
    highest = ev["rate_mbps"].max()
    floor = 1.0                                                     # KB, lower end of the log axis
    total = 0
    for k, g in ts.groupby("path_id"):
        col, name, t = C["path"][k], "P%d" % k, g["time_s"].to_numpy()
        ax = rate[k]
        v = g["inst_thr_mbps"].to_numpy()
        ax.fill_between(np.append(t - dt, t[-1]), np.append(v, v[-1]), step="post", color=col, alpha=0.55, lw=0, label="%s 수신 속도" % name)
        links = link_rows(ev, k, tmax)
        ax.step([x[0] for x in links] + [tmax], [0 if x[4] else x[2] for x in links] + [0 if links[-1][4] else links[-1][2]],
                where="post", color="k", lw=1.4, label="%s 링크 속도" % name)
        ax.set_ylim(0, highest * 1.12)
        ax.set_ylabel("Mb/s")
        rtt.plot(*rtt_line(g), color=col, lw=2.2, marker="o", ms=2.4, label="%s SRTT" % name)
        rtt.step([x[0] for x in links] + [tmax], [2 * x[3] for x in links] + [2 * links[-1][3]], where="post", color=col,
                 lw=0.9, alpha=0.7, label="%s 왕복 전파 지연" % name)
        win.plot(t, (g["cwnd_bytes"] / 1000).clip(lower=floor), color=col, lw=2.2, label="%s cwnd" % name)
        win.plot(t, (g["inflight_bytes"] / 1000).clip(lower=floor), color=col, lw=1.4, ls=":", label="%s 전송 중" % name)
        off = g.set_index((g["time_s"] / dt).round().astype(int))
        off = off["inflight_bytes"].gt(0) & off["alarm_running"].eq(0)
        lasting = [(a, z) for a, z in spans(off, dt) if z - a > 5 * dt]
        for j, (a, z) in enumerate(lasting):
            win.plot([a, z], [floor * (1.25 + 0.45 * k)] * 2, color=col, lw=5, solid_capstyle="butt",
                     label="%s 타이머 꺼짐" % name if j == 0 else None)
        cum.fill_between(t, total, total + g["rx_bytes_total"].to_numpy() / 1e6, color=col, alpha=0.35, lw=0,
                         label="%s로 도착\n(중복·헤더 포함)" % name)
        total = total + g["rx_bytes_total"].to_numpy() / 1e6
    rtt.set_ylabel("RTT (ms)")
    rtt.set_ylim(0, None)
    win.set_yscale("log")
    win.set_ylim(floor, None)
    win.set_ylabel("KB (로그 축)")
    win.yaxis.set_major_formatter(FuncFormatter(lambda v, _: "%g" % v))
    if "app" in b:
        a = ts.drop_duplicates("time_s")
        cum.plot(a["time_s"], a["app_rx_bytes_total"] / 1e6, color="k", lw=2.6, label="앱이 받음")
    cum.set_ylabel("누적 MB")
    cum.set_ylim(0, None)
    for ax in axes[1:]:
        ax.legend(loc="center left", bbox_to_anchor=(1.005, 0.5), fontsize=10, frameon=False)
    cum.set_xlabel("앱 시각 (s)")
    cum.set_xlim(0, tmax)
    fig.align_ylabels(axes[1:])
    fig.suptitle(title, y=0.935, fontsize=14)
    fig.savefig(path, dpi=110, bbox_inches="tight")
    plt.close(fig)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("run_dirs", nargs="+")
    ap.add_argument("--tmax", type=float, default=15.0)
    ap.add_argument("--out", help="write <DIR>/<run folder name>.png instead of <run folder>/panel3.png")
    a = ap.parse_args()
    use_korean_font()
    if a.out:
        Path(a.out).mkdir(parents=True, exist_ok=True)
    n = 0
    for d in map(Path, a.run_dirs):
        if not (d / "timeseries.csv").exists() or not (d / "events.csv").exists():
            print("skipped (no timeseries.csv or events.csv): %s" % d)
            continue
        draw(d, a.tmax, Path(a.out) / (d.name + ".png") if a.out else d / "panel3.png")
        n += 1
    print("%d charts -> %s" % (n, a.out or "panel3.png in each run folder"))


if __name__ == "__main__":
    main()
