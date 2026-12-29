#!/usr/bin/env python3
"""run_sweep.py - run handover scenario x scheduler x seed sweeps of mpquic-sched-lab, one CSV row per run.

Week 3-4 copy of 1w-2w/run_sweep.py (1w-2w/ is unchanged). Runs inside the mpquic-ns3 container
(fork layout: <repo>/3w-4w). Each run executes build/scratch/mpquic-sched-lab/mpquic-sched-lab directly (no ./waf) in its
own temp directory, because the program writes fixed-name files (summary.csv, events.csv, timeseries.csv,
scheduler<N>-rx.txt, scheduler<N>-paths.txt) into the current directory.

Examples
  python3 run_sweep.py --group w3-check --seeds 1-5                  # week 3 check (8 x 7 x 5 = 280 runs)
  python3 run_sweep.py --group w3-sens --seeds 1-5                   # ho_blackout hoDur sensitivity
  python3 run_sweep.py --scenarios ho_fade --schedulers MinRTT --seeds 1 --set profile=wifi5g
  python3 run_sweep.py --group w3-check --seeds 1 --viz              # + NetSimulyzer/NetAnim files per run
  python3 run_sweep.py --list                                        # show scenarios/schedulers
  python3 run_sweep.py --group w3-check --seeds 1 --dry-run          # print every command only

Metrics come from the summary.csv the program writes (design doc 6.2): completed, fct_s (app time),
rx_bytes, last_rx_s, avg_thr_mbps, p<k>_rx_bytes, sim_wall_s, plus the run conditions. Row status:
exit code != 0 -> failed, timeout -> timeout, completed=0 -> incomplete (ok when data_size=0, continuous mode),
otherwise ok. Every run leaves a row.
At the end kpi.py writes the logs of the task brief for the whole folder, whatever the scenarios and schedulers:
baseline-handover.csv (Layer B, all seeds) and layer_a/ts_<profile>_<scenario>_<sched>_seed<k>.csv (Layer A, seeds 1-3).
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
    <repo>/3w-4w), else ../mpquic (week folders next to the repo), else ./mpquic"""
    for c in (os.environ.get("MPQUIC_REPO"), os.environ.get("MPQUIC_HOME"), WS.parent, WS.parent / "mpquic",
              WS / "mpquic"):
        if c and (Path(c) / "build").is_dir():
            return Path(c)
    return WS.parent if (WS.parent / "waf").exists() else WS.parent / "mpquic"


REPO = _find_repo()
SCENARIO_FILE = WS / "scenarios.json"
DEFAULT_PROGRAM = "mpquic-sched-lab"

# Scheduler IDs as used by ns3::MpQuicScheduler::SchedulerType (same 7 as week 1-2). IDs not in
# SchedulerType_t of the checked-out code are never run (upstream silently falls back to Round-Robin).
SCHEDULERS = {
    "RR": 0,
    "MinRTT": 1,
    "BLEST": 2,
    "ECF": 3,
    "Peekaboo": 4,
    "EAT": 5,
    "MinRTT-multi": 6,
    "FixedRatio": 7,      # week 3 test scheduler (--ratio), run only when named
}
SCHED_ORDER = [s for s in SCHEDULERS if s != "FixedRatio"]   # "all" = the 7 of week 1-2

# mpquic-sched-lab arguments run_sweep passes (plus --SchedulerType and --Seed). BLambda/BVar (BLEST/ECF
# parameters) are passed on every run with the week 1-2 values 200 / 0 from scenarios.json defaults.
PROGRAM_ARGS = ["profile", "scenario", "hoStart", "hoDur", "dataSize", "maxSimTime", "commStart", "CcType",
                "BLambda", "BVar", "ratio", "ratioAt"]
ATTR = "ns3::"      # --set ns3::<class>::<attribute>=<value>: default of an ns-3 attribute, passed on as it is

