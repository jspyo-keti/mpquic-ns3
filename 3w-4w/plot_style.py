"""Colors, Korean names and Korean font of the time charts (plot_3panel.py, plot_timeline.py)."""
from pathlib import Path

import matplotlib
from matplotlib import font_manager

C = {"path": {0: "tab:blue", 1: "tab:red"}, "ok": "#5aa469", "stall": "#c0392b", "degraded": "#f5c26b"}

_PROFILE = {"wifi5g": "Wi-Fi/5G", "drone": "드론"}
_EVENT = {"none": "정상", "ho_fade": "H1 점진 열화", "ho_blackout": "H2 급단절", "ho_mbb": "H3 MBB", "ho_mbb_emul": "H3 MBB 흉내",
          "ho_long": "H4 긴 전송"}
SCENARIO_KO = {"%s_%s%s" % (p, r, e): "%s %s%s" % (pk, ek, " (고정 비율)" if r else "")
               for p, pk in _PROFILE.items() for e, ek in _EVENT.items() for r in ("", "r_")}
END_KO = {"completed": "완료", "early_close": "조기 종료", "stalled timer_off": "멈춤(타이머 꺼짐)",
          "stalled timer_on": "멈춤(타이머 켜짐)", "time_limit": "시간 부족", "crashed": "강제 종료", "killed": "시간 제한 초과"}

FONT_DIR = Path(__file__).resolve().parent / "fonts"      # not in git: copies of times*.ttf, malgun*.ttf (C:/Windows/Fonts)
FAMILY = "Times Malgun"


def build_font(times, malgun, style, weight, path):
    """One font file: Latin letters, digits and signs that Times New Roman has, everything else from Malgun Gothic.

    matplotlib before 3.6 draws a whole string with one font, so two families cannot be mixed by a fallback list.
    """
    from fontTools.merge import Merger
    from fontTools.subset import Options, Subsetter
    from fontTools.ttLib import TTFont
    latin = {c for c in TTFont(str(times)).getBestCmap() if 0x20 <= c <= 0x24f or 0x2010 <= c <= 0x2044 or c == 0x2212}
    parts = []
    for k, src in enumerate((times, malgun)):
        font = TTFont(str(src))
        o = Options()
        o.hinting, o.layout_features, o.notdef_outline = False, [], True
        o.drop_tables += ["GSUB", "GPOS", "GDEF", "kern", "DSIG", "vhea", "vmtx", "BASE", "JSTF", "LTSH", "VDMX", "hdmx",
                          "gasp", "meta", "PCLT", "MERG"]
        sub = Subsetter(o)
        sub.populate(unicodes=latin if k == 0 else {c for c in font.getBestCmap() if c not in latin and not 0x3400 <= c <= 0x9fff})
        sub.subset(font)
        parts.append(path.with_name("%s.part%d" % (path.name, k)))
        font.save(str(parts[-1]))
    merged = Merger().merge([str(x) for x in parts])
    for r in merged["name"].names:
        new = {1: FAMILY, 2: style, 4: "%s %s" % (FAMILY, style), 6: "TimesMalgun-" + style, 16: FAMILY, 17: style}.get(r.nameID)
        if new:
            r.string = new
    merged["OS/2"].usWeightClass = weight
    merged.save(str(path))
    for x in parts:
        x.unlink()


def use_korean_font():
    """Korean in Malgun Gothic, Latin letters and digits in Times New Roman (built once into fonts/).

    Without those files: first other font of fonts/, else an installed one. Without any, Korean text is drawn as boxes.
    """
    name = None
    for times, malgun, style, weight in (("times.ttf", "malgun.ttf", "Regular", 400), ("timesbd.ttf", "malgunbd.ttf", "Bold", 700)):
        src, path = (FONT_DIR / times, FONT_DIR / malgun), FONT_DIR / ("_TimesMalgun-%s.ttf" % style)
        if not path.exists() and all(x.exists() for x in src):
            build_font(src[0], src[1], style, weight, path)
        if path.exists():
            font_manager.fontManager.addfont(str(path))
            name = FAMILY
    if name is None:
        for f in sorted(x for x in FONT_DIR.glob("*.ttf") if not x.name.startswith("times")):
            font_manager.fontManager.addfont(str(f))
            name = font_manager.FontProperties(fname=str(f)).get_name()
            break
    if name is None:
        have = {f.name for f in font_manager.fontManager.ttflist}
        name = next((n for n in ("Malgun Gothic", "NanumGothic", "Noto Sans CJK KR", "Noto Sans KR") if n in have), None)
    if name is None:
        print("warning: no Korean font. Copy times*.ttf and malgun*.ttf of C:/Windows/Fonts to %s" % FONT_DIR)
        return None
    matplotlib.rcParams["font.family"] = [name, "DejaVu Sans"]
    matplotlib.rcParams["axes.unicode_minus"] = False
    return name


def use_paper_style():
    """Style of wns3-draw-figures (8x6 in, thick lines, dashed grid, bold 20 pt Times New Roman). English labels only."""
    files = sorted(FONT_DIR.glob("times*.ttf"))
    for f in files:
        font_manager.fontManager.addfont(str(f))
    if not files:
        print("warning: no Times New Roman. Copy C:/Windows/Fonts/times*.ttf to %s" % FONT_DIR)
    matplotlib.rcParams.update({
        "font.family": "serif", "font.serif": ["Times New Roman", "DejaVu Serif"], "font.size": 20, "font.weight": "bold",
        "axes.labelsize": 20, "axes.labelweight": "bold", "xtick.labelsize": 20, "ytick.labelsize": 20,
        "legend.fontsize": 20, "legend.frameon": False, "lines.linewidth": 4, "figure.figsize": (8, 6),
        "axes.grid": True, "grid.linestyle": "--", "axes.axisbelow": True})
