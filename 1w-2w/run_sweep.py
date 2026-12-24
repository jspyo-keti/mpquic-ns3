#!/usr/bin/env python3
"""run_sweep.py - run MPQUIC scheduler x scenario x seed sweeps and collect one CSV row per run.

Runs inside the mpquic-ns3 image (fork layout: <repo>/1w-2w, see README.md). Each run executes the
compiled scratch program directly (no ./waf), in its own temp directory, because the
programs write fixed-name files (./scheduler<N>-rx.txt) into the current directory.

Examples
  python3 run_sweep.py --group w1 --seeds 1-10                      # week 1
  python3 run_sweep.py --group w1 --seeds 1-3 --tag setup-check     # quick check (setup.sh)
  python3 run_sweep.py --scenarios dominating degrade --schedulers MinRTT ECF --seeds 1,2,5
  python3 run_sweep.py --list                                       # show scenarios/schedulers
  python3 run_sweep.py --group w1 --seeds 1-10 --dry-run            # print commands only

Metrics (same definition as the authors' figure scripts, e.g. wns3-draw-figures/figure9a.py):
  ct_abs_s      time of the last stream frame received (stdout of the program), absolute sim time
  completion_s  ct_abs_s - app start time (1 s)
  complete      last received stream offset > Size * 5000000/5242800 (the paper's 5,000,000-byte rule)
Per-path numbers (flow 1 = P0, flow 3 = P1) come from the FlowMonitor summary on stderr.
"""
import argparse
import concurrent.futures as cf
import csv
import datetime as dt
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

WS = Path(os.environ.get("LAB_WS", Path(__file__).resolve().parent))
def _find_repo():
    """mpquic repo: $MPQUIC_REPO, else $MPQUIC_HOME, else the repo this folder lives in (fork layout:
    <repo>/1w-2w), else ../mpquic (week folders next to the repo), else ./mpquic"""
    for c in (os.environ.get("MPQUIC_REPO"), os.environ.get("MPQUIC_HOME"), WS.parent, WS.parent / "mpquic",
              WS / "mpquic"):
        if c and (Path(c) / "build").is_dir():
            return Path(c)
    return WS.parent if (WS.parent / "waf").exists() else WS.parent / "mpquic"


REPO = _find_repo()
SCENARIO_FILE = WS / "scenarios.json"

# Scheduler IDs as used by ns3::MpQuicScheduler::SchedulerType. IDs 5 and 6 (EAT, MinRTT-multi)
# are part of the lab plan; new schedulers start at 7. Upstream mpquic-1.2 implements only 0-4
# and silently falls back to Round-Robin for any other ID, so unsupported IDs are never run.
SCHEDULERS = {
    "RR": 0,
    "MinRTT": 1,
    "BLEST": 2,
    "ECF": 3,
    "Peekaboo": 4,
    "EAT": 5,
    "MinRTT-multi": 6,
}
SCHED_ORDER = list(SCHEDULERS)

PROGRAM_ARGS = ["Rate0a", "Rate0b", "Delay0a", "Delay0b", "Rate1a", "Rate1b", "Delay1a", "Delay1b",
                "LossRate", "LossUnit", "Size", "BLambda", "BVar", "CcType", "CwndTrace", "SimEnd"]

COLUMNS = ["scenario", "scheduler", "scheduler_id", "seed", "status", "complete",
           "ct_abs_s", "completion_s", "goodput_mbps",
           "p0_rx_bytes", "p1_rx_bytes", "p0_share", "p0_rx_pkts", "p1_rx_pkts",
           "p0_mean_delay_ms", "p1_mean_delay_ms", "p0_last_rx_s", "p1_last_rx_s",
           "last_offset", "max_ooo_buf_bytes", "n_frames",
           "size", "loss_rate", "loss_unit", "cc_type", "program", "wall_s", "returncode", "note", "cmd"]

PAPER_COMPLETE_RATIO = 5000000 / 5242800


# ---------------------------------------------------------------- helpers
def parse_seeds(text):
    seeds = []
    for part in str(text).split(","):
        part = part.strip()
        if not part:
            continue
        if "-" in part:
            a, b = part.split("-", 1)
            seeds.extend(range(int(a), int(b) + 1))
        else:
            seeds.append(int(part))
    return sorted(dict.fromkeys(seeds))