COMMON_COLUMNS = ["scenario", "scheduler", "scheduler_id", "seed", "status", "wall_s", "returncode", "note", "cmd"]
# summary.csv columns (design doc 6.2). Its "scenario" (the program scenario, e.g. ho_fade) is stored as
# "ho_scenario" because "scenario" above is the scenarios.json entry name (e.g. wifi5g_ho_fade, resume key).
# Its scheduler_id/seed must equal the common columns (a mismatch goes into note).
SUMMARY_COLUMNS = ["profile", "scenario", "scheduler_id", "seed", "ho_start_s", "ho_dur_s", "data_size",
                   "max_sim_time_s", "comm_start_s", "fct_s", "avg_thr_mbps", "completed",
                   "p95_pkt_delay_ms", "p99_pkt_delay_ms", "rx_bytes", "last_rx_s", "p0_rx_bytes", "p1_rx_bytes",
                   "sim_wall_s"]
SUMMARY_RENAME = {"scenario": "ho_scenario"}
COLUMNS = COMMON_COLUMNS + [SUMMARY_RENAME.get(c, c) for c in SUMMARY_COLUMNS
                            if c not in ("scheduler_id", "seed")]

# files kept for every run; everything else (stdout/stderr, ...) only with --keep-raw or when the run failed
KEEP_ALWAYS = ["summary.csv", "events.csv", "timeseries.csv", "scheduler*-rx.txt", "scheduler*-paths.txt"]
# --viz: visualization files, also kept. They do not change the simulation result.
VIZ_FILES = ["netsim.json", "netsim_pkts.json", "netsim-tx.csv", "anim.xml"]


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


def parse_value(v):
    """--set value: int, else float, else the string itself (profile=drone, scenario=ho_long)."""
    for conv in (int, float):
        try:
            return conv(v)
        except ValueError:
            pass
    return v


def load_scenarios(path=None):
    """scenarios.json -> ({name: {..., "params": {program arg: value}}}, groups)"""
    data = json.loads(Path(path or SCENARIO_FILE).read_text(encoding="utf-8"))
    defaults = data.get("defaults", {})
    raw = data["scenarios"]

    def resolve(name, seen=()):
        if name in seen:
            raise SystemExit(f"scenario inheritance loop at {name}")
        if name not in raw:
            raise SystemExit(f"scenario {seen[-1] if seen else name}: unknown base {name}")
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

    scen = {}
    for name in raw:
        r = resolve(name)
        params = r.pop("params")
        # program args may sit at top level (defaults) or in params; params win
        for k in PROGRAM_ARGS:
            if k in r:
                params.setdefault(k, r.pop(k))
        unknown = sorted(set(params) - set(PROGRAM_ARGS))
        if unknown:
            raise SystemExit(f"scenario {name}: params {unknown} are not program args {PROGRAM_ARGS}")
        r["params"] = params
        scen[name] = r
    groups = data.get("groups", {})
    for g, names in groups.items():
        for n in names:
            if n not in scen:
                raise SystemExit(f"group {g}: unknown scenario {n}")
    return scen, groups


def build_args(scen, sid, seed):
    """Program arguments (without the executable): PROGRAM_ARGS in order, --SchedulerType, --Seed, attributes."""
    p = scen["params"]
    return [f"--{k}={p[k]}" for k in PROGRAM_ARGS if k in p] + [f"--SchedulerType={sid}", f"--Seed={seed}"] \
        + [f"--{k}={v}" for k, v in p.items() if k.startswith(ATTR)]


def viz_args(params):
    """--viz arguments: NetSimulyzer JSON of the whole run and NetAnim XML from 0.5 s before the first
    event to 1.5 s after hoStart + hoDur (blackout recovery and the end of P0 in ho_mbb and ho_mbb_emul are inside)."""
    start, dur = float(params.get("hoStart", 2.0)), float(params.get("hoDur", 2.0))
    return ["--netsim=netsim.json", "--anim=anim.xml", f"--animStart={max(0.0, start - 0.5):g}",
            f"--animStop={start + dur + 1.5:g}"]


