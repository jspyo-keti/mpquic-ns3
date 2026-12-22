#!/usr/bin/env python3
"""Target vs actual path ratio of the FixedRatio scheduler (ID 7), all seeds of one or more sweeps.

  python3 ratio_check.py results/<date>_w3-ratio_strict_cc1 results/<date>_w3-ratio_strict_cc0 [...] --out <dir>

Writes <dir>/ratio_check.csv (one row per run), ratio_check.md (medians) and ratio_check.png.
Columns, P0 share in %:
  target        --ratio
  assigned      new data packets the scheduler gave to P0 / to all paths
  sent          IP bytes sent on P0 / on all paths (data direction)
  capacity      mean cwnd/RTT of P0 / sum over the paths = split if both windows were always full
  outside_pk    bytes on path k that the scheduler did not assign (probes, retransmissions, ACK-only
                packets) in % of the bytes of path k, estimated with WIRE bytes per assigned packet
"""
import argparse
import re
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

WIRE = 1520   # IP bytes of one full data packet as FlowMonitor counts it (before fragmentation)
CC = {0: "NewReno", 1: "OLIA"}


def share(a, b):
    return 100.0 * a / (a + b) if a + b > 0 else np.nan


def run_metrics(ts):
    """timeseries.csv of one two-path run -> dict of shares."""
    p = {k: g for k, g in ts.groupby("path")}
    last = {k: g.iloc[-1] for k, g in p.items()}
    out = {"assigned": share(last[0].sched_pkts, last[1].sched_pkts),
           "sent": share(last[0].tx_bytes, last[1].tx_bytes)}
    rate = {}
    for k, g in p.items():
        r = g[g.rtt_last_ms > 0]
        rate[k] = (r.cwnd_B * 8 / r.rtt_last_ms / 1000).mean()          # Mb/s
        out["cwnd_p%d_KB" % k] = g.cwnd_B.median() / 1000
        out["rtt_p%d_ms" % k] = r.rtt_last_ms.median()
        tx = last[k].tx_bytes
        out["outside_p%d" % k] = 100.0 * max(0.0, tx - WIRE * last[k].sched_pkts) / tx if tx else np.nan
    out["capacity"] = share(rate[0], rate[1])
    n = last[0].sched_pkts + last[1].sched_pkts
    out["spilled"] = 100.0 * (last[0].sched_spill_pkts + last[1].sched_spill_pkts) / n if n else np.nan
    return out


def load(run_dir):
    run_dir = Path(run_dir)
    rows = []
    for r in pd.read_csv(run_dir / "runs.csv").itertuples():
        cmd = dict(re.findall(r"--(\w+)=(\S+)", r.cmd))
        ts = run_dir / "raw" / ("%s__%s__s%d" % (r.scenario, r.scheduler, r.seed)) / "timeseries.csv"
        a, b = (float(x) for x in cmd["ratio"].split(":"))
        row = {"profile": r.profile, "cc": CC[int(cmd["CcType"])], "mode": cmd.get("ratioMode", "strict"),
               "ratio": cmd["ratio"], "target": share(a, b), "seed": r.seed, "completed": r.completed,
               "avg_thr_mbps": r.rx_bytes * 8 / r.last_rx_s / 1e6}
        row.update(run_metrics(pd.read_csv(ts)))
        rows.append(row)
    return rows


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("run_dirs", nargs="+")
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    d = pd.DataFrame([r for x in a.run_dirs for r in load(x)])
    d.to_csv(out / "ratio_check.csv", index=False)

    keys = ["profile", "cc", "mode", "target"]
    g = d.groupby(keys)
    med = g.median(numeric_only=True).reset_index().sort_values(keys, ascending=[False, False, True, False])
    cnt = g["completed"].agg(["sum", "size"])
    lo, hi = g["sent"].min(), g["sent"].max()
    lines = ["| profile | cc | mode | target P0 % | assigned | sent (min..max) | capacity | outside P0 / P1 % | "
             "cwnd P0 / P1 KB | RTT P0 / P1 ms | thr Mb/s | completed |", "|" + "---|" * 12]
    for r in med.itertuples():
        k = (r.profile, r.cc, r.mode, r.target)
        lines.append("| %s | %s | %s | %.0f | %.1f | %.1f (%.1f..%.1f) | %.1f | %.1f / %.1f | %.1f / %.1f | "
                     "%.1f / %.1f | %.2f | %d/%d |" % (
                         r.profile, r.cc, r.mode, r.target, r.assigned, r.sent, lo[k], hi[k], r.capacity,
                         r.outside_p0, r.outside_p1, r.cwnd_p0_KB, r.cwnd_p1_KB, r.rtt_p0_ms, r.rtt_p1_ms,
                         r.avg_thr_mbps, cnt.loc[k, "sum"], cnt.loc[k, "size"]))
    (out / "ratio_check.md").write_text("\n".join(lines) + "\n", encoding="utf-8")

    profiles = sorted(d.profile.unique(), reverse=True)
    fig, axes = plt.subplots(2, len(profiles), figsize=(7 * len(profiles), 9), squeeze=False)
    style = {("OLIA", "strict"): ("tab:red", "-", "o"), ("NewReno", "strict"): ("tab:blue", "--", "s"),
             ("OLIA", "spill"): ("tab:gray", ":", "^")}
    for j, p in enumerate(profiles):
        for (cc, mode), (color, ls, mk) in style.items():
            x = d[d.profile.eq(p) & d.cc.eq(cc) & d["mode"].eq(mode)]
            if x.empty:
                continue
            for ax, col in ((axes[0][j], "sent"), (axes[1][j], "avg_thr_mbps")):
                q = x.groupby("target")[col].agg(["median", "min", "max"])
                ax.errorbar(q.index, q["median"], yerr=[q["median"] - q["min"], q["max"] - q["median"]], color=color,
                            ls=ls, marker=mk, lw=2.6, ms=8, capsize=4, label="%s, %s" % (cc, mode))
        axes[0][j].plot([0, 100], [0, 100], color="k", lw=1, label="target = actual")
        axes[0][j].set_title("%s: P0 share of sent bytes (median, min..max of seeds)" % p)
        axes[0][j].set_ylabel("actual P0 share (%)")
        axes[1][j].set_title("%s: application throughput until the last byte received" % p)
        axes[1][j].set_ylabel("Mb/s")
        axes[1][j].set_ylim(0, None)
        for ax in (axes[0][j], axes[1][j]):
            ax.set_xlabel("target P0 share (%)")
            ax.grid(alpha=0.3)
            ax.legend(fontsize=10)
    fig.tight_layout()
    fig.savefig(out / "ratio_check.png", dpi=110)
    print("\n".join(lines))


if __name__ == "__main__":
    main()
