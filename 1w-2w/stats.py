#!/usr/bin/env python3
"""stats.py - paired (same-seed) comparison of schedulers, and the baseline data set.

Every scenario/seed combination is the same network realisation for every scheduler (same random streams),
so schedulers are compared seed by seed: d = completion_s(A) - completion_s(B) for each seed where both
finished. That removes the seed-to-seed spread that dominates unpaired box plots.

Per scenario and scheduler pair (A, B):
  n_pair            seeds where both finished
  only_A / only_B   seeds where only A / only B finished, neither = both unfinished
  mean_diff, ci95   mean of d and its paired-t 95 % confidence interval (s); negative = A faster
  median_diff       median of d
  win_rate          share of paired seeds where A was faster (ties count half)
  win_rate_all      same, but a seed where only A finished counts as an A win (and vice versa)
  p_wilcoxon        two-sided Wilcoxon signed-rank test on d (exact for small n); p_holm = Holm-corrected
                    over all pairs of the scenario
  sig               '*' if p_holm < 0.05

Usage:
  python3 stats.py results/w2/<ts>                         # pairs within the run -> stats.csv, stats.md, stats_figs/
  python3 stats.py results/w2/<ts> --make-baseline         # also write baseline.csv (+ copy to 1w-2w/baseline/)
  python3 ../1w-2w/stats.py results/<ts> --baseline ../1w-2w/baseline/baseline.csv
                         # new schedulers/scenarios of a later run vs the baseline schedulers (same scenario+seed)
"""
import argparse
import itertools
import json
import shutil
import sys
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
ORDER = ["RR", "MinRTT", "BLEST", "ECF", "Peekaboo", "EAT", "MinRTT-multi"]
SHORT = {"MinRTT": "MRTT", "MinRTT-multi": "MRTT-M"}
SCEN_ORDER = ["dominating", "competing", "degrade"]
T975 = [12.706, 4.303, 3.182, 2.776, 2.571, 2.447, 2.365, 2.306, 2.262, 2.228, 2.201, 2.179, 2.160, 2.145,
        2.131, 2.120, 2.110, 2.101, 2.093, 2.086, 2.080, 2.074, 2.069, 2.064, 2.060, 2.056, 2.052, 2.048,
        2.045, 2.042]
BASE_COLS = ["scenario", "scheduler", "scheduler_id", "seed", "complete", "status", "completion_s", "ct_abs_s",
             "goodput_mbps", "p0_share", "p0_rx_bytes", "p1_rx_bytes", "last_offset", "loss_rate", "size",
             "cc_type", "program", "cmd"]


def short(s):
    return SHORT.get(s, s)


def load_runs(run_dir):
    df = pd.read_csv(Path(run_dir) / "runs.csv")
    df = df.drop_duplicates(["scenario", "scheduler", "seed"], keep="last")
    df["complete"] = df["complete"].astype(str).str.lower().eq("true")
    df["completion_s"] = pd.to_numeric(df["completion_s"], errors="coerce")
    return df


def t975(dof):
    return T975[dof - 1] if 1 <= dof <= len(T975) else 1.96


def wilcoxon_p(d):
    d = np.asarray([x for x in d if x != 0])
    if len(d) < 2:
        return np.nan
    try:
        from scipy.stats import wilcoxon
        return float(wilcoxon(d).pvalue)
    except Exception:                       # scipy missing: normal approximation
        n = len(d)
        r = pd.Series(np.abs(d)).rank().values
        w = r[d > 0].sum()
        mu, sd = n * (n + 1) / 4, np.sqrt(n * (n + 1) * (2 * n + 1) / 24)
        from math import erfc, sqrt
        return erfc(abs(w - mu) / sd / sqrt(2))


def holm(ps):
    ps = np.asarray(ps, float)
    out = np.full(len(ps), np.nan)
    ok = ~np.isnan(ps)
    idx = np.argsort(ps[ok])
    vals = ps[ok][idx]
    m = len(vals)
    adj = np.minimum(1, np.maximum.accumulate((m - np.arange(m)) * vals))
    tmp = np.empty(m)
    tmp[idx] = adj
    out[ok] = tmp
    return out


