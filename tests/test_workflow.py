"""Exercise numerical outputs and decision checks together, without model calls."""
import json
import unittest
from pathlib import Path

from scripts import optics
from scripts.validate_report import validate

ROOT = Path(__file__).resolve().parents[1]


def derived(value, unit, formula, assumptions, inputs, **extra):
    return dict(value=value, unit=unit, basis="derived", source="模拟规格表",
                calc=dict(formula=formula, assumptions=assumptions, inputs=[
                    dict(name=name, value=x, unit=u, basis="nominal", source="模拟规格表")
                    for name, x, u in inputs]), **extra)


class WorkflowTests(unittest.TestCase):
    def test_eh11_budget_reversal(self):
        inputs = dict(diameter_um=3, depth_um=16, wavelength_um=0.6, wall_index=3.9)
        result = optics.eh11(**inputs)
        self.assertLess(result["one_way_loss_db"], 7)
        self.assertGreater(result["round_trip_loss_db"], 7)
        loss = derived(result["round_trip_loss_db"], "dB", "40*alpha*h/ln(10)",
                       "EH11 propagation only", [(k, v, "um" if k.endswith("_um") else "1")
                                                 for k, v in inputs.items()])
        candidate = dict(id="hole", state="fail", blockers=["往返损耗超过 7 dB"], facts={"loss": loss})
        data = dict(mode="B", requirements={"loss": dict(op="<=", value=7, unit="dB", guarantee=False)},
                    candidates=[candidate], action="none", recommended=None,
                    comparisons=[], power_checks=[], bom=[])
        self.assertIn("无已证合格", validate(data))
        candidate.update(state="pass", blockers=[])
        with self.assertRaisesRegex(ValueError, "fail"):
            validate(data)

    def test_two_sources_neither_qualified(self):
        data = dict(mode="C", requirements={"sample": dict(op=">=", value=3, unit="mW",
                                                            power_role="received", guarantee=False)},
                    candidates=[], action="trial", recommended=None, comparisons=[], power_checks=[], bom=[])
        for name, d, na, power, expected, state in [
                ("L80", 400, 0.2, 80, 2.5, "fail"), ("L8", 200, 0.1, 8, 4, "pending")]:
            result = optics.etendue(d, na, 200, 0.1, power, 40, 1, 0.5)
            cap = result["received_max_mw"]
            self.assertAlmostEqual(cap, expected)
            fact = derived(cap, "mW", "P * eta * min(1, Gr/Gs)", "uniform fill 520-560 nm",
                           [("P", power, "mW"), ("eta", 0.5, "1"),
                            ("Gr", result["receiver_mm2_sr"], "mm2 sr"),
                            ("Gs", result["source_mm2_sr"], "mm2 sr")], bound="upper")
            data["candidates"].append(dict(id=name, state=state, blockers=["仅有上限"],
                                           facts={"sample": fact}))
            data["power_checks"].append(dict(id=name, fact="sample", band_mw=power,
                                             received_mw=cap, efficiency=0.5))
        summary = validate(data)
        self.assertIn("L80 | 淘汰", summary)
        self.assertIn("L8 | 待证", summary)
        self.assertIn("无已证合格", summary)

    def test_isolated_case_set(self):
        cases = json.loads((ROOT / "evals" / "cases.json").read_text(encoding="utf-8"))
        self.assertGreaterEqual(len(cases), 12)
        self.assertEqual(len(cases), len({c["id"] for c in cases}))
        self.assertEqual({c["mode"] for c in cases}, {"A", "B", "C", "none"})
        for c in cases:
            with self.subTest(case=c["id"]):
                self.assertTrue(c["prompt"].strip())
                for key in ("must", "must_not"):
                    self.assertIsInstance(c[key], list)
                    self.assertTrue(c[key] and all(x.strip() for x in c[key]))

    def test_runtime_references(self):
        import re
        for path in [ROOT / "SKILL.md", *(ROOT / "references").glob("*.md")]:
            for ref in re.findall(r"\]\(([^)]+)\)", path.read_text(encoding="utf-8")):
                if not ref.startswith(("#", "https://", "http://")):
                    self.assertTrue((path.parent / ref.split("#")[0]).is_file(), ref)
        for cli in ("optics.py", "validate_report.py"):
            self.assertTrue((ROOT / "scripts" / cli).is_file())
