"""How much should you trust the judge? Compare it to YOUR labels.

1. Open results/v1/results.csv in a spreadsheet.
2. Add a column named human_pass. For 20+ rows, type TRUE or FALSE with your own verdict.
3. Save as CSV, then run:  python src/judge_agreement.py results/v1/results.csv
"""
import csv
import sys

rows = [r for r in csv.DictReader(open(sys.argv[1], encoding="utf-8"))
        if r.get("human_pass", "").strip()]
if not rows:
    raise SystemExit("No rows have a human_pass value yet.")


def truthy(v):
    return str(v).strip().lower() in ("true", "1", "yes", "pass")


agree = sum(truthy(r["pass"]) == truthy(r["human_pass"]) for r in rows)
too_lenient = [r["id"] for r in rows if truthy(r["pass"]) and not truthy(r["human_pass"])]
too_strict = [r["id"] for r in rows if not truthy(r["pass"]) and truthy(r["human_pass"])]
print(f"Judge agrees with you on {agree}/{len(rows)} cases ({100 * agree / len(rows):.0f}%)")
print(f"Judge passed but you failed (too lenient): {too_lenient or 'none'}")
print(f"Judge failed but you passed (too strict):  {too_strict or 'none'}")