def load_scenarios():
    data = json.loads(SCENARIO_FILE.read_text(encoding="utf-8"))
    defaults = data.get("defaults", {})
    raw = data["scenarios"]

    def resolve(name, seen=()):
        if name in seen:
            raise SystemExit(f"scenario inheritance loop at {name}")
        s = raw[name]
        if "base" in s:
            out = resolve(s["base"], seen + (name,))
        else:
            out = {k: v for k, v in defaults.items()}
            out["params"] = {}
        out = json.loads(json.dumps(out))
        for k, v in s.items():
            if k == "params":
                out["params"].update(v)
            elif k != "base":
                out[k] = v
        return out

    settings = data.get("settings", {})

    def from_settings(name, paths):
        """["0", "1"] -> Rate0a/Rate0b/Delay0a/Delay0b/Rate1a/... (+ LossRate when the settings agree)"""
        p = {}
        for i, sid in enumerate(paths):
            if str(sid) not in settings:
                raise SystemExit(f"scenario {name}: unknown path setting {sid!r} (known: {list(settings)})")
            st = settings[str(sid)]
            p[f"Rate{i}a"], p[f"Rate{i}b"] = st["rate"]
            p[f"Delay{i}a"], p[f"Delay{i}b"] = st["delay"]
        losses = {settings[str(s)].get("loss") for s in paths}
        if len(losses) == 1 and None not in losses:
            p["LossRate"] = losses.pop()
        return p

    scen = {}
    for name in raw:
        r = resolve(name)
        params = r.pop("params")
        if "paths" in r:
            # path settings first, explicit params override them
            params = {**from_settings(name, r["paths"]), **params}
            if "LossRate" not in params:
                raise SystemExit(f"scenario {name}: settings {r['paths']} disagree on loss; set params.LossRate")
        # Size/CcType/BLambda/BVar may sit at top level (defaults) or in params
        for k in ("LossUnit", "Size", "BLambda", "BVar", "CcType"):
            if k in r and k not in params:
                params[k] = r[k]
        r["params"] = params
        scen[name] = r
    return scen, data.get("groups", {})


def supported_scheduler_ids(repo=REPO):
    """Scheduler ids defined in MpQuicScheduler::SchedulerType_t of the checked-out code: {id: name}."""
    h = repo / "src/quic/model/mp-quic-scheduler.h"
    m = re.search(r"typedef\s+enum\s*\{(.*?)\}\s*SchedulerType_t", h.read_text(), re.S)
    if not m:
        raise SystemExit(f"cannot find SchedulerType_t in {h}")
    # {id: name}; honours explicit values such as MIN_RTT_N = 20 (lab-4w)
    ids, nxt = {}, 0
    for x in re.sub(r"//.*", "", m.group(1)).split(","):
        if not x.strip():
            continue
        name, _, val = x.partition("=")
        nxt = int(val.strip(), 0) if val.strip() else nxt
        ids[nxt] = name.strip()
        nxt += 1
    return ids


def git_info(repo=REPO):
    def g(*a):
        try:
            return subprocess.run(["git", "-C", str(repo), *a], capture_output=True, text=True).stdout.strip()
        except Exception as e:  # noqa: BLE001 - report, don't hide
            return f"ERR {e}"
    return {"commit": g("rev-parse", "HEAD"), "branch": g("rev-parse", "--abbrev-ref", "HEAD"),
            "dirty_files": g("status", "--porcelain", "--untracked-files=no").splitlines()}


# ---------------------------------------------------------------- one run
FLOW_RE = re.compile(
    r"Flow (\d+) \(([\d.]+) -> ([\d.]+)\)\s*\n\s*Last rx Seconds: ([\d.eE+-]+)\s*\n\s*Rx Bytes: (\d+)"
    r"\s*\n\s*DelaySum\(s\): ([\d.eE+-]+)\s*\n\s*rxPackets: (\d+)")


