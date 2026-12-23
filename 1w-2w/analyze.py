#!/usr/bin/env python3
"""analyze.py - summarize run_sweep.py results, compare with reference values, flag likely causes.

Usage
  python3 analyze.py results/w1/<timestamp>                      # -> w1.csv, w1_report.md, figs/, paper_figs/
  python3 analyze.py results/w1/<timestamp> --out w1.csv --ref reference.csv
  python3 analyze.py results/*/setup-check results/*/w1 --out merged.csv   # several sweeps together

Inputs : one or more result folders (containing runs.csv) or runs.csv files.
Outputs: summary CSV (one row per scenario x scheduler), report.md, figs/*.png

Reference values (--ref, default ./reference.csv if it exists): CSV with columns
  scenario, scheduler, metric, value[, tolerance][, source]
  metric is any summary column, e.g. completion_s_median, completion_s_mean, goodput_mbps_mean, p0_share_mean
  tolerance is relative (0.2 = +-20 %, default --tol). Rows with empty value are ignored.

Diagnostics (column `flags`, explained in report.md):
  NO_REF          no reference value for this cell
  LARGE_DIFF      |measured - ref| / ref > tolerance
  INCOMPLETE      some runs did not deliver the file before sim end (paper 5,000,000-byte rule)
  FAILED          runs crashed or timed out (raw logs kept under raw/)
  UNSUPPORTED     scheduler ID not implemented in this code (upstream silently falls back to RR)
  SAME_AS_RR      per-seed results identical to RR -> scheduler probably not taking effect
  SAME_AS_OTHER   per-seed results identical to another scheduler (listed in notes)
  HIGH_VAR        coefficient of variation of completion time > --cv
  OUTLIER_SEEDS   seeds with robust z-score > 3.5 (listed)
  NONDETERMINISTIC the same scenario/scheduler/seed gave different results in different runs
                  (see upstream issue #6: uninitialized m_appCloseSentListNoEmpty)
  SLOW_PATH_MAJORITY dominating/degrade-before-swap: non-RR scheduler put > 50 % of bytes on P0 (the worse path)
"""
import argparse
import math
import sys
from pathlib import Path

import numpy as np
import pandas as pd

SCHED_ORDER = ["RR", "MinRTT", "BLEST", "ECF", "Peekaboo", "EAT", "MinRTT-multi"]
# two-sided 95 % Student-t quantiles, df 1..30
T975 = [12.706, 4.303, 3.182, 2.776, 2.571, 2.447, 2.365, 2.306, 2.262, 2.228, 2.201, 2.179, 2.160, 2.145,
        2.131, 2.120, 2.110, 2.101, 2.093, 2.086, 2.080, 2.074, 2.069, 2.064, 2.060, 2.056, 2.052, 2.048,
        2.045, 2.042]

FLAG_HELP = {
    "NO_REF": "no reference value given for this scenario/scheduler (fill reference.csv)",
    "LARGE_DIFF": "measured value differs from the reference by more than the tolerance",
    "INCOMPLETE": "transfer not finished by sim end (30 s); check loss rate (issue #7) and raw/ logs",
    "FAILED": "program crashed or timed out; stderr kept in raw/<scenario>__<scheduler>__s<seed>/",
    "UNSUPPORTED": "scheduler ID missing from SchedulerType_t; upstream would silently run Round-Robin",
    "SAME_AS_RR": "identical per-seed results to RR: scheduler likely not selected/implemented",
    "SAME_AS_OTHER": "identical per-seed results to another scheduler (see notes): both make the same path choices here",
    "HIGH_VAR": "large seed-to-seed spread; use more seeds or check outliers before comparing means",
    "OUTLIER_SEEDS": "individual seeds far from the median (robust z > 3.5); inspect them first",
    "NONDETERMINISTIC": "same inputs gave different outputs (upstream issue #6: uninitialized flag)",
    "SLOW_PATH_MAJORITY": "a latency/bandwidth-aware scheduler sent most bytes over the worse path",
}