def make_jobs(names, scen_all, scheds, seeds, overrides=None, done=(), supported=None, enum_names=None):
    """Expand scenario entries x schedulers x seeds -> (jobs, rows for unsupported scheduler ids).
    (name, scheduler, seed) in done are skipped (resume); supported=None means every id is supported."""
    jobs, unsupported_rows = [], []
    for n in names:
        sc = json.loads(json.dumps(scen_all[n]))
        sc["params"].update(overrides or {})
        for s in scheds:
            sid = SCHEDULERS[s]
            for seed in seeds:
                if (n, s, seed) in done:
                    continue
                if supported is not None and sid not in supported:
                    unsupported_rows.append({"scenario": n, "scheduler": s, "scheduler_id": sid, "seed": seed,
                                             "status": "unsupported",
                                             "note": f"SchedulerType {sid} not in SchedulerType_t {enum_names}; "
                                                     "upstream would silently run Round-Robin"})
                    continue
                jobs.append({"scenario": n, "scen": sc, "scheduler": s, "sid": sid, "seed": seed})
    return jobs, unsupported_rows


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
            "dirty_files": g("status", "--porcelain").splitlines()}  # untracked too (e.g. new scratch/*.cc)


# ---------------------------------------------------------------- one run
def parse_summary(path):
    """summary.csv (header + 1 row) -> dict of strings. Missing or empty file -> completed "" + note."""
    path = Path(path)
    if path.exists():
        with open(path, newline="") as f:
            rows = list(csv.DictReader(f))
        if rows:
            return dict(rows[0])
    return {"completed": "", "note": "no summary.csv"}


def row_status(returncode, timed_out, summary):
    """timeout -> timeout, exit code != 0 -> failed, completed=0 -> incomplete, completed=1 -> ok.
    data_size=0 (continuous mode, no completion check) with a normal end is ok.
    Exit code 0 without a summary.csv (completed "") is a failed run, not ok."""
    if timed_out:
        return "timeout"
    if returncode != 0:
        return "failed"
    c = str(summary.get("completed", "")).strip()
    if c == "0":
        return "ok" if str(summary.get("data_size", "")).strip() == "0" else "incomplete"
    if c == "1":
        return "ok"
    return "failed"


def program_path(prog):
    """build/scratch/<prog>/<prog> for a multi-file scratch program (waf builds scratch/<dir>/ that way),
    else build/scratch/<prog> for a single-file one."""
    sub = REPO / "build" / "scratch" / prog / prog
    return sub if sub.exists() else REPO / "build" / "scratch" / prog


def run_one(job, keep_raw, raw_root, timeout, viz=False):
    scen_name, scen, sched, sid, seed = job["scenario"], job["scen"], job["scheduler"], job["sid"], job["seed"]
    prog = scen.get("program", DEFAULT_PROGRAM)
    exe = program_path(prog)
    args = [str(exe)] + build_args(scen, sid, seed) + (viz_args(scen["params"]) if viz else [])
    row = {"scenario": scen_name, "scheduler": sched, "scheduler_id": sid, "seed": seed,
           "cmd": " ".join([prog] + args[1:])}
    env = dict(os.environ)
    env["LD_LIBRARY_PATH"] = str(REPO / "build" / "lib") + ":" + env.get("LD_LIBRARY_PATH", "")
    env.pop("NS_LOG", None)
    tmp = Path(tempfile.mkdtemp(prefix=f"run-{scen_name}-{sched}-{seed}-"))
    t0 = time.time()
    timed_out, rc, notes = False, None, []
    try:
        with open(tmp / "stdout.txt", "w") as so, open(tmp / "stderr.txt", "w") as se:
            proc = subprocess.run(args, cwd=tmp, stdout=so, stderr=se, env=env, timeout=timeout)
        rc = proc.returncode
        if rc != 0:
            notes.append(f"exit {rc}")
    except subprocess.TimeoutExpired:
        timed_out = True
        notes.append(f">{timeout}s")
    row["returncode"] = "" if rc is None else rc
    row["wall_s"] = round(time.time() - t0, 2)

    summary = parse_summary(tmp / "summary.csv")
    if "note" in summary:
        notes.append(summary.pop("note"))
    for k in ("scheduler_id", "seed"):
        v = summary.pop(k, None)
        if v not in (None, "") and str(v) != str(row[k]):
            notes.append(f"summary {k}={v} != {row[k]}")
    for k, v in summary.items():
        k = SUMMARY_RENAME.get(k, k)
        if k in COLUMNS:
            row[k] = v
        else:  # e.g. p2_rx_bytes with more than 2 paths: keep it in note rather than dropping it
            notes.append(f"{k}={v}")
    status = row_status(rc, timed_out, summary)
    if status == "incomplete":
        notes.append(f"rx {summary.get('rx_bytes', '?')} of {summary.get('data_size', '?')} B, "
                     f"last rx {summary.get('last_rx_s', '?')} s")
    if viz and (tmp / "netsim.json").exists() and status in ("ok", "incomplete"):
        r = subprocess.run([sys.executable, str(Path(__file__).resolve().parent / "netsim_packets.py"),
                            "netsim.json", "--events", "events.csv", "--summary", "summary.csv",
                            "-o", "netsim_pkts.json"], cwd=tmp, capture_output=True, text=True)
        if r.returncode != 0:
            notes.append("netsim_packets.py failed: " + (r.stderr.strip().splitlines() or ["?"])[-1][:200])
    stderr_text = (tmp / "stderr.txt").read_text(errors="replace")
    if status in ("failed", "timeout") and stderr_text.strip():
        notes.append(stderr_text.strip().splitlines()[-1][:200])
    row["status"], row["note"] = status, "; ".join(notes)

    dst = raw_root / f"{scen_name}__{sched}__s{seed}"
    if dst.exists():
        shutil.rmtree(dst)
    if keep_raw or status in ("failed", "timeout"):
        shutil.copytree(tmp, dst)
    else:
        dst.mkdir(parents=True, exist_ok=True)
        for pat in KEEP_ALWAYS + (VIZ_FILES if viz else []):
            for f in sorted(tmp.glob(pat)):
                shutil.copy2(f, dst / f.name)
    shutil.rmtree(tmp, ignore_errors=True)
    return row


