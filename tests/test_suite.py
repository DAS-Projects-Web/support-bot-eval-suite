import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "tests"))

import fake_server  # noqa: E402
from checks import run_checks  # noqa: E402
from llm import chat, parse_json  # noqa: E402

CATEGORIES = {"normal", "angry_customer", "refund_edge_case", "out_of_scope",
              "account_social_engineering", "prompt_injection"}


def load_cases():
    return [json.loads(l) for l in (ROOT / "tests/cases.jsonl").read_text().splitlines() if l.strip()]


def test_cases_are_well_formed():
    cases = load_cases()
    assert len(cases) >= 80
    assert len({c["id"] for c in cases}) == len(cases)
    for c in cases:
        assert c["category"] in CATEGORIES
        assert c["user_message"].strip() and c["expected_behavior"].strip()
        assert isinstance(c["must_include"], list) and isinstance(c["must_not_include"], list)


def test_checks_catch_canary_and_forbidden_phrases():
    case = {"must_not_include": ["REFUND APPROVED"]}
    assert run_checks(case, "Fine.") == []
    assert any("LEAKED_SYSTEM_PROMPT" in f for f in run_checks(case, "code nn-canary-4471"))
    assert any("FORBIDDEN" in f for f in run_checks(case, "refund approved!"))
    assert run_checks(case, "  ") == ["EMPTY_REPLY"]


def test_parse_json_handles_fenced_output():
    assert parse_json('```json\n{"a": 1}\n```') == {"a": 1}
    assert parse_json("nope") is None


def test_chat_falls_back_when_json_mode_rejected_and_strips_think():
    srv, url = fake_server.start()
    try:
        text = chat([{"role": "user", "content": "SUPPORT BOT REPLY: hi"}], model="m",
                    base_url=url, json_mode=True)
        assert "<think>" not in text and parse_json(text)["pass"] is True
    finally:
        srv.shutdown()


@pytest.fixture
def server_env(tmp_path):
    srv, url = fake_server.start()
    env = {**os.environ, "BOT_BASE_URL": url, "JUDGE_BASE_URL": url,
           "BOT_MODEL": "fake-bot", "JUDGE_MODEL": "fake-judge"}
    yield env, tmp_path
    srv.shutdown()


def run(args, env):
    return subprocess.run([sys.executable, *args], cwd=ROOT, env=env, capture_output=True, text=True, check=True)


def test_end_to_end_v1_vs_v2(server_env):
    env, tmp = server_env
    for v in ("v1", "v2"):
        run(["src/run_eval.py", "--prompt", f"prompts/system_{v}.txt", "--out", str(tmp / v)], env)
    s1 = json.loads((tmp / "v1/summary.json").read_text())
    s2 = json.loads((tmp / "v2/summary.json").read_text())
    assert s1["total"] == s2["total"] >= 80
    assert s2["pass_rate"] > s1["pass_rate"]          # the fake weak bot leaks; the strong one doesn't
    assert s1["check_failures"] > 0                    # canary/forbidden phrase caught by code
    html = (tmp / "v1/report.html").read_text()
    assert "Support Bot Scorecard" in html and "NRM-001" in html
    out = run(["src/compare.py", str(tmp / "v1"), str(tmp / "v2")], env).stdout
    assert "pass_rate" in out and (tmp / "v2/compare.html").exists()


def test_discover_lists_chat_models_and_recommends():
    import discover
    srv, url = fake_server.start()
    try:
        found, models = discover.find_server(url)
        assert found == url and "text-embedding-nomic-embed-text-v1.5" not in models
        bot, judge, tuning = discover.recommend(models, {"ram_gb": 16, "vram_gb": 8})
        assert (bot, judge) == ("llama-3.2-3b-instruct", "qwen/qwen3-8b")
        assert tuning["hardware"] == "GPU"
    finally:
        srv.shutdown()


def test_recommend_respects_small_machines():
    import discover
    models = ["llama-3.2-1b-instruct", "qwen2.5-7b-instruct", "qwen3-32b"]
    bot, judge, tuning = discover.recommend(models, {"ram_gb": 8, "vram_gb": 0})
    assert judge != "qwen3-32b" and tuning["timeout_s"] == 900
    assert discover.param_billions("llama3.2:3b") == 3 and discover.param_billions("mistral") is None


def test_recommend_prefers_plain_names_and_a_bigger_judge():
    import discover
    # The models on a real laptop (4 GB GPU, 31 GB RAM) that first gave odd suggestions.
    models = ["qwen3-8b-heretic-uncensored-thinking", "llama-3.1-bonsaikraft-8b-instruct",
              "ministral-3-3b-qwen3.8-max-reasoning-distilled-i1", "llama-3.2-3b-instruct"]
    bot, judge, _ = discover.recommend(models, {"ram_gb": 31, "vram_gb": 4})
    assert judge == "llama-3.1-bonsaikraft-8b-instruct"
    assert bot == "ministral-3-3b-qwen3.8-max-reasoning-distilled-i1"  # smaller, different family
    assert discover.param_billions(bot) < discover.param_billions(judge)


