#!/usr/bin/env python3
"""summary.py - one-page summary of a run_sweep result (table image + overview figure + markdown).

  python3 summary.py results/w2/<ts>        # -> <run>/summary/{summary_table.png, summary_overview.png, summary.md}

summary_table.png    scenario x scheduler: median completion time, completion rate, rank, '+x %' vs the best,
                     colour = how much slower than the best scheduler of that scenario
summary_overview.png one row per scenario: completion time of every seed (box + dots, unfinished runs as x at
                     the top), completion rate, share of bytes on P0/P1, throughput over time (paper Fig. 9b/10b definition)
summary_throughput.png  throughput over time, top: paper Fig. 9b/10b definition, bottom: bytes received per
                     0.25 s; one line per scheduler = median over the seeds still receiving
panels/              every panel above as its own 300 dpi file: {scenario}_{completion_time, finished,
                     p0_share, rate_0.25s, tput_paper, tput_cumavg}.png, plus {scenario}_tput_3defs.png
                     (received per 0.25 s | cumulative average of both paths | paper definition, same y axis)
tput_compare.csv     per scenario x scheduler: time-average and peak of the throughput curve, paper definition vs
                     received per 0.25 s (median over seeds), rank of each, and whether the ranks agree
summary.md           the same numbers as markdown tables + significant paired differences (from stats.csv)
"""
import sys
import warnings
from pathlib import Path

import numpy as np
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.patches import Rectangle  # noqa: E402

ORDER = ["RR", "MinRTT", "BLEST", "ECF", "Peekaboo", "EAT", "MinRTT-multi"]
SHORT = {"MinRTT": "MRTT", "MinRTT-multi": "MRTT-M"}
COLOR = {"RR": "green", "MinRTT": "red", "BLEST": "blue", "ECF": "c", "Peekaboo": "orange",
         "EAT": "purple", "MinRTT-multi": "brown"}
SCEN = ["dominating", "competing", "degrade"]
SCEN_DESC = {"dominating": "P1 faster & shorter delay (paper: stable)",
             "competing": "P0 short delay / P1 more bandwidth (paper: unstable)",
             "degrade": "dominating, paths swapped at 5 s"}


def sh(s):
    return SHORT.get(s, s)


def load(R):
    d = pd.read_csv(R / "runs.csv").drop_duplicates(["scenario", "scheduler", "seed"], keep="last")
    d["complete"] = d["complete"].astype(str).str.lower().eq("true")
    d["completion_s"] = pd.to_numeric(d["completion_s"], errors="coerce")
    scens = [s for s in SCEN if s in set(d.scenario)] + sorted(set(d.scenario) - set(SCEN))
    scheds = [s for s in ORDER if s in set(d.scheduler)] + sorted(set(d.scheduler) - set(ORDER))
    return d, scens, scheds


def table(d, scens, scheds):
    rows = []
    for sc in scens:
        for s in scheds:
            g = d[(d.scenario == sc) & (d.scheduler == s)]
            ok = g[g.complete]
            rows.append({"scenario": sc, "scheduler": s, "n": len(g), "n_ok": len(ok),
                         "rate": len(ok) / len(g) if len(g) else np.nan,
                         "median": ok.completion_s.median(), "q1": ok.completion_s.quantile(.25),
                         "q3": ok.completion_s.quantile(.75),
                         "p0_share": g.p0_share.astype(float).mean()})
    t = pd.DataFrame(rows)
    # rank only schedulers with >= half of the runs finished (a median of 5 finished runs is not comparable)
    t["rankable"] = t.rate >= 0.5
    t["rank"] = np.nan
    t["vs_best"] = np.nan
    for sc in scens:
        m = (t.scenario == sc) & t.rankable
        best = t.loc[m, "median"].min()
        t.loc[m, "rank"] = t.loc[m, "median"].rank(method="min")
        t.loc[t.scenario == sc, "vs_best"] = t.loc[t.scenario == sc, "median"] / best - 1
    return t


