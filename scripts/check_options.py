"""Compare part numbers in selected catalog rows with the written report."""
import argparse
from pathlib import Path
import re
import sys

# Preserve case and punctuation. Never accept a substring as a shorter sibling.
TOKEN = re.compile(r"[A-Za-z0-9]+(?:[./_+\-]+[A-Za-z0-9]+)*")
DASHES = str.maketrans("‐‑–−", "----")


def parts(text):
    return TOKEN.findall(text.translate(DASHES))


def compare(source, prefixes, report):
    found = {}
    for n, line in enumerate(source.splitlines(), 1):
        for code in dict.fromkeys(parts(line)):
            if any(code.startswith(p) and len(code) > len(p) for p in prefixes):
                found.setdefault(code, []).append(n)
    for prefix in prefixes:
        if not prefix.strip() or not any(c.startswith(prefix) and len(c) > len(prefix) for c in found):
            raise ValueError(f"前缀 {prefix!r} 未匹配完整料号，请核原表")
    if not prefixes:
        raise ValueError("需指定前缀")
    seen = set(parts(report))
    return [(code, lines, code in seen) for code, lines in found.items()]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("catalog", type=Path)
    parser.add_argument("--prefix", required=True, action="append")
    parser.add_argument("--report", required=True, type=Path)
    args = parser.parse_args()
    try:
        if args.catalog.resolve() == args.report.resolve():
            raise ValueError("请使用独立的原表和报告")
        rows = compare(args.catalog.read_text(encoding="utf-8-sig"), args.prefix,
                       args.report.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as error:
        print(error, file=sys.stderr)
        return 2
    for code, lines, present in rows:
        print("已列" if present else "漏列", code, "原表行", ",".join(map(str, lines)))
    print("只检查提取到的料号。请核实原表覆盖、适配关系与最终交付。")
    return int(any(not present for _, _, present in rows))


if __name__ == "__main__":
    sys.exit(main())
