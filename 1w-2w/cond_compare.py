#!/usr/bin/env python3
"""cond_compare.py - loss setting (per byte / per packet) x congestion control (OLIA / NewReno).

  python3 cond_compare.py --byte-olia <run>... --packet-olia <run>... --byte-newreno <run>... --packet-newreno <run>... --out <dir>

A <run> is a run_sweep.py result folder made with --keep-raw --set CwndTrace=1 (same input as loss_compare.py).

Outputs (<s> = scenario)
  loss_<cc>_<s>.png    same congestion control, loss per byte (dashed) against per packet (solid)
  cc_<loss>_<s>.png    same loss setting, OLIA (dashed) against NewReno (solid)
                       rows = cwnd / receive rate / HOL buffer, one column per scheduler, median over the seeds
  completion.png       finish time of the four conditions, without the wait for the last packet
  completion_last.png  completion time including that wait (completion_s of runs.csv)
  summary.csv          per scenario, scheduler and condition: completed runs, median completion time, cwnd, rates, HOL
  windows.csv          every 0.25 s window of every run
A curve stops when fewer than half of the seeds are still running.

"finish" = everything except the last packet (1,500 B) has arrived in order. When the last packet of the transfer is
lost, this code base sends it again only after up to tens of seconds, which says nothing about the scheduler or
the congestion control. summary.csv has both times and the number of runs with such a wait (> 2 s).
"""
import argparse
from pathlib import Path

import pandas as pd

from loss_compare import LOSS, SCENARIOS, SCHEDS, SHORT, W, load, median, plt

C0, C1, CH = "tab:blue", "tab:red", "tab:purple"
CONDS = ["byte-olia", "packet-olia", "byte-newreno", "packet-newreno"]
CC = {"olia": "OLIA", "newreno": "NewReno"}
BOX = {"byte-olia": "0.6", "packet-olia": "tab:blue", "byte-newreno": "tab:orange", "packet-newreno": "tab:green"}


def loss_text(cond, scen):
    return LOSS["before" if cond.startswith("byte") else "after"][scen]


def overlay(df, scen, old, new, common, names, path):
    """old = dashed, new = solid"""
    fig, axs = plt.subplots(3, len(SCHEDS), figsize=(3.6 * len(SCHEDS), 8.8), sharex=True, sharey="row")
    tmax, cmax = [0] * len(SCHEDS), 1000
    for j, s in enumerate(SCHEDS):
        ends = []
        for cond in (old, new):
            g = df[(df.scenario == scen) & (df.scheduler == s) & (df.loss == cond)]
            m = median(g)
            r = g.drop_duplicates("seed")
            v = r[r.complete].end - 1
            ends.append(f"{v.median():.1f}" + (f" [{len(v)}/{len(r)}]" if len(v) < len(r) else ""))
            tmax[j], cmax = max(tmax[j], m.t.max()), max(cmax, m.cwnd0_kb.max(), m.cwnd1_kb.max())
            dash = cond == old
            st = dict(lw=1.3, ls="--", alpha=0.7) if dash else dict(lw=1.9)
            axs[0, j].step(m.t, m.cwnd0_kb, where="post", color=C0, **st)
            axs[0, j].step(m.t, m.cwnd1_kb, where="post", color=C1, **st)
            axs[1, j].plot(m.t, m.p0_mbps, color=C0, **st)
            axs[1, j].plot(m.t, m.p1_mbps, color=C1, **st)
            if dash:
                axs[2, j].step(m.t - W, m.hol_kb, where="post", color="k", lw=1.1, ls="--", zorder=3)
            else:
                axs[2, j].bar(m.t - W / 2, m.hol_kb, width=W, color=CH, alpha=0.7)
            for ax in axs[:, j]:
                ax.axvline(v.median() + 1, color="0.5" if dash else "k", ls="--" if dash else ":", lw=1.1)
        for ax in axs[:, j]:
            ax.grid(ls="--", alpha=0.5)
            if scen == "degrade":
                ax.axvline(5.0, color="tab:green", ls="-.", lw=1.2)
        axs[0, j].set_title(f"{SHORT.get(s, s)}  (finish median {' → '.join(ends)} s)", fontsize=12)
        axs[2, j].set_xlabel("time (s)  (app starts at 1 s)", fontsize=11)
    for ax, label in zip(axs[:, 0], ("cwnd (KB, log scale)", "received per 0.25 s (Mbps)", "HOL buffer, time avg (KB)")):
        ax.set_ylabel(label, fontsize=11)
    axs[0, 0].set_yscale("log")
    axs[0, 0].set_ylim(2, cmax * 1.3)
    axs[1, 0].set_ylim(bottom=0)
    axs[2, 0].set_ylim(bottom=0)
    # one very slow scheduler would squeeze all the others: cut its column and say so
    longest, second = sorted(tmax)[-1], sorted(tmax)[-2]
    xmax = second * 1.1 if longest > 1.6 * second else longest
    axs[0, 0].set_xlim(0, xmax + 0.5)
    for j, t in enumerate(tmax):
        if t > xmax:
            axs[0, j].text(0.98, 0.96, f"continues to {t:.0f} s", transform=axs[0, j].transAxes, ha="right", va="top", fontsize=10)
    L = plt.Line2D
    h = [L([], [], color=C0, lw=2, label="P0"), L([], [], color=C1, lw=2, label="P1"),
         L([], [], color="k", lw=1.3, ls="--", label=names[0]), L([], [], color="k", lw=2, label=names[1]),
         plt.Rectangle((0, 0), 1, 1, color=CH, alpha=0.7, label=f"HOL buffer, {names[1]}"),
         L([], [], color="k", lw=1.1, ls=":", label="median finish (grey dashed = dashed curves)")]
    if scen == "degrade":
        h.append(L([], [], color="tab:green", ls="-.", lw=1.2, label="path swap"))
    n = df.seed.nunique()
    fig.suptitle(f"{scen}: {SCENARIOS[scen]}, {common}, 20 MB  (median over {n} seeds)", fontsize=14, y=0.995)
    fig.legend(handles=h, loc="upper center", ncol=len(h), fontsize=11, bbox_to_anchor=(0.5, 0.972), frameon=False)
    fig.tight_layout(rect=(0, 0, 1, 0.945))
    fig.savefig(path, dpi=170)
    plt.close(fig)


