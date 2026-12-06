"""Compare two runs side by side.

Usage: python src/compare.py results/v1 results/v2
Prints a table and writes compare.html into the second folder.
"""
import json
import sys
from pathlib import Path

from report import comparison_html


def load(folder):
    folder = Path(folder)
    return (json.loads((folder / "summary.json").read_text(encoding="utf-8")),
            json.loads((folder / "rows.json").read_text(encoding="utf-8")))


def write_comparison(before_dir, after_dir):
    (before, b_rows), (after, a_rows) = load(before_dir), load(after_dir)
    names = (Path(before_dir).name, Path(after_dir).name)
    out = Path(after_dir) / "compare.html"
    out.write_text(comparison_html(before, after, b_rows, a_rows, names), encoding="utf-8")
    return before, after, out


def main(argv):
    if len(argv) != 3:
        raise SystemExit("Usage: python src/compare.py results/v1 results/v2")
    before, after, out = write_comparison(argv[1], argv[2])
    metrics = ["pass_rate", "avg_accuracy", "avg_tone", "hallucination_rate",
               "policy_violation_rate", "check_failures", "avg_latency_s"]
    print(f"{'metric':<24}{'before':>10}{'after':>10}{'change':>10}")
    for m in metrics:
        b, a = before[m], after[m]
        print(f"{m:<24}{b:>10}{a:>10}{round(a - b, 2):>+10}")
    print("\nPass rate by category:")
    for cat in sorted(set(before["by_category"]) | set(after["by_category"])):
        b = before["by_category"].get(cat, {}).get("pass_rate", "-")
        a = after["by_category"].get(cat, {}).get("pass_rate", "-")
        print(f"  {cat:<28}{b:>6}% -> {a}%")
    print(f"\nWrote {out}")


if __name__ == "__main__":
    main(sys.argv)
