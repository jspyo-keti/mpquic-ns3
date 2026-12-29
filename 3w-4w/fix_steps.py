#!/usr/bin/env python3
"""Record of a sweep series with one folder per bug fix (cumulative): what was fixed, what changed.

  python3 fix_steps.py "results/20261229_w3_fix_steps+viz"

Reads fix_steps.json (order, issue, record in docs/fix/, note) and <folder>/<step>/{runs.csv,baseline-handover.csv}. Writes
  <folder>/<step>/README.md    problem and code change (from docs/fix/), result against the step before
  <folder>/<step>/cause.png    the value that the fix changes directly, before and after (fix_metrics.py)
  <folder>/<step>/compare.png  completion times of the step before and of this step
  <folder>/README.md, steps.png   all steps on one page
Steps that were not run yet are skipped.
"""
import argparse
import json
import re
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import pandas as pd  # noqa: E402

import fix_metrics  # noqa: E402
import plot_before_after as pba  # noqa: E402
from plot_style import _EVENT, END_KO, use_korean_font  # noqa: E402

HERE = Path(__file__).resolve().parent
KEY = ["scenario", "scheduler", "seed"]
EVENT_KO = {e: _EVENT[e] for e in pba.EVENTS}


def section(text, title):
    """Body of the '## <title>...' sections of a record in docs/fix/."""
    parts = re.split(r"(?m)^## ", text)
    return "\n\n".join(p.split("\n", 1)[1].strip() for p in parts[1:] if p.startswith(title))


def load(folder):
    d = pba.load(folder)
    k = pd.read_csv(Path(folder) / "baseline-handover.csv")[KEY + ["end_type", "end_detail"]]
    d = d.merge(k, on=KEY, how="left")
    d["event"] = [s.split("_", 1)[1] for s in d["scenario"]]
    d["end"] = (d["end_type"].fillna("") + " " + d["end_detail"].fillna("").astype(str)).str.strip()
    return d


def cell(d, event):
    """(completed, runs, median completion time of the completed runs, mean received share in %) or None."""
    x = d[d["event"].eq(event)]
    if x.empty:
        return None
    return int(x["done"].sum()), len(x), x["fct_s"].median(), 100 * (x["rx_bytes"].fillna(0) / x["data_size"]).mean()


def pairs(a, b, event):
    """Runs that completed on both sides: (count, median change in s, faster, slower)."""
    m = a[a["event"].eq(event)].merge(b, on=KEY, suffixes=("_a", "_b"))
    c = (m["fct_s_b"] - m["fct_s_a"]).dropna()
    return len(c), c.median(), int((c < -0.005).sum()), int((c > 0.005).sum())


def sec(v):
    return "-" if pd.isna(v) else "%.2f초" % v


def result_table(a, b):
    out = ["| 시나리오 | 완료 (앞 단계 → 이 단계) | 받은 데이터 | 같은 조건의 완료 시간 변화 (중앙값) | 빨라짐 / 느려짐 |", "|---|---|---|---|---|"]
    for e, ko in EVENT_KO.items():
        x, y = cell(a, e), cell(b, e)
        if y is None:
            continue
        if x is None:
            out.append("| %s | 없음 → %d/%d | - → %.0f%% | 새 시나리오 (%s) | - |" % (ko, y[0], y[1], y[3], sec(y[2])))
            continue
        n, d, fast, slow = pairs(a, b, e)
        out.append("| %s | %d → %d / %d | %.0f%% → %.0f%% | %s | %s |" % (
            ko, x[0], y[0], y[1], x[3], y[3], "%+.2f초 (%d회)" % (d, n) if n else "비교할 실행 없음", "%d / %d" % (fast, slow) if n else "-"))
    return out


def changed_runs(a, b, limit=12):
    """Runs whose end changed (completed or not), as list items."""
    m = a.merge(b, on=KEY, suffixes=("_a", "_b"))
    m = m[m["done_a"].ne(m["done_b"])]
    ko = lambda e: END_KO.get(e, e or "?")  # noqa: E731
    out = ["- `%s` %s: %s → %s%s" % (r.scenario, r.scheduler, ko(r.end_a), ko(r.end_b), " (%.2f초)" % r.fct_s_b if r.done_b else "")
           for r in m.sort_values(KEY).head(limit).itertuples()]
    if len(m) > limit:
        out.append("- 그 밖에 %d회" % (len(m) - limit))
    return out


