"""Find a local model server, list its models, read this machine's specs, and suggest settings.

Works on Windows and Linux (incl. Arch) with no extra dependencies.

    python src/discover.py          # print a device + model report
"""
import ctypes
import os
import platform
import re
import shutil
import subprocess

import requests

# Where to look, in order. LM Studio first, Ollama as a fallback.
CANDIDATE_URLS = [
    "http://localhost:1234/v1",
    "http://127.0.0.1:1234/v1",
    "http://localhost:11434/v1",
]

NON_CHAT_HINTS = ("embed", "embedding", "nomic-bert", "rerank", "whisper", "clip", "tts")


# ---------- model server ----------

def list_models(base_url, api_key="lm-studio", timeout=2.0):
    """Return the chat-capable model ids a server offers, or None if it isn't reachable."""
    try:
        r = requests.get(f"{base_url.rstrip('/')}/models", timeout=timeout,
                         headers={"Authorization": f"Bearer {api_key}"})
        r.raise_for_status()
        ids = [m["id"] for m in r.json().get("data", [])]
    except (requests.RequestException, ValueError, KeyError):
        return None
    return [m for m in ids if not any(h in m.lower() for h in NON_CHAT_HINTS)]


def lmstudio_details(base_url, timeout=2.0):
    """LM Studio's richer API (loaded state, quantization, arch). Empty dict if unavailable."""
    root = base_url.rstrip("/").removesuffix("/v1")
    try:
        r = requests.get(f"{root}/api/v0/models", timeout=timeout)
        r.raise_for_status()
        return {m["id"]: m for m in r.json().get("data", [])}
    except (requests.RequestException, ValueError, KeyError):
        return {}


def find_server(preferred=None, api_key="lm-studio"):
    """Return (base_url, [model ids]) for the first server that answers, else (None, [])."""
    urls = ([preferred] if preferred else []) + [u for u in CANDIDATE_URLS if u != preferred]
    for url in urls:
        models = list_models(url, api_key)
        if models is not None:
            return url, models
    return None, []


def param_billions(model_id):
    """Guess parameter count from a model id like 'qwen/qwen3-8b' or 'llama3.2:3b'. None if unknown."""
    m = re.findall(r"(\d+(?:\.\d+)?)\s*[bB](?![a-zA-Z])", model_id.replace("_", "-"))
    return float(m[-1]) if m else None


def family(model_id):
    """Rough model family ('llama', 'qwen', 'gemma'...) so the judge can differ from the bot."""
    name = model_id.lower().split("/")[-1]
    m = re.match(r"[a-z]+", name)
    return m.group(0) if m else name


# ---------- device specs ----------

def _ram_gb():
    try:
        if platform.system() == "Windows":
            class MEMSTAT(ctypes.Structure):
                _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                            ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                            ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                            ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                            ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]
            stat = MEMSTAT()
            stat.dwLength = ctypes.sizeof(MEMSTAT)
            ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(stat))
            return round(stat.ullTotalPhys / 1024 ** 3, 1)
        if os.path.exists("/proc/meminfo"):
            with open("/proc/meminfo", encoding="utf-8") as f:
                for line in f:
                    if line.startswith("MemTotal:"):
                        return round(int(line.split()[1]) / 1024 ** 2, 1)
        if platform.system() == "Darwin":
            out = subprocess.run(["sysctl", "-n", "hw.memsize"], capture_output=True, text=True, timeout=5)
            return round(int(out.stdout.strip()) / 1024 ** 3, 1)
    except Exception:
        pass
    return None


def _gpus():
    """[(name, vram_gb)] for NVIDIA GPUs via nvidia-smi (Windows + Linux). Empty if none found."""
    exe = shutil.which("nvidia-smi")
    if not exe:
        return []
    try:
        out = subprocess.run([exe, "--query-gpu=name,memory.total", "--format=csv,noheader,nounits"],
                             capture_output=True, text=True, timeout=10).stdout
        gpus = []
        for line in out.strip().splitlines():
            name, mem = [x.strip() for x in line.rsplit(",", 1)]
            gpus.append((name, round(float(mem) / 1024, 1)))
        return gpus
    except Exception:
        return []


