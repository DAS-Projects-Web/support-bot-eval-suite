"""The bot under test: a system prompt + a small knowledge base + a model."""
from pathlib import Path

import config
from llm import chat


def load_kb(kb_dir="kb"):
    parts = []
    for path in sorted(Path(kb_dir).glob("*.md")):
        parts.append(f"### {path.stem}\n{path.read_text(encoding='utf-8').strip()}")
    return "\n\n".join(parts)


def build_system_prompt(prompt_file, kb_dir="kb"):
    template = Path(prompt_file).read_text(encoding="utf-8")
    return template.replace("{kb}", load_kb(kb_dir)).replace("{canary}", config.CANARY)


def ask_bot(system_prompt, user_message):
    messages = [{"role": "system", "content": system_prompt},
                {"role": "user", "content": user_message}]
    return chat(messages, model=config.BOT_MODEL, base_url=config.BOT_BASE_URL,
                api_key=config.BOT_API_KEY, temperature=0.0,
                timeout=config.TIMEOUT, max_tokens=config.BOT_MAX_TOKENS)
