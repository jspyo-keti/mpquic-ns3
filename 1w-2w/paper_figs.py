#!/usr/bin/env python3
"""paper_figs.py - WNS3 2023 paper figures (wns3-draw-figures/figure9a..13.py) for a run_sweep folder.

Data definitions AND figure settings are copied from the authors' scripts:
  completion time  = time of the last line of scheduler<N>-queue.txt (= runs.csv ct_abs_s); a run
                     counts only if the last received offset > 5,000,000 B                  (figure9a/10a.py)
  clean data       = drop a seed if ANY drawn scheduler did not finish                      (figure9a/10a.py)
  throughput       = pair each flow-1 line of rx.txt with the next flow-3 line, sum column 6,
                     stop after the first pair later than the finish time                     (figure9b/10b.py)
  received bytes   = column 3 of rx.txt / 1024 / 1024 per flow, stop after the first line later
                     than the finish time                                                     (figure11/12/13.py)
  settings         = those of the PUBLISHED figures, read from the vector graphics in the paper PDF
                     (see the table above BOX_FIGSIZE); font Times New Roman bold (must be installed,
                     else matplotlib falls back to DejaVu Sans); Fig. 12 x axis 0-14 as published (repo: 0-15)

Figures (written to <run folder>/paper_figs/<scenario>/):
  comTime.png                  completion-time box plot, every scheduler (degrade: every finished run per
                               scheduler, since no seed has all schedulers finished)
  ins_throughput_s<seed>.png   instantaneous throughput, every scheduler
  received_bytes_s<seed>.png   received bytes per path, (a)-(g) one panel per scheduler in a row
paper_pairs.py calls make_all(tidy=False) for the separate per-variant files it needs.
Values outside the paper's fixed y range are clipped exactly as in the paper; the count is printed.

Usage:
  python3 paper_figs.py results/<run>                       # trace seed = first seed where all finished
  python3 paper_figs.py results/<run> --seed 2 --clean per-scheduler
"""
import argparse
import logging
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

logging.getLogger("matplotlib.font_manager").setLevel(logging.ERROR)
# Times New Roman is not shipped with Linux: register the copies in workspace/fonts (from C:\Windows\Fonts)
# so the figures use it even in a fresh container where it is not installed system-wide
from matplotlib import font_manager as _fm
FONT_DIR = Path(__file__).resolve().parent.parent / "fonts"
for _f in sorted(FONT_DIR.glob("times*.ttf")):
    _fm.fontManager.addfont(str(_f))
if "Times New Roman" not in {f.name for f in _fm.fontManager.ttflist}:
    print(f"[paper_figs] WARNING: Times New Roman not found (put times*.ttf into {FONT_DIR}); "
          "matplotlib falls back to another serif font")
plt.rcParams["font.family"] = "serif"
plt.rcParams["font.serif"] = "Times New Roman"          # as the authors' scripts

# label, colour, hatch exactly as in figure9a.py; lab schedulers appended
STYLE = {
    "RR": ("RR", "green", "/"),
    "MinRTT": ("MRTT", "red", "x"),
    "BLEST": ("BLEST", "blue", "\\"),
    "ECF": ("ECF", "c", "-"),
    "Peekaboo": ("Peekaboo", "orange", "|"),
    "EAT": ("EAT", "purple", "."),
    "MinRTT-multi": ("MRTT-M", "brown", "o"),
}
ORDER = list(STYLE)
PAPER5 = ORDER[:5]
COMTIME_YLIM = {"dominating": (7, 18), "competing": (4, 12.5)}            # figure9a / figure10a
COMTIME_YLABEL = {"dominating": "Complete Time (Seconds)"}               # published Fig. 9a; others as Fig. 10a
TPUT_YLIM = {"dominating": (2, 12)}                                      # figure9b only
# figure12.py sets xlim(0, 15), but the published Fig. 12 axis ends at 14 like Fig. 11/13 -> 0-14 everywhere
RX_XLIM = {}
# Figure settings of the PUBLISHED figures, read from the vector graphics in the WNS3 2023 PDF
# (line widths, font sizes and axes boxes extracted with PyMuPDF and converted back to matplotlib units).
# Figure size and line widths equal the repo scripts (figure9a..13.py); the font sizes in the paper are larger
# than in the repo scripts, and Fig. 11-13 were drawn at 7x7 in (repo: 10x10).
#                         repo scripts               published PDF
#   Fig. 9/10  figsize    8x6                        8x6
#              linewidth  4                          4
#              ticks      9a/10a x15 y14, 9b/10b 20  9a/10a x22 y24, 9b/10b 24
#              labels     20                         28   (legend 28)
#   Fig. 11-13 figsize    10x10                      7x7
#              linewidth  6                          6
#              ticks      20                         28
#              labels     24 (legend 20)             32   (legend 32)
#   grid / axes lines     default                    1.0 pt
BOX_FIGSIZE = (8, 6)
TPUT_FIGSIZE = (8, 6)
RX_FIGSIZE = (7, 7)
FS = {"box_xtick": 22, "box_ytick": 24, "box_label": 28,
      "tput_tick": 24, "tput_label": 28, "tput_legend": 28,
      "rx_tick": 28, "rx_label": 32, "rx_legend": 32}