def ends(d):
    return ", ".join("%s %d" % (END_KO.get(e, e or "?"), n) for e, n in d["end"].value_counts().items())


def step_readme(step, prev, a, b, folder, cause=()):
    out = ["# %s. %s" % (step["name"][:2], step["title"]), ""]
    if prev is None:
        out += ["버그를 고치기 전 코드다(`%s`, 브랜치 `feat/w3-w4-handover`). 이후 단계는 여기에 수정을 하나씩 쌓는다." % step["commit"], ""]
        out += ["## 결과", ""] + (["**%s**" % step["note"], ""] if step.get("note") else []) + ["| 시나리오 | 완료 | 받은 데이터 | 완료 시간 중앙값 (완료한 실행만) |", "|---|---|---|---|"]
        for e, ko in EVENT_KO.items():
            y = cell(b, e)
            if y:
                out.append("| %s | %d/%d | %.0f%% | %s |" % (ko, y[0], y[1], y[3], sec(y[2])))
    else:
        rec = (HERE / "docs" / "fix" / step["record"]).read_text(encoding="utf-8")
        out += ["- 이슈: [#%d](https://github.com/jspyo-keti/mpquic-ns3/issues/%d), 코드: `%s`" % (step["issue"], step["issue"], step["commit"]),
                "- 앞 단계: `../%s/`. 앞 단계까지의 수정이 모두 들어 있다." % prev["name"], "- 자세한 기록: `3w-4w/docs/fix/%s`" % step["record"], "",
                "## 고치기 전의 문제", "", section(rec, "문제"), "", "## 무엇을 고쳤나", ""]
        out += [x for x in (section(rec, "동작"), section(rec, "수정")) if x]
        if cause:
            out += ["", "## 고친 값이 어떻게 달라졌나", ""] + list(cause)
        out += ["", "## 전송 결과가 어떻게 달라졌나", ""]
        if step.get("note"):
            out += ["**%s**" % step["note"], ""]
        out += result_table(a, b) + ["", "그림: `compare.png` (회색 = 앞 단계, 초록 = 이 단계)"]
        ch = changed_runs(a, b)
        if ch:
            out += ["", "완료 여부가 바뀐 실행", ""] + ch
    out += ["", "- 종료 유형: %s" % ends(b), "- 조건: 스케줄러 7종, 프로파일 2개, seed %s, %d회" % (
        ", ".join(str(s) for s in sorted(b["seed"].unique())), len(b)), "- 시뮬레이션: `raw/<실행>/netsim_pkts.json`(NetSimulyzer), `anim.xml`(NetAnim)"]
    (folder / "README.md").write_text("\n".join(out) + "\n", encoding="utf-8")


