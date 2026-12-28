#!/usr/bin/env python3
"""Pictures for the two week 3 acceptance criteria (ID 7 ratio, 7 schedulers x H1~H3 x 5 seeds), one question each.

  python3 plot_w3_summary.py --check results/<d>_w3_handover --ratio results/<d>_w3_ratio_cc1 results/<d>_w3_ratio_cc0 \\
                             [--rtt results/<d>_w3_ratio_rtt/rtt_control.csv] --out results/<d>_w3_summary

  1a_id7_ratio.png         what the scheduler assigned, and what was sent on top of it without the scheduler
  1b_id7_rtt.png           control runs in which only the delay of P1 differs (only with --rtt)
  2a_check_runs.png        how each run ended, and its run time
  2b_series_<profile>.png  time series of one seed, 7 schedulers x H1~H3 on one page
"""
import argparse
import re
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from matplotlib.patches import Patch  # noqa: E402

from kpi import end_state, load_runs, per_interval, read_raw  # noqa: E402
from log_columns import read_timeseries  # noqa: E402
from plot_3panel import link_rows, spans, stall_limit  # noqa: E402
from plot_style import C, END_KO, SCENARIO_KO, use_korean_font  # noqa: E402
from ratio_check import CC, wire_size  # noqa: E402

PROFILES = ["wifi5g", "drone"]
EVENTS = ["none", "ho_fade", "ho_blackout", "ho_mbb", "ho_mbb_emul"]
END_COLOR = {"completed": "#5aa469", "stalled timer_on": "#f0a030", "stalled timer_off": "#c0392b",
             "early_close": "#8e44ad", "time_limit": "#6c8ebf", "crashed": "k", "killed": "0.5"}


# ---------------------------------------------------------------- 1a: ID 7
def split_bytes(run_dir):
    """One row per run: share (%) of the sent bytes that the scheduler assigned / that bypassed it, per path."""
    rows = []
    for r in pd.read_csv(Path(run_dir) / "runs.csv").itertuples():
        arg = dict(re.findall(r"--(\w+)=(\S+)", r.cmd))
        ts = read_timeseries(Path(run_dir) / "raw" / ("%s__%s__s%d" % (r.scenario, r.scheduler, r.seed)) / "timeseries.csv")
        last = ts.groupby("path_id").last()
        total = last["tx_bytes_total"].sum()
        a = np.minimum(last["sched_pkts_total"] * wire_size(ts), last["tx_bytes_total"])
        o = last["tx_bytes_total"] - a
        n = last["sched_pkts_total"]
        rows.append(dict(profile=r.profile, cc=CC[int(arg["CcType"])], target=float(arg["ratio"].split(":")[0]), seed=r.seed,
                         done=r.completed, assigned=100 * n[0] / n.sum(), sent=100 * last["tx_bytes_total"][0] / total,
                         a0=100 * a[0] / total, o0=100 * o[0] / total, o1=100 * o[1] / total, a1=100 * a[1] / total))
    return pd.DataFrame(rows)


