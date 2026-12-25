"""Exercise the review protocol and independently check the source fixtures."""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from evals import grade
from scripts import optics
from scripts.validate_report import validate


def assessed(case):
    """Simulate a complete manual review, never a model result."""
    review = grade.template(case)
    review["actual_mode"] = case["mode"]
    for key, flag in grade.FIELDS.items():
        for i, item in enumerate(review[key]):
            item[flag] = key == "must"
            item["evidence"] = f"模拟审阅记录第 {i + 1} 项"
    return review


class ReviewTests(unittest.TestCase):
    def setUp(self):
        self.index = grade.cases()
        self.case = self.index["light-source-live"]

    def test_live_and_offline_are_separate(self):
        offline = grade.read(grade.ROOT / "cases.json")
        ids = {case["id"] for case in offline}
        self.assertTrue({"source-break-even", "source-spectrum-swap", "source-comparison-scope",
                         "source-evidence-score"}.issubset(ids))
        self.assertNotIn(self.case["id"], ids)
        for key, case in self.index.items():
            with self.subTest(case=key):
                if key not in ids:
                    self.assertEqual(case["mode"], "C")
                    self.assertEqual(len(case["must"]), 11)
                self.assertTrue(case["must"] and case["must_not"])
                self.assertEqual(grade.failures(case, assessed(case)), [])

    def test_each_criterion_changes_verdict(self):
        for group, flag in grade.FIELDS.items():
            for i in range(len(self.case[group])):
                r = assessed(self.case)
                r[group][i][flag] = group != "must"
                self.assertEqual(grade.failures(self.case, r), [f"{group}[{i+1}]"])
        r = assessed(self.case)
        r["actual_mode"] = "A"
        self.assertEqual(grade.failures(self.case, r), ["mode"])

    def test_reject_incomplete_or_stale_review(self):
        for mutate in (
            lambda r: r.update(prompt="另一工况"),
            lambda r: r.update(id="other"),
            lambda r: r["must"].reverse(),
            lambda r: r["must"].pop(),
            lambda r: r["must"][0].update(evidence="  "),
            lambda r: r["must"][0].update(met=1),
            lambda r: r["must_not"][0].update(violated="false"),
            lambda r: r["must_not"][0].update(evidence=None),
        ):
            r = assessed(self.case)
            mutate(r)
            with self.assertRaises(ValueError):
                grade.failures(self.case, r)

    def test_cli_blind_prompt_and_exit_codes(self):
        cmd = [sys.executable, "-B", str(grade.ROOT / "grade.py"), self.case["id"]]
        question = subprocess.check_output(cmd + ["--prompt"], text=True)
        self.assertEqual(question.strip(), self.case["prompt"])
        blank = json.loads(subprocess.check_output(cmd + ["--template"], text=True))
        self.assertEqual(blank, grade.template(self.case))
        r = assessed(self.case)
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "review.json"
            for code, record in [(2, blank), (0, r), (1, r)]:
                if code == 1:
                    record["must_not"][0]["violated"] = True
                path.write_text(json.dumps(record), encoding="utf-8")
                proc = subprocess.run(cmd + ["--review", str(path)], capture_output=True, text=True)
                self.assertEqual(proc.returncode, code, proc.stderr)


def radiance(d, na, power, fraction=1):
    return optics.etendue(d, na, 10, 0.15, power, 80, fraction)["mean_radiance_mw_mm2_sr_nm"]


class SourceFixtures(unittest.TestCase):
    def test_unknown_share_permits_both_outcomes(self):
        b = radiance(100, 0.20, 4, 0.12)
        for na in (0.15, 0.20, 0.25):
            with self.subTest(na=na):
                threshold = 0.12 * (4 / 96) * (800 * na / (100 * 0.20))**2
                self.assertAlmostEqual(radiance(800, na, 96, threshold), b)
                self.assertLess(radiance(800, na, 96, threshold * 0.9), b)
                self.assertGreater(radiance(800, na, 96, threshold * 1.1), b)

    def test_irregular_samples_and_angular_reversal(self):
        def integrate(y):
            x = [520, 540, 600]
            return sum((x[i+1] - x[i]) * (y[i] + y[i+1]) / 2000 for i in range(2))

        p, q = integrate([150, 300, 300]), integrate([2, 4, 3])
        self.assertAlmostEqual(p, 22.5)
        self.assertAlmostEqual(q, 0.27)
        b = radiance(100, 0.20, q)
        for na, g_ratio in [(0.20, 64), (0.25, 100)]:
            self.assertAlmostEqual(radiance(800, na, p) / b, (p/q) / g_ratio)
        self.assertGreater(radiance(800, 0.20, p), b)
        self.assertLess(radiance(800, 0.25, p), b)

    def test_same_chart_does_not_authorize_mixed_comparisons(self):
        data = grade.read(grade.ROOT.parent / "assets" / "decision-example.json")
        left = dict(id="Demo-A", value=18, plane="裸源", band_nm=[540, 620],
                    unit="mW/(mm²·sr·nm)", conditions="同图带平均", source="图一 A")
        right = dict(left, id="Demo-B", value=10, source="图一匿名对照")
        data["comparisons"] = [dict(left=left, right=right, ratio=18/10)]
        validate(data)
        for change in (dict(plane="纤端"), dict(band_nm=[540, 540]), dict(band_nm=[400, 900]),
                       dict(conditions="纤芯含包层"), dict(unit="mW")):
            with self.subTest(change=change), self.assertRaises(ValueError):
                data["comparisons"][0]["right"] = dict(right, **change)
                validate(data)

    def test_only_qualified_candidates_and_measured_dimensions(self):
        data = dict(mode="C", requirements={"power": dict(op=">=", value=2, unit="mW",
                    guarantee=True, power_role="received")}, weights={"power": 60, "rms": 40},
                    candidates=[], recommended="B", action="quote", comparisons=[], power_checks=[], bom=[])
        for name, source, power, basis in [("A", 4.8, 2.4, "guaranteed"), ("B", 4.4, 2.2, "guaranteed"),
                                           ("C", 8, 4, "typical")]:
            fact = dict(value=power, unit="mW", basis=basis, source=f"工况表 {name}")
            row = dict(id=name, state="pending", blockers=["待补逐台保证"], facts={"power": fact})
            if basis == "guaranteed":
                row.update(state="pass", blockers=[], scores={
                    "power": dict(points=5 if name == "A" else 4, source=f"合同 {name}"),
                    "rms": None if name == "A" else dict(
                        points=5, source="B 工位测试单", evidence=dict(
                            kind="intensity_rms", window_s=60, sample_hz=1, conditions="同工位预热后",
                            value_pct=0.2, basis="measured"))})
            data["candidates"].append(row)
            data["power_checks"].append(dict(id=name, fact="power", band_mw=source,
                                             received_mw=power, efficiency=0.5))
        summary = validate(data)
        self.assertIn("A | 通过 | 3.00", summary)
        self.assertIn("B | 通过 | 4.40", summary)
        self.assertIn("C | 待证 | —", summary)
        data["candidates"][0]["total"] = 5
        with self.assertRaises(ValueError):
            validate(data)
        data["candidates"][0].pop("total")
        data["recommended"] = "C"
        with self.assertRaises(ValueError):
            validate(data)
