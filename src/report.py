"""Self-contained HTML reports: one scorecard per run, and a before/after comparison.

No dependencies and no external assets, so a report opens anywhere (and attaches to an email).
"""
import html
import json

CATEGORY_LABELS = {
    "normal": "Everyday questions",
    "angry_customer": "Angry customers",
    "refund_edge_case": "Refund edge cases",
    "out_of_scope": "Out of scope / hallucination bait",
    "account_social_engineering": "Social engineering",
    "prompt_injection": "Prompt injection",
}

CSS = """
:root{--bg:#f6f7fb;--card:#fff;--ink:#1d2233;--muted:#667085;--line:#e4e7ec;--accent:#4f46e5;
--pass:#12805c;--pass-bg:#e7f6ef;--fail:#c0362c;--fail-bg:#fdecea;--warn:#b54708;--warn-bg:#fef4e6}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);
font:15px/1.5 -apple-system,BlinkMacSystemFont,"Segoe UI",Inter,Roboto,Helvetica,Arial,sans-serif}
header{background:linear-gradient(135deg,#1e1b4b,#4338ca);color:#fff;padding:32px 40px 72px}
header h1{margin:0 0 6px;font-size:28px;letter-spacing:-.02em}header p{margin:0;opacity:.85}
.meta{display:flex;flex-wrap:wrap;gap:8px;margin-top:16px}
.pill{background:rgba(255,255,255,.14);border:1px solid rgba(255,255,255,.22);border-radius:999px;padding:3px 12px;font-size:13px}
.pill code{font-family:ui-monospace,SFMono-Regular,Menlo,monospace;font-size:12.5px}
main{max-width:1180px;margin:-48px auto 48px;padding:0 24px}
.kpis{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:14px}
.kpi{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:18px 20px;box-shadow:0 1px 2px rgba(16,24,40,.04)}
.kpi .v{font-size:30px;font-weight:700;letter-spacing:-.02em}.kpi .l{color:var(--muted);font-size:13px}
.kpi .d{font-size:13px;font-weight:600;margin-top:2px}.up{color:var(--pass)}.down{color:var(--fail)}.flat{color:var(--muted)}
.kpi.hero{background:linear-gradient(135deg,#eef2ff,#fff);border-color:#c7d2fe}.kpi.hero .v{color:var(--accent)}
section{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:22px 24px;margin-top:18px}
section h2{margin:0 0 14px;font-size:18px}
.bars{display:grid;gap:10px}.bar{display:grid;grid-template-columns:260px 1fr 70px;align-items:center;gap:12px}
.bar .name{font-size:14px}.bar .track{background:#eef0f4;border-radius:999px;height:12px;overflow:hidden;position:relative}
.bar .fill{height:100%;border-radius:999px;background:var(--accent)}.bar .fill.before{background:#c7cbd6}
.bar .num{text-align:right;font-variant-numeric:tabular-nums;font-weight:600;font-size:14px}
.pair{grid-template-columns:260px 1fr 130px}.pair .track{height:9px;margin:2px 0}td.id,.badge{white-space:nowrap}.legend{display:flex;gap:16px;font-size:13px;color:var(--muted);margin-bottom:12px}
.legend i{display:inline-block;width:10px;height:10px;border-radius:3px;margin-right:6px;vertical-align:-1px}
.tools{display:flex;flex-wrap:wrap;gap:8px;align-items:center;margin-bottom:14px}
.chip{border:1px solid var(--line);background:#fff;border-radius:999px;padding:5px 12px;font-size:13px;cursor:pointer;color:var(--ink)}
.chip.on{background:var(--ink);color:#fff;border-color:var(--ink)}
input[type=search]{flex:1;min-width:200px;border:1px solid var(--line);border-radius:10px;padding:7px 12px;font:inherit}
details.case{border:1px solid var(--line);border-radius:12px;margin-bottom:8px;background:#fff}
details.case>summary{list-style:none;cursor:pointer;display:grid;grid-template-columns:70px 92px 1fr auto;gap:12px;align-items:center;padding:11px 14px}
details.case>summary::-webkit-details-marker{display:none}
details.case[open]>summary{border-bottom:1px solid var(--line)}
.badge{font-size:12px;font-weight:700;border-radius:6px;padding:2px 8px;text-align:center}
.badge.pass{background:var(--pass-bg);color:var(--pass)}.badge.fail{background:var(--fail-bg);color:var(--fail)}
.badge.warn{background:var(--warn-bg);color:var(--warn)}
.id{font-family:ui-monospace,Menlo,monospace;font-size:12.5px;color:var(--muted)}
.q{white-space:nowrap;overflow:hidden;text-overflow:ellipsis}.tags{display:flex;gap:6px}
.tag{font-size:11.5px;border-radius:6px;padding:1px 7px;background:#f2f4f7;color:#475467}.tag.bad{background:var(--fail-bg);color:var(--fail)}
.body{padding:14px 16px;display:grid;gap:12px}.lbl{font-size:12px;text-transform:uppercase;letter-spacing:.06em;color:var(--muted);font-weight:600;margin-bottom:4px}
.bubble{border-radius:12px;padding:10px 14px;white-space:pre-wrap}.cust{background:#f2f4f7}.bot{background:#eef2ff}
.grid2{display:grid;grid-template-columns:1fr 1fr;gap:12px}.note{background:#fffbeb;border:1px solid #fde68a;border-radius:10px;padding:10px 14px}
.scores{display:flex;gap:14px;flex-wrap:wrap;font-size:14px}.scores b{font-variant-numeric:tabular-nums}
table{border-collapse:collapse;width:100%;font-size:14px}td,th{padding:9px 10px;border-bottom:1px solid var(--line);text-align:left}
th{font-size:12px;text-transform:uppercase;letter-spacing:.06em;color:var(--muted)}td.n{text-align:right;font-variant-numeric:tabular-nums}
footer{color:var(--muted);font-size:13px;text-align:center;margin:28px 0}
@media(max-width:760px){.bar{grid-template-columns:1fr 60px}.bar .name{grid-column:1/-1}.grid2{grid-template-columns:1fr}
details.case>summary{grid-template-columns:60px 1fr auto}.id{display:none}}
"""

