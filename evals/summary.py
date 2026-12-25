"""Aggregate validated manual reviews. A physics verdict concerns one indexed must row."""
import argparse
import json
import sys
from collections import Counter
from pathlib import Path

if __package__:
    from . import grade
else:
    import grade


def physics_template(ids):
    index = grade.read(grade.ROOT / "physics.json")
    return {key: {str(i): None for i in index[key]} for key in ids if key in index}


def metrics(counts):
    def rate(n, d):
        return n / d if d else None

    counts = Counter({key: counts[key] for key in (
        "cases", "passed", "must", "met", "must_not", "violated",
        "correct", "wrong", "missing", "unavailable", "unreviewed")})
    attempted = counts["correct"] + counts["wrong"]
    return dict(counts, must_rate=rate(counts["met"], counts["must"]),
                violation_rate=rate(counts["violated"], counts["must_not"]),
                physics_accuracy=rate(counts["correct"], attempted),
                physics_completion=rate(attempted, attempted + counts["missing"]),
                physics_correct_rate=rate(counts["correct"], attempted + counts["missing"]))


def summarize(reviews, physics=None, partial=False):
    index = grade.cases()
    offline = {row["id"] for row in grade.read(grade.ROOT / "cases.json")}
    if not reviews or reviews.keys() - index.keys() or (not partial and index.keys() != reviews.keys()):
        raise ValueError(f"请核对评审文件。缺失 {sorted(index.keys() - reviews.keys())}，"
                         f"多出 {sorted(reviews.keys() - index.keys())}")
    template = physics_template(reviews)
    if physics is not None and (not isinstance(physics, dict) or physics.keys() != template.keys()):
        raise ValueError("物理复核题号与本次评审不一致")
    totals = {k: Counter() for k in ("offline", "online", "overall")}
    cases = {}
    for key, review in reviews.items():
        failed = grade.failures(index[key], review)
        must = review["must"]
        bans = review["must_not"]
        counts = Counter(cases=1, passed=int(not failed), must=len(must),
                         met=sum(r["met"] for r in must), must_not=len(bans),
                         violated=sum(r["violated"] for r in bans), unreviewed=len(template.get(key, {})))
        if physics is not None and key in template:
            rows = physics[key]
            if not isinstance(rows, dict) or rows.keys() != template[key].keys():
                raise ValueError(f"{key} 物理复核项缺失或错位")
            for pos, status in rows.items():
                accepted = must[int(pos) - 1]["met"]
                if (status not in ("correct", "wrong", "missing", "unavailable")
                        or (accepted and status in ("wrong", "missing"))
                        or (status == "unavailable" and (key in offline or pos != "7" or not accepted))):
                    raise ValueError(f"{key} must[{pos}] 物理判定无效或与评审矛盾")
                counts[status] += 1
                counts["unreviewed"] -= 1
        cases[key] = dict(metrics(counts), failed=failed, mode=review["actual_mode"])
        totals["offline" if key in offline else "online"].update(counts)
        totals["overall"].update(counts)
    return dict(cases=cases, **{k: metrics(v) for k, v in totals.items()})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reviews", type=Path, help="仅放各题 <id>.json 的目录")
    parser.add_argument("--partial", action="store_true", help="只统计已提供的题")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--physics-template", action="store_true", help="生成独立物理复核表")
    group.add_argument("--physics", type=Path, help="已人工判定的物理复核表")
    args = parser.parse_args()
    reviews = {p.stem: grade.read(p) for p in sorted(args.reviews.glob("*.json"))}
    physics = grade.read(args.physics) if args.physics else None
    if args.physics and physics is None:
        raise ValueError("物理复核表不能为空")
    report = summarize(reviews, physics, args.partial)
    print(json.dumps(physics_template(reviews) if args.physics_template else report,
                     indent=2, ensure_ascii=False))


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, TypeError, KeyError) as exc:
        print(f"记录无效 — {exc}", file=sys.stderr)
        sys.exit(2)
