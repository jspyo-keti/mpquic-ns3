"""Tests of plot_before_after.py: python3 -m unittest discover -s tests -t . (in 3w-4w)"""
import sys
import tempfile
import unittest
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import plot_before_after as pba  # noqa: E402


def write(folder, rows):
    Path(folder).mkdir()
    pd.DataFrame(rows, columns=["scenario", "scheduler", "seed", "completed", "fct_s", "rx_bytes", "data_size"]).to_csv(
        Path(folder) / "runs.csv", index=False)
    return folder


class BeforeAfterTest(unittest.TestCase):
    def test_table_and_figure(self):
        with tempfile.TemporaryDirectory() as t:
            a = pba.load(write(t + "/a", [("wifi5g_none", "RR", 1, 1, 8.0, 100, 100), ("wifi5g_none", "RR", 2, 0, None, 50, 100)]))
            b = pba.load(write(t + "/b", [("wifi5g_none", "RR", 1, 1, 7.0, 100, 100), ("wifi5g_none", "RR", 2, 1, 9.0, 100, 100),
                                          ("wifi5g_ho_mbb", "RR", 1, 1, 10.0, 100, 100)]))
            self.assertEqual(pba.summary(a, "wifi5g_none"), (1, 2, 8.0, 75.0))     # the unfinished run has no completion time
            self.assertIsNone(pba.summary(a, "wifi5g_ho_mbb"))
            rows = pba.table(a, b, ("전", "후"))
            self.assertEqual(rows[2], "| Wi-Fi/5G 정상 | 1/2 | 2/2 | 75% → 100% | 8.00초 → 8.00초 |")
            self.assertEqual(rows[3], "| Wi-Fi/5G H3 MBB | 없음 | 1/1 | - → 100% | - → 10.00초 |")
            pba.use_korean_font()
            pba.draw(a, b, ("전", "후"), t + "/x.png")
            self.assertTrue(Path(t + "/x.png").stat().st_size > 0)


if __name__ == "__main__":
    unittest.main()
