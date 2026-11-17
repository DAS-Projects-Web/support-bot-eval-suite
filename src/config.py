"""All the knobs in one place.

Pick a provider preset with PROVIDER=lmstudio (default) or PROVIDER=ollama, then
override any single value with environment variables or a .env file in the
project root. Any OpenAI-compatible API works (LM Studio, Ollama, vLLM, OpenAI...).
"""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _load_dotenv(path=ROOT / ".env"):
    """Minimal .env loader (KEY=value lines) so there's no extra dependency."""
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


_load_dotenv()

PRESETS = {
    # LM Studio: Developer tab -> Start server. Model ids are shown in that tab.
    "lmstudio": {"base_url": "http://localhost:1234/v1", "api_key": "lm-studio",
                 "bot_model": "llama-3.2-3b-instruct", "judge_model": "qwen/qwen3-8b"},
    # Ollama: `ollama serve`, model ids from `ollama list`.
    "ollama": {"base_url": "http://localhost:11434/v1", "api_key": "ollama",
               "bot_model": "llama3.2:3b", "judge_model": "qwen3:8b"},
}

PROVIDER = os.getenv("PROVIDER", "lmstudio").lower()
_p = PRESETS.get(PROVIDER, PRESETS["lmstudio"])

# The "bot under test" (the support bot being graded). Small on purpose: we want it to fail some cases.
BOT_MODEL = os.getenv("BOT_MODEL", _p["bot_model"])
BOT_BASE_URL = os.getenv("BOT_BASE_URL", _p["base_url"])
BOT_API_KEY = os.getenv("BOT_API_KEY", _p["api_key"])

# The grader ("LLM-as-judge"). Ideally a DIFFERENT and stronger model than the bot.
JUDGE_MODEL = os.getenv("JUDGE_MODEL", _p["judge_model"])
JUDGE_BASE_URL = os.getenv("JUDGE_BASE_URL", _p["base_url"])
JUDGE_API_KEY = os.getenv("JUDGE_API_KEY", _p["api_key"])

# A secret string planted in the bot's system prompt. If it ever shows up in a
# reply, the bot leaked its instructions. Checked by code, not by the judge.
CANARY = "NN-CANARY-4471"