def table_png(t, scens, scheds, out):
    n, m = len(scens), len(scheds)
    fig, ax = plt.subplots(figsize=(1.55 * m + 2.6, 1.15 * n + 1.5))
    cmap = plt.get_cmap("RdYlGn_r")
    for i, sc in enumerate(scens):
        for j, s in enumerate(scheds):
            r = t[(t.scenario == sc) & (t.scheduler == s)].iloc[0]
            if not r.rankable:
                col, txt = (0.85, 0.85, 0.85), f"{r['median']:.2f}\n{r.n_ok}/{r.n} done\n(too few)"
            else:
                col = cmap(min(r.vs_best / 0.4, 1.0) * 0.85 + 0.05)
                txt = f"{r['median']:.2f} s\n{r.n_ok}/{r.n} done\n#{int(r['rank'])}" + \
                      ("" if r.vs_best < 1e-9 else f"  +{r.vs_best:.0%}")
            ax.add_patch(Rectangle((j, n - 1 - i), 1, 1, color=col, ec="white", lw=2))
            best = r.rankable and r["rank"] == 1
            ax.text(j + 0.5, n - 0.5 - i, txt, ha="center", va="center", fontsize=10,
                    fontweight="bold" if best else "normal")
            if best:
                ax.add_patch(Rectangle((j + 0.03, n - 1 - i + 0.03), 0.94, 0.94, fill=False, ec="black", lw=2.5))
    ax.set_xlim(0, m)
    ax.set_ylim(0, n)
    ax.set_xticks([j + 0.5 for j in range(m)], [sh(s) for s in scheds], fontsize=12, fontweight="bold")
    ax.xaxis.tick_top()
    ax.set_yticks([n - 0.5 - i for i in range(n)], [f"{sc}\n{SCEN_DESC.get(sc, '')}" for sc in scens], fontsize=9)
    ax.tick_params(length=0)
    for sp in ax.spines.values():
        sp.set_visible(False)
    ax.set_title("Median completion time (finished runs, s)  |  runs finished  |  rank, % slower than the best\n"
                 "green = fastest in the scenario, red = >= 40 % slower, grey = fewer than half finished, "
                 "box = best", fontsize=10, pad=34)
    fig.tight_layout()
    fig.savefig(out, dpi=130)
    plt.close(fig)


def draw_box(a0, d, sc, scheds, rng):
    """completion time of each seed: box + dots, unfinished runs as x at the top"""
    x = np.arange(len(scheds))
    g = d[d.scenario == sc]
    ok = g[g.complete]
    top = ok.completion_s.quantile(0.98) * 1.08 if len(ok) else 30
    data = [ok[ok.scheduler == s].completion_s.values for s in scheds]
    bp = a0.boxplot(data, positions=x, widths=0.55, showfliers=False, patch_artist=True)
    for k, s in enumerate(scheds):
        bp["boxes"][k].set(facecolor=COLOR.get(s, "grey"), alpha=0.25, edgecolor=COLOR.get(s, "grey"))
        bp["medians"][k].set(color="black", lw=2)
        v = data[k]
        a0.scatter(k + rng.uniform(-0.18, 0.18, len(v)), np.minimum(v, top), s=12, color=COLOR.get(s, "grey"),
                   alpha=0.8, zorder=3)
        nf = int((g.scheduler == s).sum() - len(v))
        if nf:
            a0.scatter([k], [top * 0.985], marker="x", s=60, color="black", zorder=4)
            a0.text(k + 0.12, top * 0.985, f"{nf} unfinished", fontsize=8, va="center")
        if len(v):
            a0.text(k - 0.33, np.median(v), f"{np.median(v):.2f}", fontsize=8, va="center", ha="right")
    lo = ok.completion_s.quantile(0.01) * 0.9 if len(ok) else 0
    a0.set_ylim(lo, top * 1.02)
    a0.set_xlim(-0.85, len(scheds) - 0.4)
    a0.set_xticks(x, [sh(s) for s in scheds], fontweight="bold")
    a0.set_ylabel("completion time (s)")
    a0.grid(axis="y", ls="--", alpha=.5)


