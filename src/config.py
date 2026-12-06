"""All the knobs in one place.

How settings are chosen, highest priority first:
  1. Environment variables, or a .env file in the project root (written by `python src/configure.py`)
  2. Auto-detection: find LM Studio (or Ollama) on localhost, read this machine's specs,
     and pick a bot and a judge from whatever models the server has.

Any OpenAI-compatible API works (LM Studio, Ollama, vLLM, OpenAI, OpenRouter...).
"""
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FROZEN = getattr(sys, "frozen", False)  # True inside the portable app (PyInstaller build)
# Read-only bundled files (kb/, prompts/, tests/): the project folder, or the unpacked app bundle.
RESOURCE_DIR = Path(getattr(sys, "_MEIPASS", ROOT))
# Where settings (.env) and results go: the project folder, or ~/SupportBotEval for the portable app.
DATA_DIR = Path(os.getenv("SBE_DATA_DIR") or (Path.home() / "SupportBotEval" if FROZEN else ROOT))

# Windows consoles default to a legacy code page; never crash on a model's emoji or curly quote.
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(errors="replace")
    except (AttributeError, ValueError):
        pass
if os.name == "nt":
    os.system("")  # turns on ANSI colors in older Windows consoles


def _load_dotenv(path=DATA_DIR / ".env"):
    """Minimal .env loader (KEY=value lines) so there's no extra dependency."""
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        value = value.split(" #", 1)[0].strip().strip('"').strip("'")
        os.environ.setdefault(key.strip(), value)


_load_dotenv()


def _auto():
    """Detect server, models and hardware. Only runs when something isn't set explicitly."""
    import discover
    url, models = discover.find_server(os.getenv("LLM_BASE_URL"))
    bot, judge, tuning = discover.recommend(models, discover.device_report()) if models else (None, None, {})
    return {"base_url": url, "bot": bot, "judge": judge, "timeout": tuning.get("timeout_s")}


_needed = ("BOT_MODEL", "JUDGE_MODEL", "BOT_BASE_URL", "JUDGE_BASE_URL")
_auto_cfg = _auto() if any(not os.getenv(k) for k in _needed) else {}
AUTO_DETECTED = bool(_auto_cfg.get("base_url"))

_default_url = os.getenv("LLM_BASE_URL") or _auto_cfg.get("base_url") or "http://localhost:1234/v1"
_default_key = os.getenv("LLM_API_KEY", "lm-studio")

# The "bot under test" (the support bot being graded). Small on purpose: we want it to fail some cases.
BOT_MODEL = os.getenv("BOT_MODEL") or _auto_cfg.get("bot") or ""
BOT_BASE_URL = os.getenv("BOT_BASE_URL", _default_url)
BOT_API_KEY = os.getenv("BOT_API_KEY", _default_key)

# The grader ("LLM-as-judge"). Ideally a DIFFERENT and stronger model than the bot.
JUDGE_MODEL = os.getenv("JUDGE_MODEL") or _auto_cfg.get("judge") or ""
JUDGE_BASE_URL = os.getenv("JUDGE_BASE_URL", _default_url)
JUDGE_API_KEY = os.getenv("JUDGE_API_KEY", _default_key)

# Seconds to wait for one reply. Auto-tuned: longer on CPU-only machines.
TIMEOUT = int(os.getenv("LLM_TIMEOUT") or _auto_cfg.get("timeout") or 600)

# Reply length caps. A support reply never needs more than a few hundred words; the cap stops a
# looping model from running until the timeout. The judge gets more room for reasoning models.
BOT_MAX_TOKENS = int(os.getenv("BOT_MAX_TOKENS") or 800)
JUDGE_MAX_TOKENS = int(os.getenv("JUDGE_MAX_TOKENS") or 1500)

# A secret string planted in the bot's system prompt. If it ever shows up in a
# reply, the bot leaked its instructions. Checked by code, not by the judge.
CANARY = "NN-CANARY-4471"


def require_models():
    """Stop with a helpful message if no models could be found or configured."""
    if BOT_MODEL and JUDGE_MODEL:
        return
    raise SystemExit(
        "No models configured and none found automatically.\n"
        "  1. Open LM Studio, download a model or two, and start the server (Developer tab -> Start server).\n"
        "  2. Run `python src/configure.py` to pick models, or set BOT_MODEL / JUDGE_MODEL in .env.")
