"""plot_w3_summary.py: split of the sent bytes into assigned by the scheduler / sent without it."""
import os
import sys
import tempfile
import unittest
from pathlib import Path

import pandas as pd

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import plot_w3_summary as w3  # noqa: E402
from ratio_check import WIRE  # noqa: E402


class SplitBytesTest(unittest.TestCase):
    def test_split(self):
        with tempfile.TemporaryDirectory() as d:
            raw = Path(d) / "raw" / "wifi5g_r0_100__FixedRatio__s1"
            raw.mkdir(parents=True)
            pd.DataFrame([dict(scenario="wifi5g_r0_100", scheduler="FixedRatio", seed=1, profile="wifi5g", completed=1,
                               cmd="x --CcType=0 --ratio=0:100")]).to_csv(Path(d) / "runs.csv", index=False)
            # P0: 10 packets sent, none assigned; P1: 90 sent, 80 assigned
            pd.DataFrame([dict(time_s=0.1, path_id=k, cwnd_bytes=2800, tx_bytes_total=n * WIRE, sched_pkts_total=a,
                               trigger_event="")
                          for k, n, a in ((0, 10, 0), (1, 90, 80))]).to_csv(raw / "timeseries.csv", index=False)
            r = w3.split_bytes(d).iloc[0]
        self.assertEqual((r.cc, r.target, r.assigned), ("NewReno", 0, 0))
        self.assertAlmostEqual(r.sent, 10)
        for col, want in (("a0", 0), ("o0", 10), ("o1", 10), ("a1", 80)):
            self.assertAlmostEqual(r[col], want)


if __name__ == "__main__":
    unittest.main()
