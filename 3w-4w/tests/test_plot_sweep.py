"""plot_sweep.py: run table loading and per-group medians (no plotting)."""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import plot_sweep as ps  # noqa: E402

HEAD = "scenario,scheduler,seed,profile,ho_scenario,completed,fct_s,rx_bytes,last_rx_s,data_size,p0_rx_bytes,p1_rx_bytes\n"


class PlotSweepTest(unittest.TestCase):
    def load(self, rows):
        with tempfile.NamedTemporaryFile("w", suffix=".csv", delete=False) as f:
            f.write(HEAD + "\n".join(rows) + "\n")
        try:
            return ps.load_runs(f.name)
        finally:
            os.remove(f.name)

    def test_paired_with_none_and_medians(self):
        d = self.load(["wifi5g_none,RR,1,wifi5g,none,1,10,100,10,100,75,25",
                       "wifi5g_none,RR,2,wifi5g,none,1,12,100,12,100,75,25",
                       "wifi5g_ho_fade,RR,2,wifi5g,ho_fade,1,15,100,15,100,50,50",
                       "wifi5g_ho_fade,RR,1,wifi5g,ho_fade,0,,40,2,100,50,50"])
        t = ps.summarize(d, ["wifi5g_none", "wifi5g_ho_fade"], ["RR"]).set_index("scenario")
        self.assertEqual(t.loc["wifi5g_none", "fct_median_s"], 11)
        self.assertEqual(t.loc["wifi5g_none", "p0_share_median_pct"], 75)
        fade = t.loc["wifi5g_ho_fade"]
        self.assertEqual((fade["completed"], fade["runs"]), (1, 2))
        self.assertEqual(fade["fct_vs_none_median_s"], 3)   # seed 2 only: 15 - 12
        self.assertEqual(fade["rx_pct_median"], 70)

    def test_resumed_run_keeps_last_row(self):
        d = self.load(["wifi5g_none,RR,1,wifi5g,none,,,,,,,",
                       "wifi5g_none,RR,1,wifi5g,none,1,10,100,10,100,75,25"])
        self.assertEqual(len(d), 1)
        self.assertTrue(d["done"].iloc[0])


if __name__ == "__main__":
    unittest.main()