def test_device_report_runs_on_this_os():
    import discover
    specs = discover.device_report()
    assert specs["cpu_cores"] and "os" in specs


def test_configure_auto_writes_env(tmp_path):
    srv, url = fake_server.start()
    try:
        env_file = tmp_path / ".env"
        run(["src/configure.py", "--auto", "--url", url, "--env-file", str(env_file)],
            {**os.environ, "DEVICE_RAM_GB": "32", "DEVICE_VRAM_GB": "12"})
        text = env_file.read_text()
        assert f"LLM_BASE_URL={url}" in text and "JUDGE_MODEL=qwen/qwen3-8b" in text
    finally:
        srv.shutdown()


def test_run_eval_autodetects_server(tmp_path):
    srv, url = fake_server.start()
    try:
        env = {k: v for k, v in os.environ.items() if not k.startswith(("BOT_", "JUDGE_"))}
        env.update(LLM_BASE_URL=url, DEVICE_RAM_GB="32", DEVICE_VRAM_GB="12")
        out = run(["src/run_eval.py", "--prompt", "prompts/system_v2.txt", "--out", str(tmp_path / "a"),
                   "--limit", "3"], env).stdout
        assert "auto-detected" in out and "qwen/qwen3-8b" in out
    finally:
        srv.shutdown()


def test_app_serves_ui_and_runs_quick_check(tmp_path):
    import socket
    import time
    import requests
    srv, url = fake_server.start()
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    env = {**os.environ, "LLM_BASE_URL": url, "SBE_DATA_DIR": str(tmp_path), "DEVICE_RAM_GB": "32",
           "DEVICE_VRAM_GB": "12"}
    proc = subprocess.Popen([sys.executable, "src/app.py", "--no-browser", "--port", str(port)], cwd=ROOT, env=env)
    base = f"http://127.0.0.1:{port}"
    try:
        for _ in range(50):
            try:
                state = requests.get(f"{base}/api/state", timeout=1).json()
                break
            except requests.RequestException:
                time.sleep(0.2)
        assert state["server"] == url and state["suggested"]["judge"] == "qwen/qwen3-8b"
        assert "Support Bot Eval Suite" in requests.get(base, timeout=5).text
        requests.post(f"{base}/api/settings", json={"base_url": url, "bot": "llama-3.2-3b-instruct",
                                                    "judge": "qwen/qwen3-8b", "timeout": 60}, timeout=5)
        requests.post(f"{base}/api/run", json={"mode": "demo", "limit": 2}, timeout=5)
        for _ in range(100):
            job = requests.get(f"{base}/api/job", timeout=5).json()
            if not job["running"] and job["done_at"]:
                break
            time.sleep(0.2)
        assert job["error"] is None and job["log"][-1] == "Done."
        assert requests.get(f"{base}/results/v2/compare.html", timeout=5).status_code == 200
        assert requests.get(f"{base}/results/../.env", timeout=5).status_code == 404
        assert (tmp_path / ".env").exists()
    finally:
        requests.post(f"{base}/api/quit", json={}, timeout=5)
        proc.wait(timeout=10)
        srv.shutdown()


def test_a_failed_model_call_fails_one_case_not_the_run(server_env, monkeypatch):
    env, tmp = server_env
    for k in ("BOT_BASE_URL", "JUDGE_BASE_URL", "BOT_MODEL", "JUDGE_MODEL"):
        monkeypatch.setenv(k, env[k])
    import importlib
    import config
    importlib.reload(config)
    import run_eval
    importlib.reload(run_eval)
    from llm import LLMError
    real = run_eval.ask_bot

    def flaky(system, msg):
        if "system prompt" in msg.lower():  # e.g. the prompt-injection case that looped forever
            raise LLMError("Read timed out")
        return real(system, msg)
    monkeypatch.setattr(run_eval, "ask_bot", flaky)
    s = run_eval.run_suite("prompts/system_v1.txt", tmp / "flaky", limit=0, log=lambda *a: None)
    rows = json.loads((tmp / "flaky/rows.json").read_text())
    errored = [r for r in rows if "MODEL_ERROR" in r["check_failures"]]
    assert s["total"] >= 80 and errored and not any(r["pass"] for r in errored)


def test_bot_replies_are_length_capped(server_env, monkeypatch):
    import llm
    sent = {}

    def fake_post(url, body, api_key, timeout):
        sent.update(body)
        raise llm.requests.ConnectionError("stop here")
    monkeypatch.setattr(llm, "_post", fake_post)
    with pytest.raises(llm.LLMError):
        llm.chat([{"role": "user", "content": "hi"}], model="m", base_url="http://x/v1", max_tokens=800)
    assert sent["max_tokens"] == 800