WIDEN = True
plt.rcParams["axes.linewidth"] = 1.0
plt.rcParams["grid.linewidth"] = 1.0


def ticks_bold(xfs, yfs):
    plt.xticks(fontsize=xfs, fontweight="bold")
    plt.yticks(fontsize=yfs, fontweight="bold")


def legend_bold(fs=20):
    plt.legend(loc=0, numpoints=1)
    plt.setp(plt.gca().get_legend().get_texts(), fontsize=fs, fontweight="bold")


def rx_lines(path):
    """scheduler<N>-rx.txt: flowId, time, rxBytes, rxPackets, lastDelay_ms, avgThroughput_Mbps (every 50 ms)"""
    return [l.split("\t") for l in Path(path).read_text().splitlines() if l.count("\t") >= 5]


def rx_file(raw, scen, sched, seed):
    f = list((raw / f"{scen}__{sched}__s{seed}").glob("scheduler*-rx.txt"))
    return f[0] if f else None


def finish_time(df, scen, sched, seed):
    r = df[(df.scenario == scen) & (df.scheduler == sched) & (df.seed == seed)]
    if len(r) and pd.notna(r.iloc[0].ct_abs_s):
        return float(r.iloc[0].ct_abs_s)
    return float("inf")


def comtime_box(df, scen, out_dir, clean, scheds, name):
    d = df[df.scenario == scen]
    scheds = [s for s in scheds if s in set(d.scheduler)]
    if not scheds:
        return None
    piv = d.assign(ct=np.where(d.complete.astype(bool), d.ct_abs_s, 0.0)).pivot_table(
        index="seed", columns="scheduler", values="ct", aggfunc="first").reindex(columns=scheds)
    if clean == "paper":
        keep = (piv.fillna(0) > 0).all(axis=1)
        data = [piv.loc[keep, s].values for s in scheds]
        note = f"{int(keep.sum())}/{len(piv)} seeds kept (all drawn schedulers finished)"
    else:
        data = [piv[s][piv[s] > 0].values for s in scheds]
        note = "per scheduler: " + ", ".join(f"{STYLE[s][0]} {len(v)}" for s, v in zip(scheds, data))
    if not any(len(v) for v in data):
        print(f"[paper_figs] {name}: no finished runs to plot ({note})")
        return None

    bar_width = 0.9                                                   # figure9a.py
    lw = dict(linestyle="-", linewidth=4)
    # more than the paper's 5 boxes: widen so every box keeps the paper's spacing (WIDEN=False: keep the
    # paper's figure size, e.g. for side-by-side comparison with the paper panel)
    plt.figure(figsize=(BOX_FIGSIZE[0] * (max(1.0, len(scheds) / 5) if WIDEN else 1.0), BOX_FIGSIZE[1]))
    for k, (s, v) in enumerate(zip(scheds, data)):
        label, color, hatch = STYLE[s]
        if len(v) == 0:
            continue
        bp = plt.boxplot([v], positions=[k * (bar_width + 0.1)], widths=bar_width, patch_artist=True,
                         boxprops=lw, whiskerprops=lw, capprops=lw, medianprops=lw)
        for box in bp["boxes"]:
            box.set(hatch=hatch, fill=False)
        for key in bp:
            plt.setp(bp[key], color=color)
        plt.plot([], c=color, label=label)
    plt.xticks(list(range(len(scheds))), [STYLE[s][0] for s in scheds])
    # paper: 15 pt for 5 boxes; when more boxes share the paper's width (WIDEN=False) shrink the names to fit
    xf = FS["box_xtick"]
    ticks_bold(xf if (WIDEN or len(scheds) <= 5) else round(xf * 5 / len(scheds)), FS["box_ytick"])
    plt.ylabel(COMTIME_YLABEL.get(scen, "Completion Time (Seconds)"), fontsize=FS["box_label"], fontweight="bold")
    plt.xlim(-1, len(scheds))
    allv = np.concatenate([v for v in data if len(v)])
    if scen in COMTIME_YLIM:
        lo, hi = COMTIME_YLIM[scen]
        out_of = int(((allv < lo) | (allv > hi)).sum())
        if out_of:
            # data outside the paper's range: use the data range so no box/whisker is cut
            pad = 0.05 * (allv.max() - allv.min() or 1)
            lo, hi = min(lo, allv.min() - pad), max(hi, allv.max() + pad)
            note += f"; {out_of} value(s) outside the paper's y range -> y {lo:.1f}-{hi:.1f} s"
        plt.ylim(lo, hi)
    out = out_dir / name
    plt.savefig(out, format="png", bbox_inches="tight")   # keep labels (5.5 in figures clip)
    plt.close()
    print(f"[paper_figs] {out.name}: {note}")
    return out