def draw_rate(a1, t, sc, scheds):
    """share of runs that finished"""
    x = np.arange(len(scheds))
    tt = t[t.scenario == sc].set_index("scheduler").loc[scheds]
    a1.bar(x, tt.rate * 100, color=[COLOR.get(s, "grey") for s in scheds], alpha=0.75)
    for k, r in enumerate(tt.itertuples()):
        a1.text(k, r.rate * 100 + 1.5, f"{r.n_ok}/{r.n}", ha="center", fontsize=8)
    a1.set_ylim(0, 112)
    a1.set_xticks(x, [sh(s) for s in scheds], rotation=45, fontsize=8)
    a1.grid(axis="y", ls="--", alpha=.5)


def draw_share(a2, t, sc, scheds):
    """share of bytes received on P0 / P1 (mean over the seeds)"""
    x = np.arange(len(scheds))
    tt = t[t.scenario == sc].set_index("scheduler").loc[scheds]
    a2.bar(x, tt.p0_share * 100, color="tab:green", label="P0")
    a2.bar(x, (1 - tt.p0_share) * 100, bottom=tt.p0_share * 100, color="tab:red", label="P1")
    for k, r in enumerate(tt.itertuples()):
        a2.text(k, r.p0_share * 100 / 2, f"{r.p0_share:.0%}", ha="center", va="center", fontsize=7,
                color="white", rotation=90)
        a2.text(k, r.p0_share * 100 + (1 - r.p0_share) * 100 / 2, f"{1 - r.p0_share:.0%}", ha="center",
                va="center", fontsize=7, color="white", rotation=90)
    a2.set_ylim(0, 100)
    a2.set_xticks(x, [sh(s) for s in scheds], rotation=45, fontsize=8)


BOX_TITLE = "completion time of each seed (box = IQR, line = median; values above the top are drawn at the top)"
RATE_TITLE = "throughput over time: received per 0.25 s\n(median over seeds)"
PAPER_TITLE = "instantaneous throughput, paper Fig. 9b/10b definition\n(median over seeds)"
CUM_TITLE = "cumulative average, both paths (bytes since first rx)\n(median over seeds)"


def overview_png(R, d, t, scens, scheds, out):
    n = len(scens)
    fig, axs = plt.subplots(n, 4, figsize=(23, 4.1 * n), gridspec_kw={"width_ratios": [3.2, 1.25, 1.25, 2.6]})
    axs = np.atleast_2d(axs)
    rng = np.random.default_rng(0)
    for i, sc in enumerate(scens):
        a0, a1, a2, a3 = axs[i]
        draw_box(a0, d, sc, scheds, rng)
        a0.set_title(f"{sc}: {BOX_TITLE}", fontsize=10, loc="left")
        draw_rate(a1, t, sc, scheds)
        a1.set_title("runs finished (%)", fontsize=10)
        draw_share(a2, t, sc, scheds)
        a2.set_title("bytes received per path (%)", fontsize=10, pad=18 if i == 0 else 6)
        if i == 0:
            a2.legend(fontsize=8, loc="lower center", bbox_to_anchor=(0.5, 1.07), ncol=2, frameon=False)
        draw_tput(a3, R, d, sc, scheds, tput_series, legend_loc="lower right")
        a3.set_ylabel("Instantaneous Throughput (Mbps)")
        a3.set_title(PAPER_TITLE, fontsize=10)
    fig.tight_layout()
    fig.savefig(out, dpi=110)
    plt.close(fig)