def completion(df, scens, col, label, path):
    r = df.drop_duplicates(["loss", "scenario", "scheduler", "seed"])
    r = r.assign(finish_s=r.end - 1)
    fig, axs = plt.subplots(len(scens), 1, figsize=(15, 4.3 * len(scens)), squeeze=False)
    for ax, scen in zip(axs[:, 0], scens):
        top = r[(r.scenario == scen) & r.complete][col].max()
        for k, cond in enumerate(CONDS):
            for j, s in enumerate(SCHEDS):
                g = r[(r.scenario == scen) & (r.scheduler == s) & (r.loss == cond)]
                v = g[g.complete][col]
                x = j + (k - 1.5) * 0.21
                if len(v):
                    b = ax.boxplot([v], positions=[x], widths=0.18, patch_artist=True, manage_ticks=False,
                                   flierprops=dict(marker="o", ms=3, mec=BOX[cond]), medianprops=dict(color="k", lw=1.5))
                    b["boxes"][0].set(facecolor=BOX[cond], alpha=0.6)
                    ax.text(x, top * 1.03, f"{v.median():.1f}", ha="center", fontsize=9)
                if len(v) < len(g):
                    ax.text(x, top * 1.10, f"{len(v)}/{len(g)}", ha="center", fontsize=8, color="tab:red")
        ax.set_xticks(range(len(SCHEDS)))
        ax.set_xticklabels([SHORT.get(s, s) for s in SCHEDS], fontsize=11)
        ax.set_xlim(-0.55, len(SCHEDS) - 0.45)
        ax.set_ylim(0, top * 1.17)
        ax.grid(axis="y", ls="--", alpha=0.5)
        ax.set_ylabel(label, fontsize=11)
        ax.set_title(f"{scen}:  per byte = {loss_text('byte', scen)},  per packet = {loss_text('packet', scen)}", fontsize=12)
    h = [plt.Rectangle((0, 0), 1, 1, color=BOX[c], alpha=0.6,
                       label=f"loss per {c.split('-')[0]}, {CC[c.split('-')[1]]}") for c in CONDS]
    h.append(plt.Line2D([], [], ls="", marker="$n/N$", ms=18, color="tab:red", label="completed runs, if not all"))
    fig.legend(handles=h, loc="lower center", ncol=len(h), fontsize=11, frameon=False)
    fig.tight_layout(rect=(0, 0.03, 1, 1))
    fig.savefig(path, dpi=170)
    plt.close(fig)


def summary(df):
    run = df.groupby(["scenario", "scheduler", "loss", "seed"]).agg(
        complete=("complete", "first"), end=("end", "first"), completion_s=("completion_s", "first"), cwnd0_kb=("cwnd0_kb", "median"),
        cwnd1_kb=("cwnd1_kb", "median"), p0_mbps=("p0_mbps", "mean"), p1_mbps=("p1_mbps", "mean"), hol_kb=("hol_kb", "mean"))
    run["completion_s"] = run.completion_s.where(run.complete)
    run["finish_s"] = (run.end - 1).where(run.complete)
    run["waited"] = run.completion_s - run.finish_s > 2
    g = run.groupby(["scenario", "scheduler", "loss"])
    out = g[["finish_s", "completion_s", "cwnd0_kb", "cwnd1_kb", "p0_mbps", "p1_mbps", "hol_kb"]].median().round(2)
    out.insert(0, "last_packet_waits", g.waited.sum())
    out.insert(0, "completed", g.complete.sum())
    out.insert(0, "runs", g.size())
    return out.reset_index().rename(columns={"loss": "condition"})


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    for c in CONDS:
        ap.add_argument(f"--{c}", nargs="+", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--scenarios", nargs="+", default=list(SCENARIOS), choices=list(SCENARIOS))
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    df = load({c: getattr(a, c.replace("-", "_")) for c in CONDS})
    df = df[df.scenario.isin(a.scenarios)]
    df.rename(columns={"loss": "condition"}).to_csv(out / "windows.csv", index=False, float_format="%.5g")
    summary(df).to_csv(out / "summary.csv", index=False)
    for scen in a.scenarios:
        for cc in CC:
            overlay(df, scen, f"byte-{cc}", f"packet-{cc}", CC[cc],
                    [f"loss {loss_text('byte', scen)}", f"loss {loss_text('packet', scen)}"], out / f"loss_{cc}_{scen}.png")
        for loss in ("byte", "packet"):
            overlay(df, scen, f"{loss}-olia", f"{loss}-newreno", f"loss {loss_text(loss, scen)}",
                    ["OLIA", "NewReno"], out / f"cc_{loss}_{scen}.png")
    completion(df, a.scenarios, "finish_s", "finish time without the last packet (s)", out / "completion.png")
    completion(df, a.scenarios, "completion_s", "completion time (s)", out / "completion_last.png")
    print(f"[cond_compare] {out}: {len(list(out.glob('*.png')))} figures, windows.csv ({len(df)} windows), summary.csv")