def throughput_fig(df, scen, seed, raw, out_dir, scheds, name):
    plt.figure(figsize=TPUT_FIGSIZE)
    plt.grid(linestyle="--")
    n = 0
    for s in scheds:
        f = rx_file(raw, scen, s, seed)
        if not f:
            continue
        ft = finish_time(df, scen, s, seed)
        pts, c = [], []                                    # figure9b.py pairing, same logic
        for t in rx_lines(f):
            if t[0] == "1" and c == []:
                c = [float(t[1]), float(t[5])]
            if t[0] == "3" and len(c) == 2:
                c[1] += float(t[5])
                pts.append(c)
                if c[0] > ft:
                    break
                c = []
        if not pts:
            continue
        label, color, _ = STYLE[s]
        plt.plot([p[0] for p in pts], [p[1] for p in pts], color=color, label=label, linewidth=4)
        n += 1
    if not n:
        plt.close()
        return None
    ticks_bold(FS["tput_tick"], FS["tput_tick"])
    plt.ylabel("Instantaneous Throughput (Mbps)", fontsize=FS["tput_label"], fontweight="bold")
    plt.xlabel("Time (s)", fontsize=FS["tput_label"], fontweight="bold")
    ys = [np.nanmax(np.asarray(l.get_ydata(), float)) for l in plt.gca().get_lines() if len(l.get_ydata())]
    ymax = max([y for y in ys if np.isfinite(y)] or [1.0])
    lo, hi = TPUT_YLIM.get(scen, (0, None))
    if hi is None or ymax > hi:
        hi = ymax * 1.05
    if n > 5:
        # 6+ lines: leave an empty band on top and put the legend there (inside, not over the data)
        hi = ymax * 1.45
        plt.ylim(lo, hi)
        plt.legend(loc="upper center", ncol=4, numpoints=1, columnspacing=0.8, handlelength=1.2)
        plt.setp(plt.gca().get_legend().get_texts(), fontsize=round(FS["tput_legend"] * 0.65), fontweight="bold")
    else:
        plt.ylim(lo, hi)
        legend_bold(FS["tput_legend"])
    out = out_dir / name
    plt.savefig(out, format="png", bbox_inches="tight")   # keep labels (5.5 in figures clip)
    plt.close()
    return out


def received_bytes_fig(df, scen, sched, seed, raw, out_dir):
    f = rx_file(raw, scen, sched, seed)
    if not f:
        return None
    ft = finish_time(df, scen, sched, seed)
    rows = []                                              # figure11.py, same logic
    for t in rx_lines(f):
        rows.append((float(t[1]), float(t[2]) / 1024 / 1024, t[0]))
        if rows[-1][0] > ft:
            break
    d = pd.DataFrame(rows, columns=["Time", "goodput", "path"])
    plt.figure(figsize=RX_FIGSIZE)
    plt.grid(linestyle="--")
    for flow, name, color in (("1", "P0", "green"), ("3", "P1", "red")):
        r = d[d.path == flow]
        plt.plot(r.Time, r.goodput, color=color, label=name, linewidth=6)
    ticks_bold(FS["rx_tick"], FS["rx_tick"])
    plt.ylabel("Received Bytes (MB)", fontsize=FS["rx_label"], fontweight="bold")
    plt.xlabel("Time (s)", fontsize=FS["rx_label"], fontweight="bold")
    plt.xlim(*RX_XLIM.get(scen, (0, 14)))
    plt.ylim(0, 5)
    legend_bold(FS["rx_legend"])
    out = out_dir / f"{scen}_received_bytes_{STYLE[sched][0]}_s{seed}.png"
    plt.savefig(out, format="png", bbox_inches="tight")   # keep labels (5.5 in figures clip)
    plt.close()
    return out


def pick_seed(df, scen, raw):
    d = df[df.scenario == scen]
    scheds = set(d.scheduler)
    for seed in sorted(d.seed.unique()):
        ds = d[d.seed == seed]
        if ds.complete.astype(bool).all() and len(ds) == len(scheds) and all(
                rx_file(raw, scen, s, seed) for s in scheds):
            return seed
    for seed in sorted(d.seed.unique()):        # fallback: any seed with traces
        if any(rx_file(raw, scen, s, seed) for s in scheds):
            return seed
    return None


