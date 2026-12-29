"""kpi.py: handover KPIs and Layer A export on hand-made 100 ms time series."""
import os
import sys
import tempfile
import unittest
from pathlib import Path

import pandas as pd

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import kpi  # noqa: E402
from log_columns import LAYER_A, LAYER_B  # noqa: E402

BLACKOUT = [(0, 0, "init", 25), (0, 1, "init", 15), (2, 0, "blackout_cut", 25), (4, 0, "blackout_recover", 25)]
MBB = [(0, 0, "init", 25), (0, 1, "init", 1), (2, 1, "mbb_p1_up", 15), (4, 0, "mbb_p0_degrade", 1),
       (5, 0, "mbb_p0_cut", 1)]


def events(rows):
    return pd.DataFrame(rows, columns=["t_app_s", "path", "label", "rate_mbps"])


def series(end, app, p0, p1, tx0=None, tx1=None):
    """app/p0/p1/tx0/tx1: rate in Mb/s of the bin that ends at t."""
    tx0, tx1 = tx0 or p0, tx1 or p1
    rows, cum = [], dict(app=0.0)
    for i in range(1, int(round(end * 10)) + 1):
        t = i / 10
        b = 1e6 / 8 * 0.1
        cum["app"] += app(t) * b
        for k in (0, 1):
            rows.append(dict(time_s=t, path_id=k, tx_bytes=(tx0 if k == 0 else tx1)(t) * b,
                             inst_thr_mbps=(p0 if k == 0 else p1)(t), app_rx_bytes_total=round(cum["app"]),
                             tx_pkts_total=10 * i, retrans_pkts_total=i if k == 0 else 0))
    return pd.DataFrame(rows)


def row(**kw):
    r = dict(scenario="wifi5g_ho_blackout", scheduler="RR", seed=1, profile="wifi5g", ho_scenario="ho_blackout",
             status="incomplete", completed=0, fct_s=float("nan"), avg_thr_mbps=1.0)
    r.update(kw)
    return r


