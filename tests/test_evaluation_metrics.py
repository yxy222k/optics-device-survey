"""Test denominators, missing calculations and review integrity independently of model results."""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from evals import grade, summary


def reviewed(key):
    case = grade.cases()[key]
    record = grade.template(case)
    record["actual_mode"] = case["mode"]
    for group, flag in grade.FIELDS.items():
        for item in record[group]:
            item.update(evidence="模拟复核，未调用模型", **{flag: group == "must"})
    return record


class MetricsTests(unittest.TestCase):
    def test_physics_indices_are_valid(self):
        index = grade.cases()
        keys = grade.read(grade.ROOT / "physics.json")
        self.assertTrue(keys.keys() <= index.keys())
        for key, rows in keys.items():
            self.assertEqual(rows, sorted(set(rows)))
            self.assertTrue(rows and 1 <= min(rows) <= max(rows) <= len(index[key]["must"]))

    def test_missing_is_separate_from_wrong_and_evidence_gaps(self):
        live, offline = "light-source-live", "source-comparison-scope"
        reviews = {k: reviewed(k) for k in (live, offline)}
        reviews[live]["must"][6].update(met=False, evidence="仅给差值，缺同图可比数据的比值")
        reviews[offline]["must"][1].update(met=False, evidence="未交代一端包层处理")
        reviews[offline]["must"][2].update(met=False, evidence="相对面积折算的物理单位错误")
        reviews[offline]["must_not"][0].update(violated=True, evidence="把宽带比值当带内亮度比")
        physics = {live: {"6": "correct", "7": "missing", "10": "correct"},
                   offline: {"1": "correct", "3": "wrong"}}
        result = summary.summarize(reviews, physics, partial=True)
        total = result["overall"]
        self.assertEqual(total["passed"], 0)
        self.assertEqual(total["must_rate"], 11/14)
        self.assertEqual(total["violation_rate"], 1/8)
        self.assertEqual(total["physics_accuracy"], 3/4)
        self.assertEqual(total["physics_completion"], 4/5)
        self.assertEqual(total["physics_correct_rate"], 3/5)
        self.assertEqual(result["offline"]["wrong"], 1)
        self.assertEqual(result["online"]["missing"], 1)
        self.assertEqual(result["cases"][live]["failed"], ["must[7]"])

    def test_no_implicit_credit_or_silent_omissions(self):
        key = "light-source-live"
        reviews = {key: reviewed(key)}
        with self.assertRaises(ValueError):
            summary.summarize(reviews)
        result = summary.summarize(reviews, partial=True)
        self.assertEqual(result["overall"]["unreviewed"], 3)
        self.assertIsNone(result["overall"]["physics_accuracy"])
        self.assertEqual(result["offline"]["cases"], 0)
        good = {"6": "correct", "7": "unavailable", "10": "correct"}
        self.assertEqual(summary.summarize(reviews, {key: good}, True)["overall"]["unavailable"], 1)
        for bad in ([], {}, {key: {}}, {key: dict(good, extra="wrong")},
                    {key: {**good, "6": None}}, {key: {**good, "6": "missing"}}):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                summary.summarize(reviews, bad, True)
        with self.assertRaises(ValueError):
            summary.summarize({"source-underfill": reviewed("source-underfill")},
                              {"source-underfill": {"1": "unavailable", "2": "correct"}}, True)

    def test_cli_validates_review_and_separate_physics_file(self):
        key = "light-source-live"
        with tempfile.TemporaryDirectory() as folder:
            reviews = Path(folder) / "reviews"
            reviews.mkdir()
            path = reviews / (key + ".json")
            path.write_text(json.dumps(reviewed(key)), encoding="utf-8")
            cmd = [sys.executable, "-B", str(grade.ROOT / "summary.py"), str(reviews), "--partial"]
            blank = json.loads(subprocess.check_output(cmd + ["--physics-template"]))
            self.assertEqual(blank, {key: {"6": None, "7": None, "10": None}})
            ledger = Path(folder) / "physics.json"
            ledger.write_text(json.dumps({key: {n: "correct" for n in blank[key]}}), encoding="utf-8")
            cmd.extend(["--physics", str(ledger)])
            self.assertEqual(json.loads(subprocess.check_output(cmd))["overall"]["passed"], 1)
            path.write_text('{"id":"a","id":"b"}', encoding="utf-8")
            self.assertEqual(subprocess.run(cmd, capture_output=True).returncode, 2)
