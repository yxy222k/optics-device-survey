"""Regression checks for overlooked catalog rows and intermediate outputs."""
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from evals import grade
from scripts.check_options import compare
from scripts.validate_report import validate

CASE = grade.read(grade.ROOT / "option-cases.json")
ALL = "AX-40 AX-40-F AX-60-F LX-7 AX-80-S"


class OptionsTests(unittest.TestCase):
    def test_exact_suffix_and_missing_sibling(self):
        rows = compare(CASE["prompt"], ["AX-", "LX-"], "AX-40-F AX-80-S LX-7")
        self.assertEqual([code for code, _, ok in rows if not ok], ["AX-40", "AX-60-F"])
        self.assertEqual(len(rows), 5)

    def test_full_catalog_and_duplicate_rows(self):
        rows = compare(CASE["prompt"]+"\nAX-40-F", ["AX-", "LX-"], ALL)
        self.assertTrue(all(ok for _, _, ok in rows))
        self.assertEqual(dict((code, lines) for code, lines, _ in rows)["AX-40-F"], [1, 2])

    def test_never_infer_no_options(self):
        for prefixes in ([], [""], ["AB-"], ["AX-", "AB-"]):
            with self.subTest(prefixes=prefixes), self.assertRaises(ValueError):
                compare(CASE["prompt"], prefixes, ALL)

    def test_token_boundaries(self):
        rows = compare("B‑12 B-12-F B-12.5 B-12/A", ["B-"], "B-12-F, B-12/A，b-12.5")
        self.assertEqual([code for code, _, ok in rows if not ok], ["B-12", "B-12.5"])

    def test_cli(self):
        with tempfile.TemporaryDirectory() as d:
            src, dst = Path(d)/"options.txt", Path(d)/"report.md"
            src.write_text(CASE["prompt"], encoding="utf-8")
            cmd = [sys.executable, "-B", str(grade.ROOT.parent/"scripts/check_options.py"),
                   str(src), "--report", str(dst), "--prefix"]
            for answer, prefix, status in [(ALL,"AX-",0), ("AX-40 AX-80-S","AX-",1), (ALL,"Z-",2)]:
                dst.write_text(answer, encoding="utf-8")
                p = subprocess.run(cmd+[prefix], capture_output=True, text=True)
                self.assertEqual(p.returncode, status, p.stderr)
                if status == 1:
                    self.assertIn("漏列 AX-40-F", p.stdout)
                    self.assertIn("漏列 AX-60-F", p.stdout)

    def test_final_delivery_state(self):
        for row in CASE["expected"]:
            with self.subTest(row=row):
                output = row["delivery"]
                fact = None if output is None else dict(value=output, unit="type", basis="nominal",
                                                       source="模拟手册 p.2–3")
                candidate = dict(id=row["item"], facts={"end": fact}, state=row["state"],
                                 blockers=[] if row["state"]=="pass" else ["接口不符或待补证"])
                record = dict(mode="B", requirements={"end":dict(op="==",value="SMA905",
                              unit="type",guarantee=False)}, candidates=[candidate],
                              action="none", recommended=None, comparisons=[], power_checks=[], bom=[])
                validate(record)
                for other in {"pass", "pending", "fail"} - {row["state"]}:
                    candidate["state"] = other
                    with self.assertRaisesRegex(ValueError, "门槛应为"):
                        validate(record)