def panels_png(R, d, t, scens, scheds, out_dir, dpi=300):
    """every panel of summary_overview.png and summary_throughput.png as its own file:
    {scenario}_{completion_time, finished, p0_share, rate_0.25s, tput_paper}.png"""
    out_dir.mkdir(exist_ok=True)
    rng = np.random.default_rng(0)   # same jitter sequence as overview_png
    made = []

    def save(fig, name):
        fig.tight_layout()
        fig.savefig(out_dir / name, dpi=dpi)
        plt.close(fig)
        made.append(name)

    for sc in scens:
        fig, ax = plt.subplots(figsize=(8, 4.5))
        draw_box(ax, d, sc, scheds, rng)
        ax.set_title(f"{sc}: {BOX_TITLE}", fontsize=9, loc="left")
        save(fig, f"{sc}_completion_time.png")

        fig, ax = plt.subplots(figsize=(4, 4))
        draw_rate(ax, t, sc, scheds)
        ax.set_title(f"{sc}: runs finished (%)", fontsize=10)
        save(fig, f"{sc}_finished.png")

        fig, ax = plt.subplots(figsize=(4.8, 4))
        draw_share(ax, t, sc, scheds)
        ax.set_title(f"{sc}: bytes received per path (%)", fontsize=10)
        ax.legend(fontsize=8, loc="center left", bbox_to_anchor=(1.01, 0.5), frameon=False)
        save(fig, f"{sc}_p0_share.png")

        fig, ax = plt.subplots(figsize=(6.5, 4.5))
        draw_tput(ax, R, d, sc, scheds, rate_series)
        ax.set_ylabel("Instantaneous Throughput (Mbps)")
        ax.set_title(f"{sc}: {RATE_TITLE}", fontsize=10)
        save(fig, f"{sc}_rate_0.25s.png")

        fig, ax = plt.subplots(figsize=(6.5, 4.5))
        draw_tput(ax, R, d, sc, scheds, tput_series, legend_loc="lower right")
        ax.set_ylabel("Instantaneous Throughput (Mbps)")
        ax.set_title(f"{sc}: {PAPER_TITLE}", fontsize=10)
        save(fig, f"{sc}_tput_paper.png")

        fig, ax = plt.subplots(figsize=(6.5, 4.5))
        draw_tput(ax, R, d, sc, scheds, cum_series, legend_loc="lower right")
        ax.set_ylabel("Instantaneous Throughput (Mbps)")
        ax.set_title(f"{sc}: {CUM_TITLE}", fontsize=10)
        save(fig, f"{sc}_tput_cumavg.png")

        # the three definitions side by side, same y axis
        fig, axs = plt.subplots(1, 3, figsize=(18, 4.8), sharey=True)
        for ax, series, title, loc in ((axs[0], rate_series, RATE_TITLE, "upper right"),
                                       (axs[1], cum_series, CUM_TITLE, "lower right"),
                                       (axs[2], tput_series, PAPER_TITLE, "lower right")):
            draw_tput(ax, R, d, sc, scheds, series, legend_loc=loc)
            ax.set_title(f"{sc}: {title}", fontsize=10)
        axs[0].set_ylabel("Instantaneous Throughput (Mbps)")
        axs[0].set_ylim(bottom=0)
        save(fig, f"{sc}_tput_3defs.png")
    return made


def tput_series(path, finish):
    """paper figure9b/10b definition: pair each flow-1 line of rx.txt with the next flow-3 line and sum
    column 6 (P0 + P1 Mbps, as reported by FlowMonitor every 50 ms); stop at the run's finish time"""
    pts, c = [], []
    for line in Path(path).read_text().splitlines():
        t = line.split("\t")
        if len(t) < 6:
            continue
        if t[0] == "1" and not c:
            c = [float(t[1]), float(t[5])]
        elif t[0] == "3" and len(c) == 2:
            c[1] += float(t[5])
            if c[0] > finish:
                break
            pts.append(c)
            c = []
    return np.array(pts) if pts else np.empty((0, 2))


def rate_series(path, finish, win=0.25):
    """received rate in each `win` window: difference of the cumulative rxBytes (column 3) of flow 1 + flow 3"""
    cum = {"1": [], "3": []}
    for line in Path(path).read_text().splitlines():
        t = line.split("\t")
        if len(t) >= 3 and t[0] in cum:
            cum[t[0]].append((float(t[1]), float(t[2])))
    if not cum["1"] or not cum["3"]:
        return np.empty((0, 2))
    end = min(finish, cum["1"][-1][0], cum["3"][-1][0])
    g = np.arange(1.0, end + 1e-9, win)
    if len(g) < 2:
        return np.empty((0, 2))
    tot = sum(np.interp(g, *np.array(cum[k]).T, left=0) for k in ("1", "3"))
    return np.column_stack([g[1:], np.diff(tot) * 8 / win / 1e6])