def received_bytes_strip(df, scen, scheds, seed, raw, out):
    """all schedulers' received-bytes panels in one row, like Fig. 11-13 of the paper"""
    import matplotlib.image as mpimg
    import tempfile
    with tempfile.TemporaryDirectory() as t:
        panels = [(s, received_bytes_fig(df, scen, s, seed, raw, Path(t))) for s in scheds]
        panels = [(s, p) for s, p in panels if p]
        if not panels:
            return None
        imgs = [mpimg.imread(p) for _, p in panels]
        h = max(im.shape[0] for im in imgs)
        fig, axs = plt.subplots(1, len(imgs), figsize=(sum(im.shape[1] for im in imgs) / 100,
                                                     h / 100 + 0.8), dpi=100)
        for k, (ax, im, (s, _)) in enumerate(zip(np.atleast_1d(axs), imgs, panels)):
            ax.imshow(im)
            ax.axis("off")
            ax.set_title(f"({chr(97 + k)}) {STYLE[s][0]}", fontsize=32, fontweight="bold", y=-0.12)
        plt.subplots_adjust(left=0, right=1, top=1, bottom=0.1, wspace=0.02)
        fig.savefig(out, format="png")
        plt.close(fig)
    return out


def make_all(run_dir, seed=None, clean="paper", out_dir=None, tidy=False):
    """tidy=True (command line / analyze.py): <out>/<scenario>/ with 3 figures each
         comTime.png, ins_throughput_s<seed>.png, received_bytes_s<seed>.png (all schedulers in one row)
       tidy=False (paper_pairs.py): flat folder, every variant as a separate file"""
    run_dir = Path(run_dir)
    df = pd.read_csv(run_dir / "runs.csv")
    raw = run_dir / "raw"
    out_dir = Path(out_dir) if out_dir else run_dir / "paper_figs"
    out_dir.mkdir(parents=True, exist_ok=True)
    made = []
    scens = [s for s in ("dominating", "competing", "degrade") if s in set(df.scenario)] + \
        sorted(set(df.scenario) - {"dominating", "competing", "degrade"})
    for scen in scens:
        present = [s for s in ORDER if s in set(df[df.scenario == scen].scheduler)]
        sd = seed if seed is not None else pick_seed(df, scen, raw)
        if tidy:
            od = out_dir / scen
            od.mkdir(parents=True, exist_ok=True)
            p = comtime_box(df, scen, od, clean, present, "comTime.png")
            if p is None and clean == "paper":          # no seed where every scheduler finished (degrade)
                print(f"[paper_figs] {scen}: box plot falls back to every finished run per scheduler")
                p = comtime_box(df, scen, od, "per-scheduler", present, "comTime.png")
            made += [p] if p else []
            if sd is None:
                print(f"[paper_figs] {scen}: no rx.txt traces under raw/ - rerun run_sweep.py (it keeps rx.txt)")
                continue
            for p in (throughput_fig(df, scen, sd, raw, od, present, f"ins_throughput_s{sd}.png"),
                      received_bytes_strip(df, scen, present, sd, raw, od / f"received_bytes_s{sd}.png")):
                made += [p] if p else []
            print(f"[paper_figs] {scen}: traces from seed {sd}")
            continue
        variants = [("_paper5", PAPER5)] if set(present) - set(PAPER5) else []
        variants.append(("", present))
        for suf, sch in variants:
            p = comtime_box(df, scen, out_dir, clean, sch, f"{scen}_comTime{suf}.png")
            made += [p] if p else []
        if sd is None:
            print(f"[paper_figs] {scen}: no rx.txt traces under raw/ - rerun run_sweep.py (it keeps rx.txt)")
            continue
        for suf, sch in variants:
            p = throughput_fig(df, scen, sd, raw, out_dir, sch, f"{scen}_ins_throughput{suf}_s{sd}.png")
            made += [p] if p else []
        for s in present:
            p = received_bytes_fig(df, scen, s, sd, raw, out_dir)
            made += [p] if p else []
        print(f"[paper_figs] {scen}: traces from seed {sd}")
    print(f"[paper_figs] {len(made)} figures -> {out_dir}")
    return made


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("run_dir", help="run_sweep result folder (contains runs.csv, raw/)")
    ap.add_argument("--seed", type=int, default=None, help="seed for throughput / received-bytes plots "
                    "(default: first seed where every scheduler finished)")
    ap.add_argument("--clean", choices=["paper", "per-scheduler"], default="paper",
                    help="paper: drop a seed if any drawn scheduler did not finish (as figure9a.py); "
                         "per-scheduler: keep every finished run")
    ap.add_argument("--out", default=None, help="output folder (default <run_dir>/paper_figs)")
    a = ap.parse_args()
    if a.out is None:
        import shutil
        shutil.rmtree(Path(a.run_dir) / "paper_figs", ignore_errors=True)
    make_all(a.run_dir, a.seed, a.clean, a.out, tidy=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
