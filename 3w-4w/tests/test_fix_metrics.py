"""fix_metrics.py: the value that a fix changes directly, on hand-made runs."""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
import fix_metrics as fm  # noqa: E402

COLS = dict(srtt_ms=10.0, rtt_last_ms=10.0, inflight_bytes=1400, alarm_running=1, app_rx_bytes_total=0, retrans_bytes_total=0,
            retrans_pkts_total=0, tx_bytes_total=0, tx_pkts_total=0, cwnd_bytes=14000, subflow_state=1, drop_ack_pkts_total=0,
            tlp_count=0, rto_count=0)


def frame(n, **cols):
    return pd.DataFrame({"time_s": [round(0.1 * (i + 1), 1) for i in range(n)], **{k: cols.get(k, [v] * n) for k, v in COLS.items()}})


class FixMetricsTest(unittest.TestCase):
    def test_values(self):
        q = {0: frame(4, srtt_ms=[0, 0, 5, 5], alarm_running=[1, 0, 0, 1], app_rx_bytes_total=[1, 1, 1, 2],
                      retrans_bytes_total=[0, 3000, 3000, 4400], retrans_pkts_total=[0, 1, 1, 2]),
             1: frame(4, rtt_last_ms=[0, 0, 0, 9], srtt_ms=[0, 0, 0, 9], tlp_count=[0, 2, 2, 0], rto_count=[0, 0, 1, 0])}
        self.assertAlmostEqual(fm.srtt_zero(q, None), 40)          # 2 of the 5 samples with an RTT
        self.assertAlmostEqual(fm.alarm_off(q, None), 0.2)
        self.assertAlmostEqual(fm.app_gap(q, None), 0.4)
        self.assertAlmostEqual(fm.retx_size(q, None), 3000)
        self.assertEqual(fm.early_timers(q, None), 3)

    def test_other_path_idle(self):
        q = {0: frame(4, inflight_bytes=[13000, 14000, 0, 13000]), 1: frame(4, inflight_bytes=[0, 14000, 0, 12600])}
        self.assertAlmostEqual(fm.other_path_idle(q, None), 50)

    def test_every_step_has_a_metric(self):
        steps = json.loads((Path(HERE).parent / "fix_steps.json").read_text(encoding="utf-8"))
        self.assertEqual([s["name"] for s in steps[1:] if s["issue"] not in fm.METRICS], [])

    def test_report(self):
        with tempfile.TemporaryDirectory() as t:
            for side, cw in (("a", 14000), ("b", 28000)):
                d = Path(t) / side / "raw" / "wifi5g_none__BLEST__s1"
                d.mkdir(parents=True)
                pd.concat([frame(5, cwnd_bytes=[cw] * 5).assign(path_id=k) for k in (0, 1)]).to_csv(d / "timeseries.csv", index=False)
                pd.DataFrame([dict(completed=1, fct_s=0.4)]).to_csv(d / "summary.csv", index=False)
            out, short = fm.report(61, Path(t) / "a", Path(t) / "b", ("a", "b"), Path(t) / "cause.png")
            self.assertTrue((Path(t) / "cause.png").exists())
        self.assertIn("| wifi5g | 1 | 14 (14 ~ 14) | **28 (28 ~ 28)** | 0 / 0 / 1 |", out)
        self.assertEqual(short, "정상 시나리오에서 P0 cwnd의 중앙값: wifi5g 14 → 28 (KB)")


if __name__ == "__main__":
    unittest.main()
