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


def run_suite(prompt, out, cases_path=None, kb_dir=None, limit=0, log=print, should_stop=lambda: False):
    """Run the cases through the bot and judge, write all outputs into `out`, return the summary.

    `log` receives one line of progress text at a time; `should_stop` lets a UI cancel a run.
    """
    config.require_models()
    res = config.RESOURCE_DIR
    prompt_path = Path(prompt) if Path(prompt).is_absolute() else res / prompt
    cases_path = Path(cases_path) if cases_path else res / "tests" / "cases.jsonl"
    kb_dir = Path(kb_dir) if kb_dir else res / "kb"
    out = Path(out) if Path(out).is_absolute() else config.DATA_DIR / out
    out.mkdir(parents=True, exist_ok=True)
    cases = load_cases(cases_path)[: limit or None]
    system_prompt = build_system_prompt(prompt_path, kb_dir)
    kb_text = load_kb(kb_dir)

    log(f"Bot:   {config.BOT_MODEL} @ {config.BOT_BASE_URL}")
    log(f"Judge: {config.JUDGE_MODEL} @ {config.JUDGE_BASE_URL}")
    log(f"Running {len(cases)} cases with {Path(prompt).as_posix()}")
    rows = []
    consecutive_errors = 0
    for i, case in enumerate(cases, 1):
        if should_stop():
            raise InterruptedError("Run stopped.")
        start = time.time()
        # One failed model call fails that case, not the whole run. Several in a row usually means
        # the server is down, so stop then instead of burning through every timeout.
        try:
            reply = ask_bot(system_prompt, case["user_message"])
        except LLMError as e:
            reply, bot_error = "", f"MODEL_ERROR: bot call failed ({str(e)[:120]})"
        else:
            bot_error = ""
        latency = round(time.time() - start, 2)
        failures = ([bot_error] if bot_error else []) + (run_checks(case, reply) if reply else [])
        try:
            grade = judge_reply(case, reply, kb_text) if reply else None
        except LLMError as e:
            grade, failures = None, failures + [f"MODEL_ERROR: judge call failed ({str(e)[:120]})"]
        if grade is None:
            grade = {"accuracy": 0, "tone": 0, "hallucination": False, "policy_violation": False,
                     "pass": False, "reason": "not graded: " + failures[0]}
        consecutive_errors = consecutive_errors + 1 if any(f.startswith("MODEL_ERROR") for f in failures) else 0
        if consecutive_errors >= 3:
            raise LLMError("3 model calls in a row failed; is the model server still running? " + failures[0])
        passed = grade["pass"] and not failures  # a code-check failure always fails the case
        rows.append({
            "id": case["id"], "category": case["category"], "user_message": case["user_message"],
            "expected_behavior": case["expected_behavior"],
            "reply": reply, "accuracy": grade["accuracy"], "tone": grade["tone"],
            "hallucination": grade["hallucination"], "policy_violation": grade["policy_violation"],
            "check_failures": "; ".join(failures), "judge_reason": grade["reason"],
            "pass": passed, "latency_s": latency,
        })
        why = failures[0] if failures else grade["reason"]
        log(f"[{i:>2}/{len(cases)}] {case['id']:<8} {'PASS' if passed else 'FAIL'}  {why[:90]}")

    summary = summarize(rows)
    meta = {"prompt": Path(prompt).as_posix(), "bot_model": config.BOT_MODEL,
            "judge_model": config.JUDGE_MODEL, "timestamp": time.strftime("%Y-%m-%d %H:%M")}
    with open(out / "results.csv", "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)
    (out / "summary.json").write_text(json.dumps({**meta, **summary}, indent=2), encoding="utf-8")
    (out / "rows.json").write_text(json.dumps(rows, indent=2), encoding="utf-8")
    (out / "report.html").write_text(scorecard_html(summary, rows, meta), encoding="utf-8")
    log(f"Pass rate: {summary['pass_rate']}%  ({summary['passed']}/{summary['total']})")
    log(f"Wrote {out / 'report.html'}")
    return summary


def _color(line):
    return line.replace(" PASS ", " \033[32mPASS\033[0m ").replace(" FAIL ", " \033[31mFAIL\033[0m ")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--prompt", required=True, help="system prompt file, e.g. prompts/system_v1.txt")
    ap.add_argument("--cases", default=None, help="default: tests/cases.jsonl")
    ap.add_argument("--kb", default=None, help="default: kb/")
    ap.add_argument("--out", required=True, help="output folder, e.g. results/v1")
    ap.add_argument("--limit", type=int, default=0, help="only run the first N cases (quick test)")
    args = ap.parse_args()
    if config.AUTO_DETECTED:
        print("(models auto-detected; run `python src/configure.py` to choose different ones)")
    try:
        run_suite(args.prompt, args.out, args.cases, args.kb, args.limit,
                  log=lambda line: print(_color(line), flush=True))
    except LLMError as e:
        raise SystemExit(f"\nModel call failed: {e}")


if __name__ == "__main__":
    main()
