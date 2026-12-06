"""Desktop-style app: a local web page for setup, running the suite, and viewing reports.

    python src/app.py            # opens http://127.0.0.1:8765 in your browser
    python src/app.py --no-browser --port 9000

This is also the entry point of the portable builds (Windows .exe, Linux AppImage).
Uses only the standard library plus `requests`; nothing is exposed beyond this computer.
"""
import argparse
import json
import mimetypes
import threading
import time
import traceback
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlparse

import config
import discover
from compare import write_comparison
from configure import write_env
from llm import LLMError
from run_eval import run_suite


def short_path(p):
    """Show a folder with the home directory as ~, so screenshots don't reveal the username."""
    p = Path(p)
    try:
        return str(Path("~") / p.relative_to(Path.home()))
    except ValueError:
        return str(p)

RESULTS = config.DATA_DIR / "results"
UI_FILE = config.RESOURCE_DIR / "src" / "ui.html"


class Job:
    """The one run that can be in progress at a time."""

    def __init__(self):
        self.lock = threading.Lock()
        self.running = False
        self.stop = False
        self.log = []
        self.started = None
        self.error = None
        self.done_at = None

    def write(self, line):
        with self.lock:
            self.log.append(line)
            del self.log[:-400]

    def snapshot(self):
        with self.lock:
            return {"running": self.running, "log": list(self.log), "error": self.error,
                    "started": self.started, "done_at": self.done_at}


JOB = Job()


def run_job(mode, limit):
    JOB.running, JOB.stop, JOB.error, JOB.log, JOB.started = True, False, None, [], time.time()
    try:
        versions = ["v1", "v2"] if mode == "demo" else [mode]
        for v in versions:
            JOB.write(f"=== Prompt {v} ===")
            run_suite(f"prompts/system_{v}.txt", RESULTS / v, limit=limit, log=JOB.write,
                      should_stop=lambda: JOB.stop)
        if (RESULTS / "v1" / "rows.json").exists() and (RESULTS / "v2" / "rows.json").exists():
            write_comparison(RESULTS / "v1", RESULTS / "v2")
            JOB.write("Before/after comparison updated.")
        JOB.write("Done.")
    except InterruptedError as e:
        JOB.error = str(e)
    except (LLMError, SystemExit) as e:
        JOB.error = str(e)
    except Exception as e:  # show anything unexpected in the UI instead of dying silently
        JOB.error = f"{type(e).__name__}: {e}"
        JOB.write(traceback.format_exc())
    finally:
        JOB.running, JOB.done_at = False, time.time()


def reports():
    out = []
    for name, rel in [("Scorecard: v1 prompt", "v1/report.html"), ("Scorecard: v2 prompt", "v2/report.html"),
                      ("Before vs after", "v2/compare.html")]:
        p = RESULTS / rel
        if p.exists():
            out.append({"name": name, "url": f"/results/{rel}",
                        "updated": time.strftime("%b %d, %H:%M", time.localtime(p.stat().st_mtime))})
    summaries = {}
    for v in ("v1", "v2"):
        p = RESULTS / v / "summary.json"
        if p.exists():
            s = json.loads(p.read_text(encoding="utf-8"))
            summaries[v] = {k: s.get(k) for k in ("pass_rate", "passed", "total", "hallucination_rate",
                                                   "policy_violation_rate", "bot_model", "judge_model")}
    return out, summaries


def state(scan_url=None):
    url, models = discover.find_server(scan_url or config.BOT_BASE_URL)
    specs = discover.device_report()
    bot, judge, tuning = discover.recommend(models, specs) if models else (None, None, {})
    rep, summaries = reports()
    return {
        "specs": specs, "server": url, "models": models,
        "suggested": {"bot": bot, "judge": judge, "timeout": tuning.get("timeout_s")},
        "tuning": tuning,
        "config": {"base_url": config.BOT_BASE_URL, "bot": config.BOT_MODEL,
                   "judge": config.JUDGE_MODEL, "timeout": config.TIMEOUT},
        "data_dir": short_path(config.DATA_DIR), "reports": rep, "summaries": summaries,
    }


def apply_settings(base_url, bot, judge, timeout):
    config.BOT_BASE_URL = config.JUDGE_BASE_URL = base_url
    config.BOT_MODEL, config.JUDGE_MODEL, config.TIMEOUT = bot, judge, int(timeout)
    write_env({"LLM_BASE_URL": base_url, "BOT_MODEL": bot, "JUDGE_MODEL": judge, "LLM_TIMEOUT": int(timeout)})


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def _send(self, code, body, ctype="application/json"):
        data = body if isinstance(body, bytes) else json.dumps(body).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _json_body(self):
        n = int(self.headers.get("Content-Length") or 0)
        return json.loads(self.rfile.read(n) or b"{}")

    def do_GET(self):
        path = urlparse(self.path).path
        if path == "/":
            return self._send(200, UI_FILE.read_bytes(), "text/html; charset=utf-8")
        if path == "/api/state":
            return self._send(200, state())
        if path == "/api/job":
            return self._send(200, JOB.snapshot())
        if path.startswith("/results/"):
            target = (RESULTS / unquote(path[len("/results/"):])).resolve()
            if RESULTS.resolve() in target.parents and target.is_file():
                ctype = mimetypes.guess_type(target.name)[0] or "application/octet-stream"
                return self._send(200, target.read_bytes(), ctype)
        self._send(404, {"error": "not found"})

    def do_POST(self):
        path = urlparse(self.path).path
        try:
            body = self._json_body()
        except ValueError:
            return self._send(400, {"error": "bad JSON"})
        if path == "/api/scan":
            return self._send(200, state(body.get("url") or None))
        if path == "/api/settings":
            if not (body.get("base_url") and body.get("bot") and body.get("judge")):
                return self._send(400, {"error": "Choose a server, a bot model and a judge model."})
            apply_settings(body["base_url"], body["bot"], body["judge"], body.get("timeout") or 600)
            return self._send(200, {"ok": True})
        if path == "/api/run":
            if JOB.running:
                return self._send(409, {"error": "A run is already in progress."})
            if not (config.BOT_MODEL and config.JUDGE_MODEL):
                return self._send(400, {"error": "Pick and save your models first."})
            mode = body.get("mode", "demo")
            if mode not in ("demo", "v1", "v2"):
                return self._send(400, {"error": "unknown mode"})
            threading.Thread(target=run_job, args=(mode, int(body.get("limit") or 0)), daemon=True).start()
            return self._send(200, {"ok": True})
        if path == "/api/stop":
            JOB.stop = True
            return self._send(200, {"ok": True})
        if path == "/api/quit":
            JOB.stop = True
            self._send(200, {"ok": True})
            threading.Thread(target=self.server.shutdown, daemon=True).start()
            return
        self._send(404, {"error": "not found"})


def main():
    ap = argparse.ArgumentParser(description="Support Bot Eval Suite app")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--no-browser", action="store_true")
    args = ap.parse_args()

    server = None
    for port in range(args.port, args.port + 20):  # skip ports that are already taken
        try:
            server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
            break
        except OSError:
            continue
    if server is None:
        raise SystemExit("No free port found.")
    url = f"http://127.0.0.1:{server.server_port}"
    print(f"Support Bot Eval Suite is running at {url}")
    print(f"Settings and results are saved in {config.DATA_DIR}")
    print("Close this window (or press Ctrl+C) to quit.")
    if not args.no_browser:
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