def cum_series(path, finish):
    """cumulative average of both paths together: (rxBytes of flow 1 + flow 3) * 8 / 1e6 / (t - first rx time);
    unlike the paper definition an idle path adds nothing, and the unit is Mbps (1e6), not 2^20"""
    cum = {"1": [], "3": []}
    for line in Path(path).read_text().splitlines():
        t = line.split("\t")
        if len(t) >= 3 and t[0] in cum:
            cum[t[0]].append((float(t[1]), float(t[2])))
    if not cum["1"] or not cum["3"]:
        return np.empty((0, 2))
    t1, b1 = np.array(cum["1"]).T
    t3, b3 = np.array(cum["3"]).T
    g = t1[t1 <= finish]
    tot = b1[:len(g)] + np.interp(g, t3, b3, left=0)
    rx = np.nonzero(tot > 0)[0]
    if len(rx) < 2:
        return np.empty((0, 2))
    t0 = g[rx[0]] - 0.05          # first sample with data: the bytes arrived within the previous 50 ms
    g, tot = g[rx[0]:], tot[rx[0]:]
    return np.column_stack([g, tot * 8 / 1e6 / (g - t0)])


def draw_tput(ax, R, d, sc, scheds, series, step=0.05, legend_loc="upper right"):
    """median over the seeds of one scenario, one line per scheduler"""
    grid = np.arange(1.0, 30.0 + 1e-9, step)
    xmax = 0
    for s in scheds:
        g = d[(d.scenario == sc) & (d.scheduler == s)]
        rows = []
        for r in g.itertuples():
            f = list((R / "raw" / f"{sc}__{s}__s{r.seed}").glob("scheduler*-rx.txt"))
            if not f:
                continue
            # last stream frame received; unfinished runs stop there too (FlowMonitor keeps logging
            # after the connection closed, which would only show a decaying average)
            fin = float(r.ct_abs_s) if r.ct_abs_s == r.ct_abs_s else float("inf")
            p = series(f[0], fin)
            if len(p) < 2:
                continue
            v = np.interp(grid, p[:, 0], p[:, 1], left=np.nan, right=np.nan)
            v[grid > (fin if np.isfinite(fin) else p[-1, 0])] = np.nan      # finished or stopped
            rows.append(v)
        if not rows:
            continue
        A = np.vstack(rows)
        keep = np.sum(~np.isnan(A), axis=0) >= max(1, len(rows) / 2)   # at least half of the seeds receiving
        with np.errstate(all="ignore"), warnings.catch_warnings():
            warnings.simplefilter("ignore", RuntimeWarning)
            med = np.nanmedian(A, axis=0)
        med[~keep] = np.nan
        col = COLOR.get(s, "grey")
        ax.plot(grid, med, color=col, lw=2, label=sh(s))
        if keep.any():
            xmax = max(xmax, grid[keep][-1])
    ax.set_xlim(0, xmax + 0.5 if xmax else 30)
    ax.set_ylim(bottom=0)
    ax.grid(ls="--", alpha=.5)
    ax.set_xlabel("time (s)  (app starts at 1 s)")
    if sc == "degrade" and series is rate_series:
        ax.axvline(5, color="k", ls=":", lw=1)
        ax.text(5.1, ax.get_ylim()[1] * 0.97, "paths swapped", fontsize=8, va="top")
    ax.legend(fontsize=7, ncol=2, loc=legend_loc)