def ratio_fig(d, path):
    ccs = [c for c in ("NewReno", "OLIA") if c in set(d["cc"])]
    fig, axes = plt.subplots(2, len(ccs), figsize=(8.6 * len(ccs), 9.4), squeeze=False)
    seg = [("a0", C["path"][0], None), ("o0", "#a9cbe8", "///"), ("o1", "#f2b5b5", "///"), ("a1", C["path"][1], None)]
    for i, p in enumerate(PROFILES):
        for j, cc in enumerate(ccs):
            ax, x = axes[i][j], d[d["profile"].eq(p) & d["cc"].eq(cc)]
            for y, t in enumerate(sorted(x["target"].unique(), reverse=True)):
                g = x[x["target"].eq(t)].sort_values("sent")
                m = g.iloc[(len(g) - 1) // 2]                      # the run with the median sent share
                left = 0
                for col, color, hatch in seg:
                    ax.barh(y, m[col], left=left, color=color, hatch=hatch, edgecolor="w", lw=0, height=0.62)
                    left += m[col]
                ax.plot([t, t], [y - 0.43, y + 0.43], color="k", lw=3.2, solid_capstyle="butt")
                gap = m["sent"] - t
                ax.text(103, y, "%.1f" % m["assigned"], va="center", ha="left", fontsize=12)
                ax.text(118, y, "%.1f" % m["sent"], va="center", ha="left", fontsize=12)
                ax.text(133, y, "%+.1f" % gap, va="center", ha="left", fontsize=12, color=C["stall"] if abs(gap) >= 5 else "k",
                        fontweight="bold" if abs(gap) >= 5 else "normal")
            for xx, s in ((103, "배정\nP0 %"), (118, "실제\nP0 %"), (133, "차이\n%p")):
                ax.text(xx, -0.55, s, va="bottom", ha="left", fontsize=10)
            n = x["target"].nunique()
            ax.set_yticks(range(n))
            ax.set_yticklabels(["%.0f : %.0f" % (t, 100 - t) for t in sorted(x["target"].unique(), reverse=True)], fontsize=12)
            ax.set_ylim(n - 0.4, -0.6)
            ax.set_xlim(0, 100)
            ax.set_ylabel("목표 P0 : P1" if j == 0 else "")
            ax.set_xlabel("보낸 바이트의 비율 (%)")
            ax.set_title("%s, %s" % ({"wifi5g": "Wi-Fi/5G", "drone": "드론"}[p], cc), fontsize=13, loc="left", pad=26)
            for s in ("top", "right"):
                ax.spines[s].set_visible(False)
    fig.legend(handles=[plt.Line2D([], [], color="k", lw=3.2, label="목표"),
                        Patch(color=C["path"][0], label="P0: 스케줄러가 배정"),
                        Patch(facecolor="#a9cbe8", hatch="///", edgecolor="w", label="P0: 스케줄러를 거치지 않음"),
                        Patch(facecolor="#f2b5b5", hatch="///", edgecolor="w", label="P1: 스케줄러를 거치지 않음"),
                        Patch(color=C["path"][1], label="P1: 스케줄러가 배정")],
               loc="lower center", ncol=5, fontsize=11, frameon=False)
    fig.suptitle("ID 7 고정 비율: 배정은 목표와 같고, 차이는 스케줄러를 거치지 않는 패킷(빗금)에서 생김", fontsize=16, y=0.985)
    fig.tight_layout(rect=(0, 0.045, 1, 0.97), w_pad=9)
    fig.savefig(path, dpi=110, bbox_inches="tight")
    plt.close(fig)


# ---------------------------------------------------------------- 1b: control runs, only the delay of P1 differs
def rtt_fig(x, path):
    ccs = [c for c in ("NewReno", "OLIA") if c in set(x["cc"])]
    delays = sorted(x["p1_delay_ms"].unique())
    shade = dict(zip(delays, ["#9ecae1", "#4292c6", "#08306b"]))
    fig, axes = plt.subplots(len(ccs), 3, figsize=(19, 5.1 * len(ccs)), squeeze=False)
    for i, cc in enumerate(ccs):
        d = x[x["cc"].eq(cc)]
        leak, gap, thr = axes[i]
        for k, t, name in ((0, 0, "P0 (목표 0:100일 때)"), (1, 100, "P1 (목표 100:0일 때)")):
            q = d[d["target"].eq(t)].groupby("p1_delay_ms")["bypass_p%d_pkts_per_s" % k].agg(["median", "min", "max"])
            leak.errorbar(2 * q.index, q["median"], yerr=[q["median"] - q["min"], q["max"] - q["median"]], color=C["path"][k],
                          marker="os"[k], ms=9, lw=2.8, capsize=5, label=name)
        leak.set_xticks([2 * v for v in delays])
        leak.set_xlabel("P1 왕복 지연 (ms). P0는 항상 10 ms")
        leak.set_ylabel("%s\n패킷/s" % cc, fontsize=13)
        leak.set_title("목표가 0%인 경로로 나간 패킷", fontsize=13)
        for v in delays:
            g = d[d["p1_delay_ms"].eq(v)].groupby("target")[["sent", "thr_to_last_rx_mbps"]].median()
            kw = dict(color=shade[v], marker="o", ms=8, lw=2.8, label="P1 %d ms%s" % (2 * v, " (P0와 같음)" if v == delays[0] else ""))
            gap.plot(g.index, g["sent"] - g.index, **kw)
            thr.plot(g.index, g["thr_to_last_rx_mbps"], **kw)
        gap.axhline(0, color="k", lw=1.2)
        gap.set_title("괴리: 실제 - 목표 P0 비율 (%p)", fontsize=13)
        thr.set_title("앱 수신 속도 (Mb/s)", fontsize=13)
        for ax in (gap, thr):
            ax.set_xlabel("목표 P0 비율 (%)")
            ax.set_xticks([0, 30, 50, 70, 100])
        for ax in (leak, thr):
            ax.set_ylim(0, None)
        for ax in axes[i]:
            ax.grid(alpha=0.3)
            ax.legend(fontsize=11)
    lim = max(abs(v) for a in axes[:, 1] for v in a.get_ylim())
    for a in axes[:, 1]:
        a.set_ylim(-lim, lim)
    fig.suptitle("P1의 지연만 바꾼 비교 실험 (Wi-Fi/5G 정상, seed 5개 중앙값): 괴리는 RTT가 같아도 생기고, RTT 차이는 괴리를 P0 쪽으로 옮김",
                 fontsize=16)
    fig.tight_layout(rect=(0, 0, 1, 0.98))
    fig.savefig(path, dpi=100, bbox_inches="tight")
    plt.close(fig)


# ---------------------------------------------------------------- 2a: every run
def check_fig(run_dir, path):
    runs = load_runs(run_dir)
    runs["end"] = [" ".join(end_state(read_raw(run_dir, r)[0], r["status"])).strip() for r in runs.to_dict("records")]
    scheds, seeds = list(dict.fromkeys(runs["scheduler"])), sorted(runs["seed"].unique())
    rows = [(p, e) for p in PROFILES for e in EVENTS if runs["scenario"].eq("%s_%s" % (p, e)).any()]
    fig, (ax, tm) = plt.subplots(1, 2, figsize=(19, 1.05 * len(rows) + 1.8), gridspec_kw=dict(width_ratios=[2.6, 1], wspace=0.16))
    w = 0.8 / len(seeds)
    for i, (p, e) in enumerate(rows):
        g = runs[runs["scenario"].eq("%s_%s" % (p, e))]
        y = i + (0.35 if p == PROFILES[1] else 0)
        for r in g.itertuples():
            x = scheds.index(r.scheduler) - 0.4 + w * seeds.index(r.seed)
            ax.add_patch(plt.Rectangle((x, y - 0.3), w * 0.9, 0.6, color=END_COLOR.get(r.end, "0.8"), lw=0))
        done = int(g["end"].eq("completed").sum())
        ax.text(len(scheds) - 0.4, y, "%d / %d" % (done, len(g)), va="center", fontsize=13)
        tm.scatter(g["wall_s"], y + np.linspace(-0.25, 0.25, len(g)), s=13, color="0.45", lw=0)
        med = g["wall_s"].median()
        tm.plot([med, med], [y - 0.34, y + 0.34], color="k", lw=3)
        tm.text(g["wall_s"].max() + 8, y, "%.0f s" % med, va="center", fontsize=12)
    ys = [i + (0.35 if p == PROFILES[1] else 0) for i, (p, _) in enumerate(rows)]
    for a in (ax, tm):
        a.set_ylim(ys[-1] + 0.55, -0.55)
        a.tick_params(length=0)
        for s in ("top", "right", "left", "bottom"):
            a.spines[s].set_visible(False)
    ax.set_yticks(ys)
    ax.set_yticklabels([SCENARIO_KO["%s_%s" % x] for x in rows], fontsize=13)
    ax.set_xlim(-0.5, len(scheds) + 0.1)
    ax.set_xticks(list(range(len(scheds))) + [len(scheds) - 0.15])
    ax.set_xticklabels(scheds + ["완료"], fontsize=13)
    ax.xaxis.tick_top()
    tm.set_yticks([])
    tm.set_xlim(0, runs["wall_s"].max() * 1.15)
    tm.grid(axis="x", alpha=0.3)
    tm.set_title("1회 실행시간 (s, 검은 선 = 중앙값, 시각화 파일 포함)", fontsize=12)
    n = runs["end"].value_counts()
    ax.legend(handles=[Patch(color=c, label="%s %d" % (END_KO[k], n[k])) for k, c in END_COLOR.items() if k in n],
              loc="upper left", bbox_to_anchor=(0, -0.01), ncol=5, fontsize=12, frameon=False)
    fig.suptitle("7종 × 시나리오 × %d seed: %d회 모두 실행, 프로그램 오류 %d회, 전송 완료 %d회   (네모 하나 = 실행 1회, 왼쪽부터 seed %d~%d)" % (
        len(seeds), len(runs), n.get("crashed", 0), n.get("completed", 0), seeds[0], seeds[-1]), fontsize=15, y=1.0)
    fig.savefig(path, dpi=110, bbox_inches="tight")
    plt.close(fig)


# ---------------------------------------------------------------- 2b: time series, one page
def series_fig(run_dir, profile, seed, tmax, path):
    runs = load_runs(run_dir)
    runs = runs[runs["seed"].eq(seed)].set_index(["scenario", "scheduler"])
    scheds = list(dict.fromkeys(runs.index.get_level_values(1)))
    events = [e for e in EVENTS[1:] if (profile + "_" + e) in runs.index.get_level_values(0)]
    fig, axes = plt.subplots(len(scheds), len(events), figsize=(6.6 * len(events), 1.75 * len(scheds) + 1.4), sharex=True,
                             sharey=True, squeeze=False)
    top = None
    for j, e in enumerate(events):
        for i, s in enumerate(scheds):
            ax, r = axes[i][j], runs.loc[(profile + "_" + e, s)]
            ts, ev = read_raw(run_dir, {**r.to_dict(), "scenario": profile + "_" + e, "scheduler": s, "seed": seed})
            kind = " ".join(end_state(ts, r["status"])).strip()
            if ts is not None and not ts.empty and ev is not None:
                dt, b = per_interval(ts)
                a = b[b.index * dt <= tmax + 1e-9]
                t = np.append(np.asarray(a.index) * dt - dt, a.index[-1] * dt)
                p0, p1 = (np.append(a[c], a[c].iloc[-1]) for c in ("rx0", "rx1"))
                ax.fill_between(t, p0, step="post", color=C["path"][0], alpha=0.75, lw=0)
                ax.fill_between(t, p0, p0 + p1, step="post", color=C["path"][1], alpha=0.65, lw=0)
                top = max(top or 0, sum(ev.loc[ev["path"].eq(k), "rate_mbps"].max() for k in (0, 1)))
                edge = sorted({x for k in (0, 1) for q in link_rows(ev, k, tmax) for x in q[:2]})
                cap = [sum(0 if q[4] else q[2] for k in (0, 1) for q in link_rows(ev, k, tmax) if q[0] <= x < q[1]) for x in edge[:-1]]
                ax.step(edge, cap + cap[-1:], where="post", color="k", lw=1.2)
                end = r["fct_s"] if kind == "completed" else tmax
                for x, z in spans(a["app"] < stall_limit(b["app"], dt, ev), dt):
                    if x < end - dt:
                        ax.axvspan(x, min(z, end), ymin=0, ymax=0.075, color=C["stall"], lw=0)
                if kind == "completed" and end <= tmax:
                    ax.axvline(end, color=END_COLOR["completed"], lw=2.5)
            text = "%.1f s 완료" % r["fct_s"] if kind == "completed" else END_KO.get(kind, "미완료")
            ax.text(0.99, 0.93, text, transform=ax.transAxes, ha="right", va="top", fontsize=11, color="w",
                    bbox=dict(fc=END_COLOR.get(kind, "0.5"), ec="none", pad=2.5))
            ax.set_xlim(0, tmax)
            ax.grid(alpha=0.2)
            if j == 0:
                ax.set_ylabel(s, fontsize=13)
            if i == 0:
                ax.set_title(SCENARIO_KO[profile + "_" + e], fontsize=14)
    axes[0][0].set_ylim(-0.085 * top, top * 1.08)
    for ax in axes[-1]:
        ax.set_xlabel("앱 시각 (s)")
    fig.legend(handles=[Patch(color=C["path"][0], alpha=0.75, label="P0 수신 (Mb/s)"),
                        Patch(color=C["path"][1], alpha=0.65, label="P1 수신 (P0 위에 쌓음)"),
                        plt.Line2D([], [], color="k", lw=1.2, label="두 링크 속도의 합"),
                        Patch(color=C["stall"], label="앱 멈춤 (아래 띠)")], loc="lower center", ncol=4, fontsize=12, frameon=False)
    fig.suptitle("대표 seed %d 시계열: %s, 7종 × H1~H3" % (seed, {"wifi5g": "Wi-Fi/5G", "drone": "드론"}[profile]), fontsize=16, y=0.995)
    fig.tight_layout(rect=(0, 0.025, 1, 0.99), h_pad=0.3)
    fig.savefig(path, dpi=100, bbox_inches="tight")
    plt.close(fig)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--check", help="7 schedulers x scenarios sweep folder")
    ap.add_argument("--ratio", nargs="+", default=[], help="FixedRatio sweep folders (group w3-ratio)")
    ap.add_argument("--rtt", help="rtt_control.csv of the control runs")
    ap.add_argument("--seed", type=int, default=1, help="seed of the time series page")
    ap.add_argument("--tmax", type=float, default=15.0)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    use_korean_font()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    if a.ratio:
        ratio_fig(pd.concat([split_bytes(x) for x in a.ratio], ignore_index=True), out / "1a_id7_ratio.png")
    if a.rtt:
        rtt_fig(pd.read_csv(a.rtt), out / "1b_id7_rtt.png")
    if a.check:
        check_fig(a.check, out / "2a_check_runs.png")
        for p in PROFILES:
            series_fig(a.check, p, a.seed, a.tmax, out / ("2b_series_%s.png" % p))
    print("%s: %s" % (out, ", ".join(sorted(x.name for x in out.glob("*.png")))))


if __name__ == "__main__":
    main()
