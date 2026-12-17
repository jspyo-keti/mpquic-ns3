"""Verify scenarios.json (w1) against the authors' experiment scripts and C++ programs."""
import importlib.util
import re
import subprocess

from pathlib import Path
spec = importlib.util.spec_from_file_location("rs", Path(__file__).resolve().parent / "run_sweep.py")
rs = importlib.util.module_from_spec(spec)
spec.loader.exec_module(rs)
scen, groups = rs.load_scenarios()

REPO = str(rs.REPO)


def upstream(path):
    """file content at the pinned upstream commit (tag upstream-base), independent of local edits"""
    return subprocess.run(["git", "-C", REPO, "show", f"upstream-base:{path}"],
                          capture_output=True, text=True, check=True).stdout
MAP = {"dominating": "exp-wns3-two-path-scheduler.sh",
       "competing": "exp-wns3-two-path-scheduler-unstable.sh",
       "degrade": "exp-wns3-two-path-scheduler-flip.sh"}
KEY = {"RATE0a": "Rate0a", "RATE0b": "Rate0b", "RATE1a": "Rate1a", "RATE1b": "Rate1b",
       "DELAY0a": "Delay0a", "DELAY0b": "Delay0b", "DELAY1a": "Delay1a", "DELAY1b": "Delay1b",
       "LOSS": "LossRate", "BLambda": "BLambda", "BVar": "BVar", "Size": "Size"}

print("groups.w1 =", groups["w1"])
for name, f in MAP.items():
    t = upstream(f)
    vals = {k: float(v) for k, v in re.findall(r'^(\w+)="?([0-9.]+)"?', t, re.M) if k in KEY}
    prog = re.search(r"scratch/(\S+)\.cc", t).group(1)
    s = scen[name]
    myprog = s.get("program", "wns3-mpquic-two-path")
    bad = [(k, v, s["params"][KEY[k]]) for k, v in vals.items() if float(s["params"][KEY[k]]) != v]
    sched_loop = re.search(r"for i in \{(\S+)\}", t).group(1)
    print(f"{name:11s} <- {f}")
    print(f"   program: script={prog}  json={myprog}  same={prog == myprog}")
    print(f"   {len(vals)}/12 params compared, mismatches={bad}")
    print(f"   script CcType arg: {'CcType' in t} -> program default; json CcType={s['params']['CcType']}")
    print(f"   script scheduler loop: {sched_loop}")

# program defaults that the scripts rely on (CcType, start/end time)
for p in ("wns3-mpquic-two-path", "wns3-mpquic-two-path-flip"):
    c = upstream("scratch/" + p + ".cc")
    cc = re.search(r"int ccType = (\S+);", c).group(1)
    st = re.search(r"int start_time = (\d+);", c).group(1)
    en = re.search(r"int simulationEndTime = (\d+);", c).group(1)
    print(f"{p}: default ccType={cc}, start_time={st}s, simulationEndTime={en}s")