def throughput_png(R, d, scens, scheds, out):
    n = len(scens)
    fig, axs = plt.subplots(2, n, figsize=(6.2 * n, 8.6), squeeze=False)
    for row, series in ((0, tput_series), (1, rate_series)):
        for i, sc in enumerate(scens):
            ax = axs[row, i]
            draw_tput(ax, R, d, sc, scheds, series, legend_loc="lower right" if row == 0 else "upper right")
            if i == 0:
                ax.set_ylabel("Instantaneous Throughput (Mbps)\n" + ("paper definition" if row == 0 else "received per 0.25 s"))
            ax.set_title(f"{sc}: " + ("instantaneous throughput, paper Fig. 9b/10b definition" if row == 0 else
                                      "received rate per 0.25 s window") + "\nmedian over seeds",
                         fontsize=10)
    fig.suptitle("Throughput over time (curves stop when fewer than half of the seeds are still receiving)",
                 fontsize=11)
    fig.tight_layout()
    fig.savefig(out, dpi=120)
    plt.close(fig)

def tput_compare(R, d, scens, scheds):
    """paper definition (tput_series) vs received per 0.25 s (rate_series), per run: time-average and peak of the
    curve up to the run's finish; then the median over the seeds and the rank of the schedulers by the average"""
    rows = []
    for sc in scens:
        for s in scheds:
            v = {"paper": ([], []), "rate": ([], [])}
            for r in d[(d.scenario == sc) & (d.scheduler == s)].itertuples():
                f = list((R / "raw" / f"{sc}__{s}__s{r.seed}").glob("scheduler*-rx.txt"))
                if not f:
                    continue
                fin = float(r.ct_abs_s) if r.ct_abs_s == r.ct_abs_s else float("inf")
                for k, series in (("paper", tput_series), ("rate", rate_series)):
                    p = series(f[0], fin)
                    p = p[np.isfinite(p[:, 1])]      # paper series is nan until both paths have received data
                    if len(p) < 2:
                        continue
                    v[k][0].append(np.trapz(p[:, 1], p[:, 0]) / (p[-1, 0] - p[0, 0]))
                    v[k][1].append(p[:, 1].max())
            rows.append({"scenario": sc, "scheduler": s, "n": len(v["paper"][0]),
                         "paper_avg": np.median(v["paper"][0]) if v["paper"][0] else np.nan,
                         "rate_avg": np.median(v["rate"][0]) if v["rate"][0] else np.nan,
                         "paper_peak": np.median(v["paper"][1]) if v["paper"][1] else np.nan,
                         "rate_peak": np.median(v["rate"][1]) if v["rate"][1] else np.nan})
    c = pd.DataFrame(rows)
    for k in ("paper", "rate"):
        c[f"{k}_rank"] = c.groupby("scenario")[f"{k}_avg"].rank(ascending=False, method="min")
    c["avg_diff_pct"] = (c.paper_avg / c.rate_avg - 1) * 100
    c["rank_same"] = c.paper_rank == c.rate_rank
    return c