def parse_run(stdout_path, stderr_text, size, start_s):
    res = {"ct_abs_s": "", "completion_s": "", "goodput_mbps": "", "last_offset": "",
           "max_ooo_buf_bytes": "", "n_frames": 0, "complete": False}
    last = None
    max_buf = 0
    n = 0
    with open(stdout_path, errors="replace") as f:
        for line in f:
            parts = line.rstrip("\n").split("\t")
            if len(parts) < 5:
                continue
            try:
                t, off, buf = float(parts[0]), int(parts[3]), int(parts[4])
            except ValueError:
                continue
            n += 1
            last = (t, off)
            max_buf = max(max_buf, buf)
    res["n_frames"] = n
    if last:
        t, off = last
        res["ct_abs_s"] = round(t, 6)
        res["last_offset"] = off
        res["max_ooo_buf_bytes"] = max_buf
        res["complete"] = off > size * PAPER_COMPLETE_RATIO
        if res["complete"]:
            ct = t - start_s
            res["completion_s"] = round(ct, 6)
            res["goodput_mbps"] = round(size * 8 / ct / 1e6, 4) if ct > 0 else ""
    flows = {int(m.group(1)): m for m in FLOW_RE.finditer(stderr_text)}
    for fid, p in ((1, "p0"), (3, "p1")):
        m = flows.get(fid)
        if m:
            rxb, dsum, pk = int(m.group(5)), float(m.group(6)), int(m.group(7))
            res[f"{p}_rx_bytes"] = rxb
            res[f"{p}_rx_pkts"] = pk
            res[f"{p}_last_rx_s"] = float(m.group(4))
            res[f"{p}_mean_delay_ms"] = round(dsum / pk * 1000, 3) if pk else ""
    b0, b1 = res.get("p0_rx_bytes"), res.get("p1_rx_bytes")
    if isinstance(b0, int) and isinstance(b1, int) and b0 + b1 > 0:
        res["p0_share"] = round(b0 / (b0 + b1), 5)
    return res


def run_one(job, keep_raw, raw_root, timeout):
    scen_name, scen, sched, sid, seed = job["scenario"], job["scen"], job["scheduler"], job["sid"], job["seed"]
    p = scen["params"]
    prog = scen.get("program", "wns3-mpquic-two-path")
    exe = REPO / "build" / "scratch" / prog
    args = [str(exe), f"--Seed={seed}", f"--SchedulerType={sid}"] + [f"--{k}={p[k]}" for k in PROGRAM_ARGS if k in p]
    row = {"scenario": scen_name, "scheduler": sched, "scheduler_id": sid, "seed": seed,
           "size": p.get("Size"), "loss_rate": p.get("LossRate"),
           "loss_unit": p.get("LossUnit", "byte"), "cc_type": p.get("CcType"),
           "program": prog, "cmd": " ".join(args[1:])}
    env = dict(os.environ)
    env["LD_LIBRARY_PATH"] = str(REPO / "build" / "lib") + ":" + env.get("LD_LIBRARY_PATH", "")
    env.pop("NS_LOG", None)
    tmp = Path(tempfile.mkdtemp(prefix=f"run-{scen_name}-{sched}-{seed}-"))
    t0 = time.time()
    status, note = "ok", ""
    try:
        with open(tmp / "stdout.txt", "w") as so, open(tmp / "stderr.txt", "w") as se:
            proc = subprocess.run(args, cwd=tmp, stdout=so, stderr=se, env=env, timeout=timeout)
        row["returncode"] = proc.returncode
        if proc.returncode != 0:
            status, note = "failed", f"exit {proc.returncode}"
    except subprocess.TimeoutExpired:
        status, note = "timeout", f">{timeout}s"
        row["returncode"] = ""
    row["wall_s"] = round(time.time() - t0, 2)
    stderr_text = (tmp / "stderr.txt").read_text(errors="replace")
    row.update(parse_run(tmp / "stdout.txt", stderr_text, int(p["Size"]), float(scen.get("start_time_s", 1.0))))
    if status == "ok" and not row["complete"]:
        status = "incomplete"
        note = (note + "; " if note else "") + f"last offset {row['last_offset']} of {p['Size']}"
    if status in ("failed", "timeout") and stderr_text.strip():
        tail = stderr_text.strip().splitlines()[-1][:200]
        note = (note + "; " if note else "") + tail
    row["status"], row["note"] = status, note
    keep = keep_raw or status != "ok"
    dst = raw_root / f"{scen_name}__{sched}__s{seed}"
    if keep:
        if dst.exists():
            shutil.rmtree(dst)
        shutil.copytree(tmp, dst)
    else:
        # always keep the small per-flow trace (scheduler<N>-rx.txt, 50 ms samples) for paper-style plots
        rx = sorted(tmp.glob("scheduler*-rx.txt"))
        if rx:
            dst.mkdir(parents=True, exist_ok=True)
            for f in rx:
                shutil.copy2(f, dst / f.name)
    shutil.rmtree(tmp, ignore_errors=True)
    return row


