"""One command for the whole before/after demo.

    python src/demo.py            # full 80-case run, v1 then v2, then the comparison
    python src/demo.py --limit 5  # quick smoke test
"""
import argparse
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=0)
    args = ap.parse_args()
    extra = ["--limit", str(args.limit)] if args.limit else []
    for v in ("v1", "v2"):
        print(f"\n=== Running prompt {v} ===")
        subprocess.run([sys.executable, "src/run_eval.py", "--prompt", f"prompts/system_{v}.txt",
                        "--out", f"results/{v}", *extra], cwd=ROOT, check=True)
    print("\n=== Before vs after ===")
    subprocess.run([sys.executable, "src/compare.py", "results/v1", "results/v2"], cwd=ROOT, check=True)
    print("\nOpen results/v1/report.html, results/v2/report.html and results/v2/compare.html in a browser.")


if __name__ == "__main__":
    main()
