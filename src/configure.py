"""Interactive setup: find LM Studio, show this machine's specs, pick models, save to .env.

    python src/configure.py          # guided: press Enter to accept each suggestion
    python src/configure.py --auto   # no questions, save the suggested settings
    python src/configure.py --url http://192.168.1.20:1234/v1   # a server on another machine
"""
import argparse
import sys
from pathlib import Path

import config
import discover

ENV_PATH = config.DATA_DIR / ".env"


def ask(prompt, default, auto):
    if auto:
        return default
    try:
        answer = input(f"{prompt} [{default}]: ").strip()
    except EOFError:
        return default
    return answer or default


def pick(label, models, default, auto):
    if auto:
        return default
    print(f"\n{label}:")
    for i, m in enumerate(models, 1):
        b = discover.param_billions(m)
        mark = "  <- suggested" if m == default else ""
        print(f"  {i:>2}. {m}" + (f"  (~{b:g}B)" if b else "") + mark)
    while True:
        raw = ask("Number or model id", str(models.index(default) + 1), auto)
        if raw.isdigit() and 1 <= int(raw) <= len(models):
            return models[int(raw) - 1]
        if raw in models:
            return raw
        print("  Not one of the options above, try again.")


def write_env(values, path=ENV_PATH):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    lines = ["# Written by `python src/configure.py`. Edit freely, or re-run configure.",
             *(f"{k}={v}" for k, v in values.items()), ""]
    Path(path).write_text("\n".join(lines), encoding="utf-8")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--auto", action="store_true", help="accept all suggestions without asking")
    ap.add_argument("--url", help="model server URL, e.g. http://localhost:1234/v1")
    ap.add_argument("--env-file", default=str(ENV_PATH), help="where to save settings (default: .env)")
    args = ap.parse_args()

    specs = discover.device_report()
    gpu = ", ".join(f"{n} ({v} GB)" for n, v in specs["gpus"]) or "no NVIDIA GPU detected"
    print(f"This machine: {specs['os']} | {specs['cpu_cores']} CPU cores | {specs['ram_gb']} GB RAM | {gpu}")

    url, models = discover.find_server(args.url)
    while not models:
        if url:
            print(f"\nThe server at {url} has no chat models available. Download one in LM Studio first.")
        else:
            print("\nNo model server found" + (f" at {args.url}" if args.url else " on localhost") + ".")
            print("In LM Studio: download a model, then Developer tab -> Start server.")
        if args.auto:
            sys.exit(1)
        typed = ask("Server URL to try (or press Enter to retry localhost)", "localhost", False)
        url, models = discover.find_server(None if typed == "localhost" else typed)
    print(f"\nFound a model server at {url} with {len(models)} chat model(s).")

    bot, judge, tuning = discover.recommend(models, specs)
    if len(models) == 1:
        print("Only one model is available, so it will both answer and grade. "
              "That works, but a second, bigger model as the judge gives fairer grades.")

    bot = pick("Bot to test (smaller is fine, it should make some mistakes)", models, bot, args.auto)
    judge = pick("Judge that grades the bot (ideally bigger, different family)", models, judge, args.auto)
    timeout = ask(f"\nSeconds to wait per reply ({tuning['hardware']} suggestion)",
                  str(tuning["timeout_s"]), args.auto)

    write_env({"LLM_BASE_URL": url, "BOT_MODEL": bot, "JUDGE_MODEL": judge, "LLM_TIMEOUT": timeout}, args.env_file)
    print(f"\nSaved to {args.env_file}:\n  bot   = {bot}\n  judge = {judge}\n  timeout = {timeout}s")
    print("\nNext: python src/demo.py --limit 5   (quick check), then python src/demo.py")


if __name__ == "__main__":
    main()