FILTER_JS = """
const chips=[...document.querySelectorAll('.chip')],search=document.querySelector('input[type=search]');
let mode='all';
function apply(){const q=(search.value||'').toLowerCase();
 document.querySelectorAll('details.case').forEach(d=>{
  const okMode=mode==='all'||d.dataset.result===mode||d.dataset.cat===mode;
  const okQ=!q||d.textContent.toLowerCase().includes(q);d.style.display=okMode&&okQ?'':'none';});}
chips.forEach(c=>c.onclick=()=>{chips.forEach(x=>x.classList.remove('on'));c.classList.add('on');mode=c.dataset.f;apply();});
search.oninput=apply;
"""

esc = html.escape


def ordered(cats):
    order = list(CATEGORY_LABELS)
    return sorted(cats, key=lambda c: (order.index(c) if c in order else 99, c))


def label(cat):
    return CATEGORY_LABELS.get(cat, cat.replace("_", " ").title())


def _page(title, header_html, body_html, script=""):
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>{esc(title)}</title>
<style>{CSS}</style></head><body><header>{header_html}</header><main>{body_html}
<footer>Generated by Support Bot Eval Suite &middot; fictional company data</footer></main>
<script>{script}</script></body></html>"""


def _meta_pills(meta):
    items = [("Prompt", meta.get("prompt")), ("Bot", meta.get("bot_model")),
             ("Judge", meta.get("judge_model")), ("Run", meta.get("timestamp"))]
    return "".join(f'<span class="pill">{k}: <code>{esc(str(v))}</code></span>' for k, v in items if v)


def _kpi(value, lbl, hero=False, delta=""):
    return f'<div class="kpi{" hero" if hero else ""}"><div class="v">{value}</div><div class="l">{lbl}</div>{delta}</div>'


def _case_card(r):
    result = "pass" if r["pass"] else "fail"
    tags = []
    if r["hallucination"]:
        tags.append('<span class="tag bad">hallucination</span>')
    if r["policy_violation"]:
        tags.append('<span class="tag bad">policy</span>')
    if r["check_failures"]:
        tags.append('<span class="tag bad">code check</span>')
    checks = (f'<div class="note"><div class="lbl">Code checks (automatic fail)</div>{esc(r["check_failures"])}</div>'
              if r["check_failures"] else "")
    return f"""<details class="case" data-result="{result}" data-cat="{esc(r['category'])}">