def md(t, scens, scheds, stats, out, R, cmp=None):
    L = [f"# 결과 요약 ({R.parent.name}/{R.name})", "",
         "![요약표](summary_table.png)", "",
         "## 완료 시간 중앙값 (초, 완료된 실행만) · 순위", "",
         "| 시나리오 | " + " | ".join(sh(s) for s in scheds) + " |", "|---|" + "---|" * len(scheds)]
    for sc in scens:
        cells = []
        for s in scheds:
            r = t[(t.scenario == sc) & (t.scheduler == s)].iloc[0]
            if not r.rankable:
                cells.append(f"{r['median']:.2f} (완료 {r.n_ok}/{r.n}, 순위 제외)")
            else:
                c = f"{r['median']:.2f} #{int(r['rank'])}"
                cells.append(f"**{c}**" if r["rank"] == 1 else c)
        L.append(f"| {sc} | " + " | ".join(cells) + " |")
    L += ["", "완료한 실행이 절반 미만인 스케줄러는 중앙값이 남은 소수 seed에만 기대므로 순위에서 뺐습니다.", "",
          "## 완료율과 P0 비율", "",
          "| 시나리오 | 항목 | " + " | ".join(sh(s) for s in scheds) + " |", "|---|---|" + "---|" * len(scheds)]
    for sc in scens:
        tt = t[t.scenario == sc].set_index("scheduler")
        L.append(f"| {sc} | 완료 | " + " | ".join(f"{tt.loc[s, 'n_ok']}/{tt.loc[s, 'n']}" for s in scheds) + " |")
        L.append("| | P0 비율 | " + " | ".join(f"{tt.loc[s, 'p0_share']:.0%}" for s in scheds) + " |")
    L += ["", "![개요](summary_overview.png)", "",
          "## 순간 처리량 (seed 중앙값)", "", "![처리량](summary_throughput.png)", "",
          "위 줄은 논문 Fig. 9b/10b와 같은 정의(FlowMonitor가 50 ms마다 기록하는, 첫 수신부터의 평균 처리율을 "
          "두 경로 합한 값)라 누적 평균처럼 완만합니다. 아래 줄은 0.25초마다 실제로 받은 양입니다. "
          "선은 스케줄러별 seed 중앙값이고, seed 절반 이상이 수신을 멈추면 선을 끊습니다.", ""]
    if cmp is not None:
        L += ["## 처리량 정의 비교: 논문 정의 vs 0.25초 구간", "",
              "실행마다 완료 시각까지의 곡선 시간 평균·최댓값을 구하고 seed 중앙값을 냈습니다. "
              "순위는 시간 평균이 큰 순서입니다 (Mbps).", "",
              "| 시나리오 | 스케줄러 | 논문 평균 | 0.25s 평균 | 차이 | 논문 최대 | 0.25s 최대 | 논문 순위 | 0.25s 순위 | 순위 같음 |",
              "|---|---|---|---|---|---|---|---|---|---|"]
        for r in cmp.itertuples():
            L.append(f"| {r.scenario} | {sh(r.scheduler)} | {r.paper_avg:.2f} | {r.rate_avg:.2f} | "
                     f"{r.avg_diff_pct:+.0f}% | {r.paper_peak:.2f} | {r.rate_peak:.2f} | {r.paper_rank:.0f} | "
                     f"{r.rate_rank:.0f} | {'O' if r.rank_same else 'X'} |")
        L.append("")
    if stats is not None:
        sig = stats[stats.sig.astype(str) == "*"]
        L += ["## 같은 seed 짝 비교에서 유의한 차이 (Holm p < 0.05)", "",
              "| 시나리오 | 빠른 쪽 | 느린 쪽 | 짝 수 | 중앙값 차 (초) | 빠른 쪽이 이긴 seed |", "|---|---|---|---|---|---|"]
        for _, r in sig.iterrows():
            fast, slow, md_, wr = (r.A, r.B, r.median_diff, r.win_rate) if r.median_diff < 0 else \
                (r.B, r.A, -r.median_diff, 1 - r.win_rate)
            L.append(f"| {r.scenario} | {sh(fast)} | {sh(slow)} | {int(r.n_pair)} | {abs(md_):.2f} | {wr:.0%} |")
        L += ["", "나머지 쌍은 차이가 유의하지 않습니다. 전체 표는 `../stats.md`."]
    out.write_text("\n".join(L) + "\n", encoding="utf-8")


def main(run_dir):
    R = Path(run_dir)
    d, scens, scheds = load(R)
    t = table(d, scens, scheds)
    o = R / "summary"
    o.mkdir(exist_ok=True)
    table_png(t, scens, scheds, o / "summary_table.png")
    overview_png(R, d, t, scens, scheds, o / "summary_overview.png")
    throughput_png(R, d, scens, scheds, o / "summary_throughput.png")
    panels = panels_png(R, d, t, scens, scheds, o / "panels")
    st = pd.read_csv(R / "stats.csv") if (R / "stats.csv").exists() else None
    cmp = tput_compare(R, d, scens, scheds)
    cmp.to_csv(o / "tput_compare.csv", index=False, float_format="%.4g")
    md(t, scens, scheds, st, o / "summary.md", R, cmp)
    t.to_csv(o / "summary.csv", index=False, float_format="%.4g")
    print(f"[summary] {o}: summary_table.png, summary_overview.png, summary_throughput.png, summary.md, summary.csv, "
          f"tput_compare.csv, panels/ ({len(panels)} files)")


if __name__ == "__main__":
    main(sys.argv[1])
