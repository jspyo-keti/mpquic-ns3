"""ratio_check.py: path shares of one run (no plotting)."""
import os
import sys
import unittest

import pandas as pd

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import ratio_check as rc  # noqa: E402


class RatioCheckTest(unittest.TestCase):
    def test_shares(self):
        # P0: 70 assigned packets and nothing else; P1: 30 assigned + as many bytes outside the scheduler
        ts = pd.DataFrame([
            dict(path_id=0, cwnd_bytes=20000, rtt_last_ms=10.0, tx_bytes_total=70 * rc.WIRE, sched_pkts_total=70),
            dict(path_id=1, cwnd_bytes=20000, rtt_last_ms=40.0, tx_bytes_total=60 * rc.WIRE, sched_pkts_total=30)])
        m = rc.run_metrics(ts)
        self.assertAlmostEqual(m["assigned"], 70)
        self.assertAlmostEqual(m["sent"], 100 * 70 / 130)
        self.assertAlmostEqual(m["capacity"], 80)        # same cwnd, RTT 1:4
        self.assertAlmostEqual(m["outside_p0"], 0)
        self.assertAlmostEqual(m["outside_p1"], 50)

    def test_unused_path(self):
        ts = pd.DataFrame([
            dict(path_id=0, cwnd_bytes=20000, rtt_last_ms=10.0, tx_bytes_total=15200, sched_pkts_total=10),
            dict(path_id=1, cwnd_bytes=2920, rtt_last_ms=0.0, tx_bytes_total=0, sched_pkts_total=0)])
        self.assertEqual(rc.run_metrics(ts)["assigned"], 100)


if __name__ == "__main__":
    unittest.main()
