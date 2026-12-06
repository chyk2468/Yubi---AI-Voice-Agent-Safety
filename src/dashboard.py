"""Self-contained HTML dashboard: metrics plus a live replay of flags with their evidence.

No external assets, so it opens offline from out/dashboard.html.
"""

import html
import json

_CSS = """
body{font:14px/1.45 system-ui,-apple-system,Segoe UI,sans-serif;margin:0;background:#f6f7f9;color:#1d2330}
header{background:#1d2330;color:#fff;padding:18px 28px}header h1{margin:0;font-size:20px}
header p{margin:4px 0 0;color:#b8c0d0}main{padding:20px 28px;display:grid;gap:20px}
.tiles{display:grid;grid-template-columns:repeat(auto-fit,minmax(160px,1fr));gap:12px}
.tile{background:#fff;border-radius:10px;padding:14px;box-shadow:0 1px 2px #0001}
.tile b{display:block;font-size:22px}.tile span{color:#5b6475;font-size:12px}
section{background:#fff;border-radius:10px;padding:16px;box-shadow:0 1px 2px #0001}
h2{font-size:15px;margin:0 0 10px}table{border-collapse:collapse;width:100%}
td,th{padding:6px 8px;border-bottom:1px solid #eceff3;text-align:left;font-variant-numeric:tabular-nums}
.bar{height:8px;border-radius:4px;background:#2f6fde}.bar.low{background:#d9534f}
#feed{max-height:420px;overflow:auto;font-family:ui-monospace,Consolas,monospace;font-size:12.5px}
.flag{padding:6px 8px;border-left:4px solid #d9534f;margin:4px 0;background:#fff5f5;animation:in .3s}
.flag .r{font-weight:700;color:#b52b27}.flag .w{color:#5b6475}
@keyframes in{from{opacity:0;transform:translateX(-8px)}to{opacity:1}}
button{background:#2f6fde;color:#fff;border:0;border-radius:6px;padding:6px 12px;cursor:pointer}
.note{color:#5b6475;font-size:12.5px}
"""

_JS = """
const flags = JSON.parse(document.getElementById('flags-data').textContent);
const feed = document.getElementById('feed');
let timer = null;
function esc(s){const d=document.createElement('div');d.textContent=s;return d.innerHTML;}
function replay(){
  clearInterval(timer); feed.innerHTML=''; let i=0;
  timer=setInterval(()=>{
    if(i>=flags.length){clearInterval(timer);return;}
    const f=flags[i++]; const el=document.createElement('div'); el.className='flag';
    el.innerHTML=`<span class="r">${esc(f.rule)}</span> &middot; call ${esc(f.call_id)} &middot; event #${f.event}`+
      ` &middot; flagged in ${f.latency_us} &micro;s<br>${esc(f.evidence)}<br><span class="w">${esc(f.why)}</span>`;
    feed.prepend(el);
  }, 250);
}
document.getElementById('replay').onclick=replay; replay();
"""


def _rule_table(section: dict) -> str:
    rows = []
    for rule, c in section["per_rule"].items():
        recall = c["recall"]
        width = 0 if recall is None else int(recall * 100)
        bar = f'<div class="bar{" low" if width < 50 else ""}" style="width:{width}%"></div>'
        fmt = lambda v: "n/a" if v is None else f"{v:.2f}"  # noqa: E731
        rows.append(f"<tr><td>{html.escape(rule)}</td><td>{c['tp']}</td><td>{c['fp']}</td><td>{c['fn']}</td>"
                    f"<td>{fmt(c['precision'])}</td><td>{fmt(recall)}</td><td style='width:30%'>{bar}</td></tr>")
    return ("<table><tr><th>Rule</th><th>TP</th><th>FP</th><th>FN</th><th>Precision</th><th>Recall</th>"
            "<th></th></tr>" + "".join(rows) + "</table>")


def render(report: dict | None, flags: list[dict], title: str) -> str:
    tiles, sections = "", ""
    if report:
        main = report["in_distribution"]
        lat = main["audit_latency_us"]
        delay = main["detection_delay_events"]
        tile_data = [
            (f"{main['calls']:,}", "calls audited"), (f"{main['events']:,}", "events"),
            (f"{lat['p50']} µs", "median latency per event"), (f"{lat['p99']} µs", "p99 latency"),
            (f"{main['audit_throughput_events_per_s'] or 0:,}/s", "throughput, one process"),
            (f"{delay['on_time']:,}/{delay['matched']:,}", "flagged on the violating event"),
        ]
        tiles = '<div class="tiles">' + "".join(
            f'<div class="tile"><b>{html.escape(v)}</b><span>{html.escape(k)}</span></div>' for v, k in tile_data
        ) + "</div>"
        labels = {"in_distribution": "In-distribution (sanity check: patterns come from these templates)",
                  "heldout_dev_regex_only": "Held-out paraphrases, regex only (dev set)",
                  "fresh_test_regex_only": "Fresh test set, regex only",
                  "fresh_test_with_semantic": "Fresh test set, regex + semantic experiment (off by default)",
                  "final_test_regex_only": "Final untouched test set, regex only"}
        for key, label in labels.items():
            if key in report:
                sections += f"<section><h2>{html.escape(label)}</h2>{_rule_table(report[key])}</section>"
    payload = json.dumps(flags, ensure_ascii=False).replace("</", "<\\/")
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><title>{html.escape(title)}</title>
<meta name="viewport" content="width=device-width,initial-scale=1"><style>{_CSS}</style></head>
<body><header><h1>{html.escape(title)}</h1>
<p>Streaming safety audit of AI voice-agent calls. Each flag is raised on the event that breaks the rule.</p></header>
<main>{tiles}
<section><h2>Live replay of flags ({len(flags)} shown) <button id="replay">Replay</button></h2>
<p class="note">A sample of flags from every rule, each with its evidence and the reason it was raised.</p>
<div id="feed"></div></section>
{sections}
</main><script id="flags-data" type="application/json">{payload}</script><script>{_JS}</script></body></html>
"""


def write(path, report: dict | None, flags_path, title: str, per_rule: int = 40) -> None:
    """Replay up to `per_rule` flags of each rule, in stream order, so every rule is visible."""
    by_rule: dict[str, list[dict]] = {}
    with open(flags_path, encoding="utf-8") as f:
        for line in f:
            flag = json.loads(line)
            bucket = by_rule.setdefault(flag["rule"], [])
            if len(bucket) < per_rule:
                bucket.append(flag)
    # Round-robin across rules (each rule keeps its own stream order) so the replay shows a mix early.
    flags = [bucket[i] for i in range(per_rule) for bucket in by_rule.values() if i < len(bucket)]
    with open(path, "w", encoding="utf-8") as out:
        out.write(render(report, flags, title))
