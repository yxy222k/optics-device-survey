"""Check a B/C survey decision record and render its auditable summary. Python 3.9+."""
import argparse
import json
import operator
import sys
from decimal import Decimal, DecimalException, ROUND_HALF_UP, localcontext
from pathlib import Path

OPS = {">=": operator.ge, "<=": operator.le, "==": operator.eq}
BASES = ("guaranteed", "measured", "nominal", "typical", "estimated", "unknown")
STATES = {"pass": "通过", "pending": "待证", "fail": "淘汰", "skip": "未细审", "control": "仅对照"}
ACTIONS = {"order": "可下单", "quote": "先补证或询价", "trial": "先借测", "none": "暂不采购"}


def require(ok, why):
    if not ok:
        raise ValueError(why)


def label(x, name):
    require(isinstance(x, str) and x.strip() == x and x and x.casefold() not in ("?", "❓", "-", "待定", "未知", "缺失", "待询价", "需询价", "unknown", "n/a"),
            f"{name} 需要有效文本")
    require(all(c.isprintable() and c != "|" for c in x), f"{name} 含控制符或表格分隔符")
    return x


def obj(data, name, required, optional=""):
    require(isinstance(data, dict), f"{name} 应为对象")
    need = set(required.split())
    extra = set(data) - need - set(optional.split())
    require(not need - set(data), f"{name} 缺少 {sorted(need - set(data))}")
    require(not extra, f"{name} 未知字段 {sorted(extra)}")


def array(value, name):
    require(isinstance(value, list), f"{name} 应为数组")
    return value


def num(x, name, low=None, high=None):
    require(type(x) in (int, float, Decimal), f"{name} 需要数值")
    d = Decimal(str(x))
    require(d.is_finite() and abs(d.adjusted()) <= 100 and len(d.as_tuple().digits) <= 24,
            f"{name} 数值无效或超出精度范围")
    require((low is None or d >= low) and (high is None or d <= high), f"{name} 超出范围")
    return d


def rounded(x):
    return x.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def money(x, name):
    value = num(x, name, 0)
    require(value == rounded(value), f"{name} 最多两位小数")
    return value


def basis(fact, name):
    """A computed fact inherits the weakest evidence used to compute it."""
    b = fact["basis"]
    if b != "derived":
        require(b in BASES[:-1] and "calc" not in fact, f"{name} 证据类别错误")
        label(fact["source"], name + ".source")
        return b
    calc = fact.get("calc")
    obj(calc, name + ".calc", "formula inputs assumptions")
    label(calc["formula"], name + ".formula")
    label(calc["assumptions"], name + ".assumptions")
    require(array(calc["inputs"], name + ".inputs"), f"{name} 缺少反算输入")
    inputs = []
    for item in calc["inputs"]:
        obj(item, name + ".input", "name value unit basis source")
        label(item["name"], name)
        num(item["value"], name)
        label(item["unit"], name)
        inputs.append(basis(item, name))
    # Even guaranteed inputs do not guarantee that a model is conservative.
    return max(["nominal"] + inputs, key=BASES.index)


def assess(facts, requirements, candidate):
    require(isinstance(facts, dict) and facts.keys() == requirements.keys(),
            f"{candidate} 必须逐项列明所有门槛，未知填 null")
    results = []
    for key, req in requirements.items():
        name = f"{candidate}.{key}"
        f = facts[key]
        if f is None:
            results.append("pending")
            continue
        obj(f, name, "value unit basis source", "calc bound")
        label(f["source"], name + ".source")
        require(f["unit"] == req["unit"], f"{name} 单位不匹配")
        b = basis(f, name)
        if isinstance(req["value"], str):
            value = label(f["value"], name)
            threshold = req["value"]
        else:
            if key == "budget_cny":
                value = money(f["value"], name)
            else:
                value = num(f["value"], name, 0 if req["unit"] == "mW" else None)
            threshold = num(req["value"], name)
        bound = f.get("bound", "exact")
        require(bound in ("exact", "upper", "lower") and
                (bound == "exact" or not isinstance(value, str)), f"{name} 限值类型无效")
        op = req["op"]
        meets = OPS[op](value, threshold)
        if b in ("estimated", "typical"):
            result = "pending"
        elif bound != "exact":
            # Upper limits can disprove a minimum, never establish that it is met.
            proves_pass = (op, bound) in ((">=", "lower"), ("<=", "upper"))
            if op == "==" or proves_pass != meets:
                result = "pending"
            elif not meets:
                result = "fail"
            else:
                result = "pending" if req["guarantee"] and b != "guaranteed" else "pass"
        elif req["guarantee"] and b != "guaranteed":
            result = "pending"
        else:
            result = "pass" if meets else "fail"
        results.append(result)
    return "fail" if "fail" in results else "pending" if "pending" in results else "pass"


