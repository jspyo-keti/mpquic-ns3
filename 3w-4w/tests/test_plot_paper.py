"""plot_paper.py: shaded link states, plotted series, KPI figures."""
import os
import sys
import tempfile
import unittest
from pathlib import Path

import pandas as pd

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from plot_paper import KPIS, kpi_figs, link_spans, series  # noqa: E402


def events(*rows):
    return pd.DataFrame(rows, columns=["t_app_s", "path", "rate_mbps", "loss", "cut"])


class LinkSpansTest(unittest.TestCase):
    def test_fade_steps_are_one_span(self):
        ev = events((0, 0, 25, 0.0005, 0), (0, 1, 15, 0.001, 0), (2, 0, 18, 0.005, 0), (3, 0, 1, 0.12, 0), (7, 0, 25, 0.0005, 0))
        self.assertEqual(link_spans(ev, 15), [(2, 7, 0, "weak")])

    def test_blackout(self):
        ev = events((0, 0, 25, 0.0005, 0), (0, 1, 15, 0.001, 0), (2, 0, 25, 0.0005, 1), (4, 0, 25, 0.0005, 0))
        self.assertEqual(link_spans(ev, 15), [(2, 4, 0, "cut")])

    def test_path_that_starts_weak_and_cut_until_the_end(self):
        ev = events((0, 0, 25, 0.0005, 0), (0, 1, 1, 0.001, 0), (2, 1, 15, 0.001, 0), (4, 0, 1, 0.12, 0), (5, 0, 1, 0.12, 1))
        self.assertEqual(link_spans(ev, 15), [(4, 5, 0, "weak"), (5, 15, 0, "cut"), (0, 2, 1, "weak")])


class SeriesTest(unittest.TestCase):
    def test_units_and_app_line(self):
        ts = pd.DataFrame([dict(time_s=0.1, path_id=k, cwnd_bytes=2000 * (k + 1), rx_bytes_total=3e6, app_rx_bytes_total=5e6)
                           for k in (0, 1)])
        self.assertEqual([(x[0], list(x[3])) for x in series(ts, "cwnd")], [("P0", [2.0]), ("P1", [4.0])])
        self.assertEqual([(x[0], list(x[3])) for x in series(ts, "rx")], [("P0", [3.0]), ("P1", [3.0]), ("App", [5.0])])


class KpiFigsTest(unittest.TestCase):
    def test_entries_without_values_are_left_out(self):
        with tempfile.TemporaryDirectory() as d:
            row = {c: 1.0 for _, c, _ in KPIS.values()}
            rows = [dict(row, scenario="wifi5g_ho_fade", scheduler="RR"),
                    dict(row, scenario="wifi5g_ho_blackout", scheduler="RR", fct_s=None)]
            pd.DataFrame(rows).to_csv(Path(d) / "baseline-handover.csv", index=False)
            self.assertEqual(kpi_figs(d, Path(d) / "out"), 2 * len(KPIS) - 1)
            self.assertEqual([x.name for x in (Path(d) / "out" / "kpi" / "fct").glob("*.png")], ["fct_wifi5g_ho_fade.png"])


if __name__ == "__main__":
    unittest.main()
