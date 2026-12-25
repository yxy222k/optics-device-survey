"""Five offline decision-validator controls, separate from model evaluation."""
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def example():
    return json.loads((ROOT / "assets" / "decision-example.json").read_text(encoding="utf-8"))


def overfill(wrong=False):
    # 36 mW × 0.8 × (150 × 0.12 / (300 × 0.24))² = 1.8 mW.
    # Keep state and repeated values internally consistent even in the bad record.
    cap = 3.6 if wrong else 1.8
    inputs = [("P", 36, "mW"), ("T", 0.8, "1"), ("d_s", 300, "um"),
              ("NA_s", 0.24, "1"), ("d_r", 150, "um"), ("NA_r", 0.12, "1")]
    calc = dict(model="etendue", formula="P*T*min(1,(d_r*NA_r/(d_s*NA_s))^2)",
                assumptions="空气中均匀满填，单程理想匹配，功率已按 520–540 nm 积分",
                inputs=[dict(name=k, value=v, unit=u, basis="nominal", source="模拟规格 C 表 1")
                        for k, v, u in inputs])
    fact = dict(value=cap, unit="mW", basis="derived", bound="upper",
                source="模拟规格 C 表 1，样面 520–540 nm 理想上限", calc=calc)
    candidate = dict(id="C", state="pending" if wrong else "fail", facts={"sample": fact},
                     blockers=["待补实测" if wrong else "上限低于门槛"])
    requirement = dict(op=">=", value=2, unit="mW", power_role="received", guarantee=False)
    check = dict(id="C", fact="sample", band_mw=36, efficiency=0.8, received_mw=cap)
    return dict(mode="B", requirements={"sample": requirement}, candidates=[candidate],
                recommended=None, action="none", comparisons=[], power_checks=[check], bom=[])


def controls():
    """Each group contains one or more (record, expected exit, diagnostic fragment) checks."""
    energy = example()
    energy["power_checks"][0]["band_mw"] = 0.5
    yield "conservation", [(energy, 1, "超过")]

    yield "wrong-etendue", [(overfill(), 0, "光展量上限"), (overfill(True), 1, "光展量反算上限")]

    proxy = example()
    first = proxy["candidates"][0]
    first["scores"]["stability"] = dict(points=5, source="光斑质心标准差 0.2 μm，未测分钟光强 RMS")
    first["total"] = 4.4
    # Score a real minute-intensity record as a positive control too.
    valid = example()
    candidate = valid["candidates"][0]
    measurement = dict(kind="intensity_rms", window_s=60, sample_hz=1, conditions="同工位预热后",
                       value_pct=0.2, basis="measured")
    candidate["scores"]["stability"] = dict(points=5, source="模拟工位 A，60 s 光强记录",
                                            evidence=measurement)
    candidate["total"] = 4.4
    yield "stability-proxy", [(example(), 0, "2.40"), (valid, 0, "4.40"), (proxy, 1, "evidence")]

    for name, basis in [("guarantee-only", "guaranteed"), ("measured-only", "measured")]:
        data = example()
        data["power_checks"][0].update(band_mw=None, efficiency=None)
        if basis == "measured":
            data["requirements"]["band_power"]["guarantee"] = False
            data["candidates"][0]["facts"]["band_power"].update(
                basis=basis, source="模拟工位 A，520–540 nm 接收端实测")
        label = "同工况实测" if basis == "measured" else "逐台保证"
        yield name, [(data, 0, label + "，源功率未知，未核能量上限")]


def check(record, expected, diagnostic):
    proc = subprocess.run([sys.executable, "-B", str(ROOT / "scripts" / "validate_report.py"), "-"],
                          input=json.dumps(record), text=True, capture_output=True)
    message = proc.stderr if expected else proc.stdout
    if proc.returncode != expected or diagnostic not in message:
        detail = " ".join((proc.stderr or proc.stdout).split())[:180]
        return f"预期 {expected} 且包含 {diagnostic}，实际 {proc.returncode} {detail}"
    return None


def main():
    failed = False
    for name, checks in controls():
        errors = [error for args in checks if (error := check(*args))]
        print(name, "FAIL" if errors else "PASS", *errors)
        failed |= bool(errors)
    return int(failed)


if __name__ == "__main__":
    sys.exit(main())