def pair_stats(df, scen, a, b):
    x = df[(df.scenario == scen) & (df.scheduler == a)].set_index("seed")
    y = df[(df.scenario == scen) & (df.scheduler == b)].set_index("seed")
    seeds = sorted(set(x.index) & set(y.index))
    ca, cb = x.loc[seeds, "complete"], y.loc[seeds, "complete"]
    both = [s for s in seeds if ca[s] and cb[s]]
    d = (x.loc[both, "completion_s"] - y.loc[both, "completion_s"]).values
    only_a = sum(1 for s in seeds if ca[s] and not cb[s])
    only_b = sum(1 for s in seeds if cb[s] and not ca[s])
    n = len(d)
    wins = float((d < 0).sum() + 0.5 * (d == 0).sum())
    r = {"scenario": scen, "A": a, "B": b, "seeds": len(seeds), "n_pair": n, "only_A": only_a, "only_B": only_b,
         "neither": len(seeds) - n - only_a - only_b,
         "mean_diff": d.mean() if n else np.nan,
         "ci95": t975(n - 1) * d.std(ddof=1) / np.sqrt(n) if n > 1 else np.nan,
         "median_diff": float(np.median(d)) if n else np.nan,
         "win_rate": wins / n if n else np.nan,
         "win_rate_all": (wins + only_a) / (n + only_a + only_b) if n + only_a + only_b else np.nan,
         "p_wilcoxon": wilcoxon_p(d)}
    return r


def scheds_of(df, scen):
    present = set(df[df.scenario == scen].scheduler)
    return [s for s in ORDER if s in present] + sorted(present - set(ORDER))


def compare(df, pairs_of=None):
    rows = []
    scens = [s for s in SCEN_ORDER if s in set(df.scenario)] + sorted(set(df.scenario) - set(SCEN_ORDER))
    for scen in scens:
        sch = scheds_of(df, scen)
        pairs = pairs_of(sch) if pairs_of else list(itertools.combinations(sch, 2))
        block = [pair_stats(df, scen, a, b) for a, b in pairs]
        for r, p in zip(block, holm([r["p_wilcoxon"] for r in block])):
            r["p_holm"] = p
            r["sig"] = "*" if p == p and p < 0.05 else ""
        rows += block
    return pd.DataFrame(rows)


def fmt(v, nd=3, sign=False):
    if v is None or v != v:
        return "-"
    return f"{v:+.{nd}f}" if sign else f"{v:.{nd}f}"


def matrix_fig(st, df, out_dir):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    out_dir.mkdir(parents=True, exist_ok=True)
    made = []
    for scen, g in st.groupby("scenario", sort=False):
        sch = scheds_of(df, scen)
        n = len(sch)
        M = np.full((n, n), np.nan)
        S = [["" for _ in range(n)] for _ in range(n)]
        for _, r in g.iterrows():
            i, j = sch.index(r.A), sch.index(r.B)
            M[i, j], M[j, i] = r.median_diff, -r.median_diff
            S[i][j] = S[j][i] = r.sig
        lim = np.nanmax(np.abs(M)) if np.isfinite(M).any() else 1
        fig, ax = plt.subplots(figsize=(1.0 * n + 2.4, 0.85 * n + 1.6))
        im = ax.imshow(M, cmap="RdBu_r", vmin=-lim, vmax=lim)
        for i in range(n):
            for j in range(n):
                if i != j and M[i, j] == M[i, j]:
                    ax.text(j, i, f"{M[i, j]:+.2f}{S[i][j]}", ha="center", va="center", fontsize=9,
                            color="white" if abs(M[i, j]) > 0.6 * lim else "black")
        ax.set_xticks(range(n), [short(s) for s in sch], rotation=30)
        ax.set_yticks(range(n), [short(s) for s in sch])
        ax.set_xlabel("B")
        ax.set_ylabel("A")
        ax.set_title(f"{scen}: median of paired diff A - B (s)\n(blue = A faster, * = Holm p < 0.05)", fontsize=10)
        fig.colorbar(im, ax=ax, shrink=0.8)
        fig.tight_layout()
        p = out_dir / f"{scen}_paired_median_diff.png"
        fig.savefig(p, dpi=120)
        plt.close(fig)
        made.append(p)
    return made


