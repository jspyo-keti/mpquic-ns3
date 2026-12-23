"""Colors, Korean names and Korean font of the time charts (plot_3panel.py, plot_timeline.py)."""
from pathlib import Path

import matplotlib
from matplotlib import font_manager

C = {"path": {0: "tab:blue", 1: "tab:red"}, "ok": "#5aa469", "stall": "#c0392b", "degraded": "#f5c26b"}

_PROFILE = {"wifi5g": "Wi-Fi/5G", "drone": "드론"}
_EVENT = {"none": "정상", "ho_fade": "H1 점진 열화", "ho_blackout": "H2 급단절", "ho_mbb_emul": "H3 MBB 흉내",
          "ho_long": "H4 긴 전송"}
SCENARIO_KO = {"%s_%s%s" % (p, r, e): "%s %s%s" % (pk, ek, " (고정 비율)" if r else "")
               for p, pk in _PROFILE.items() for e, ek in _EVENT.items() for r in ("", "r_")}
END_KO = {"completed": "완료", "early_close": "조기 종료", "stalled timer_off": "멈춤(타이머 꺼짐)",
          "stalled timer_on": "멈춤(타이머 켜짐)", "time_limit": "시간 부족", "crashed": "강제 종료", "killed": "시간 제한 초과"}

FONT_DIR = Path(__file__).resolve().parent / "fonts"      # not in git: put any Korean .ttf here


def use_korean_font():
    """First font of fonts/, else an installed one. Without any, Korean text is drawn as boxes: say so."""
    for f in sorted(FONT_DIR.glob("*.ttf")):
        font_manager.fontManager.addfont(str(f))
        name = font_manager.FontProperties(fname=str(f)).get_name()
        break
    else:
        have = {f.name for f in font_manager.fontManager.ttflist}
        name = next((n for n in ("Malgun Gothic", "NanumGothic", "Noto Sans CJK KR", "Noto Sans KR") if n in have), None)
    if name is None:
        print("warning: no Korean font. Copy one (e.g. C:/Windows/Fonts/malgun.ttf) to %s" % FONT_DIR)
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
