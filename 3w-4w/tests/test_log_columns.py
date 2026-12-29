"""log_columns.py: names and order of the task brief, files with the old names."""
import os
import sys
import tempfile
import unittest
from pathlib import Path

import pandas as pd

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import log_columns as lc  # noqa: E402


class LogColumnsTest(unittest.TestCase):
    def test_timer_off(self):
        ts = pd.DataFrame({"inflight_bytes": [1460, 1460, 0, 1460], "alarm_running": [0, 1, 0, 0]})
        self.assertEqual(lc.timer_off(ts).tolist(), [True, False, False, True])           # files without the state
        self.assertEqual(lc.timer_off(ts.assign(subflow_state=[1, 1, 1, 2])).tolist(), [True, False, False, False])

    def test_brief_order(self):
        self.assertEqual(lc.LAYER_A, "time_s path_id tx_bytes rx_bytes inst_thr_mbps srtt_ms cwnd_bytes "
                         "inflight_bytes loss_pkts retrans_pkts subflow_state target_ratio actual_ratio "
                         "trigger_event".split())
        self.assertEqual(lc.LAYER_B, "fct_s avg_thr_mbps completed stall_dur_s min_thr_mbps switch_time_s "
                         "reentry_time_s bad_path_tx_ratio retrans_ratio p95_pkt_delay_ms p99_pkt_delay_ms".split())

    def test_program_writes_the_same_names(self):
        src = Path(lc.__file__).resolve().parents[1] / "scratch" / "mpquic-sched-lab" / "timeseries.cc"
        text = "".join(src.read_text(encoding="utf-8").split())
        self.assertIn('"' + ",".join(lc.LAYER_A[:7]), text.replace('""', ""))
        self.assertIn(",".join(lc.LAYER_A), text.replace('""', ""))

    def test_old_file(self):
        rows = []
        for i in range(1, 41):
            for k in (0, 1):
                rows.append(dict(t_app_s=i / 10, path=k, subflow_state=1, cwnd_B=1000, inflight_B=500,
                                 srtt_ewma_ms=0 if i == 1 else 10, tx_bytes=(300 if k == 0 else 100) * i,
                                 rx_bytes=90 * i, rx_rate_mbps=1, retx_pkts=2 * i, drop_data_pkts=i,
                                 qdrop_data_pkts=i, target_ratio=-1, sched_spill_pkts=0))
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "timeseries.csv"
            pd.DataFrame(rows).to_csv(p, index=False)
            pd.DataFrame([(0, 0, "init"), (2, 0, "blackout_cut")], columns=["t_app_s", "path", "label"]).to_csv(
                Path(d) / "events.csv", index=False)
            t = lc.read_timeseries(p)
        self.assertEqual(list(t.columns[:14]), lc.LAYER_A)
        a = t[t.path_id.eq(0)]
        self.assertEqual(set(a.tx_bytes), {300})
        self.assertEqual(set(a.loss_pkts), {2})
        self.assertEqual(set(a.retrans_pkts), {2})
        self.assertAlmostEqual(a.actual_ratio.iloc[5], 0.75)
        self.assertEqual(a.tx_bytes_total.iloc[-1], 12000)
        self.assertTrue(pd.isna(a.srtt_ms.iloc[0]) and a.target_ratio.isna().all())
        self.assertEqual(a[a.trigger_event.ne("")][["time_s", "trigger_event"]].values.tolist(),
                         [[0.1, "init"], [2.1, "blackout_cut"]])
        self.assertNotIn("sched_spill_pkts", t)


if __name__ == "__main__":
    unittest.main()