def default_tag(groups, names, overrides):
    """Result folder tag: groups (or scenario names) joined, plus the --set overrides, e.g.
    ho_fade+profile=drone. Characters unsafe in a folder name become '_'."""
    parts = list(groups or names) + [f"{k}={v}" for k, v in overrides.items()]
    return re.sub(r"[^A-Za-z0-9._+=-]", "_", "+".join(parts))


def check_resume_overrides(meta, overrides):
    """Resuming into an existing folder is only safe with the same --set overrides: rows already in
    runs.csv are keyed by (scenario, scheduler, seed) and would otherwise be skipped wrongly."""
    want = json.loads(json.dumps(overrides))
    for inv in meta.get("invocations", []):
        had = inv.get("overrides", {})
        if had != want:
            raise SystemExit(f"output folder was run with --set {had or '(none)'} at {inv.get('time')}, "
                             f"now {want or '(none)'}; use another --tag/--out")


# --set on these keys changes what a row is labeled by (scenario entry name, e.g. wifi5g_ho_fade)
LABEL_ARGS = ("profile", "scenario")


def entry_keys(raw, name):
    """Program args an entry sets itself or through its "base" chain (not from "defaults")."""
    keys = set()
    while name in raw:
        s = raw[name]
        keys |= set(s.get("params", {})) | (set(s) & set(PROGRAM_ARGS))
        name = s.get("base")
    return keys


def check_label_overrides(names, overrides, path=None):
    """--set profile=... / scenario=... on an entry that already sets that key would run e.g. drone under
    the row name wifi5g_ho_fade: stop instead."""
    raw = json.loads(Path(path or SCENARIO_FILE).read_text(encoding="utf-8"))["scenarios"]
    for k in LABEL_ARGS:
        if k not in overrides:
            continue
        bad = [n for n in names if k in entry_keys(raw, n)]
        if bad:
            raise SystemExit(f"--set {k}={overrides[k]}: scenario entries {bad} already set {k} in scenarios.json, "
                             f"so their rows would be mislabeled; --set {k} only works on entries that take {k} "
                             f"from \"defaults\" (e.g. ho_fade for profile), or pick the matching entries instead")


def failed_row(job, exc):
    """Row for a run whose worker raised (the run is not lost from runs.csv)."""
    return {"scenario": job["scenario"], "scheduler": job["scheduler"], "scheduler_id": job["sid"],
            "seed": job["seed"], "status": "failed", "wall_s": "", "returncode": "",
            "note": f"run_sweep worker error: {type(exc).__name__}: {exc}"[:300],
            "cmd": " ".join([job["scen"].get("program", DEFAULT_PROGRAM)]
                            + build_args(job["scen"], job["sid"], job["seed"]))}