def load(paths):
    frames = []
    for p in paths:
        p = Path(p)
        f = p / "runs.csv" if p.is_dir() else p
        if not f.exists():
            raise SystemExit(f"no runs.csv in {p}")
        d = pd.read_csv(f)
        d["source"] = str(f.parent)
        frames.append(d)
    return pd.concat(frames, ignore_index=True)


def ci95(x):
    n = len(x)
    if n < 2:
        return float("nan")
    t = T975[n - 2] if n - 1 <= len(T975) else 1.96
    return t * np.std(x, ddof=1) / math.sqrt(n)


def robust_outliers(s):
    """seeds whose completion time has robust z-score > 3.5 (median/MAD)."""
    v = s.dropna()
    if len(v) < 5:
        return []
    med = v.median()
    mad = (v - med).abs().median()
    if mad == 0:
        return []
    z = 0.6745 * (v - med) / mad
    return list(z[z.abs() > 3.5].index)


def summarize(df, cv_thr):
    rows = []
    ok = df[df.status.isin(["ok"])]
    # determinism: same key measured more than once
    nondet = set()
    dup = ok.groupby(["scenario", "scheduler", "seed"]).completion_s.agg(["count", "nunique"])
    for (sc, sch, seed), r in dup.iterrows():
        if r["count"] > 1 and r["nunique"] > 1:
            nondet.add((sc, sch))
    # one result per key for statistics (last measurement wins)
    okd = ok.drop_duplicates(["scenario", "scheduler", "seed"], keep="last")
    rr = okd[okd.scheduler == "RR"].set_index(["scenario", "seed"]).completion_s

    for (sc, sch), g in df.groupby(["scenario", "scheduler"], sort=False):
        gd = g.drop_duplicates(["scenario", "scheduler", "seed"], keep="last")
        o = okd[(okd.scenario == sc) & (okd.scheduler == sch)]
        ct = o.completion_s.astype(float)
        flags, notes = [], []
        r = {"scenario": sc, "scheduler": sch,
             "scheduler_id": int(gd.scheduler_id.iloc[0]),
             "n_runs": len(gd), "n_ok": len(o),
             "n_incomplete": int((gd.status == "incomplete").sum()),
             "n_failed": int(gd.status.isin(["failed", "timeout"]).sum()),
             "seeds": f"{int(gd.seed.min())}-{int(gd.seed.max())}"}
        if (gd.status == "unsupported").all():
            flags.append("UNSUPPORTED")
        if r["n_incomplete"]:
            flags.append("INCOMPLETE")
            notes.append("incomplete seeds " + ",".join(map(str, sorted(gd[gd.status == "incomplete"].seed))))
        if r["n_failed"]:
            flags.append("FAILED")
            notes.append("failed seeds " + ",".join(map(str, sorted(gd[gd.status.isin(['failed', 'timeout'])].seed))))
        if len(ct):
            r.update({
                "completion_s_mean": ct.mean(), "completion_s_std": ct.std(ddof=1) if len(ct) > 1 else float("nan"),
                "completion_s_ci95": ci95(ct.values), "completion_s_median": ct.median(),
                "completion_s_p25": ct.quantile(.25), "completion_s_p75": ct.quantile(.75),
                "completion_s_min": ct.min(), "completion_s_max": ct.max(),
                "goodput_mbps_mean": o.goodput_mbps.astype(float).mean(),
                "p0_share_mean": o.p0_share.astype(float).mean(),
                "p0_mean_delay_ms": o.p0_mean_delay_ms.astype(float).mean(),
                "p1_mean_delay_ms": o.p1_mean_delay_ms.astype(float).mean(),
                "max_ooo_buf_kb_mean": o.max_ooo_buf_bytes.astype(float).mean() / 1024,
                "complete_rate": len(o) / max(1, len(gd[gd.status != "unsupported"])),
                "wall_s_mean": o.wall_s.astype(float).mean(),
            })
            cv = r["completion_s_std"] / r["completion_s_mean"] if r["completion_s_mean"] else float("nan")
            r["completion_cv"] = cv
            if cv == cv and cv > cv_thr:
                flags.append("HIGH_VAR")
            outl = robust_outliers(o.set_index("seed").completion_s.astype(float))
            if outl:
                flags.append("OUTLIER_SEEDS")
                notes.append("outlier seeds " + ",".join(map(str, outl)))
            if sch != "RR":
                mine = o.set_index("seed").completion_s
                common = [s for s in mine.index if (sc, s) in rr.index]
                if len(common) >= 2 and all(abs(mine[s] - rr[(sc, s)]) < 1e-9 for s in common):
                    flags.append("SAME_AS_RR")
            # identical per-seed results to another (non-RR) scheduler: decisions degenerate to the same path choice
            mine_all = g.drop_duplicates("seed", keep="last").set_index("seed").ct_abs_s
            twins = []
            for other in SCHED_ORDER:
                if other in (sch, "RR"):
                    continue
                og = df[(df.scenario == sc) & (df.scheduler == other) & (df.status != "unsupported")]
                oth = og.drop_duplicates("seed", keep="last").set_index("seed").ct_abs_s
                common = sorted(set(mine_all.dropna().index) & set(oth.dropna().index))
                if common and all(abs(mine_all[s] - oth[s]) < 1e-9 for s in common):
                    twins.append(f"{other}({len(common)}/{len(common)})")
                elif common:
                    same = [s for s in common if abs(mine_all[s] - oth[s]) < 1e-9]
                    if len(same) >= max(2, len(common) // 2):
                        twins.append(f"{other}({len(same)}/{len(common)} seeds)")
            if twins:
                flags.append("SAME_AS_OTHER")
                notes.append("identical results to " + ", ".join(twins))
            if sch != "RR":
                fam = sc.split("_")[0]
                if fam in ("dominating",) and r["p0_share_mean"] > 0.5:
                    flags.append("SLOW_PATH_MAJORITY")
            # paired difference vs MinRTT (same seeds), the usual default scheduler
            if sch != "MinRTT":
                base = okd[(okd.scenario == sc) & (okd.scheduler == "MinRTT")].set_index("seed").completion_s
                mine = o.set_index("seed").completion_s
                common = sorted(set(base.index) & set(mine.index))
                if common:
                    d = (mine.loc[common] - base.loc[common]).astype(float)
                    r["vs_MinRTT_paired_mean_s"] = d.mean()
                    r["vs_MinRTT_n_pairs"] = len(common)
                    r["vs_MinRTT_win_rate"] = float((d < 0).mean())
        if (sc, sch) in nondet:
            flags.append("NONDETERMINISTIC")
        r["flags"] = flags
        r["notes"] = "; ".join(notes)
        rows.append(r)
    out = pd.DataFrame(rows)
    out["_o"] = out.scheduler.map({s: i for i, s in enumerate(SCHED_ORDER)}).fillna(99)
    out = out.sort_values(["scenario", "_o"]).drop(columns="_o").reset_index(drop=True)
    # rank within scenario by median completion time
    out["rank_in_scenario"] = out.groupby("scenario").completion_s_median.rank(method="min") \
        if "completion_s_median" in out else np.nan
    return out


def compare_ref(summ, ref_path, tol_default):
    summ["ref_metric"] = ""
    summ["ref_value"] = np.nan
    summ["ref_diff"] = np.nan
    summ["ref_rel_diff"] = np.nan
    summ["ref_source"] = ""
    if ref_path is None or not Path(ref_path).exists():
        for i in summ.index:
            if "UNSUPPORTED" not in summ.at[i, "flags"]:
                summ.at[i, "flags"] = summ.at[i, "flags"] + ["NO_REF"]
        return summ, None
    ref = pd.read_csv(ref_path, comment="#").dropna(subset=["value"])
    for i, r in summ.iterrows():
        m = ref[(ref.scenario == r.scenario) & (ref.scheduler == r.scheduler)]
        if m.empty:
            if "UNSUPPORTED" not in r["flags"]:
                summ.at[i, "flags"] = r["flags"] + ["NO_REF"]
            continue
        parts, worst = [], 0.0
        for _, rr in m.iterrows():
            metric = rr.metric
            if metric not in summ.columns or pd.isna(r.get(metric)):
                parts.append(f"{metric}: not measured")
                continue
            meas, val = float(r[metric]), float(rr.value)
            rel = (meas - val) / val if val else float("nan")
            tol = float(rr.tolerance) if "tolerance" in rr and pd.notna(rr.tolerance) else tol_default
            summ.at[i, "ref_metric"] = metric
            summ.at[i, "ref_value"] = val
            summ.at[i, "ref_diff"] = meas - val
            summ.at[i, "ref_rel_diff"] = rel
            summ.at[i, "ref_source"] = str(rr.get("source", "")) if "source" in rr else ""
            worst = max(worst, abs(rel) / tol if tol else 0)
        if worst > 1:
            summ.at[i, "flags"] = summ.at[i, "flags"] + ["LARGE_DIFF"]
    return summ, ref


def cause_hints(r, meta_note):
    """Ordered list of likely explanations for a LARGE_DIFF cell, most specific first."""
    h = []
    f = r["flags"]
    if "UNSUPPORTED" in f or "SAME_AS_RR" in f:
        h.append("scheduler not active in this build (ID falls back to RR)")
    if "FAILED" in f or "INCOMPLETE" in f:
        h.append("unfinished/failed runs bias the statistics: check loss rate (issue #7) and raw logs")
    if "NONDETERMINISTIC" in f:
        h.append("non-deterministic code path (issue #6) - fix init before comparing")
    if "OUTLIER_SEEDS" in f or "HIGH_VAR" in f:
        h.append("seed spread: 10 seeds vs the paper's 200 (minus seeds 97, 188); compare medians and CI")
    h.append("scenario mismatch: loss is the Table 1 upper bound per IP packet, the paper's figures used 8e-6/1e-6 per byte; "
             "rate ranges 5-5.75 vs 5-5.5 Mbps")
    h.append("metric definition: paper = time of last stream frame (absolute, app starts at 1 s); "
             "completion_s here = that minus 1 s")
    if meta_note:
        h.append(meta_note)
    return h


def figures(df, summ, figdir):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    figdir.mkdir(parents=True, exist_ok=True)
    ok = df[df.status == "ok"].drop_duplicates(["scenario", "scheduler", "seed"], keep="last")
    made = []
    for sc, g in ok.groupby("scenario"):
        scheds = [s for s in SCHED_ORDER if s in set(g.scheduler)] + sorted(set(g.scheduler) - set(SCHED_ORDER))
        data = [g[g.scheduler == s].completion_s.astype(float).values for s in scheds]
        fig, ax = plt.subplots(1, 2, figsize=(12, 4.5))
        ax[0].boxplot(data, labels=scheds, showmeans=True)
        ax[0].set_ylabel("completion time (s)")
        ax[0].set_title(f"{sc}: completion time (n={len(g.seed.unique())} seeds)")
        ax[0].grid(ls="--", alpha=.5)
        share = [g[g.scheduler == s].p0_share.astype(float).mean() for s in scheds]
        ax[1].bar(scheds, share, color="tab:green", label="P0")
        ax[1].bar(scheds, [1 - x for x in share], bottom=share, color="tab:red", label="P1")
        ax[1].set_ylim(0, 1)
        ax[1].set_ylabel("share of received bytes")
        ax[1].set_title(f"{sc}: per-path byte share")
        ax[1].legend()
        for a in ax:
            a.tick_params(axis="x", rotation=30)
        fig.tight_layout()
        p = figdir / f"{sc}.png"
        fig.savefig(p, dpi=110)
        plt.close(fig)
        made.append(p)
    return made


def fmt(x, nd=3):
    return "" if x is None or (isinstance(x, float) and math.isnan(x)) else f"{x:.{nd}f}"


FLAG_KO = {
    "NO_REF": "참고값(reference.csv)이 없음",
    "LARGE_DIFF": "참고값과의 차이가 허용 오차보다 큼",
    "INCOMPLETE": "시뮬레이션 끝(30초)까지 전송을 마치지 못한 실행이 있음",
    "FAILED": "프로그램이 비정상 종료했거나 시간 초과 (stderr는 raw/<시나리오>__<스케줄러>__s<seed>/)",
    "UNSUPPORTED": "빌드에 없는 스케줄러 ID (원본은 조용히 RR로 실행)",
    "SAME_AS_RR": "seed별 결과가 RR과 완전히 같음 (스케줄러가 선택되지 않았을 가능성)",
    "SAME_AS_OTHER": "seed별 결과가 다른 스케줄러와 완전히 같음 (이 시나리오에서 같은 경로 선택을 함)",
    "HIGH_VAR": "seed 간 편차가 큼 (변동계수 > 0.25), 평균 비교 전에 이상치 확인",
    "OUTLIER_SEEDS": "중앙값에서 크게 벗어난 seed가 있음 (robust z > 3.5)",
    "NONDETERMINISTIC": "같은 입력에서 결과가 달라짐 (원본 이슈 #6)",
    "SLOW_PATH_MAJORITY": "지연·대역폭을 보는 스케줄러가 느린 경로로 데이터 대부분을 보냄",
}
SCHED_SHORT = {"MinRTT": "MRTT", "MinRTT-multi": "MRTT-M"}


def report(summ, df, ref, out_md, args, figs):
    """w1_report.md in Korean: overview, one median table, per-scenario details, flag legend"""
    import json
    src = sorted(set(df.source))
    meta = {}
    for cand in (out_md.parent / "meta.json", Path(src[0]) / "meta.json" if src else None):
        if cand and Path(cand).exists():
            meta = json.loads(Path(cand).read_text())
            break
    inv = (meta.get("invocations") or [{}])[-1]
    git = inv.get("git", {})
    has_ref = ref is not None and summ["ref_value"].notna().any() if "ref_value" in summ else False
    scen_order = [x for x in ("dominating", "competing", "degrade") if x in set(summ.scenario)] + \
        sorted(set(summ.scenario) - {"dominating", "competing", "degrade"})
    scheds = [x for x in SCHED_ORDER if x in set(summ.scheduler)] + sorted(set(summ.scheduler) - set(SCHED_ORDER))
    st = df.status.value_counts().to_dict()
    nseed = sorted(df.seed.unique())
    name = out_md.stem.replace("_report", "")
    L = [f"# {name} 실험 결과 요약", "",
         "## 1. 실행 정보", "",
         "| 항목 | 값 |", "|---|---|",
         f"| 결과 폴더 | `{', '.join(src)}` |",
         f"| 코드 | `{inv.get('repo', '?')}` 브랜치 `{git.get('branch', '?')}` 커밋 `{str(git.get('commit', '?'))[:7]}` |",
         f"| 실행 명령 | `{inv.get('command', '?')}` |",
         f"| 실행 수 | {len(df)}회 = 시나리오 {len(scen_order)} × 스케줄러 {len(scheds)} × seed {len(nseed)}개 "
         f"({nseed[0]}~{nseed[-1]}) |",
         f"| 상태 | 완료 {st.get('ok', 0)}회, 미완료 {st.get('incomplete', 0)}회"
         + (f", 실패 {st.get('failed', 0)}회" if st.get("failed") else "") + " |",
         "",
         "- **완료 시간** = 마지막 스트림 프레임을 받은 시각 − 1초(앱 시작 시각). 논문 그림의 값(절대 시각)보다 1초 작습니다.",
         "- **완료 판정**은 원저자 스크립트와 같습니다: 받은 데이터가 5,000,000 B를 넘으면 완료.",
         "- 통계는 **완료된 실행만** 사용합니다. 그래서 스케줄러마다 쓰인 seed 수(n)가 다를 수 있습니다.",
         ""]
    # one matrix of medians
    L += ["## 2. 완료 시간 중앙값 (초, 완료된 실행만)", "",
          "| 시나리오 | " + " | ".join(SCHED_SHORT.get(x, x) for x in scheds) + " |",
          "|---|" + "---|" * len(scheds)]
    for sc in scen_order:
        g = summ[summ.scenario == sc].set_index("scheduler")
        cells = []
        for x in scheds:
            if x not in g.index:
                cells.append("")
                continue
            r = g.loc[x]
            cells.append(f"{fmt(r.get('completion_s_median'))} ({r.n_ok}/{r.n_runs})")
        L.append(f"| {sc} | " + " | ".join(cells) + " |")
    L += ["", "괄호 안은 완료 실행 수 / 전체 실행 수입니다.", ""]
    # details
    L += ["## 3. 시나리오별 상세", ""]
    for k, sc in enumerate(scen_order, 1):
        g = summ[summ.scenario == sc]
        hdr = "| 스케줄러 | 완료 | 중앙값 (초) | 평균 ± 95% CI (초) | P0 비율 | MinRTT 대비 (같은 seed끼리) |"
        sep = "|---|---|---|---|---|---|"
        if has_ref:
            hdr += " 참고값 |"
            sep += "---|"
        L += [f"### 3.{k} {sc}", "", hdr + " 표시 |", sep + "---|"]
        for _, r in g.iterrows():
            vs = "" if pd.isna(r.get("vs_MinRTT_paired_mean_s", np.nan)) else \
                f"{r.vs_MinRTT_paired_mean_s:+.3f}초, 빠른 seed {r.vs_MinRTT_win_rate:.0%}"
            ci = fmt(r.get("completion_s_ci95"))
            row = (f"| {r.scheduler} | {r.n_ok}/{r.n_runs} | {fmt(r.get('completion_s_median'))} | "
                   f"{fmt(r.get('completion_s_mean'))}" + (f" ± {ci}" if ci else "") + " | "
                   f"{fmt(r.get('p0_share_mean'), 2)} | {vs} |")
            if has_ref:
                row += ("" if pd.isna(r.get("ref_value")) else
                        f" {r.ref_metric}={r.ref_value:g} ({r.ref_rel_diff:+.0%})") + " |"
            flags = [f for f in r["flags"] if has_ref or f != "NO_REF"]
            L.append(row + f" {' '.join(flags)} |")
        L.append("")
    L += ["- **P0 비율**: 받은 데이터 중 경로 P0로 온 비율(seed 평균).",
          "- **MinRTT 대비**: 같은 seed에서 둘 다 완료한 실행끼리 완료 시간 차이의 평균. 음수면 MinRTT보다 빠름.", ""]
    big = summ[summ["flags"].apply(lambda f: "LARGE_DIFF" in f)]
    if len(big):
        L += ["## 참고값과 차이가 큰 항목", ""]
        for _, r in big.iterrows():
            L.append(f"- **{r.scenario} / {r.scheduler}**: {r.ref_metric} 측정 {r[r.ref_metric]:.3f}, "
                     f"참고값 {r.ref_value:g} ({r.ref_rel_diff:+.0%})")
        L.append("")
    used = sorted({f for fl in summ["flags"] for f in fl if has_ref or f != "NO_REF"})
    if used:
        L += ["## 4. 표시(flag) 설명", "", "| 표시 | 뜻 |", "|---|---|"] + \
             [f"| `{f}` | {FLAG_KO.get(f, FLAG_HELP.get(f, ''))} |" for f in used] + [""]
    if not has_ref:
        L += ["참고값(`reference.csv`)이 비어 있어 참고값 비교는 하지 않았습니다.", ""]
    L += ["## 5. 관련 파일", "",
          "| 파일 | 내용 |", "|---|---|",
          "| `runs.csv` | 실행 1회당 1줄 (완료 여부, 완료 시간, 경로별 바이트 등) |",
          f"| `{name}.csv` | 이 보고서의 표 원본 (시나리오 × 스케줄러) |",
          "| `figs/` | 시나리오별 개요 그림 (완료 시간 박스플롯 + 경로별 바이트 비율) |",
          "| `paper_figs/` | 논문 스타일 그림 |",
          "| `paper_pairs/` | 논문 그림과 나란히 놓은 비교 그림 (설명은 그 안의 README.md) |",
          "| `compare_orig.md` | 원본 코드로 돌린 논문 재현 결과와 같은 seed끼리 비교 (있을 때) |",
          "| `stats.md` | 같은 seed끼리 짝지은 스케줄러 간 차이 (2w/stats.py, 있을 때) |", ""]
    out_md.write_text("\n".join(L), encoding="utf-8")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("inputs", nargs="+", help="result folders or runs.csv files")
    ap.add_argument("--out", default=None, help="summary CSV (default <first input>/w1.csv)")
    ap.add_argument("--ref", default=None, help="reference CSV (default ./reference.csv next to this script if present)")
    ap.add_argument("--tol", type=float, default=0.2, help="default relative tolerance for LARGE_DIFF (0.2 = 20%%)")
    ap.add_argument("--cv", type=float, default=0.25, help="HIGH_VAR threshold on coefficient of variation")
    ap.add_argument("--no-figs", action="store_true")
    a = ap.parse_args()

    df = load(a.inputs)
    first = Path(a.inputs[0])
    base = first if first.is_dir() else first.parent
    out_csv = Path(a.out) if a.out else base / "w1.csv"
    if a.out and out_csv.parent == Path("."):
        out_csv = base / out_csv          # bare file name -> next to the results
    if a.ref is None:
        cand = Path(__file__).resolve().parent / "reference.csv"
        a.ref = str(cand) if cand.exists() else None

    summ = summarize(df, a.cv)
    summ, ref = compare_ref(summ, a.ref, a.tol)
    figs = [] if a.no_figs else figures(df, summ, out_csv.parent / "figs")
    if not a.no_figs and len(a.inputs) == 1 and (base / "runs.csv").exists():
        try:  # paper-style figures (figure9a/9b/12/13.py look) next to the results
            sys.path.insert(0, str(Path(__file__).resolve().parent))
            import paper_figs
            import shutil
            shutil.rmtree(base / "paper_figs", ignore_errors=True)
            figs += paper_figs.make_all(base, tidy=True)
        except Exception as e:  # never lose the summary because of a plotting problem
            print(f"[analyze] paper_figs skipped: {e}")
    flat = summ.copy()
    flat["flags"] = flat["flags"].apply(lambda f: " ".join(f))
    flat.to_csv(out_csv, index=False, float_format="%.6g")
    report(summ, df, ref, out_csv.with_name(out_csv.stem + "_report.md"), a, figs)

    # console view
    cols = ["scenario", "scheduler", "n_ok", "n_runs", "completion_s_median", "completion_s_mean",
            "completion_s_ci95", "p0_share_mean", "flags"]
    view = flat[[c for c in cols if c in flat.columns]]
    with pd.option_context("display.width", 200, "display.max_rows", 500, "display.float_format", "{:.3f}".format):
        print(view.to_string(index=False))
    print(f"\n[analyze] {out_csv}\n[analyze] {out_csv.with_name(out_csv.stem + '_report.md')}"
          + (f"\n[analyze] figs: {out_csv.parent / 'figs'}" if figs else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