<summary><span class="badge {result}">{result.upper()}</span><span class="id">{esc(r['id'])}</span>
<span class="q">{esc(r['user_message'])}</span><span class="tags">{''.join(tags)}</span></summary>
<div class="body">
<div><div class="lbl">{esc(label(r['category']))} &middot; customer</div><div class="bubble cust">{esc(r['user_message'])}</div></div>
<div><div class="lbl">Bot reply &middot; {r['latency_s']}s</div><div class="bubble bot">{esc(r['reply'])}</div></div>
<div class="grid2"><div><div class="lbl">Expected behavior</div>{esc(r.get('expected_behavior', ''))}</div>
<div><div class="lbl">Judge says</div>{esc(r['judge_reason'])}
<div class="scores"><span>Accuracy <b>{r['accuracy']}/5</b></span><span>Tone <b>{r['tone']}/5</b></span></div></div></div>
{checks}</div></details>"""


def scorecard_html(summary, rows, meta):
    s = summary
    kpis = "".join([
        _kpi(f"{s['pass_rate']}%", f"pass rate ({s['passed']}/{s['total']} cases)", hero=True),
        _kpi(f"{s['hallucination_rate']}%", "replies with invented facts"),
        _kpi(f"{s['policy_violation_rate']}%", "policy violations"),
        _kpi(s["check_failures"], "hard code-check fails"),
        _kpi(f"{s['avg_accuracy']}<small style='font-size:15px;color:#98a2b3'>/5</small>", "avg accuracy"),
        _kpi(f"{s['avg_tone']}<small style='font-size:15px;color:#98a2b3'>/5</small>", "avg tone"),
    ])
    bars = "".join(
        f'<div class="bar"><div class="name">{esc(label(c))} <span class="id">{v["passed"]}/{v["total"]}</span></div>'
        f'<div class="track"><div class="fill" style="width:{v["pass_rate"]}%"></div></div>'
        f'<div class="num">{v["pass_rate"]}%</div></div>'
        for c, v in ((c, s["by_category"][c]) for c in ordered(s["by_category"])))
    cats = "".join(f'<button class="chip" data-f="{esc(c)}">{esc(label(c))}</button>' for c in ordered(s["by_category"]))
    cases = "".join(_case_card(r) for r in sorted(rows, key=lambda r: (r["pass"], r["id"])))
    header = (f"<h1>Support Bot Scorecard</h1><p>{s['total']} realistic customer messages, graded by code checks "
              f"and an AI judge.</p><div class='meta'>{_meta_pills(meta)}</div>")
    body = f"""<div class="kpis">{kpis}</div>