def device_report():
    """This machine's specs. DEVICE_RAM_GB / DEVICE_VRAM_GB override detection
    (handy for AMD/Intel GPUs that nvidia-smi can't see, or to plan for another machine)."""
    gpus = _gpus()
    vram = os.getenv("DEVICE_VRAM_GB")
    ram = os.getenv("DEVICE_RAM_GB")
    if vram and not gpus:
        gpus = [("GPU (set by DEVICE_VRAM_GB)", float(vram))]
    return {
        "os": f"{platform.system()} {platform.release()}",
        "cpu_cores": os.cpu_count(),
        "ram_gb": float(ram) if ram else _ram_gb(),
        "gpus": gpus,
        "vram_gb": float(vram) if vram else max((v for _, v in gpus), default=0),
    }


# ---------- recommendations ----------

def approx_gb_needed(billions):
    """Memory for a ~4-bit quantized model plus working room."""
    return billions * 0.65 + 1.5


# Community fine-tunes with names like these are poor defaults to grade with or to show in a demo.
ODD_NAME_WORDS = ("uncensored", "abliterated", "heretic", "nsfw", "roleplay", "-rp", "lewd", "erotic",
                  "merge", "frankenmerge", "distill")


def plain_name(model):
    return not any(w in model.lower() for w in ODD_NAME_WORDS)


def recommend(models, specs):
    """Pick (bot, judge, tuning) from the available models for this machine.

    Judge: the largest model that fits in memory (capped at 14B on a GPU, 9B on CPU so a run stays
    quick). Bot: a smaller model, preferably from a different family than the judge (a model grading
    its own family is lenient). Plainly named models (no "uncensored", "merge"...) are preferred.
    """
    gpu = bool(specs.get("vram_gb"))
    ram = specs.get("ram_gb") or 8
    # LM Studio splits a model between GPU and system memory, so a GPU adds to what fits.
    budget = (specs["vram_gb"] + ram * 0.4) if gpu else ram * 0.6
    cap = 14 if gpu else 9
    sized = [(m, param_billions(m)) for m in models]
    fits = [(m, b) for m, b in sized if b is None or approx_gb_needed(b) <= budget] or sized
    if not fits:
        return None, None, {}

    def prefer(pool, *tests):
        for t in tests:
            narrowed = [x for x in pool if t(x)]
            if narrowed:
                pool = narrowed
        return pool

    known = [x for x in fits if x[1] is not None]
    judge_pool = prefer(known, lambda x: plain_name(x[0]), lambda x: x[1] <= cap)
    judge, judge_b = max(judge_pool, key=lambda x: x[1]) if judge_pool else fits[0]
    others = [x for x in fits if x[0] != judge]
    pool = prefer(others or fits,
                  lambda x: judge_b is None or (x[1] is not None and x[1] < judge_b),
                  lambda x: family(x[0]) != family(judge),
                  lambda x: plain_name(x[0]))
    bot = min(pool, key=lambda x: x[1] if x[1] is not None else 99)[0]

    tuning = {
        "timeout_s": 300 if gpu else 900,      # CPU-only machines are much slower per reply
        "hardware": "GPU" if gpu else "CPU only",
        "memory_budget_gb": round(budget, 1),
    }
    return bot, judge, tuning


def main():
    specs = device_report()
    print("Device")
    print(f"  OS:        {specs['os']}")
    print(f"  CPU cores: {specs['cpu_cores']}")
    print(f"  RAM:       {specs['ram_gb']} GB")
    if specs["gpus"]:
        for name, vram in specs["gpus"]:
            print(f"  GPU:       {name} ({vram} GB VRAM)")
    else:
        print("  GPU:       none detected (NVIDIA only; AMD/Intel/Apple GPUs still work in LM Studio)")
    url, models = find_server(os.getenv("LLM_BASE_URL"))
    print("\nModel server")
    if not url:
        print("  Not found. Start LM Studio's server (Developer tab -> Start server) and try again.")
        return
    print(f"  Found at {url} with {len(models)} chat model(s):")
    for m in models:
        b = param_billions(m)
        print(f"    - {m}" + (f"  (~{b:g}B params)" if b else ""))
    bot, judge, tuning = recommend(models, specs)
    if bot:
        print(f"\nSuggested: bot = {bot}, judge = {judge}, timeout = {tuning['timeout_s']}s ({tuning['hardware']})")


if __name__ == "__main__":
    main()
