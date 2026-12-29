"""Unit tests for 3w-4w/run_sweep.py (no ns-3 binary needed: summary.csv files are fixtures).

Run inside the container:
  docker exec -w /workspace/mpquic/3w-4w mpquic-ho python3 -m unittest tests.test_run_sweep -v
"""
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import run_sweep  # noqa: E402
from log_columns import LAYER_B  # noqa: E402

HEADER = ("profile,scenario,scheduler_id,seed,ho_start_s,ho_dur_s,data_size,max_sim_time_s,comm_start_s,"
          "completed,fct_s,rx_bytes,last_rx_s,avg_thr_mbps,p0_rx_bytes,p1_rx_bytes,sim_wall_s")


def write_summary(tmp, row):
    p = Path(tmp) / "summary.csv"
    p.write_text(HEADER + "\n" + row + "\n")
    return p


class ParseSummaryTest(unittest.TestCase):
    def test_parse_summary_completed(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = write_summary(tmp, "wifi5g,ho_fade,1,3,2,2,25000000,60,1,1,9.5,25000000,9.5,21.05,"
                                   "15000000,10000000,12.3")
            s = run_sweep.parse_summary(p)
        self.assertEqual(s["completed"], "1")
        self.assertEqual(s["fct_s"], "9.5")
        self.assertEqual(s["profile"], "wifi5g")
        self.assertEqual(s["p1_rx_bytes"], "10000000")
        self.assertNotIn("note", s)
        self.assertEqual(run_sweep.row_status(0, False, s), "ok")

    def test_parse_summary_incomplete(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = write_summary(tmp, "wifi5g,ho_blackout,1,3,2,2,25000000,60,1,0,,9000000,2.01,1.2,"
                                   "4000000,5000000,30.1")
            s = run_sweep.parse_summary(p)
        self.assertEqual(s["completed"], "0")
        self.assertEqual(s["fct_s"], "")
        self.assertEqual(run_sweep.row_status(0, False, s), "incomplete")
        # exit code and timeout take precedence over completed
        self.assertEqual(run_sweep.row_status(1, False, s), "failed")
        self.assertEqual(run_sweep.row_status(None, True, s), "timeout")

    def test_parse_summary_missing(self):
        with tempfile.TemporaryDirectory() as tmp:
            s = run_sweep.parse_summary(Path(tmp) / "summary.csv")
            empty = Path(tmp) / "empty.csv"
            empty.write_text("")
            e = run_sweep.parse_summary(empty)
        self.assertEqual(s["completed"], "")
        self.assertEqual(s["note"], "no summary.csv")
        self.assertEqual(e["note"], "no summary.csv")
        self.assertEqual(run_sweep.row_status(1, False, s), "failed")

    def test_continuous_mode_is_ok(self):
        # dataSize=0: the program never sets completed=1; a normal end is ok, not incomplete
        with tempfile.TemporaryDirectory() as tmp:
            p = write_summary(tmp, "wifi5g,ho_fade,1,3,2,2,0,10,1,0,,9000000,9.99,7.2,5000000,4000000,3.1")
            s = run_sweep.parse_summary(p)
        self.assertEqual(run_sweep.row_status(0, False, s), "ok")
        self.assertEqual(run_sweep.row_status(1, False, s), "failed")
        self.assertEqual(run_sweep.row_status(None, True, s), "timeout")


class ArgsAndGroupsTest(unittest.TestCase):
    def setUp(self):
        self.scen, self.groups = run_sweep.load_scenarios()

    def test_build_args(self):
        args = run_sweep.build_args(self.scen["wifi5g_ho_fade"], 1, 3)
        for a in ("--profile=wifi5g", "--scenario=ho_fade", "--hoStart=2.0", "--hoDur=2.0",
                  "--maxSimTime=60", "--commStart=1.0", "--CcType=1", "--BLambda=200", "--BVar=0",
                  "--SchedulerType=1", "--Seed=3"):
            self.assertIn(a, args)
        # program args first, in PROGRAM_ARGS order, then SchedulerType and Seed
        self.assertEqual(args[:3], ["--profile=wifi5g", "--scenario=ho_fade", "--hoStart=2.0"])
        self.assertEqual(args[-4:], ["--BLambda=200", "--BVar=0", "--SchedulerType=1", "--Seed=3"])
        self.assertNotIn("scheduler_attrs", self.scen["wifi5g_ho_fade"])
        self.assertEqual(run_sweep.build_args(self.scen["drone_ho_blackout"], 0, 1)[:2],
                         ["--profile=drone", "--scenario=ho_blackout"])

    def test_viz_args(self):
        self.assertEqual(run_sweep.viz_args({"hoStart": 2.0, "hoDur": 2.0}),
                         ["--netsim=netsim.json", "--anim=anim.xml", "--animStart=1.5", "--animStop=5.5"])
        self.assertIn("--animStop=16.5", run_sweep.viz_args({"hoStart": 5.0, "hoDur": 10.0}))
        self.assertIn("--animStart=1.5", run_sweep.viz_args({}))   # none: program defaults 2.0 / 2.0

    def test_groups(self):
        names = self.groups["w3-check"]
        self.assertEqual(len(names), 8)
        self.assertEqual({(self.scen[n]["params"]["profile"], self.scen[n]["params"]["scenario"]) for n in names},
                         {(p, s) for p in ("wifi5g", "drone")
                          for s in ("none", "ho_fade", "ho_blackout", "ho_mbb_emul")})
        sched = run_sweep.SCHED_ORDER
        self.assertEqual(len(sched), 7)
        for seeds in ([1], [1, 2, 3, 4, 5]):
            jobs, unsup = run_sweep.make_jobs(names, self.scen, sched, seeds, supported=set(range(7)))
            self.assertEqual(len(jobs), 2 * 4 * 7 * len(seeds))
            self.assertEqual(unsup, [])

    def test_set_attribute(self):
        key = "ns3::MpQuicScheduler::FullPacketWindow"
        jobs, _ = run_sweep.make_jobs(["wifi5g_none"], self.scen, ["MinRTT"], [1], {key: "true", "BLambda": 1}, supported={1})
        args = run_sweep.build_args(jobs[0]["scen"], 1, 1)
        self.assertEqual(args[-1], "--ns3::MpQuicScheduler::FullPacketWindow=true")
        self.assertIn("--BLambda=1", args)
        self.assertEqual(run_sweep.default_tag(["g"], [], {key: "true"}), "g+ns3__MpQuicScheduler__FullPacketWindow=true")

    def test_fixed_ratio_scheduler(self):
        self.assertEqual(run_sweep.SCHEDULERS["FixedRatio"], 7)
        self.assertNotIn("FixedRatio", run_sweep.SCHED_ORDER)      # --schedulers all stays the 7 of week 1-2
        names = self.groups["w3-ratio"]
        got = {(self.scen[n]["params"]["profile"], self.scen[n]["params"]["scenario"],
                self.scen[n]["params"]["ratio"]) for n in names}
        self.assertEqual(got, {(p, "none", r) for p in ("wifi5g", "drone")
                               for r in ("100:0", "70:30", "50:50", "30:70", "0:100")})
        args = run_sweep.build_args(self.scen["wifi5g_r70_30"], 7, 1)
        self.assertIn("--ratio=70:30", args)
        self.assertIn("--SchedulerType=7", args)
        for n in self.groups["w3-check"]:                          # other groups pass no ratio argument
            self.assertNotIn("ratio", self.scen[n]["params"])

    def test_ratio_switch_group(self):
        names = self.groups["w3-ratio-ho"]
        self.assertEqual(len(names), 6)
        for n in names:
            args = run_sweep.build_args(self.scen[n], 7, 1)
            self.assertTrue(any(a.startswith("--ratioAt=") for a in args), n)
        self.assertEqual(self.scen["wifi5g_r_ho_blackout"]["params"]["scenario"], "ho_blackout")

    def test_delay_columns(self):
        # result columns in the order of the task brief (log_columns.LAYER_B)
        c = [x for x in run_sweep.COLUMNS if x in LAYER_B]
        self.assertEqual(c, ["fct_s", "avg_thr_mbps", "completed", "p95_pkt_delay_ms", "p99_pkt_delay_ms"])
        self.assertNotIn("ratioMode", run_sweep.PROGRAM_ARGS)

    def test_resume_keeps_old_header(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "runs.csv"
            self.assertEqual(run_sweep.csv_fields(p), run_sweep.COLUMNS)
            p.write_text("scenario,scheduler,seed\n")
            self.assertEqual(run_sweep.csv_fields(p), ["scenario", "scheduler", "seed"])

    def test_sens_group(self):
        names = self.groups["w3-sens"]
        got = {(self.scen[n]["params"]["profile"], self.scen[n]["params"]["scenario"],
                self.scen[n]["params"]["hoDur"]) for n in names}
        self.assertEqual(got, {(p, "ho_blackout", d) for p in ("wifi5g", "drone") for d in (0.5, 2.0, 4.0)})
        self.assertEqual(self.groups["w4-main"], [])
        self.assertEqual(self.groups["w4-long"], [])

    def test_set_override_string(self):
        self.assertEqual(run_sweep.parse_value("drone"), "drone")
        self.assertEqual(run_sweep.parse_value("0.5"), 0.5)
        self.assertEqual(run_sweep.parse_value("25000000"), 25000000)
        jobs, _ = run_sweep.make_jobs(["ho_fade"], self.scen, ["MinRTT"], [1], overrides={"profile": "drone"},
                                      supported={1})
        self.assertIn("--profile=drone", run_sweep.build_args(jobs[0]["scen"], 1, 1))

    def test_set_label_override_rejected(self):
        # wifi5g_ho_fade sets profile (own params) and scenario (via base ho_fade): --set would mislabel rows
        with self.assertRaises(SystemExit) as cm:
            run_sweep.check_label_overrides(["ho_fade", "wifi5g_ho_fade"], {"profile": "drone"})
        self.assertIn("wifi5g_ho_fade", str(cm.exception))
        self.assertNotIn("'ho_fade'", str(cm.exception))
        with self.assertRaises(SystemExit):
            run_sweep.check_label_overrides(["ho_fade"], {"scenario": "ho_long"})
        # profile only comes from defaults on the base entries: allowed; other keys never checked
        run_sweep.check_label_overrides(["ho_fade", "none"], {"profile": "drone"})
        run_sweep.check_label_overrides(self.groups["w3-check"], {"hoDur": 0.5, "dataSize": 0})
        run_sweep.check_label_overrides(self.groups["w3-check"], {})

    def test_default_tag(self):
        self.assertEqual(run_sweep.default_tag(["w3-check"], [], {}), "w3-check")
        self.assertEqual(run_sweep.default_tag([], ["ho_fade"], {"profile": "drone"}), "ho_fade+profile=drone")
        self.assertEqual(run_sweep.default_tag([], ["ho_fade"], {"profile": "drone", "hoDur": 0.5}),
                         "ho_fade+profile=drone+hoDur=0.5")
        self.assertEqual(run_sweep.default_tag([], ["a"], {"profile": "x/y z"}), "a+profile=x_y_z")
        # a run with --set never shares the folder of the same scenarios without it
        self.assertNotEqual(run_sweep.default_tag([], ["ho_fade"], {}),
                            run_sweep.default_tag([], ["ho_fade"], {"profile": "drone"}))

    def test_check_resume_overrides(self):
        meta = {"invocations": [{"time": "t0", "overrides": {"profile": "drone"}}]}
        run_sweep.check_resume_overrides(meta, {"profile": "drone"})  # same: no error
        run_sweep.check_resume_overrides({"invocations": []}, {"profile": "wifi5g"})
        with self.assertRaises(SystemExit) as cm:
            run_sweep.check_resume_overrides(meta, {})
        self.assertIn("--set", str(cm.exception))
        with self.assertRaises(SystemExit):
            run_sweep.check_resume_overrides(meta, {"profile": "wifi5g"})

    def test_worker_error_row(self):
        import concurrent.futures as cf
        jobs, _ = run_sweep.make_jobs(["wifi5g_ho_fade"], self.scen, ["MinRTT"], [3], supported={1})
        fu = cf.Future()
        fu.set_exception(RuntimeError("boom"))
        r = run_sweep.result_row(fu, jobs[0])
        self.assertEqual((r["scenario"], r["scheduler"], r["scheduler_id"], r["seed"], r["status"]),
                         ("wifi5g_ho_fade", "MinRTT", 1, 3, "failed"))
        self.assertIn("RuntimeError: boom", r["note"])
        self.assertIn("--SchedulerType=1 --Seed=3", r["cmd"])
        self.assertEqual(set(r) - set(run_sweep.COLUMNS), set())
        ok = cf.Future()
        ok.set_result({"status": "ok"})
        self.assertEqual(run_sweep.result_row(ok, jobs[0]), {"status": "ok"})


FAKE_PROGRAM = """#!/bin/sh
# stand-in for mpquic-sched-lab: writes the 5 kept files + one extra file, echoes its args
echo "$@" > stdout_args.txt
printf '%s\\n' '{header}' '{row}' > summary.csv
echo 't_app_s,path,kind,bw_mbps,delay_ms,loss' > events.csv
echo 't_app_s,path,cwnd_B' > timeseries.csv
echo 'rx' > scheduler1-rx.txt
echo 'paths' > scheduler1-paths.txt
exit {rc}
"""


class RunOneTest(unittest.TestCase):
    """run_one against a fake program (the real binary is not needed)."""

    def run_fake(self, row, rc=0, keep_raw=False):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        repo = Path(tmp.name) / "repo"
        exe = repo / "build" / "scratch" / "fake-lab"
        exe.parent.mkdir(parents=True)
        exe.write_text(FAKE_PROGRAM.format(header=HEADER, row=row, rc=rc))
        exe.chmod(0o755)
        old = run_sweep.REPO
        run_sweep.REPO = repo
        self.addCleanup(setattr, run_sweep, "REPO", old)
        scen = {"program": "fake-lab", "params": {"profile": "wifi5g", "scenario": "ho_fade", "hoStart": 2.0}}
        job = {"scenario": "wifi5g_ho_fade", "scen": scen, "scheduler": "MinRTT", "sid": 1, "seed": 3}
        raw_root = Path(tmp.name) / "raw"
        r = run_sweep.run_one(job, keep_raw, raw_root, 30)
        return r, raw_root / "wifi5g_ho_fade__MinRTT__s3"

    def test_run_one_ok_keeps_five_files(self):
        r, d = self.run_fake("wifi5g,ho_fade,1,3,2,2,25000000,60,1,1,9.5,25000000,9.5,21.05,15000000,10000000,1.2")
        self.assertEqual(r["status"], "ok")
        self.assertEqual(r["scenario"], "wifi5g_ho_fade")
        self.assertEqual(r["ho_scenario"], "ho_fade")
        self.assertEqual(r["fct_s"], "9.5")
        self.assertEqual(r["returncode"], 0)
        self.assertEqual(r["note"], "")
        self.assertTrue(r["cmd"].startswith("fake-lab --profile=wifi5g --scenario=ho_fade --hoStart=2.0"))
        self.assertEqual(set(set(r) - set(run_sweep.COLUMNS)), set())
        self.assertEqual(sorted(p.name for p in d.iterdir()),
                         ["events.csv", "scheduler1-paths.txt", "scheduler1-rx.txt", "summary.csv", "timeseries.csv"])

    def test_run_one_incomplete_and_keep_raw(self):
        r, d = self.run_fake("wifi5g,ho_fade,1,3,2,2,25000000,60,1,0,,9000000,2.01,1.2,4000000,5000000,1.2",
                             keep_raw=True)
        self.assertEqual(r["status"], "incomplete")
        self.assertEqual(r["fct_s"], "")
        self.assertIn("rx 9000000 of 25000000", r["note"])
        self.assertIn("stdout_args.txt", [p.name for p in d.iterdir()])

    def test_run_one_failed(self):
        r, d = self.run_fake("wifi5g,ho_fade,1,3,2,2,25000000,60,1,1,9.5,25000000,9.5,21.05,15000000,10000000,1.2",
                             rc=2)
        self.assertEqual(r["status"], "failed")
        self.assertIn("exit 2", r["note"])
        self.assertTrue((d / "stdout.txt").exists())


if __name__ == "__main__":
    unittest.main()
