#!/usr/bin/env python3
"""loss_compare.py - what the change of the loss setting does: the byte-loss runs and the packet-loss runs in one figure.

  python3 loss_compare.py --before <run> [<run> ...] --after <run> [<run> ...] --out <dir> [--scenarios ...]

A <run> is a run_sweep.py result folder made with --keep-raw --set CwndTrace=1 (needs, per run,
stdout.txt, scheduler<N>-rx.txt and scheduler<N>-cwnd-change-{0,1}.txt).

Outputs (<s> = scenario)
  <s>_overlay.png   rows = cwnd / receive rate / HOL buffer, one column per scheduler, median over the seeds;
                    before = dashed, after = solid
  <s>_before.png, <s>_after.png   the same figure for one loss setting
  completion.png    completion time before / after, one panel per scenario
  windows.csv       every 0.25 s window of every run
Same definitions as 2w/cwnd_view.py: a curve stops when fewer than half of the seeds are still running.
"""
import argparse
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib import font_manager  # noqa: E402

HERE = Path(__file__).resolve().parent
for f in (HERE.parent / "3w-4w" / "fonts").glob("times*.ttf"):
    font_manager.fontManager.addfont(str(f))
if any(f.name == "Times New Roman" for f in font_manager.fontManager.ttflist):
    plt.rcParams["font.family"] = "Times New Roman"

SCHEDS = ["RR", "EAT", "MinRTT-multi", "MinRTT", "BLEST", "ECF", "Peekaboo"]
SHORT = {"MinRTT": "MRTT", "MinRTT-multi": "MRTT-M"}
SCENARIOS = {"dominating": "P0 5 Mbps / 50 ms, P1 10 Mbps / 10 ms",
             "competing": "P0 5 Mbps / 10 ms, P1 10 Mbps / 50 ms",
             "degrade": "P0 5 Mbps / 50 ms, P1 10 Mbps / 10 ms, swapped at t = 5 s"}
LOSS = {"before": {"dominating": "8e-6 per byte (1.2% per packet)", "competing": "1e-6 per byte (0.15% per packet)",
                   "degrade": "8e-6 per byte (1.2% per packet)"},
        "after": {"dominating": "0.08% per packet", "competing": "0.01% per packet", "degrade": "0.08% per packet"}}
W = 0.25
C0, C1 = "tab:green", "tab:red"
VALUES = ["cwnd0_kb", "cwnd1_kb", "p0_mbps", "p1_mbps", "hol_kb"]


def hol_buffer(stdout, edges, size):
    """time average of the receiver's reorder buffer per window, time of the last useful frame"""
    f = pd.read_csv(stdout, sep="\t", header=None, usecols=[0, 1, 2, 4], names=["t", "st", "recv", "buf"],
                    on_bad_lines="skip").dropna()
    f = f[f.st == f.groupby("st").recv.max().idxmax()]              # the data stream
    t, buf = f.t.to_numpy(float), f.buf.to_numpy(float)
    done = np.nonzero(f.recv.to_numpy(float) >= size - 1500)[0]
    end = t[done[0]] if len(done) else t[-1]
    out = []
    for a, b in zip(edges[:-1], edges[1:]):
        if a >= end:
            break
        b = min(b, end)
        inside = (t > a) & (t < b)
        i = np.searchsorted(t, a, side="right") - 1
        pts = np.concatenate([[a], t[inside], [b]])
        out.append(np.sum(np.diff(pts) * np.concatenate([[buf[i] if i >= 0 else 0.0], buf[inside]])) / (b - a) / 1e3)
    return np.array(out), end


def path_rates(rx_file, edges):
    r = pd.read_csv(rx_file, sep="\t", header=None, usecols=[0, 1, 2], names=["flow", "t", "rx"], on_bad_lines="skip")
    r["flow"] = r.flow.astype(str)
    return [np.diff(np.interp(edges, g.t.astype(float), g.rx.astype(float), left=0)) * 8 / W / 1e6
            for g in (r[r.flow == "1"], r[r.flow == "3"])]


def cwnd_at(f, t):
    a = np.loadtxt(f, ndmin=2)
    i = np.searchsorted(a[:, 0], t, side="right") - 1
    return np.where(i >= 0, a[np.clip(i, 0, None), 2], np.nan) / 1e3


