"""fix_steps.py: records of a sweep series with one folder per fix, on hand-made folders."""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

import pandas as pd

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import fix_steps as fs  # noqa: E402


def write(folder, rows):
    """rows: (scenario, scheduler, completed, fct, received share)"""
    folder.mkdir(parents=True)
    d = pd.DataFrame([dict(scenario=s, scheduler=c, seed=1, completed=k, fct_s=t, rx_bytes=100 * r, data_size=100) for s, c, k, t, r in rows])
    d.to_csv(folder / "runs.csv", index=False)
    d.assign(end_type=["completed" if k else "stalled" for k in d["completed"]],
             end_detail=["" if k else "timer_off" for k in d["completed"]]).to_csv(folder / "baseline-handover.csv", index=False)


class FixStepsTest(unittest.TestCase):
    def test_section(self):
        text = "# t\n\n## 문제\na\nb\n\n## 수정\nc\n## 검증\nd\n"
        self.assertEqual(fs.section(text, "문제"), "a\nb")
        self.assertEqual(fs.section(text, "수정"), "c")
        self.assertEqual(fs.section(text, "동작"), "")

    def test_list_matches_the_records(self):
        steps = json.loads((fs.HERE / "fix_steps.json").read_text(encoding="utf-8"))
        self.assertEqual([s["name"] for s in steps], sorted(s["name"] for s in steps))
        for s in steps[1:]:
            rec = (fs.HERE / "docs" / "fix" / s["record"]).read_text(encoding="utf-8")
            self.assertTrue(rec.startswith("# #%d " % s["issue"]), s["name"])
            self.assertTrue(fs.section(rec, "문제") and fs.section(rec, "수정"), s["name"])

    def test_compare(self):
        with tempfile.TemporaryDirectory() as t:
            a, b = Path(t) / "a", Path(t) / "b"
            write(a, [("wifi5g_none", "RR", 1, 8.0, 1), ("wifi5g_ho_blackout", "RR", 0, None, 0.2), ("wifi5g_none", "EAT", 1, 6.0, 1)])
            write(b, [("wifi5g_none", "RR", 1, 7.0, 1), ("wifi5g_ho_blackout", "RR", 1, 9.0, 1), ("wifi5g_none", "EAT", 1, 6.5, 1),
                      ("wifi5g_ho_mbb", "RR", 1, 10.0, 1)])
            a, b = fs.load(a), fs.load(b)
        self.assertEqual(fs.pairs(a, b, "none"), (2, -0.25, 1, 1))
        self.assertEqual(fs.cell(a, "ho_blackout")[:2], (0, 1))
        rows = fs.result_table(a, b)
        self.assertEqual(rows[2], "| 정상 | 2 → 2 / 2 | 100% → 100% | -0.25초 (2회) | 1 / 1 |")
        self.assertEqual(rows[3], "| H2 급단절 | 0 → 1 / 1 | 20% → 100% | 비교할 실행 없음 | - |")
        self.assertEqual(rows[4], "| H3 MBB | 없음 → 1/1 | - → 100% | 새 시나리오 (10.00초) | - |")
        self.assertEqual(fs.changed_runs(a, b), ["- `wifi5g_ho_blackout` RR: 멈춤(타이머 꺼짐) → 완료 (9.00초)"])


if __name__ == "__main__":
    unittest.main()
