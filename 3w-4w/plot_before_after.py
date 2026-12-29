#!/usr/bin/env python3
"""One page that compares two sweep folders, e.g. before and after the bug fixes: every run of every scheduler.

  python3 plot_before_after.py <before> <after> -o before_after.png [--labels "수정 전" "수정 후"]

One panel per scenario entry. Dots: completion time of one seed, short line: median of the completed runs. Runs that did not
complete are drawn in the band at the top, with "completed / runs" above them. Also prints a markdown table per scenario.
"""
import argparse
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import pandas as pd  # noqa: E402

from plot_style import SCENARIO_KO, use_korean_font  # noqa: E402

EVENTS = ["none", "ho_fade", "ho_blackout", "ho_mbb_emul", "ho_mbb"]
SCHED = ["RR", "MinRTT", "BLEST", "ECF", "Peekaboo", "EAT", "MinRTT-multi"]
COLOR = ("0.55", "#1b7f5c")


def load(run_dir):
    """runs.csv with the columns used here; fct_s is NaN unless the run completed."""
    d = pd.read_csv(Path(run_dir) / "runs.csv")
    d["done"] = d["completed"].fillna(0).astype(int).eq(1)
    d["fct_s"] = d["fct_s"].where(d["done"])
    return d


def summary(d, entry):
    """(completed, runs, median completion time, mean received share in %) of a scenario entry, None if it was not run."""
    x = d[d["scenario"].eq(entry)]
    if x.empty:
        return None
    return int(x["done"].sum()), len(x), x["fct_s"].median(), 100 * (x["rx_bytes"].fillna(0) / x["data_size"]).mean()


def table(a, b, labels):
    out = ["| 시나리오 | 완료 (%s) | 완료 (%s) | 받은 데이터 (%s → %s) | 완료 시간 중앙값 (%s → %s) |" % (labels + labels + labels),
           "|---|---|---|---|---|"]
    t = lambda v: "-" if pd.isna(v) else "%.2f초" % v  # noqa: E731
    for e in entries(a, b):
        x, y = summary(a, e), summary(b, e)
        n = lambda s: "없음" if s is None else "%d/%d" % s[:2]  # noqa: E731
        out.append("| %s | %s | %s | %s → %s | %s → %s |" % (
            SCENARIO_KO[e], n(x), n(y), "-" if x is None else "%.0f%%" % x[3], "-" if y is None else "%.0f%%" % y[3],
            "-" if x is None else t(x[2]), "-" if y is None else t(y[2])))
    return out


def entries(a, b):
    have = set(a["scenario"]) | set(b["scenario"])
    return [p + "_" + e for p in ("wifi5g", "drone") for e in EVENTS if p + "_" + e in have]


def draw(a, b, labels, path):
    names = entries(a, b)
    cols = [e for e in EVENTS if any(n.split("_", 1)[1] == e for n in names)]
    rows = [p for p in ("wifi5g", "drone") if any(n.startswith(p) for n in names)]
    fig, axes = plt.subplots(len(rows), len(cols), figsize=(4.3 * len(cols), 4.6 * len(rows)), sharey="row", squeeze=False)
    for i, p in enumerate(rows):
        sel = [d[d["scenario"].isin([p + "_" + e for e in cols])] for d in (a, b)]
        top = max(d["fct_s"].max() for d in sel if d["fct_s"].notna().any())
        band = top * 1.12                      # runs that did not complete
        for j, e in enumerate(cols):
            ax = axes[i][j]
            ax.axhspan(band * 0.97, band * 1.07, color="#f6dcd8", lw=0)
            for m, d in enumerate(sel):
                for k, s in enumerate(SCHED):
                    x = d[d["scenario"].eq(p + "_" + e) & d["scheduler"].eq(s)].sort_values("seed")
                    if x.empty:
                        continue
                    x0 = k + (-0.2, 0.2)[m]
                    off = [0.05 * (q - (len(x) - 1) / 2) for q in range(len(x))]
                    ok = x["done"].to_numpy()
                    ax.plot([x0 + o for o, y in zip(off, ok) if y], x["fct_s"][x["done"]], "o", ms=5, color=COLOR[m], alpha=0.8, mew=0)
                    ax.plot([x0 + o for o, y in zip(off, ok) if not y], [band * 1.02] * (~ok).sum(), "x", ms=6, color=COLOR[m], mew=1.6)
                    if ok.any():
                        ax.hlines(x["fct_s"].median(), x0 - 0.17, x0 + 0.17, color=COLOR[m], lw=2)
                    ax.text(x0, band * (1.09 + 0.055 * m), "%d/%d" % (ok.sum(), len(x)), ha="center", fontsize=9.5, color=COLOR[m])
            if a[a["scenario"].eq(p + "_" + e)].empty:
                ax.text(0.03, 0.04, "%s 결과 없음 (경로 추가·제거 기능이 없었음)" % labels[0], transform=ax.transAxes, fontsize=10, color="0.35")
            ax.set_title(SCENARIO_KO[p + "_" + e], fontsize=14)
            ax.set_xticks(range(len(SCHED)))
            ax.set_xticklabels(SCHED, rotation=35, ha="right", fontsize=10)
            ax.set_xlim(-0.6, len(SCHED) - 0.4)
            ax.set_ylim(0, band * 1.22)
            ax.grid(axis="y", alpha=0.25)
            if j == 0:
                ax.set_ylabel("완료 시간 (s)", fontsize=12)
    seeds = max(d["seed"].nunique() for d in (a, b))
    hand = [plt.Line2D([], [], marker="o", ls="", color=c, label="%s: 완료한 실행 (가로선 = 중앙값)" % n) for c, n in zip(COLOR, labels)]
    hand += [plt.Line2D([], [], marker="x", ls="", color="k", label="완료하지 못한 실행 (위쪽 띠)")]
    fig.legend(handles=hand, loc="lower center", ncol=3, fontsize=12, frameon=False)
    fig.suptitle("완료 시간 비교 (%s, %s): 스케줄러 7종, seed %d개, 위 숫자 = 완료 / 실행" % (labels[0], labels[1], seeds), fontsize=17, y=0.995)
    fig.tight_layout(rect=(0, 0.045, 1, 0.985))
    fig.savefig(path, dpi=130)
    plt.close(fig)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("before")
    ap.add_argument("after")
    ap.add_argument("-o", "--out", default="before_after.png")
    ap.add_argument("--labels", nargs=2, default=("수정 전", "수정 후"))
    q = ap.parse_args()
    use_korean_font()
    a, b = load(q.before), load(q.after)
    draw(a, b, tuple(q.labels), q.out)
    print("\n".join(table(a, b, tuple(q.labels))))


if __name__ == "__main__":
    main()