def load_run(job):
    loss, row = job
    d = Path(row["dir"])
    hol, end = hol_buffer(d / "stdout.txt", np.arange(0, 301, W), row["size"])
    edges = np.arange(len(hol) + 1) * W
    t = edges[1:]
    p0, p1 = path_rates(next(d.glob("scheduler*-rx.txt")), edges)
    return pd.DataFrame(dict(loss=loss, scenario=row["scenario"], scheduler=row["scheduler"], seed=row["seed"],
                             complete=row["complete"], completion_s=row["completion_s"], end=end, t=t,
                             cwnd0_kb=cwnd_at(next(d.glob("*-cwnd-change-0.txt")), t),
                             cwnd1_kb=cwnd_at(next(d.glob("*-cwnd-change-1.txt")), t),
                             p0_mbps=p0, p1_mbps=p1, hol_kb=hol))


def load(runs):
    jobs = []
    for loss, dirs in runs.items():
        for run in dirs:
            for r in pd.read_csv(Path(run) / "runs.csv").to_dict("records"):
                r["dir"] = Path(run) / "raw" / f"{r['scenario']}__{r['scheduler']}__s{r['seed']}"
                jobs.append((loss, r))
    with ProcessPoolExecutor() as ex:
        return pd.concat(ex.map(load_run, jobs, chunksize=8), ignore_index=True)


def median(g):
    n = g.seed.nunique()
    m = g.groupby("t")[VALUES].median()
    return m[g.groupby("t").seed.count() >= n / 2].reset_index()


def figure(df, scen, kinds, path):
    """kinds: ["before"], ["after"] or both (overlay)"""
    both = len(kinds) == 2
    fig, axs = plt.subplots(3, len(SCHEDS), figsize=(3.6 * len(SCHEDS), 8.8), sharex=True, sharey="row")
    tmax = 0
    for j, s in enumerate(SCHEDS):
        ends = {}
        for kind in kinds:
            g = df[(df.scenario == scen) & (df.scheduler == s) & (df.loss == kind)]
            m = median(g)
            end = ends[kind] = g.groupby("seed").end.first().median()
            tmax = max(tmax, m.t.max())
            old = both and kind == "before"
            st = dict(lw=1.3, ls="--", alpha=0.65) if old else dict(lw=2.0)
            axs[0, j].step(m.t, m.cwnd0_kb, where="post", color=C0, **st)
            axs[0, j].step(m.t, m.cwnd1_kb, where="post", color=C1, **st)
            axs[1, j].plot(m.t, m.p0_mbps, color=C0, **st)
            axs[1, j].plot(m.t, m.p1_mbps, color=C1, **st)
            if old:
                axs[2, j].step(m.t - W, m.hol_kb, where="post", color="k", lw=1.2, ls="--", zorder=3)
            else:
                axs[2, j].bar(m.t - W / 2, m.hol_kb, width=W * 0.9, color="tab:purple", alpha=0.75)
            for ax in axs[:, j]:
                ax.axvline(end, color="0.45" if old else "k", ls="--" if old else ":", lw=1.1)
        for ax in axs[:, j]:
            ax.grid(ls="--", alpha=0.5)
            if scen == "degrade":
                ax.axvline(5.0, color="tab:blue", ls="-.", lw=1.1)
        finish = " → ".join(f"{ends[k] - 1:.2f}" for k in kinds)
        axs[0, j].set_title(f"{SHORT.get(s, s)}  (finish median {finish} s)", fontsize=12)
        axs[2, j].set_xlabel("time (s)  (app starts at 1 s)", fontsize=11)
    for ax, label in zip(axs[:, 0], ("cwnd (KB)", "received per 0.25 s (Mbps)", "HOL buffer, time avg (KB)")):
        ax.set_ylabel(label, fontsize=11)
        ax.set_ylim(bottom=0)
    if both:                                    # about 10 KB before, hundreds of KB after
        axs[0, 0].set_yscale("log")
        axs[0, 0].set_ylim(2, 1000)
        axs[0, 0].set_ylabel("cwnd (KB, log scale)", fontsize=11)
    axs[0, 0].set_xlim(0, tmax + 0.5)
    L = plt.Line2D
    h = [L([], [], color=C0, lw=2, label="P0"), L([], [], color=C1, lw=2, label="P1")]
    if both:
        h += [L([], [], color="k", lw=1.3, ls="--", label=f"before: loss {LOSS['before'][scen]}"),
              L([], [], color="k", lw=2, label=f"after: loss {LOSS['after'][scen]}")]
    h += [plt.Rectangle((0, 0), 1, 1, color="tab:purple", alpha=0.75, label="HOL buffer" + (" (after)" if both else "")),
          L([], [], color="k", lw=1.1, ls=":", label="median finish" + (" (after; grey dashed = before)" if both else ""))]
    if scen == "degrade":
        h.append(L([], [], color="tab:blue", ls="-.", lw=1.1, label="path swap"))
    what = "" if both else f", loss {LOSS[kinds[0]][scen]}"
    fig.suptitle(f"{scen}: {SCENARIOS[scen]}{what}  (median over {df.seed.nunique()} seeds)", fontsize=14, y=0.995)
    fig.legend(handles=h, loc="upper center", ncol=len(h), fontsize=11, bbox_to_anchor=(0.5, 0.972), frameon=False)
    fig.tight_layout(rect=(0, 0, 1, 0.945))
    fig.savefig(path, dpi=170)
    plt.close(fig)


