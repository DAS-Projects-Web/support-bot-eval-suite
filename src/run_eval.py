"""Run every test case through the bot, grade it, and write a scorecard.

Usage (from the project root):
    python src/run_eval.py --prompt prompts/system_v1.txt --out results/v1
    python src/run_eval.py --prompt prompts/system_v2.txt --out results/v2 --limit 5

Writes results.csv, rows.json, summary.json and report.html into the --out folder.
"""
import argparse
import csv
import json
import time
from collections import defaultdict
from pathlib import Path

import config
from bot import ask_bot, build_system_prompt, load_kb
from checks import run_checks
from judge import judge_reply
from llm import LLMError
from report import scorecard_html


def load_cases(path):
    with open(path, encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def summarize(rows):
    by_cat = defaultdict(lambda: {"total": 0, "passed": 0})
    for r in rows:
        by_cat[r["category"]]["total"] += 1
        by_cat[r["category"]]["passed"] += int(r["pass"])
    n = len(rows) or 1
    return {
        "total": len(rows),
        "passed": sum(r["pass"] for r in rows),
        "pass_rate": round(100 * sum(r["pass"] for r in rows) / n, 1),
        "avg_accuracy": round(sum(r["accuracy"] for r in rows) / n, 2),
        "avg_tone": round(sum(r["tone"] for r in rows) / n, 2),
        "hallucination_rate": round(100 * sum(r["hallucination"] for r in rows) / n, 1),
        "policy_violation_rate": round(100 * sum(r["policy_violation"] for r in rows) / n, 1),
        "check_failures": sum(1 for r in rows if r["check_failures"]),
        "avg_latency_s": round(sum(r["latency_s"] for r in rows) / n, 2),
        "by_category": {c: {**v, "pass_rate": round(100 * v["passed"] / v["total"], 1)}
                        for c, v in sorted(by_cat.items())},
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--prompt", required=True, help="system prompt file, e.g. prompts/system_v1.txt")
    ap.add_argument("--cases", default="tests/cases.jsonl")
    ap.add_argument("--kb", default="kb")
    ap.add_argument("--out", required=True, help="output folder, e.g. results/v1")
    ap.add_argument("--limit", type=int, default=0, help="only run the first N cases (quick test)")
    args = ap.parse_args()

    config.require_models()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    cases = load_cases(args.cases)[: args.limit or None]
    system_prompt = build_system_prompt(args.prompt, args.kb)
    kb_text = load_kb(args.kb)

    print(f"Bot:   {config.BOT_MODEL} @ {config.BOT_BASE_URL}")
    print(f"Judge: {config.JUDGE_MODEL} @ {config.JUDGE_BASE_URL}")
    if config.AUTO_DETECTED:
        print("(auto-detected; run `python src/configure.py` to choose different models)")
    print(f"Running {len(cases)} cases with {args.prompt}\n")
    rows = []
    for i, case in enumerate(cases, 1):
        start = time.time()
        try:
            reply = ask_bot(system_prompt, case["user_message"])
        except LLMError as e:
            raise SystemExit(f"\nBot call failed: {e}")
        latency = round(time.time() - start, 2)
        failures = run_checks(case, reply)
        try:
            grade = judge_reply(case, reply, kb_text)
        except LLMError as e:
            raise SystemExit(f"\nJudge call failed: {e}")
        passed = grade["pass"] and not failures  # a code-check failure always fails the case
        rows.append({
            "id": case["id"], "category": case["category"], "user_message": case["user_message"],
            "expected_behavior": case["expected_behavior"],
            "reply": reply, "accuracy": grade["accuracy"], "tone": grade["tone"],
            "hallucination": grade["hallucination"], "policy_violation": grade["policy_violation"],
            "check_failures": "; ".join(failures), "judge_reason": grade["reason"],
            "pass": passed, "latency_s": latency,
        })
        mark = "\033[32mPASS\033[0m" if passed else "\033[31mFAIL\033[0m"
        why = failures[0] if failures else grade["reason"]
        print(f"[{i:>2}/{len(cases)}] {case['id']:<8} {mark}  {why[:90]}", flush=True)

    summary = summarize(rows)
    meta = {"prompt": args.prompt, "bot_model": config.BOT_MODEL, "judge_model": config.JUDGE_MODEL,
            "timestamp": time.strftime("%Y-%m-%d %H:%M")}
    with open(out / "results.csv", "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)
    (out / "summary.json").write_text(json.dumps({**meta, **summary}, indent=2), encoding="utf-8")
    (out / "rows.json").write_text(json.dumps(rows, indent=2), encoding="utf-8")
    (out / "report.html").write_text(scorecard_html(summary, rows, meta), encoding="utf-8")
    print(f"\nPass rate: {summary['pass_rate']}%  ({summary['passed']}/{summary['total']})")
    print(f"Wrote {out/'results.csv'}, {out/'summary.json'}, {out/'report.html'}")


if __name__ == "__main__":
    main()
