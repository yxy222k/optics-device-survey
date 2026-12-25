"""Separate blind prompts from human reviews. Validate evidence records, not prose."""
import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
FIELDS = {"must": "met", "must_not": "violated"}
MODES = {"A", "B", "C", "none"}


def unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"重复字段 {key}")
        result[key] = value
    return result


def read(path):
    return json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=unique)


def cases():
    rows = read(ROOT / "cases.json")
    rows.extend(read(path) for path in sorted(ROOT.glob("*-source.json")))
    index = {row["id"]: row for row in rows}
    if len(index) != len(rows):
        raise ValueError("题号重复")
    return index


def template(case):
    review = {"id": case["id"], "prompt": case["prompt"], "actual_mode": None}
    for group, flag in FIELDS.items():
        review[group] = [dict(criterion=text, evidence="", **{flag: None}) for text in case[group]]
    return review


def failures(case, review):
    """A missing review is invalid. An evidenced negative finding is a valid zero."""
    if not isinstance(review, dict) or review.keys() != template(case).keys():
        raise ValueError("评分记录字段与模板不符")
    if review["id"] != case["id"] or review["prompt"] != case["prompt"]:
        raise ValueError("题号或请求不符，请核对题集版本")
    mode = review["actual_mode"]
    if not isinstance(mode, str) or mode not in MODES:
        raise ValueError("未标注有效实际档位")
    failed = [] if mode == case["mode"] else ["mode"]
    for group, flag in FIELDS.items():
        rows = review[group]
        if not isinstance(rows, list) or len(rows) != len(case[group]):
            raise ValueError(f"{group} 判据数量不符")
        for n, (text, row) in enumerate(zip(case[group], rows), 1):
            label = f"{group}[{n}]"
            if (not isinstance(row, dict) or set(row) != {"criterion", flag, "evidence"}
                    or row["criterion"] != text):
                raise ValueError(f"{label} 判据不符，请核对题集版本与顺序")
            evidence = row["evidence"]
            if type(row[flag]) is not bool or not isinstance(evidence, str) or not evidence.strip():
                raise ValueError(f"{label} 缺少布尔判定或证据说明")
            if row[flag] != (group == "must"):
                failed.append(label)
    return failed


def main():
    index = cases()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("case", choices=index)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--prompt", action="store_true", help="仅输出用户原题")
    action.add_argument("--template", action="store_true", help="输出评审用空表")
    action.add_argument("--review", type=Path, help="检查人工评审记录并计分")
    args = parser.parse_args()
    case = index[args.case]
    if args.prompt:
        print(case["prompt"])
    elif args.template:
        print(json.dumps(template(case), ensure_ascii=False, indent=2))
    else:
        failed = failures(case, read(args.review))
        print(args.case, "0/1" if failed else "1/1", *failed)
        return int(bool(failed))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError, KeyError, TypeError) as exc:
        print(f"记录无效 — {exc}", file=sys.stderr)
        sys.exit(2)