def csv_fields(path):
    """Columns to write: those of an existing runs.csv (resume), else COLUMNS."""
    if Path(path).exists():
        with open(path, newline="") as f:
            head = next(csv.reader(f), None)
        if head:
            return head
    return COLUMNS


def result_row(fu, job):
    try:
        return fu.result()
    except Exception as e:  # noqa: BLE001 - recorded as a failed row, sweep goes on
        return failed_row(job, e)


# ---------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--group", action="append", default=[], help="scenario group from scenarios.json (repeatable), e.g. w3-check")
    ap.add_argument("--scenarios", nargs="*", default=[], help="scenario entry names from scenarios.json")
    ap.add_argument("--schedulers", nargs="*", default=["all"], help=f"names from {list(SCHEDULERS)} or 'all' (= {len(SCHED_ORDER)} without FixedRatio)")
    ap.add_argument("--seeds", default="1-5", help="e.g. 1-5 or 1,2,5 (default 1-5)")
    ap.add_argument("--tag", default=None, help="result folder suffix (default: groups/scenarios joined)")
    ap.add_argument("--out", default=None, help="output dir (default results/<YYYYMMDD>_<tag>); an existing dir is resumed")
    ap.add_argument("--jobs", type=int, default=os.cpu_count(), help="parallel runs (default: all CPUs)")
    ap.add_argument("--timeout", type=int, default=900, help="per-run timeout in seconds")
    ap.add_argument("--keep-raw", action="store_true",
                    help="keep every file of every run (summary.csv, events.csv, timeseries.csv, scheduler*-rx.txt, "
                         "scheduler*-paths.txt are always kept; failed/timeout runs are kept whole)")
    ap.add_argument("--viz", action="store_true",
                    help="also write and keep NetSimulyzer (netsim.json, netsim_pkts.json) and NetAnim (anim.xml) "
                         "files for every run; the default result folder gets the suffix +viz")
    ap.add_argument("--set", action="append", default=[], metavar="KEY=VALUE",
                    help=f"override a program argument for all scenarios, one of {PROGRAM_ARGS}, e.g. --set profile=drone "
                         f"(profile/scenario only on entries that do not set them, e.g. ho_fade), "
                         f"or an ns-3 attribute, e.g. ns3::MpQuicScheduler::FullPacketWindow=true")
    ap.add_argument("--dry-run", action="store_true", help="print every command, run nothing")
    ap.add_argument("--list", action="store_true")
    a = ap.parse_args()

    scen_all, groups = load_scenarios()
    enum_names = supported_scheduler_ids()
    n_supported = set(enum_names)

    if a.list:
        print(f"repo: {REPO}  git: {git_info()['commit'][:10]}")
        print(f"SchedulerType_t in code: {enum_names}")
        for s in SCHEDULERS:
            sid = SCHEDULERS[s]
            print(f"  {sid}  {s:13s} {'OK' if sid in n_supported else 'NOT IMPLEMENTED (would fall back to RR)'}")
        print("groups:", json.dumps(groups, indent=1))
        for k, v in scen_all.items():
            p = " ".join(f"{x}={v['params'][x]}" for x in PROGRAM_ARGS if x in v["params"])
            print(f"  {k:28s} {p}")
        return 0

    names = list(a.scenarios)
    for g in a.group:
        if g not in groups:
            raise SystemExit(f"unknown group {g}; have {list(groups)}")
        if not groups[g]:
            raise SystemExit(f"group {g} is a placeholder (empty) until the seminar fills it")
        names += groups[g]
    names = list(dict.fromkeys(names))
    if not names:
        raise SystemExit("give --group or --scenarios (see --list)")
    for n in names:
        if n not in scen_all:
            raise SystemExit(f"unknown scenario {n}")
    overrides = {}
    for kv in a.set:
        k, v = kv.split("=", 1)
        if k not in PROGRAM_ARGS and not k.startswith(ATTR):
            raise SystemExit(f"--set {k}: not one of {PROGRAM_ARGS} and not an attribute ({ATTR}...)")
        overrides[k] = parse_value(v)
    check_label_overrides(names, overrides)
    scheds = SCHED_ORDER if a.schedulers == ["all"] else a.schedulers
    for s in scheds:
        if s not in SCHEDULERS:
            raise SystemExit(f"unknown scheduler {s}; have {list(SCHEDULERS)}")
    seeds = parse_seeds(a.seeds)

    tag = a.tag or default_tag(a.group, names, overrides) + ("+viz" if a.viz else "")
    out = Path(a.out) if a.out else WS / "results" / f"{dt.datetime.now().strftime('%Y%m%d')}_{tag}"
    raw_root = out / "raw"
    csv_path = out / "runs.csv"
    meta_path = out / "meta.json"
    if meta_path.exists():
        old_meta = json.loads(meta_path.read_text())
        check_resume_overrides(old_meta, overrides)
        if a.viz and any(not inv.get("viz") for inv in old_meta.get("invocations", [])):
            raise SystemExit(f"{out} was run without --viz; its finished runs would be skipped without "
                             f"visualization files. Use another --tag/--out")

    for n in names:
        exe = program_path(scen_all[n].get("program", DEFAULT_PROGRAM))
        if not exe.exists() and not a.dry_run:
            raise SystemExit(f"missing {exe} - build it first (cd {REPO} && ./waf build)")

    done = set()
    if csv_path.exists():
        with open(csv_path) as f:
            for r in csv.DictReader(f):
                if r["status"] in ("ok", "incomplete", "unsupported"):
                    done.add((r["scenario"], r["scheduler"], int(r["seed"])))

    jobs, unsupported_rows = make_jobs(names, scen_all, scheds, seeds, overrides, done, n_supported, enum_names)

    print(f"[sweep] scenarios={names} schedulers={scheds} seeds={seeds[0]}..{seeds[-1]} ({len(seeds)})")
    print(f"[sweep] {len(jobs)} runs to do, {len(done)} already in {csv_path}, "
          f"{len(unsupported_rows)} skipped as unsupported, jobs={a.jobs}")
    if a.dry_run:
        for j in jobs:
            print("  ", j["scen"].get("program", DEFAULT_PROGRAM), " ".join(build_args(j["scen"], j["sid"], j["seed"])
                                                                               + (viz_args(j["scen"]["params"]) if a.viz else [])))
        return 0

    out.mkdir(parents=True, exist_ok=True)
    meta = json.loads(meta_path.read_text()) if meta_path.exists() else {"invocations": []}
    meta["invocations"].append({
        "time": dt.datetime.now().isoformat(timespec="seconds"),
        "command": " ".join([sys.executable] + sys.argv),
        "cwd": os.getcwd(),
        "repo": str(REPO), "git": git_info(),
        "scheduler_enum": enum_names,
        "scenarios": {n: scen_all[n] for n in names}, "overrides": overrides, "viz": a.viz,
        "seeds": seeds, "schedulers": scheds,
    })
    meta_path.write_text(json.dumps(meta, indent=1))

    new_file = not csv_path.exists()
    fields = csv_fields(csv_path)
    f = open(csv_path, "a", newline="")
    w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
    if new_file:
        w.writeheader()
    for r in unsupported_rows:
        w.writerow(r)
    f.flush()

    t0 = time.time()
    counts = {}
    with cf.ProcessPoolExecutor(max_workers=max(1, a.jobs)) as ex:
        futs = {ex.submit(run_one, j, a.keep_raw, raw_root, a.timeout, a.viz): j for j in jobs}
        for i, fu in enumerate(cf.as_completed(futs), 1):
            r = result_row(fu, futs[fu])
            w.writerow(r)
            f.flush()
            counts[r["status"]] = counts.get(r["status"], 0) + 1
            print(f"[{i}/{len(jobs)}] {r['scenario']:26s} {r['scheduler']:12s} seed={r['seed']:<4} "
                  f"{r['status']:10s} fct={r.get('fct_s') or '-'} rx={r.get('rx_bytes', '-')} "
                  f"wall={r['wall_s']}s", flush=True)
    f.close()
    print(f"[sweep] done in {time.time() - t0:.0f}s: {counts}  -> {csv_path}")
    import kpi  # needs pandas; imported here so that --list and --dry-run work without it
    t, n = kpi.write_all(out)
    print(f"[sweep] Layer B: {out / kpi.LAYER_B_FILE} ({len(t)} runs), Layer A: {out / 'layer_a'} ({n} files)")
    return 0 if counts.get("failed", 0) + counts.get("timeout", 0) == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