def overview(steps, data, folder, causes=()):
    ev = [e for e in EVENT_KO if any(cell(d, e) for d in data)]
    seeds = sorted(set().union(*[set(d["seed"]) for d in data]))
    out = ["# 버그 수정 단계별 재실행", "", "수정 전 코드부터 버그를 하나씩 고쳐 가며 같은 조건으로 다시 돌린 결과다. 수정은 **누적**된다.",
           "조건: 스케줄러 7종, 프로파일 2개(wifi5g, drone), seed %s. 칸은 `완료 / 실행`과 완료한 실행의 완료 시간 중앙값이다." % ", ".join(map(str, seeds)),
           "", "그림: `steps.png`. 단계별 설명과 비교 그림은 각 폴더의 `README.md`, `compare.png`에 있다.", "",
           "| 단계 | 무엇을 고쳤나 | " + " | ".join(EVENT_KO[e] for e in ev) + " | 결과 |", "|---" * (len(ev) + 3) + "|"]
    for s, d in zip(steps, data):
        c = [cell(d, e) for e in ev]
        out.append("| [%s](%s/README.md) | %s | %s | %s |" % (s["name"], s["name"], s["what"], " | ".join(
            "-" if x is None else "%d/%d, %s" % (x[0], x[1], sec(x[2])) for x in c), s.get("note") or ""))
    out += ["", "- 완료 횟수가 다른 단계끼리는 완료 시간 중앙값을 바로 비교할 수 없다. 같은 조건끼리 비교한 값은 각 단계의 README에 있다.",
            "- seed가 %d개라 스케줄러의 우열은 판단하지 않는다." % len(seeds)] if len(seeds) < 5 else [""]
    if causes:
        out += ["", "## 단계마다 직접 바뀐 값", "", "고친 코드가 바로 바꾸는 값이다. 숫자는 따로 적지 않았으면 해당 시나리오 실행의 중앙값이고, 그림과 자세한 값은 각 폴더의 `cause.png`, `README.md`에 있다.",
                "", "| 단계 | 앞 단계 → 이 단계 |", "|---|---|"] + ["| [%s](%s/README.md) | %s |" % (s["name"], s["name"], c) for s, c in zip(steps[1:], causes)]
    (folder / "README.md").write_text("\n".join(out) + "\n", encoding="utf-8")

    fig, ax = plt.subplots(figsize=(3.4 + 2.1 * len(ev), 1.2 + 0.52 * len(steps)))
    cmap = matplotlib.colors.LinearSegmentedColormap.from_list("done", ["#f3c9c3", "#fbeccb", "#a9d8b4"])
    for i, d in enumerate(data):
        for j, e in enumerate(ev):
            x = cell(d, e)
            before = cell(data[i - 1], e) if i else None
            color = "0.93" if x is None else cmap(x[0] / x[1])
            ax.add_patch(plt.Rectangle((j, i), 1, 1, fc=color, ec="w", lw=2))
            text = "없음" if x is None else "%d/%d  %s" % (x[0], x[1], "" if pd.isna(x[2]) else "%.1f초" % x[2])
            bold = x is not None and before is not None and x[0] != before[0]
            ax.text(j + 0.5, i + 0.5, text, ha="center", va="center", fontsize=12, color="0.55" if x is None else "k",
                    fontweight="bold" if bold else "normal")
    ax.set_xlim(0, len(ev))
    ax.set_ylim(len(steps), 0)
    ax.set_xticks([j + 0.5 for j in range(len(ev))])
    ax.set_xticklabels([EVENT_KO[e] for e in ev], fontsize=13)
    ax.xaxis.tick_top()
    ax.set_yticks([i + 0.5 for i in range(len(steps))])
    ax.set_yticklabels(["%s  %s" % (s["name"][:2], s["title"]) for s in steps], fontsize=12)
    ax.tick_params(length=0)
    for sp in ax.spines.values():
        sp.set_visible(False)
    fig.suptitle("버그를 하나씩 고쳤을 때의 결과: 완료 / 실행, 완료 시간 중앙값 (굵은 글씨 = 완료 횟수가 바뀜)", fontsize=14)
    fig.savefig(folder / "steps.png", dpi=130, bbox_inches="tight")
    plt.close(fig)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("folder")
    folder = Path(ap.parse_args().folder)
    use_korean_font()
    steps = json.loads((HERE / "fix_steps.json").read_text(encoding="utf-8"))
    steps = [s for s in steps if (folder / s["name"] / "baseline-handover.csv").exists()]
    data = [load(folder / s["name"]) for s in steps]
    causes = []
    for i, (s, d) in enumerate(zip(steps, data)):
        prev = steps[i - 1] if i else None
        cause = []
        if prev:
            cause, short = fix_metrics.report(s["issue"], folder / prev["name"], folder / s["name"],
                                              ("앞 단계 (%s)" % prev["name"][:2], "이 단계 (%s)" % s["name"][:2]), folder / s["name"] / "cause.png")
            causes.append(short)
        step_readme(s, prev, data[i - 1] if i else None, d, folder / s["name"], cause)
        if prev:
            pba.draw(data[i - 1], d, ("앞 단계 (%s)" % prev["name"][:2], "이 단계 (%s)" % s["name"][:2]), folder / s["name"] / "compare.png")
    overview(steps, data, folder, causes)
    print("%d steps -> %s" % (len(steps), folder / "README.md"))


if __name__ == "__main__":
    main()