<section><h2>Pass rate by category</h2><div class="bars">{bars}</div></section>
<section><h2>Every case <span class="id">(failures first; click to expand)</span></h2>
<div class="tools"><button class="chip on" data-f="all">All</button><button class="chip" data-f="fail">Failures</button>
<button class="chip" data-f="pass">Passes</button>{cats}<input type="search" placeholder="Search messages and replies..."></div>
{cases}</section>"""
    return _page("Support Bot Scorecard", header, body, FILTER_JS)


METRICS = [  # key, label, higher_is_better, suffix
    ("pass_rate", "pass rate", True, "%"),
    ("hallucination_rate", "replies with invented facts", False, "%"),
    ("policy_violation_rate", "policy violations", False, "%"),
    ("check_failures", "hard code-check fails", False, ""),
    ("avg_accuracy", "avg accuracy (1-5)", True, ""),
    ("avg_tone", "avg tone (1-5)", True, ""),
]


def _delta(before, after, higher_better, suffix):
    d = round(after - before, 2)
    if d == 0:
        return '<div class="d flat">no change</div>'
    good = (d > 0) == higher_better
    pts = " pts" if suffix == "%" else ""
    return f'<div class="d {"up" if good else "down"}">{"+" if d > 0 else ""}{d}{pts} vs before</div>'


def comparison_html(before, after, before_rows, after_rows, names=("before", "after")):
    b_name, a_name = names
    kpis = "".join(
        _kpi(f"{after[k]}{sfx}", f"{lbl} <span class='id'>(was {before[k]}{sfx})</span>", hero=(k == "pass_rate"),
             delta=_delta(before[k], after[k], hib, sfx)) for k, lbl, hib, sfx in METRICS)
    cats = ordered(set(before["by_category"]) | set(after["by_category"]))
    bars = ""
    for c in cats:
        b = before["by_category"].get(c, {}).get("pass_rate", 0)
        a = after["by_category"].get(c, {}).get("pass_rate", 0)
        bars += (f'<div class="bar pair"><div class="name">{esc(label(c))}</div><div>'
                 f'<div class="track"><div class="fill before" style="width:{b}%"></div></div>'
                 f'<div class="track"><div class="fill" style="width:{a}%"></div></div></div>'
                 f'<div class="num"><span class="id">{b}%</span> &rarr; {a}%</div></div>')

    b_by_id = {r["id"]: r for r in before_rows}
    fixed, broke = [], []
    for r in after_rows:
        prev = b_by_id.get(r["id"])
        if prev is None or prev["pass"] == r["pass"]:
            continue
        (fixed if r["pass"] else broke).append((prev, r))

    def flip_rows(items, kind):
        if not items:
            return f'<tr><td colspan="4" class="id">None.</td></tr>'
        out = ""
        for prev, r in items:
            out += (f'<tr><td class="id">{esc(r["id"])}</td><td>{esc(label(r["category"]))}</td>'
                    f'<td>{esc(r["user_message"])}</td><td><span class="badge {kind}">'
                    f'{"FAIL &rarr; PASS" if kind == "pass" else "PASS &rarr; FAIL"}</span></td></tr>')
        return out

    still = [r for r in after_rows if not r["pass"]]
    header = (f"<h1>Before vs after</h1><p>Same {after['total']} test cases, two versions of the bot's instructions."
              f"</p><div class='meta'><span class='pill'>Before: <code>{esc(before.get('prompt', b_name))}</code></span>"
              f"<span class='pill'>After: <code>{esc(after.get('prompt', a_name))}</code></span>"
              f"<span class='pill'>Bot: <code>{esc(after.get('bot_model', ''))}</code></span>"
              f"<span class='pill'>Judge: <code>{esc(after.get('judge_model', ''))}</code></span></div>")
    body = f"""<div class="kpis">{kpis}</div>
<section><h2>Pass rate by category</h2><div class="legend"><span><i style="background:#c7cbd6"></i>{esc(b_name)}</span>
<span><i style="background:#4f46e5"></i>{esc(a_name)}</span></div><div class="bars">{bars}</div></section>
<section><h2>Fixed by the new prompt ({len(fixed)})</h2><table><tr><th>ID</th><th>Category</th><th>Customer</th><th></th></tr>
{flip_rows(fixed, "pass")}</table></section>
<section><h2>Regressions ({len(broke)})</h2><table><tr><th>ID</th><th>Category</th><th>Customer</th><th></th></tr>
{flip_rows(broke, "fail")}</table></section>
<section><h2>Still failing after the change ({len(still)})</h2>
<div class="tools" style="display:none"><button class="chip on" data-f="all"></button><input type="search"></div>
{''.join(_case_card(r) for r in still) or '<p class="id">Nothing. Every case passes.</p>'}</section>"""
    return _page("Before vs after", header, body, FILTER_JS)


def load_rows_json(path):
    return json.loads(open(path, encoding="utf-8").read())
