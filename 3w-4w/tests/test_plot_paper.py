"""plot_paper.py: shaded link states."""
import os
import sys
import unittest

import pandas as pd

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from plot_paper import link_spans  # noqa: E402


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


if __name__ == "__main__":
    unittest.main()
