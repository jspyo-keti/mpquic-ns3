#!/usr/bin/env python3
"""Compare two sweep folders run before and after a bug fix (plan/w3-bug-fix-plan.md, section 3).

  python3 fix_compare.py <before> <after> [--all]

Prints markdown: end types per scenario, then every run (scenario entry x scheduler x seed) whose end type, completion time
or received bytes changed. --all lists the unchanged runs too. Reads baseline-handover.csv and runs.csv (rx_bytes).
"""
import argparse
from pathlib import Path

import pandas as pd

KEY = ["scenario", "scheduler", "seed"]


def load(run_dir):
    d = pd.read_csv(Path(run_dir) / "baseline-handover.csv")
    r = pd.read_csv(Path(run_dir) / "runs.csv")[KEY + ["rx_bytes"]]
    d = d.merge(r, on=KEY, how="left")
    detail = d["end_detail"].fillna("").astype(str) if "end_detail" in d else ""
    d["end"] = d["end_type"].astype(str) + (detail.where(detail == "", " (" + detail + ")") if "end_detail" in d else "")
    return d


def end_table(a, b):
    """Markdown table: scenario x end type, 'before -> after' counts."""
    ends = sorted(set(a["end"]) | set(b["end"]), key=lambda e: (not e.startswith("completed"), e))
    out = ["| scenario | " + " | ".join(ends) + " |", "|---" * (len(ends) + 1) + "|"]
    for s in sorted(set(a["scenario"]) | set(b["scenario"])):
        x, y = a[a["scenario"].eq(s)]["end"], b[b["scenario"].eq(s)]["end"]
        out.append("| %s | %s |" % (s, " | ".join("%d -> %d" % (x.eq(e).sum(), y.eq(e).sum()) for e in ends)))
    out.append("| **total** | %s |" % " | ".join("%d -> %d" % (a["end"].eq(e).sum(), b["end"].eq(e).sum()) for e in ends))
    return out


def run_table(a, b, show_all=False):
    m = a.merge(b, on=KEY, how="outer", suffixes=("_a", "_b"))
    same = pd.Series(True, index=m.index)
    for c in ("end", "fct_s", "rx_bytes"):
        same &= m[c + "_a"].eq(m[c + "_b"]) | (m[c + "_a"].isna() & m[c + "_b"].isna())
    out = ["%d of %d runs unchanged (end type, completion time, received bytes)" % (same.sum(), len(m)), "",
           "| scenario | scheduler | seed | end | completion (s) | received (MB) |", "|---|---|---|---|---|---|"]
    num = lambda v, f=1.0: "-" if pd.isna(v) else "%.2f" % (v * f)  # noqa: E731
    for _, r in (m if show_all else m[~same]).iterrows():
        out.append("| %s | %s | %s | %s -> %s | %s -> %s | %s -> %s |" % (
            r["scenario"], r["scheduler"], r["seed"], r["end_a"], r["end_b"], num(r["fct_s_a"]), num(r["fct_s_b"]),
            num(r["rx_bytes_a"], 1e-6), num(r["rx_bytes_b"], 1e-6)))
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("before")
    ap.add_argument("after")
    ap.add_argument("--all", action="store_true")
    a = ap.parse_args()
    x, y = load(a.before), load(a.after)
    print("\n".join(end_table(x, y) + [""] + run_table(x, y, a.all)))


if __name__ == "__main__":
    main()