def write_md(st, df, out_md, title, note=""):
    L = [f"# {title}", "",
         "같은 seed는 모든 스케줄러에게 같은 네트워크 조건(같은 난수열)이므로, seed끼리 짝을 지어 "
         "**d = 완료 시간(A) − 완료 시간(B)**를 계산했습니다. 음수면 A가 빠릅니다.", "",
         "| 열 | 뜻 |", "|---|---|",
         "| 짝 수 | 두 스케줄러가 모두 완료한 seed 수 (d를 계산한 seed) |",
         "| A만 / B만 | 한쪽만 완료한 seed 수 |",
         "| 평균 차 ± CI | d의 평균과 95% 신뢰구간 (paired t) |",
         "| 중앙값 차 | d의 중앙값 |",
         "| A 승률 | 짝지은 seed 중 A가 빠른 비율 |",
         "| A 승률(미완료 포함) | 한쪽만 완료한 seed를 완료한 쪽의 승리로 셈 |",
         "| p (Holm) | Wilcoxon 부호순위 검정 p값을 시나리오 안의 모든 쌍에 대해 Holm 보정. * = 0.05 미만 |", ""]
    if note:
        L += [note, ""]
    for k, (scen, g) in enumerate(st.groupby("scenario", sort=False), 1):
        L += [f"## {k}. {scen}", "",
              "| A | B | 짝 수 | A만 / B만 | 평균 차 ± CI (초) | 중앙값 차 (초) | A 승률 | A 승률(미완료 포함) | p (Holm) |",
              "|---|---|---|---|---|---|---|---|---|"]
        for _, r in g.iterrows():
            L.append(f"| {short(r.A)} | {short(r.B)} | {r.n_pair}/{r.seeds} | {r.only_A} / {r.only_B} | "
                     f"{fmt(r.mean_diff, sign=True)} ± {fmt(r.ci95)} | {fmt(r.median_diff, sign=True)} | "
                     f"{fmt(r.win_rate * 100 if r.win_rate == r.win_rate else np.nan, 0)}% | "
                     f"{fmt(r.win_rate_all * 100 if r.win_rate_all == r.win_rate_all else np.nan, 0)}% | "
                     f"{fmt(r.p_holm, 3)}{r.sig} |")
        L.append("")
    out_md.write_text("\n".join(L), encoding="utf-8")


def make_baseline(run_dir, df):
    meta = json.loads((Path(run_dir) / "meta.json").read_text()) if (Path(run_dir) / "meta.json").exists() else {}
    inv = (meta.get("invocations") or [{}])[-1]
    b = df[[c for c in BASE_COLS if c in df.columns]].copy()
    b.insert(0, "commit", str(inv.get("git", {}).get("commit", ""))[:7])
    rp = Path(run_dir).resolve()
    try:
        rp = rp.relative_to(HERE.parent)             # e.g. 2w/results/w2/<ts>, relative to the workspace
    except ValueError:
        pass
    b.insert(1, "run", str(rp))
    b["scen_key"] = pd.Categorical(b.scenario, [s for s in SCEN_ORDER if s in set(b.scenario)] +
                                   sorted(set(b.scenario) - set(SCEN_ORDER)), ordered=True)
    b["sch_key"] = b.scheduler.map({s: i for i, s in enumerate(ORDER)}).fillna(99)
    b = b.sort_values(["scen_key", "sch_key", "seed"]).drop(columns=["scen_key", "sch_key"])
    out = Path(run_dir) / "baseline.csv"
    b.to_csv(out, index=False, float_format="%.6g")
    canon = HERE / "baseline"
    canon.mkdir(exist_ok=True)
    shutil.copy(out, canon / "baseline.csv")
    (canon / "SOURCE.txt").write_text(f"copied from {out}\ncommit {b.commit.iloc[0]}\n")
    print(f"[stats] baseline: {len(b)} runs -> {out} (+ {canon / 'baseline.csv'})")
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("run_dir")
    ap.add_argument("--baseline", default=None, help="baseline.csv: compare this run's schedulers against it")
    ap.add_argument("--make-baseline", action="store_true", help="write <run_dir>/baseline.csv and 1w-2w/baseline/")
    a = ap.parse_args()
    R = Path(a.run_dir)
    df = load_runs(R)
    if a.make_baseline:
        make_baseline(R, df)
    if a.baseline:
        base = pd.read_csv(a.baseline)
        base["complete"] = base["complete"].astype(str).str.lower().eq("true")
        base = base[base.scenario.isin(set(df.scenario))].copy()
        base["scheduler"] = "base:" + base.scheduler
        new = sorted(set(df.scheduler))
        both = pd.concat([df[base.columns.intersection(df.columns)], base[base.columns.intersection(df.columns)]])
        st = compare(both, lambda sch: [(n, b) for n in sch if not n.startswith("base:")
                                        for b in sch if b.startswith("base:")])
        tag = "stats_vs_baseline"
        title = "기준값(baseline) 대비 같은 seed 짝 비교"
        note = f"기준값: `{a.baseline}`. B 쪽 `base:` 스케줄러가 기준값입니다. 이번 실행의 스케줄러: {', '.join(new)}."
        dfig = both
    else:
        st = compare(df)
        tag, title, note, dfig = "stats", "스케줄러 간 같은 seed 짝 비교", "", df
    st.to_csv(R / f"{tag}.csv", index=False, float_format="%.6g")
    write_md(st, dfig, R / f"{tag}.md", title, note)
    figs = [] if a.baseline else matrix_fig(st, df, R / "stats_figs")
    print(f"[stats] {len(st)} pairs -> {R / (tag + '.csv')}, {R / (tag + '.md')}"
          + (f", {len(figs)} figures in stats_figs/" if figs else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