# ---------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--group", action="append", default=[], help="scenario group from scenarios.json (repeatable), e.g. w1")
    ap.add_argument("--scenarios", nargs="*", default=[], help="scenario names")
    ap.add_argument("--schedulers", nargs="*", default=["all"], help=f"names from {SCHED_ORDER} or 'all'")
    ap.add_argument("--seeds", default="1-10", help="e.g. 1-10 or 1,2,5 (default 1-10)")
    ap.add_argument("--tag", default=None, help="result folder name (default: groups/scenarios joined)")
    ap.add_argument("--out", default=None, help="output dir (default results/<tag>/<YYYY-MM-DD_HHMMSS>); pass an existing dir to resume it")
    ap.add_argument("--jobs", type=int, default=os.cpu_count(), help="parallel runs (default: all CPUs)")
    ap.add_argument("--timeout", type=int, default=900, help="per-run timeout in seconds")
    ap.add_argument("--keep-raw", action="store_true", help="keep stdout/stderr/rx.txt of every run (failed runs are always kept)")
    ap.add_argument("--set", action="append", default=[], metavar="KEY=VALUE",
                    help="override a program parameter for all scenarios, e.g. --set Size=524280")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--list", action="store_true")
    a = ap.parse_args()

    scen_all, groups = load_scenarios()
    enum_names = supported_scheduler_ids()
    n_supported = set(enum_names)

    if a.list:
        print(f"repo: {REPO}  git: {git_info()['commit'][:10]}")
        print(f"SchedulerType_t in code: {enum_names}")
        for s in SCHED_ORDER:
            sid = SCHEDULERS[s]
            print(f"  {sid}  {s:13s} {'OK' if sid in n_supported else 'NOT IMPLEMENTED (would fall back to RR)'}")
        print("groups:", json.dumps(groups, indent=1))
        print("path settings (Table 1 = 0-3):")
        for sid, st in json.loads(SCENARIO_FILE.read_text(encoding="utf-8")).get("settings", {}).items():
            print(f"  {sid}: {st['rate'][0]}-{st['rate'][1]} Mbps, {st['delay'][0]}-{st['delay'][1]} ms,"
                  f" loss {st.get('loss', '-')}  ({st.get('desc', '')})")
        for k, v in scen_all.items():
            paths = "P0=S{} P1=S{}".format(*v["paths"]) if len(v.get("paths", [])) == 2 else ""
            print(f"  {k:26s} {paths:12s} {v.get('program', ''):27s} {v.get('desc', '')}")
        return 0

    names = list(a.scenarios)
    for g in a.group:
        if g not in groups:
            raise SystemExit(f"unknown group {g}; have {list(groups)}")
        names += groups[g]
    names = list(dict.fromkeys(names)) or groups["w1"]
    for n in names:
        if n not in scen_all:
            raise SystemExit(f"unknown scenario {n}")
    overrides = {}
    for kv in a.set:
        k, v = kv.split("=", 1)
        if k not in PROGRAM_ARGS:
            raise SystemExit(f"--set {k}: not one of {PROGRAM_ARGS}")
        if k == "LossUnit":
            overrides[k] = v
            continue
        overrides[k] = float(v) if "." in v or "e" in v.lower() else int(v)
    scheds = SCHED_ORDER if a.schedulers == ["all"] else a.schedulers
    for s in scheds:
        if s not in SCHEDULERS:
            raise SystemExit(f"unknown scheduler {s}; have {SCHED_ORDER}")
    seeds = parse_seeds(a.seeds)

    tag = a.tag or "+".join(a.group or names)
    out = Path(a.out) if a.out else WS / "results" / tag / dt.datetime.now().strftime('%Y-%m-%d_%H%M%S')
    raw_root = out / "raw"
    csv_path = out / "runs.csv"

    for n in names:
        exe = REPO / "build" / "scratch" / scen_all[n].get("program", "wns3-mpquic-two-path")
        if not exe.exists() and not a.dry_run:
            raise SystemExit(f"missing {exe} - run setup.sh (build) first")

    done = set()
    if csv_path.exists():
        with open(csv_path) as f:
            for r in csv.DictReader(f):
                if r["status"] in ("ok", "incomplete", "unsupported"):
                    done.add((r["scenario"], r["scheduler"], int(r["seed"])))

    jobs, unsupported_rows = [], []
    for n in names:
        sc = json.loads(json.dumps(scen_all[n]))
        sc["params"].update(overrides)
        for s in scheds:
            sid = SCHEDULERS[s]
            for seed in seeds:
                if (n, s, seed) in done:
                    continue
                if sid not in n_supported:
                    unsupported_rows.append({"scenario": n, "scheduler": s, "scheduler_id": sid, "seed": seed,
                                             "status": "unsupported", "complete": False, "program": sc.get("program"),
                                             "note": f"SchedulerType {sid} not in SchedulerType_t {enum_names}; "
                                                     "upstream would silently run Round-Robin"})
                    continue
                jobs.append({"scenario": n, "scen": sc, "scheduler": s, "sid": sid, "seed": seed})

    print(f"[sweep] scenarios={names} schedulers={scheds} seeds={seeds[0]}..{seeds[-1]} ({len(seeds)})")
    print(f"[sweep] {len(jobs)} runs to do, {len(done)} already in {csv_path}, "
          f"{len(unsupported_rows)} skipped as unsupported, jobs={a.jobs}")
    if a.dry_run:
        for j in jobs[:20]:
            p = j["scen"]["params"]
            print("  ", j["scen"].get("program"), f"--Seed={j['seed']} --SchedulerType={j['sid']}",
                  " ".join(f"--{k}={p[k]}" for k in PROGRAM_ARGS if k in p))
        if len(jobs) > 20:
            print(f"   ... {len(jobs) - 20} more")
        return 0

    out.mkdir(parents=True, exist_ok=True)
    meta_path = out / "meta.json"
    meta = json.loads(meta_path.read_text()) if meta_path.exists() else {"invocations": []}
    meta["invocations"].append({
        "time": dt.datetime.now().isoformat(timespec="seconds"),
        "command": " ".join([sys.executable] + sys.argv),
        "cwd": os.getcwd(),
        "repo": str(REPO), "git": git_info(),
        "scheduler_enum": enum_names,
        "scenarios": {n: scen_all[n] for n in names}, "overrides": overrides,
        "seeds": seeds, "schedulers": scheds,
    })
    meta_path.write_text(json.dumps(meta, indent=1))

    new_file = not csv_path.exists()
    f = open(csv_path, "a", newline="")
    w = csv.DictWriter(f, fieldnames=COLUMNS, extrasaction="ignore")
    if new_file:
        w.writeheader()
    for r in unsupported_rows:
        w.writerow(r)
    f.flush()

    t0 = time.time()
    counts = {}
    with cf.ProcessPoolExecutor(max_workers=max(1, a.jobs)) as ex:
        futs = [ex.submit(run_one, j, a.keep_raw, raw_root, a.timeout) for j in jobs]
        for i, fu in enumerate(cf.as_completed(futs), 1):
            r = fu.result()
            w.writerow(r)
            f.flush()
            counts[r["status"]] = counts.get(r["status"], 0) + 1
            ct = r.get("completion_s") or "-"
            print(f"[{i}/{len(jobs)}] {r['scenario']:12s} {r['scheduler']:12s} seed={r['seed']:<4} "
                  f"{r['status']:10s} ct={ct} p0_share={r.get('p0_share', '-')} wall={r['wall_s']}s", flush=True)
    f.close()
    print(f"[sweep] done in {time.time() - t0:.0f}s: {counts}  -> {csv_path}")
    return 0 if counts.get("failed", 0) + counts.get("timeout", 0) == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
