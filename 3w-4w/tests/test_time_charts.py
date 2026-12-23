"""plot_3panel.py / plot_timeline.py: what the time charts show, on hand-made series."""
import os
import sys
import tempfile
import unittest
from pathlib import Path

import pandas as pd

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import plot_3panel as p3  # noqa: E402
import plot_timeline as tl  # noqa: E402

EVENTS = pd.DataFrame([(0, 0, "init", 25, 5, 0.0005, 0), (0, 1, "init", 15, 20, 0.001, 0),
                       (2, 0, "blackout_cut", 25, 5, 0.0005, 1), (4, 0, "blackout_recover", 25, 5, 0.0005, 0)],
                      columns=["t_app_s", "path", "label", "rate_mbps", "delay_ms", "loss", "cut"])


class TimeChartsTest(unittest.TestCase):
    def test_link_rows(self):
        rows = p3.link_rows(EVENTS, 0, 10)
        self.assertEqual([(a, z, cut) for a, z, _, _, cut, _ in rows], [(0, 2, False), (2, 4, True), (4, 10, False)])
        self.assertEqual(len(p3.link_rows(EVENTS, 0, 3)), 2)          # nothing beyond the right edge

    def test_spans(self):
        f = pd.Series([True, True, False, True], index=[1, 2, 3, 4])
        got = [(round(a, 6), round(z, 6)) for a, z in p3.spans(f, 0.1)]
        self.assertEqual(got, [(0.0, 0.2), (0.3, 0.4)])

    def test_stall_limit(self):
        app = pd.Series([20.0] * 20 + [0.0] * 20, index=range(1, 41))
        self.assertAlmostEqual(p3.stall_limit(app, 0.1, EVENTS), 2.0)      # 10% of the last second before 2.0 s
        self.assertEqual(p3.stall_limit(app, 0.1, EVENTS[:2]), p3.FALLBACK_LIMIT)

    def test_rtt_line_breaks_without_samples(self):
        g = pd.DataFrame({"time_s": [i / 10 for i in range(1, 31)],
                          "rtt_last_ms": [10, 11, 11, 12] + [12] * 20 + [13] * 6, "srtt_ms": 10.0})
        t, v = p3.rtt_line(g)
        self.assertEqual(t, [0.1, 0.2, 0.4, 0.4, 2.5])                     # 0.3 s unchanged: joined, 2.1 s: broken
        self.assertEqual([pd.isna(x) for x in v], [False, False, False, True, False])

    def test_completed_run_is_not_stalled_at_its_end(self):
        with tempfile.TemporaryDirectory() as d:
            raw = Path(d) / "raw" / "wifi5g_none__RR__s1"
            raw.mkdir(parents=True)
            rows = [dict(time_s=i / 10, path_id=k, tx_bytes=1, inst_thr_mbps=10, app_rx_bytes_total=min(i, 5) * 250000,
                         trigger_event="")
                    for i in range(1, 9) for k in (0, 1)]
            pd.DataFrame(rows).to_csv(raw / "timeseries.csv", index=False)
            EVENTS[:2].to_csv(raw / "events.csv", index=False)
            r = dict(scenario="wifi5g_none", scheduler="RR", seed=1, status="ok", fct_s=0.55)
            state, _, _, text, kind, _ = tl.one_run(d, r, 10)
        self.assertEqual(state.tolist(), [1] * 6 + [0] * 4)
        self.assertEqual((text, kind), ("완료 0.6 s", "completed"))


if __name__ == "__main__":
    unittest.main()
