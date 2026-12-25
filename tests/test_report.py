import io
import json
import subprocess
import sys
import unittest
from copy import deepcopy
from decimal import Decimal, getcontext
from pathlib import Path

from scripts.validate_report import load, validate

ROOT = Path(__file__).resolve().parents[1]


def record(name="example"):
    return json.loads((ROOT / "assets" / f"decision-{name}.json").read_text(encoding="utf-8"))


class DecisionTests(unittest.TestCase):
    def setUp(self):
        self.data = record()
        self.a, self.b = self.data["candidates"]

    def blocked(self, message):
        with self.assertRaisesRegex(ValueError, message):
            validate(self.data)

    def test_summary(self):
        result = validate(self.data)
        self.assertIn("Demo-A | 通过 | 2.40", result)
        self.assertIn("Demo-B | 待证 | —", result)
        self.assertIn("已核价小计 CNY 6000.00", result)
        self.assertNotIn("合计", result)

    def test_none_qualified(self):
        self.data["candidates"] = [self.b]
        self.data.update(recommended=None, action="none", bom=[])
        self.data["power_checks"].pop(0)
        self.assertIn("无已证合格", validate(self.data))
        self.data["candidates"] = []
        self.data["power_checks"] = []
        self.assertIn("无已证合格", validate(self.data))

    def test_pending_cannot_be_promoted(self):
        for basis in ("typical", "estimated", "nominal", "measured"):
            self.a["facts"]["band_power"]["basis"] = basis
            self.blocked("pending")
        self.a["facts"]["band_power"] = None
        self.blocked("pending")

    def test_unfavorable_numeric_and_interface(self):
        check = self.data["power_checks"][0]
        power = self.a["facts"]["band_power"]
        check["received_mw"] = power["value"] = 0.4
        validate(self.data)
        check["received_mw"] = power["value"] = 0.39
        self.blocked("fail")
        self.data["requirements"]["band_power"]["op"] = "<="
        validate(self.data)
        self.a["facts"]["interface"]["value"] = "FC"
        self.blocked("fail")

    def test_reject_reentry(self):
        self.b.update(state="fail", scores=self.a["scores"])
        self.b["facts"]["interface"]["value"] = "FC"
        self.blocked("不得打分")
        del self.b["scores"]
        self.data["recommended"] = self.b["id"]
        self.blocked("仅已过门槛")

    def test_skip_and_control(self):
        self.data["power_checks"].pop()
        for state in ("skip", "control"):
            self.data["candidates"][1] = dict(id="Demo-B", state=state, blockers=["仅作对照"])
            validate(self.data)
            self.data["candidates"][1]["total"] = 1
            self.blocked("不得打分")

    def test_missing_gate_and_unit(self):
        self.a["facts"]["band_power"]["unit"] = "W"
        self.blocked("单位")
        del self.a["facts"]["band_power"]
        self.blocked("逐项")

    def test_derived(self):
        self.data = record("pending")
        self.assertIn("无已证合格", validate(self.data))
        fact = self.data["candidates"][0]["facts"]["power"]
        calc = fact.pop("calc")
        self.blocked("calc")
        fact["calc"] = calc
        calc["inputs"] = []
        self.blocked("反算输入")

    def test_weak_input_cannot_be_laundered(self):
        self.data = record("pending")
        self.data["requirements"]["power"]["guarantee"] = False
        self.data["candidates"][0]["state"] = "pass"
        self.blocked("pending")
        self.data["candidates"][0]["facts"]["power"]["calc"]["inputs"][0]["basis"] = "measured"
        validate(self.data)

    def test_decision_and_order(self):
        self.data["action"] = "order"
        self.blocked("核价")
        self.data["bom"][1].update(unit_cny=19.95, source="报价 S2")
        self.data["total_cny"] = 6039.90
        self.assertIn("合计 CNY 6039.90", validate(self.data))
        self.a["blockers"].append("合同待确认")
        self.blocked("阻断")
        self.data["recommended"] = None
        self.blocked("阻断")

    def test_bom(self):
        self.data["total_cny"] = 6000
        self.blocked("不可报总价")
        self.data["bom"][1].update(unit_cny=10, source="模拟报价")
        self.blocked("6020")
        self.data["bom"][1]["qty"] = 0.5
        self.blocked("正整数")

    def test_order_requires_recommended_main_item(self):
        self.data["action"] = "order"
        self.data["bom"].pop()
        row = self.data["bom"][0]
        row["item"] = "Demo-B"
        self.blocked("其他候选")
        row["main_for"] = "Demo-A"
        self.blocked("推荐型号")
        row["item"] = "Kit-001"
        row["main_for"] = "Demo-B"
        self.blocked("推荐型号")
        del row["main_for"]
        self.blocked("主件")
        row["main_for"] = "Demo-A"
        self.assertIn("可下单", validate(self.data))
        self.data["bom"].append(dict(item="Demo-B", qty=1, unit_cny=50, source="B"))
        self.blocked("其他候选")

    def test_whole_system_budget(self):
        req = dict(op="<=", value=6040, unit="CNY", guarantee=True)
        self.data["requirements"]["budget_cny"] = req
        self.a["facts"]["budget_cny"] = dict(value=6040, unit="CNY", basis="guaranteed",
                                             source="含税套装报价 A")
        self.b["facts"]["budget_cny"] = None
        self.data["action"] = "order"
        cable = self.data["bom"][1]
        cable.update(unit_cny=20, source="线缆含税报价")
        self.assertIn("合计 CNY 6040.00", validate(self.data))
        cable["unit_cny"] = 20.01
        self.blocked("超出整套预算")
        cable["unit_cny"] = 19.99
        self.blocked("整套含税价格不一致")
        cable["unit_cny"] = 20
        req["op"] = ">="
        self.blocked("budget_cny")
        req.update(op="<=", unit="USD")
        self.blocked("budget_cny")
        req.update(unit="CNY", value=6039.99)
        self.blocked("fail")

    def test_score_rounds_only_at_end(self):
        precision = getcontext().prec
        self.data["weights"] = dict(margin=Decimal("49.999999999999999"),
                                    stability=Decimal("50.000000000000001"))
        self.a["scores"] = dict(margin=dict(points=Decimal("1.0050000000000001"), source="A"),
                                stability=dict(points=Decimal("1.0049999999999999"), source="B",
                                    evidence=dict(kind="intensity_rms", window_s=60, sample_hz=1,
                                                  value_pct=0.3, basis="measured", conditions="工位 A")))
        self.a["total"] = 1
        self.assertIn("通过 | 1.00", validate(self.data))
        self.assertEqual(getcontext().prec, precision)

    def test_unknown_score_and_arithmetic(self):
        self.a["scores"]["stability"] = {"points": 5, "source": "❓"}
        self.blocked("source")
        self.a["scores"]["stability"] = None
        self.a["total"] = 4.4
        self.blocked("2.40")
        self.data["weights"]["margin"] = 61
        self.blocked("100")

    def test_ratios(self):
        a = dict(id="Demo-A", band_nm=[500, 700], plane="接收端", unit="mW",
                 conditions="NA 0.22 典型值", value=2, source="A1")
        b = dict(a, id="Demo-B", value=1.5, source="B1")
        pair = dict(left=a, right=b, ratio=1.33)
        self.data["comparisons"] = [pair]
        self.assertIn("1.33×", validate(self.data))
        for field, value in dict(band_nm=[240, 1200], plane="裸源", unit="µW", conditions="额定").items():
            pair["right"] = dict(b, **{field: value})
            self.blocked("口径不一致")
        pair.update(right=b, ratio=5.6)
        self.blocked("倍数应为")
        b["value"] = 0
        self.blocked("分母")

    def test_energy_check(self):
        self.data["power_checks"][0]["received_mw"] = 0.61
        self.blocked("超过")
        self.data["power_checks"][0]["efficiency"] = 1.01
        self.blocked("超出范围")

    def test_energy_product_is_not_rounded_up(self):
        self.a["facts"]["band_power"]["value"] = 0.5
        self.data["power_checks"][0].update(received_mw=0.5, band_mw=Decimal("0.50000000000000005"),
                                            efficiency=Decimal("0.9999999999999999"))
        self.blocked("超过")

    def test_missing_or_duplicated_power_binding(self):
        check = self.data["power_checks"][0]
        del check["fact"]
        check.update(band_mw=0.25, received_mw=0.2)
        self.blocked("缺少接收功率核查")
        self.data["power_checks"].pop(0)
        self.blocked("缺少接收功率核查")
        self.a["facts"]["band_power"] = None
        self.a.pop("scores")
        self.a.pop("total")
        self.a.update(state="pending", blockers=["待测"])
        self.data["recommended"] = None
        validate(self.data)
        self.data["power_checks"].append(dict(check, fact="band_power"))
        self.blocked("接收功率门槛")
        self.data["power_checks"][1] = deepcopy(self.data["power_checks"][0])
        self.blocked("重复核查")

    def test_power_roles_and_auxiliary_checks(self):
        req = self.data["requirements"]["band_power"]
        del req["power_role"]
        self.blocked("power_role")
        req["power_role"] = "other"
        self.blocked("接收功率门槛")
        for p in self.data["power_checks"]:
            del p["fact"]
        validate(self.data)
        self.data["power_checks"] = []
        validate(self.data)
        self.data["requirements"]["interface"]["power_role"] = "received"
        self.blocked("仅 mW")

    def test_receiver_measurement_without_source(self):
        check = self.data["power_checks"][0]
        check.update(band_mw=None, efficiency=None)
        self.assertIn("逐台保证，源功率未知，未核能量上限", validate(self.data))
        self.a["facts"]["band_power"]["basis"] = "measured"
        self.blocked("pending")
        self.data["requirements"]["band_power"]["guarantee"] = False
        self.assertIn("源功率未知，未核能量上限", validate(self.data))
        check["efficiency"] = 1
        self.blocked("实测")
        check["efficiency"] = None
        check["received_mw"] = 0.7
        self.blocked("门槛数据")

    def test_unverified_energy_and_guarantee_only(self):
        self.data["power_checks"][0].update(band_mw=None, efficiency=None)
        self.data["action"] = "order"
        self.data["bom"][1].update(unit_cny=12, source="报价 B")
        self.blocked("未核能量")
        self.data["action"] = "trial"
        validate(self.data)
        self.data["power_checks"][1].update(band_mw=None, efficiency=None)
        self.blocked("实测或逐台保证")

    def test_metric_evidence_must_match(self):
        spec = dict(kind="intensity_rms", window_s=60, sample_hz=1, conditions="同一工位")
        self.data["score_metrics"] = {"stability": spec}
        evidence = dict(spec, basis="measured", value_pct=0.3)
        item = dict(points=5, source="工位记录 B", evidence=evidence)
        self.a["scores"]["stability"] = item
        self.a["total"] = 4.4
        validate(self.data)
        for k, v in [("kind", "centroid"), ("kind", "hourly_drift"), ("window_s", 3600),
                     ("sample_hz", 0), ("sample_hz", 2), ("value_pct", -0.1),
                     ("conditions", "另一个工位"), ("basis", "typical")]:
            with self.subTest(field=k, value=v), self.assertRaises(ValueError):
                item["evidence"] = dict(evidence, **{k: v})
                validate(self.data)
        self.data["score_metrics"] = {"stability": dict(spec, window_s=30)}
        item["evidence"] = dict(evidence, window_s=30)
        self.blocked("60 s")

    def test_auxiliary_geometry(self):
        pc = self.data["power_checks"][0]
        pc["geometry"] = dict(source_diameter_um=100, source_na=0.15,
                              receiver_diameter_um=200, receiver_na=0.2)
        self.assertIn("光展量上限", validate(self.data))
        pc["geometry"]["receiver_na"] = 0.025
        self.blocked("光展量")
        pc["geometry"]["receiver_na"] = 1.1
        self.blocked("NA")

    def test_model_units_binding_and_legacy(self):
        self.data = record("etendue")
        fact = self.data["candidates"][0]["facts"]["sample"]
        calc = fact["calc"]
        calc.pop("model")
        params = {x["name"]: x for x in calc["inputs"]}
        params["d_s"].update(value=0.3, unit="mm")
        self.assertIn("光展量上限 1.8", validate(self.data))
        calc["model"] = "etendue"
        for key, field, value in [("d_s", "unit", "m"), ("d_r", "name", "d_s"),
                                  ("T", "value", 0.9), ("P", "value", 35),
                                  ("NA_r", "value", 0.1), ("d_r", "value", -1)]:
            with self.subTest(key=key, field=field):
                old = params[key][field]
                params[key][field] = value
                self.blocked("光展量|直径")
                params[key][field] = old
        calc["model"] = "other"
        self.blocked("模型")

    def test_decimal_boundary_cannot_change_state(self):
        self.data = record("etendue")
        c = self.data["candidates"][0]
        c.update(state="pass", blockers=[])
        self.data["requirements"]["sample"].update(op="<=", value=1.8)
        validate(self.data)
        # Rounding 1.80000000000005 down would falsely qualify the item.
        check = self.data["power_checks"][0]
        check["band_mw"] = Decimal("36.000000000001")
        c["facts"]["sample"]["calc"]["inputs"][0]["value"] = check["band_mw"]
        self.blocked("临界值")

    def test_unverified_source_cannot_authorize_order(self):
        self.data["action"] = "order"
        self.data["bom"][1].update(unit_cny=32, source="待询价")
        self.blocked("source")

    def test_schema(self):
        for field, value in (("mode", "A"), ("action", "buy"), ("extra", {}), ("requirements", {})):
            with self.assertRaises(ValueError):
                validate(dict(self.data, **{field: value}))
        self.data["candidates"].append(deepcopy(self.a))
        self.blocked("重复")
        with self.assertRaises(ValueError):
            load(io.StringIO('{"a": 1, "a": 2}'))

    def test_bad_number(self):
        for x in (True, float("nan"), float("inf"), "3", [], {}):
            self.a["facts"]["band_power"]["value"] = x
            self.blocked("数值")

    def test_cli_stdin(self):
        for content, code in [(json.dumps(self.data), 0), ("{", 1), ("null", 1), ("{}", 1)]:
            proc = subprocess.run([sys.executable, str(ROOT / "scripts" / "validate_report.py"), "-"],
                                  input=content, capture_output=True, text=True)
            self.assertEqual(proc.returncode, code, proc.stderr)
            self.assertEqual("BLOCK" in proc.stderr, bool(code))
            if code:
                self.assertEqual(proc.stdout, "")


class BoundTests(unittest.TestCase):
    def test_bound_truth_table(self):
        from scripts.validate_report import assess
        for op, bound, below, above in [
            (">=", "upper", "fail", "pending"), (">=", "lower", "pending", "pass"),
            ("<=", "upper", "pass", "pending"), ("<=", "lower", "pending", "fail")
        ]:
            req = {"power": dict(value=3, op=op, unit="mW", guarantee=False)}
            for value, state in [(2, below), (4, above)]:
                fact = dict(value=value, unit="mW", basis="nominal", source="test", bound=bound)
                self.assertEqual(assess({"power": fact}, req, "test"), state)

    def test_fact_connection(self):
        d = record()
        d["power_checks"][0].update(fact="band_power", received_mw=0.5)
        with self.assertRaisesRegex(ValueError, "门槛数据"):
            validate(d)


if __name__ == "__main__":
    unittest.main()