def score(candidate, weights):
    name = candidate["id"]
    scores = candidate.get("scores")
    require(weights and isinstance(scores, dict) and scores.keys() == weights.keys(),
            f"{name} 评分维度与权重不一致")
    total = Decimal(0)
    for key, item in scores.items():
        if item is None:
            continue  # Missing evidence scores zero; never renormalize the remaining weights.
        obj(item, f"{name}.{key}", "points source")
        label(item["source"], f"{name}.{key}.source")
        total += num(item["points"], key, 0, 5) * weights[key] / 100
    total = rounded(total)
    if "total" in candidate:
        require(num(candidate["total"], name) == total, f"{name} 加权总分应为 {total}")
    return total


def extra_checks(data, ids):
    lines = []
    for pair in array(data["comparisons"], "comparisons"):
        obj(pair, "comparison", "left right ratio")
        a, b = pair["left"], pair["right"]
        for p in (a, b):
            obj(p, "measurement", "id value band_nm plane unit conditions source")
            require(label(p["id"], "id") in ids, "比值中有未知候选")
            for field in ("plane", "unit", "conditions", "source"):
                label(p[field], field)
            band = array(p["band_nm"], "band_nm")
            require(len(band) == 2 and 0 < num(band[0], "band") <= num(band[1], "band"),
                    "波段无效")
        for field in ("band_nm", "plane", "unit", "conditions"):
            require(a[field] == b[field], f"倍数比较口径不一致 {field}")
        require(a["id"] != b["id"], "比值需要两个候选")
        denom = num(b["value"], "right", 0)
        require(denom > 0, "倍数分母必须为正")
        ratio = rounded(num(a["value"], "left", 0) / denom)
        require(num(pair["ratio"], "ratio") == ratio, f"倍数应为 {ratio}")
        lines.append(f"- {a['id']} / {b['id']} = {ratio}×（{a['band_nm'][0]}–{a['band_nm'][1]} nm，{a['plane']}，{a['unit']}，{a['conditions']}）")
    received_facts = {
        (c["id"], key): fact
        for c in data["candidates"] for key, fact in c.get("facts", {}).items()
        if fact is not None and data["requirements"][key].get("power_role") == "received"
    }
    for p in array(data["power_checks"], "power_checks"):
        obj(p, "power_check", "id band_mw received_mw efficiency", "fact")
        require(label(p["id"], "id") in ids, "功率核查中有未知候选")
        received = num(p["received_mw"], "received_mw", 0)
        fact = None
        if "fact" in p:
            key = (p["id"], label(p["fact"], "fact"))
            fact = received_facts.pop(key, None)
            require(fact, f"{key} 不是已填接收功率门槛或重复核查")
        if p["band_mw"] is None:
            require(p["efficiency"] is None and fact and fact["basis"] == "measured",
                    "源功率未知时仅允许绑定接收端实测事实，efficiency 填 null")
            limit = "源功率未知，未核能量上限"
        else:
            maximum = num(p["band_mw"], "band_mw", 0) * num(p["efficiency"], "efficiency", 0, 1)
            require(received <= maximum, f"{p['id']} 接收功率超过光源工作段上限 {maximum} mW")
            limit = f"能量上限 {maximum} mW"
        if fact:
            require(num(fact["value"], "value") == received, "接收功率与门槛数据不一致")
        lines.append(f"- {p['id']} 接收 {received} mW，{limit}")
    require(not received_facts, f"缺少接收功率核查 {sorted(received_facts)}")
    return lines


def check_bom(data):
    subtotal = Decimal(0)
    missing = []
    rec = data["recommended"]
    others = {c["id"] for c in data["candidates"] if c["id"] != rec}
    has_main = False
    items = array(data["bom"], "bom")
    for row in items:
        obj(row, "bom row", "item qty unit_cny", "source main_for")
        item = label(row["item"], "item")
        if "main_for" in row:
            require(label(row["main_for"], "main_for") == rec and item not in others,
                    "BOM 套件主件与推荐型号不一致")
        if data["action"] == "order":
            require(item not in others, "下单 BOM 不得包含其他候选型号")
        has_main = has_main or item == rec or "main_for" in row
        qty = num(row["qty"], "qty", 0)
        require(qty > 0 and qty == int(qty), "数量应为正整数")
        if row["unit_cny"] is None:
            missing.append(item)
        else:
            price = money(row["unit_cny"], item + " 单价")
            label(row.get("source"), item + ".source")
            subtotal += price * qty
    if "total_cny" in data:
        require(items and not missing, "含待询价项或空 BOM 不可报总价")
        require(num(data["total_cny"], "total_cny") == subtotal, f"BOM 总价应为 {subtotal}")
    if data["action"] == "order":
        require(items and not missing, "直接下单要求完整已核价 BOM")
        require(has_main, "下单 BOM 缺少推荐型号或明确归属的套件主件")
    if rec and "budget_cny" in data["requirements"]:
        candidate = next(c for c in data["candidates"] if c["id"] == rec)
        fact = candidate["facts"]["budget_cny"]
        require(fact.get("bound", "exact") == "exact", "推荐方案应填写整套含税确价")
        quoted = money(fact["value"], "budget_cny")
        ceiling = money(data["requirements"]["budget_cny"]["value"], "budget_cny")
        require(subtotal <= ceiling, "已核价 BOM 超出整套预算")
        require(subtotal <= quoted and (not items or missing or subtotal == quoted),
                "BOM 与推荐方案整套含税价格不一致")
    if not items:
        return "未列采购物料"
    if missing:
        return f"已核价小计 CNY {subtotal:.2f}，待询价 " + "、".join(missing)
    return f"已核价合计 CNY {subtotal:.2f}"


