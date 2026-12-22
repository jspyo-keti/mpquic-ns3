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
            dict(path=0, cwnd_B=20000, rtt_last_ms=10.0, tx_bytes=70 * rc.WIRE, sched_pkts=70, sched_spill_pkts=0),
            dict(path=1, cwnd_B=20000, rtt_last_ms=40.0, tx_bytes=60 * rc.WIRE, sched_pkts=30, sched_spill_pkts=5)])
        m = rc.run_metrics(ts)
        self.assertAlmostEqual(m["assigned"], 70)
        self.assertAlmostEqual(m["sent"], 100 * 70 / 130)
        self.assertAlmostEqual(m["capacity"], 80)        # same cwnd, RTT 1:4
        self.assertAlmostEqual(m["outside_p0"], 0)
        self.assertAlmostEqual(m["outside_p1"], 50)
        self.assertAlmostEqual(m["spilled"], 5)

    def test_unused_path(self):
        ts = pd.DataFrame([
            dict(path=0, cwnd_B=20000, rtt_last_ms=10.0, tx_bytes=15200, sched_pkts=10, sched_spill_pkts=0),
            dict(path=1, cwnd_B=2920, rtt_last_ms=0.0, tx_bytes=0, sched_pkts=0, sched_spill_pkts=0)])
        self.assertEqual(rc.run_metrics(ts)["assigned"], 100)


if __name__ == "__main__":
    unittest.main()