class KpiTest(unittest.TestCase):
    def test_app_stall_is_seen_while_p1_still_receives(self):
        ts = series(12, lambda t: 20 if t <= 2.0 else 0, lambda t: 15 if t <= 2.0 else 0, lambda t: 5)
        k = kpi.compute(ts, events(BLACKOUT), row())
        self.assertAlmostEqual(k["stall_dur_s"], 6.0)     # (2, 8]
        self.assertEqual(k["min_thr_mbps"], 0)
        self.assertTrue(pd.isna(k["switch_time_s"]))      # P1 never reaches 12 Mb/s
        self.assertTrue(pd.isna(k["reentry_time_s"]))
        self.assertAlmostEqual(k["retrans_ratio"], 0.05)  # 120 / 2400

    def test_switch_time_needs_half_a_second(self):
        up = series(12, lambda t: 20, lambda t: 0, lambda t: 13.5 if t > 2.75 else 5)
        self.assertAlmostEqual(kpi.compute(up, events(BLACKOUT), row())["switch_time_s"], 0.7)
        short = series(12, lambda t: 20, lambda t: 0, lambda t: 13.5 if 2.75 < t < 3.15 else 5)
        self.assertTrue(pd.isna(kpi.compute(short, events(BLACKOUT), row())["switch_time_s"]))

    def test_reentry_counts_from_recovery(self):
        ts = series(12, lambda t: 20, lambda t: 0 if 2.0 < t < 5.05 else 15, lambda t: 5)
        self.assertAlmostEqual(kpi.compute(ts, events(BLACKOUT), row())["reentry_time_s"], 1.0)

    def test_windows_end_at_completion(self):
        ts = series(4, lambda t: 20 if t <= 2.5 else 0, lambda t: 15, lambda t: 5)
        k = kpi.compute(ts, events(BLACKOUT), row(status="ok", completed=1, fct_s=3.0))
        self.assertAlmostEqual(k["stall_dur_s"], 0.5)
        self.assertTrue(pd.isna(k["reentry_time_s"]))
        early = kpi.compute(ts, events(BLACKOUT), row(status="ok", completed=1, fct_s=1.5))
        self.assertTrue(pd.isna(early["stall_dur_s"]))
        self.assertIn("before the event", early["kpi_note"])

    def test_bad_path_share(self):
        ts = series(12, lambda t: 20, lambda t: 0, lambda t: 5, tx0=lambda t: 1, tx1=lambda t: 3)
        self.assertAlmostEqual(kpi.compute(ts, events(BLACKOUT), row())["bad_path_tx_ratio"], 0.25, places=3)

    def test_stall_before_event_is_not_reported_as_zero(self):
        ts = series(12, lambda t: 20 if t <= 0.5 else 0, lambda t: 15, lambda t: 5)
        k = kpi.compute(ts, events(BLACKOUT), row())
        self.assertTrue(pd.isna(k["stall_dur_s"]))
        self.assertIn("no application data", k["kpi_note"])

    def test_mbb_uses_p1_normal_rate_and_has_no_reentry(self):
        w = kpi.windows(events(MBB))
        self.assertEqual((w["t_ev"], w["bad_end"], w["t_rec"], w["t_end"]), (4, 9, None, 9))
        ts = series(12, lambda t: 20, lambda t: 15, lambda t: 11 if t <= 5.0 else 13)
        k = kpi.compute(ts, events(MBB), row(ho_scenario="ho_mbb_emul"))
        self.assertAlmostEqual(k["switch_time_s"], 1.0)   # 80% of 15, not of the weak 1 Mb/s
        self.assertTrue(pd.isna(k["reentry_time_s"]))

    def test_none_and_broken_runs_keep_their_row(self):
        ts = series(12, lambda t: 20, lambda t: 15, lambda t: 5)
        ev = events(BLACKOUT[:2])
        self.assertIsNone(kpi.windows(ev))
        k = kpi.compute(ts, ev, row(ho_scenario="none", status="ok", completed=1, fct_s=11.0))
        self.assertTrue(pd.isna(k["stall_dur_s"]))
        self.assertAlmostEqual(k["retrans_ratio"], 0.05)
        for t in (None, series(5, lambda t: 20, lambda t: 15, lambda t: 5)):
            k = kpi.compute(t, events(BLACKOUT), row(status="failed", completed=float("nan")))
            self.assertTrue(pd.isna(k["stall_dur_s"]))
            self.assertTrue(k["kpi_note"])

    def test_old_folder_without_app_column(self):
        ts = series(12, lambda t: 20, lambda t: 15, lambda t: 5).drop(columns=["app_rx_bytes_total", "tx_pkts_total"])
        k = kpi.compute(ts, events(BLACKOUT), row())
        self.assertTrue(pd.isna(k["stall_dur_s"]))
        self.assertTrue(pd.isna(k["retrans_ratio"]))
        self.assertIn("app_rx_bytes_total", k["kpi_note"])
        self.assertFalse(pd.isna(k["bad_path_tx_ratio"]))

    def test_none_and_ho_long_notes(self):
        ts = series(12, lambda t: 20, lambda t: 15, lambda t: 5)
        long = events(BLACKOUT[:2] + [(5, 0, "long_p0_degrade", 4)])
        self.assertIn("no KPI window", kpi.compute(ts, long, row(ho_scenario="ho_long"))["kpi_note"])
        self.assertEqual(kpi.compute(ts, events(BLACKOUT[:2]), row(ho_scenario="none"))["kpi_note"], "")

    def test_end_state(self):
        def ts(app=lambda t: 0, tx=lambda t: 1, fly=(0, 0), alarm=(1, 1)):
            s = series(60, app, tx, tx)
            return s.assign(inflight_bytes=s["path_id"].map(dict(enumerate(fly))),
                            alarm_running=s["path_id"].map(dict(enumerate(alarm))))
        end = lambda s, status="incomplete": kpi.end_state(s, status)   # noqa: E731
        self.assertEqual(end(ts(), "ok"), ("completed", ""))
        self.assertEqual(end(None, "failed"), ("crashed", ""))
        self.assertEqual(end(None, "timeout"), ("killed", ""))
        self.assertEqual(end(ts(app=lambda t: 1)), ("time_limit", ""))
        self.assertEqual(end(ts(tx=lambda t: 1 if t < 15 else 0)), ("early_close", ""))
        self.assertEqual(end(ts(fly=(1460, 0), alarm=(0, 1))), ("stalled", "timer_off"))
        self.assertEqual(end(ts(fly=(1460, 0), alarm=(1, 0))), ("stalled", "timer_on"))
        # unacknowledged data and silence is a stall, not a close; so is an open connection that only sends ACKs
        self.assertEqual(end(ts(tx=lambda t: 0, fly=(1460, 0), alarm=(0, 0))), ("stalled", "timer_off"))
        self.assertEqual(end(ts())[0], "stalled")
        # a path that is being closed has data in flight and no timer: that is not the stall of a lost timer
        s = ts(fly=(1460, 0), alarm=(0, 1))
        self.assertEqual(end(s.assign(subflow_state=s["path_id"].map({0: 2, 1: 1}))), ("stalled", "timer_on"))
        self.assertEqual(end(s.assign(subflow_state=1)), ("stalled", "timer_off"))
        # data 4.5 s before the end is still "receiving", 5.5 s before it is not
        self.assertEqual(end(ts(app=lambda t: t < 55.55))[0], "time_limit")
        self.assertEqual(end(ts(app=lambda t: t < 54.55))[0], "stalled")
        self.assertEqual(end(series(60, lambda t: 0, lambda t: 1, lambda t: 1)), ("", ""))   # old file

    def test_run_folder(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            pd.DataFrame([row(), row(seed=2, status="failed")]).to_csv(d / "runs.csv", index=False)
            r = d / "raw" / "wifi5g_ho_blackout__RR__s1"
            r.mkdir(parents=True)
            ts = series(12, lambda t: 20, lambda t: 15, lambda t: 5)
            for c in LAYER_A:
                ts[c] = ts.get(c, 0)
            ts.to_csv(r / "timeseries.csv", index=False)
            events(BLACKOUT).to_csv(r / "events.csv", index=False)
            self.assertEqual(kpi.write_all(d, [1, 2, 3])[1], 1)
            t = pd.read_csv(d / "baseline-handover.csv")
            self.assertEqual(len(t), 2)
            self.assertEqual(list(t.columns), ["scenario", "profile", "ho_scenario", "scheduler", "seed", "status"]
                             + kpi.END_COLUMNS + LAYER_B + ["kpi_note"])
            a = pd.read_csv(d / "layer_a" / "ts_wifi5g_ho_blackout_RR_seed1.csv")
            self.assertEqual(list(a.columns), LAYER_A)


if __name__ == "__main__":
    unittest.main()