def completion(df, scens, path):
    r = df.drop_duplicates(["loss", "scenario", "scheduler", "seed"])
    fig, axs = plt.subplots(1, len(scens), figsize=(6.4 * len(scens), 4.8), squeeze=False)
    for ax, scen in zip(axs[0], scens):
        top = r[(r.scenario == scen) & r.complete].completion_s.max()
        for k, (kind, color) in enumerate((("before", "0.6"), ("after", "tab:blue"))):
            for j, s in enumerate(SCHEDS):
                g = r[(r.scenario == scen) & (r.scheduler == s) & (r.loss == kind)]
                v = g[g.complete].completion_s
                x = j + (k - 0.5) * 0.4
                b = ax.boxplot([v], positions=[x], widths=0.34, patch_artist=True, showfliers=True,
                               flierprops=dict(marker="o", ms=3, mec=color), medianprops=dict(color="k", lw=1.6))
                b["boxes"][0].set(facecolor=color, alpha=0.55)
                ax.text(x, top * 1.04, f"{v.median():.1f}", ha="center", fontsize=9, color="0.35" if k == 0 else "tab:blue")
                if len(v) < len(g):
                    ax.text(x, top * 1.10, f"{len(v)}/{len(g)}", ha="center", fontsize=6.5, color="tab:red")
        ax.set_xticks(range(len(SCHEDS)))
        ax.set_xticklabels([SHORT.get(s, s) for s in SCHEDS])
        ax.set_xlim(-0.6, len(SCHEDS) - 0.4)
        ax.set_ylim(0, top * 1.16)
        ax.grid(axis="y", ls="--", alpha=0.5)
        ax.set_title(f"{scen}\n{LOSS['before'][scen]} → {LOSS['after'][scen]}", fontsize=12)
    axs[0, 0].set_ylabel("completion time (s)", fontsize=12)
    fig.legend(handles=[plt.Rectangle((0, 0), 1, 1, color="0.6", alpha=0.55, label="before: loss per byte"),
                        plt.Rectangle((0, 0), 1, 1, color="tab:blue", alpha=0.55, label="after: loss per packet"),
                        plt.Line2D([], [], ls="", marker="$n/N$", ms=18, color="tab:red", label="completed runs, if not all")],
               loc="lower center", ncol=3, fontsize=11, frameon=False)
    fig.tight_layout(rect=(0, 0.06, 1, 1))
    fig.savefig(path, dpi=170)
    plt.close(fig)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--before", nargs="+", required=True)
    ap.add_argument("--after", nargs="+", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--scenarios", nargs="+", default=list(SCENARIOS), choices=list(SCENARIOS))
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    df = load({"before": a.before, "after": a.after})
    df = df[df.scenario.isin(a.scenarios)]
    df.to_csv(out / "windows.csv", index=False, float_format="%.5g")
    for scen in a.scenarios:
        figure(df, scen, ["before", "after"], out / f"{scen}_overlay.png")
        for kind in ("before", "after"):
            figure(df, scen, [kind], out / f"{scen}_{kind}.png")
    completion(df, a.scenarios, out / "completion.png")
    print(f"[loss_compare] {out}: {len(list(out.glob('*.png')))} figures, windows.csv ({len(df)} windows)")