def validate(data):
    # Inputs have <=24 significant digits and adjusted exponents in [-100, 100].
    # Preserve products spanning decimal positions -246..201 through summation.
    with localcontext() as context:
        context.prec = 512
        return _validate(data)


def _validate(data):
    obj(data, "report", "mode requirements candidates action recommended comparisons power_checks bom",
        "weights total_cny")
    mode = data["mode"]
    require(mode in ("B", "C"), "mode 应为 B 或 C")
    reqs = data["requirements"]
    require(isinstance(reqs, dict) and reqs, "硬门槛不能为空")
    for key, req in reqs.items():
        label(key, "requirement")
        obj(req, key, "op value unit guarantee", "power_role")
        require(req["op"] in tuple(OPS) and type(req["guarantee"]) is bool, f"{key} 门槛无效")
        label(req["unit"], key)
        if req["unit"] == "mW":
            require(req.get("power_role") in ("received", "other"), f"{key} 须明确 power_role")
            num(req["value"], key, 0)
        else:
            require("power_role" not in req, f"{key} 仅 mW 门槛可设 power_role")
        if key == "budget_cny":
            require(req["unit"] == "CNY" and req["op"] == "<=", "budget_cny 须为 <= 且单位 CNY")
            money(req["value"], key)
        if isinstance(req["value"], str):
            require(req["op"] == "==", f"{key} 文本门槛只能比较相等")
            label(req["value"], key)
        else:
            num(req["value"], key)
    weights = data.get("weights", {})
    require(isinstance(weights, dict) and (mode == "C" or not weights), "仅 C 档可设权重")
    if weights:
        weights = {label(k, "weight"): num(v, k, 0, 100) for k, v in weights.items()}
        require(sum(weights.values()) == 100 and min(weights.values()) > 0, "正权重之和应为 100")
    candidates = array(data["candidates"], "candidates")
    require(mode != "B" or len(candidates) == 1, "B 档应有且仅有一个候选")
    states = {}
    lines = ["| 候选 | 门槛 | 加权分 | 阻断项或原因 |", "|---|---|---|---|"]
    for c in candidates:
        obj(c, "candidate", "id state blockers", "facts scores total")
        cid = label(c["id"], "candidate.id")
        require(cid not in states, f"重复候选 {cid}")
        state = c["state"]
        require(state in tuple(STATES), f"{cid} 状态无效")
        blockers = [label(x, cid) for x in array(c["blockers"], "blockers")]
        if state in ("skip", "control"):
            require(mode == "C" and "facts" not in c, "未细审或对照路线仅在 C 档单列原因")
        else:
            actual = assess(c.get("facts"), reqs, cid)
            require(state == actual, f"{cid} 门槛应为 {actual}")
        require(state == "pass" or blockers, f"{cid} 应列明原因或缺口")
        states[cid] = (state, blockers)
        if mode == "C" and state == "pass":
            total = score(c, weights)
        else:
            require("scores" not in c and "total" not in c, f"{cid} 不得打分")
            total = "—"
        lines.append(f"| {cid} | {STATES[state]} | {total} | {'；'.join(blockers) or '—'} |")
    action, rec = data["action"], data["recommended"]
    require(action in tuple(ACTIONS), "未知采购动作")
    if rec is not None:
        label(rec, "recommended")
        require(rec in states and states[rec][0] == "pass", "仅已过门槛的候选可推荐")
    if action == "order":
        require(rec is not None and not states[rec][1], "直接下单需要无阻断项的合格推荐")
    if action == "none":
        require(rec is None, "暂不采购时推荐应为空")
    if not any(s == "pass" for s, _ in states.values()):
        lines.append("\n**当前无已证合格候选。**")
    choice = f"推荐 {rec}。" if rec else "暂无推荐型号。"
    lines += ["", f"建议{ACTIONS[action]}。{choice}", "", check_bom(data)]
    lines.extend(extra_checks(data, states))
    return "\n".join(lines)


def unique(pairs):
    out = {}
    for k, v in pairs:
        require(k not in out, f"JSON 键重复 {k}")
        out[k] = v
    return out


def load(stream):
    return json.load(stream, parse_float=Decimal, parse_constant=Decimal, object_pairs_hook=unique)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("record", help="decision.json 或 - 从标准输入读取")
    path = parser.parse_args().record
    try:
        if path == "-":
            data = load(sys.stdin)
        else:
            with Path(path).open(encoding="utf-8") as f:
                data = load(f)
        print(validate(data))
        return 0
    except (ValueError, OSError, DecimalException, RecursionError) as exc:
        print(f"BLOCK {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
