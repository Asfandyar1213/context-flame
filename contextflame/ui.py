"""Local web dashboard, FTS5 search API, live compression toggle, and SVG export."""

from __future__ import annotations

import html
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

from .proxy import ProxyConfig
from .storage import SessionStore


FONT_DIR = Path(__file__).with_name("fonts")

DASHBOARD_HTML = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>ContextFlame — where your tokens go</title>
<style>
  @font-face { font-family: "Archivo"; font-weight: 500; font-style: normal; font-display: swap;
    src: url("/fonts/archivo-500.woff2") format("woff2"); }
  @font-face { font-family: "Archivo"; font-weight: 600; font-style: normal; font-display: swap;
    src: url("/fonts/archivo-600.woff2") format("woff2"); }
  @font-face { font-family: "Archivo"; font-weight: 700; font-style: normal; font-display: swap;
    src: url("/fonts/archivo-700.woff2") format("woff2"); }
  @font-face { font-family: "Plex Mono"; font-weight: 400; font-style: normal; font-display: swap;
    src: url("/fonts/ibm-plex-mono-400.woff2") format("woff2"); }
  @font-face { font-family: "Plex Mono"; font-weight: 500; font-style: normal; font-display: swap;
    src: url("/fonts/ibm-plex-mono-500.woff2") format("woff2"); }

  :root {
    --soot: #17130f;
    --ash: #201a14;
    --ink: #f4ede4;
    --smoke: #a2937f;
    --rule: #352b21;
    --heat-history: #3b3358;
    --heat-system: #55689a;
    --heat-skills: #8e4f91;
    --heat-tools: #c25c2e;
    --heat-files: #e3a33c;
    --heat-out: #d8372c;
    --ember: #e3a33c;
  }
  * { box-sizing: border-box; }
  html, body { margin: 0; background: var(--soot); color: var(--ink); }
  body {
    font-family: "Archivo", "Helvetica Neue", Arial, sans-serif;
    font-weight: 500;
    font-size: 15px;
    line-height: 1.5;
    -webkit-font-smoothing: antialiased;
  }
  .mono, .num { font-family: "Plex Mono", ui-monospace, Consolas, monospace; font-variant-numeric: tabular-nums; }

  .top {
    border-bottom: 1px solid var(--rule);
    padding: 18px 32px;
  }
  .top-inner {
    max-width: 1100px; margin: 0 auto;
    display: flex; align-items: center; justify-content: space-between; gap: 20px; flex-wrap: wrap;
  }
  .wordmark { display: flex; align-items: baseline; gap: 10px; font-weight: 700; font-size: 19px; letter-spacing: -0.012em; }
  .wordmark .ver { font-family: "Plex Mono", ui-monospace, monospace; font-size: 11px; font-weight: 400; color: var(--smoke); letter-spacing: 0.02em; }
  .controls { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }

  .btn {
    font: inherit; font-size: 13px;
    color: var(--ink);
    background: transparent;
    border: 1px solid var(--rule);
    border-radius: 2px;
    padding: 7px 12px;
    cursor: pointer;
  }
  .btn:hover { border-color: var(--smoke); }
  .btn:focus-visible, select:focus-visible, input:focus-visible { outline: 2px solid var(--ember); outline-offset: 2px; }
  .btn.is-on { border-color: var(--ember); color: var(--ember); }
  .btn.is-on::before { content: ""; display: inline-block; width: 7px; height: 7px; margin-right: 7px; background: var(--ember); border-radius: 50%; vertical-align: 1px; }

  select {
    font: inherit; font-size: 13px;
    color: var(--ink); background: var(--ash);
    border: 1px solid var(--rule); border-radius: 2px;
    padding: 7px 10px; max-width: 320px;
  }

  main { max-width: 1100px; margin: 0 auto; padding: 28px 32px 72px; }

  .session-line {
    margin: 0 0 22px;
    font-family: "Plex Mono", ui-monospace, monospace;
    font-size: 12px; color: var(--smoke);
    letter-spacing: 0.01em;
    word-break: break-all;
  }

  .figures {
    display: grid;
    grid-template-columns: repeat(4, 1fr);
    border-top: 1px solid var(--rule);
    border-bottom: 1px solid var(--rule);
    padding: 18px 0 20px;
    gap: 24px;
  }
  .fig { padding-left: 20px; border-left: 1px solid var(--rule); }
  .fig:first-child { padding-left: 0; border-left: 0; }
  .fig-val { font-family: "Plex Mono", ui-monospace, monospace; font-variant-numeric: tabular-nums;
             font-size: 34px; font-weight: 500; line-height: 1.1; letter-spacing: -0.02em; }
  .fig-unit { font-size: 14px; color: var(--smoke); margin-left: 3px; }
  .fig-label { font-size: 12.5px; color: var(--smoke); margin-top: 6px; }
  .fig-note { display: block; font-family: "Plex Mono", ui-monospace, monospace; font-size: 11.5px; color: var(--heat-files); margin-top: 3px; }
  .fig-note.is-flat { color: var(--smoke); }

  section { margin-top: 40px; }
  h2 { font-size: 17px; font-weight: 600; letter-spacing: -0.008em; margin: 0 0 4px; }
  .sub { margin: 0 0 18px; font-size: 13px; color: var(--smoke); max-width: 64ch; }

  .ruler { display: grid; grid-template-columns: 78px 1fr 92px; gap: 14px; margin-bottom: 4px; }
  .ruler-ticks { position: relative; height: 18px; border-bottom: 1px solid var(--rule); }
  .ruler-ticks span {
    position: absolute; bottom: 4px; transform: translateX(-50%);
    font-family: "Plex Mono", ui-monospace, monospace; font-size: 10.5px; color: var(--smoke);
  }
  .ruler-ticks span:first-child { transform: none; }
  .ruler-ticks span:last-child { transform: translateX(-100%); }

  .strip-row { display: grid; grid-template-columns: 78px 1fr 92px; gap: 14px; align-items: center; padding: 7px 0; }
  .strip-turn { font-family: "Plex Mono", ui-monospace, monospace; font-size: 12px; color: var(--smoke); }
  .track { height: 30px; display: flex; background: #120f0c; border: 1px solid var(--rule); overflow: hidden; }
  .seg { height: 100%; animation: swelter 520ms cubic-bezier(.2,.7,.3,1) both; }
  .strip-total { font-family: "Plex Mono", ui-monospace, monospace; font-size: 13px; text-align: right; }
  .strip-total small { display: block; font-size: 10.5px; color: var(--smoke); }
  @keyframes swelter { from { transform: scaleX(0); } to { transform: scaleX(1); } }

  .legend { display: flex; flex-wrap: wrap; gap: 18px; list-style: none; margin: 16px 0 0; padding: 0; }
  .legend li { display: flex; align-items: center; gap: 7px; font-size: 12.5px; color: var(--smoke); }
  .swatch { width: 11px; height: 11px; border-radius: 1px; flex: none; }

  .alert { padding: 12px 0 12px 16px; border-left: 3px solid var(--heat-out); margin-bottom: 2px; }
  .alert.medium { border-left-color: var(--heat-files); }
  .alert-head { display: flex; gap: 10px; align-items: baseline; flex-wrap: wrap; }
  .alert-rule { font-family: "Plex Mono", ui-monospace, monospace; font-size: 12px; color: var(--ink); }
  .alert-sev { font-size: 11px; color: var(--smoke); }
  .alert-msg { font-size: 13.5px; color: var(--ink); margin-top: 3px; }
  .alert-fix { margin-top: 6px; font-family: "Plex Mono", ui-monospace, monospace; font-size: 12px; color: var(--heat-files); }
  .quiet { font-size: 13.5px; color: var(--smoke); }

  .search { display: flex; gap: 8px; }
  .search input {
    font-family: "Plex Mono", ui-monospace, monospace; font-size: 13px;
    flex: 1; min-width: 200px;
    background: var(--ash); color: var(--ink);
    border: 1px solid var(--rule); border-radius: 2px;
    padding: 9px 12px;
  }
  .search input::placeholder { color: #6a5c4c; }

  .hit { padding: 12px 0; border-bottom: 1px solid var(--rule); font-size: 13px; }
  .hit-src { font-family: "Plex Mono", ui-monospace, monospace; font-size: 12px; color: var(--ink); }
  .hit-session { font-family: "Plex Mono", ui-monospace, monospace; font-size: 11px; color: var(--smoke); margin-left: 8px; }
  .hit-snip { display: block; margin-top: 5px; font-family: "Plex Mono", ui-monospace, monospace;
              font-size: 12px; color: var(--smoke); white-space: pre-wrap; word-break: break-word; }
  .hit-snip mark { background: var(--ember); color: #23190c; padding: 0 2px; }

  table { width: 100%; border-collapse: collapse; font-size: 13px; }
  th { text-align: left; font-weight: 500; font-size: 12px; color: var(--smoke); padding: 0 10px 8px 0; border-bottom: 1px solid var(--rule); }
  td { padding: 9px 10px 9px 0; border-bottom: 1px solid var(--rule); vertical-align: top; }
  th.n, td.n { text-align: right; font-family: "Plex Mono", ui-monospace, monospace; font-variant-numeric: tabular-nums; }
  td.mono { font-family: "Plex Mono", ui-monospace, monospace; font-size: 12.5px; }
  td.prev { color: var(--smoke); max-width: 420px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }

  .empty { padding: 26px 0; border-top: 1px solid var(--rule); border-bottom: 1px solid var(--rule); color: var(--smoke); font-size: 13.5px; }

  @media (max-width: 760px) {
    .top, main { padding-left: 18px; padding-right: 18px; }
    .figures { grid-template-columns: 1fr 1fr; gap: 18px 0; }
    .fig:nth-child(3) { padding-left: 0; border-left: 0; }
    .fig-val { font-size: 26px; }
    .ruler, .strip-row { grid-template-columns: 52px 1fr 68px; gap: 10px; }
    td.prev { max-width: 140px; }
  }
  @media (prefers-reduced-motion: reduce) {
    .seg { animation: none; }
  }
</style>
</head>
<body>
<header class="top">
  <div class="top-inner">
    <div class="wordmark">ContextFlame <span class="ver">v1.0</span></div>
    <div class="controls">
      <select id="sessionSelect" aria-label="Session"></select>
      <button id="compressBtn" class="btn" onclick="toggleCompress()">Auto-Shrink: off</button>
      <button class="btn" onclick="exportSVG()">Download SVG</button>
      <button class="btn" onclick="loadAll()">Refresh</button>
    </div>
  </div>
</header>

<main>
  <p class="session-line" id="sessionLine">Reading the local database…</p>

  <div class="figures" id="figures"></div>

  <section>
    <h2>What each turn carried</h2>
    <p class="sub">Every bar is one request. The width is the size of that request against the largest turn in this session.</p>
    <div class="ruler">
      <span></span>
      <div class="ruler-ticks" id="rulerTicks"></div>
      <span></span>
    </div>
    <div id="flamegraph"></div>
    <ul class="legend">
      <li><span class="swatch" style="background:var(--heat-system)"></span>System prompt</li>
      <li><span class="swatch" style="background:var(--heat-skills)"></span>Skills and CLAUDE.md</li>
      <li><span class="swatch" style="background:var(--heat-tools)"></span>Tool schemas</li>
      <li><span class="swatch" style="background:var(--heat-out)"></span>Tool output</li>
      <li><span class="swatch" style="background:var(--heat-files)"></span>File reads</li>
      <li><span class="swatch" style="background:var(--heat-history)"></span>History</li>
    </ul>
  </section>

  <section>
    <h2>What to fix</h2>
    <p class="sub">Alerts come from the latest turn of the selected session.</p>
    <div id="alerts"></div>
  </section>

  <section>
    <h2>Search the archive</h2>
    <p class="sub">Auto-Shrink moves raw tool output out of the prompt and into SQLite FTS5. Search it here.</p>
    <form class="search" onsubmit="event.preventDefault(); searchArchive();">
      <input id="ftsInput" placeholder="FATAL, nav-item, connection refused" aria-label="Search archived tool output">
      <button class="btn" type="submit">Search</button>
    </form>
    <div id="ftsResults"></div>
  </section>

  <section>
    <h2>Biggest segments of the latest turn</h2>
    <p class="sub">The ten largest pieces of the selected turn, largest first.</p>
    <table>
      <thead><tr><th>Source</th><th>Kind</th><th class="n">Tokens</th><th>Start of the text</th></tr></thead>
      <tbody id="hogs"></tbody>
    </table>
  </section>
</main>

<script>
const ESC = s => String(s ?? '').replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;');
const HEAT = {
  system_prompt: 'var(--heat-system)', skills_rules: 'var(--heat-skills)',
  tool_definitions: 'var(--heat-tools)', tool_outputs: 'var(--heat-out)',
  file_reads: 'var(--heat-files)', history: 'var(--heat-history)'
};
const KIND = {
  system_prompt: 'System prompt', skills_rules: 'Skills', tool_definitions: 'Tool schemas',
  tool_outputs: 'Tool output', file_reads: 'File read', history: 'History'
};
const num = n => Number(n || 0).toLocaleString('en-US');

async function loadConfig() {
  const cfg = await (await fetch('/api/config')).json();
  const btn = document.getElementById('compressBtn');
  btn.textContent = 'Auto-Shrink: ' + (cfg.compress_enabled ? 'on' : 'off');
  btn.classList.toggle('is-on', !!cfg.compress_enabled);
  btn.setAttribute('aria-pressed', cfg.compress_enabled ? 'true' : 'false');
}

async function toggleCompress() {
  await fetch('/api/config', { method: 'POST', headers: {'Content-Type':'application/json'}, body: JSON.stringify({toggle: true}) });
  await loadConfig();
}

async function loadAll() {
  await loadConfig();
  const sessions = await (await fetch('/api/sessions')).json();
  const sel = document.getElementById('sessionSelect');
  const prev = sel.value;
  if (!sessions.length) {
    sel.innerHTML = '<option>No sessions yet</option>';
    document.getElementById('figures').innerHTML = '';
    document.getElementById('sessionLine').textContent = 'The database is empty. Start the proxy, or run with --demo to see a sample session.';
    document.getElementById('flamegraph').innerHTML = '<div class="empty">No turns recorded yet.</div>';
    document.getElementById('alerts').innerHTML = '<div class="quiet">Nothing to check yet.</div>';
    return;
  }
  sel.innerHTML = sessions.map(s => `<option value="${ESC(s.session_id)}">${ESC(s.session_id)} · ${s.turn_count} turns</option>`).join('');
  if (prev && sessions.some(s => s.session_id === prev)) sel.value = prev;
  document.getElementById('sessionLine').textContent =
    `${sel.value} · ${sessions.find(s => s.session_id === sel.value).model} · ${sessions.find(s => s.session_id === sel.value).turn_count} turns recorded`;
  if (sel.value) await loadSession(sel.value);
}

async function loadSession(id) {
  const turns = await (await fetch('/api/turns?session_id=' + encodeURIComponent(id))).json();
  const sessions = await (await fetch('/api/sessions')).json();
  const meta = sessions.find(s => s.session_id === id);
  if (meta) document.getElementById('sessionLine').textContent =
    `${id} · ${meta.model} · ${meta.turn_count} turns recorded`;
  if (!turns.length) return;

  const last = turns[turns.length - 1];
  const cost = turns.reduce((a, t) => a + t.estimated_cost_usd, 0);
  const saved = turns.reduce((a, t) => a + (t.tokens_saved || 0), 0);
  const dollars = turns.reduce((a, t) => a + (t.dollars_saved || 0), 0);

  document.getElementById('figures').innerHTML = `
    <div class="fig">
      <div class="fig-val">${num(last.total_tokens)}<span class="fig-unit">tok</span></div>
      <div class="fig-label">in the window now</div>
    </div>
    <div class="fig">
      <div class="fig-val">${last.utilization_pct}<span class="fig-unit">%</span></div>
      <div class="fig-label">of a ${num(last.context_window)} token window</div>
    </div>
    <div class="fig">
      <div class="fig-val">${num(saved)}</div>
      <div class="fig-label">tokens Auto-Shrink kept out</div>
    </div>
    <div class="fig">
      <div class="fig-val">$${cost.toFixed(4)}</div>
      <div class="fig-label">spent this session</div>
      <span class="fig-note${saved ? '' : ' is-flat'}">${saved ? 'saved $' + dollars.toFixed(4) : 'no savings yet'}</span>
    </div>`;

  const maxTok = Math.max(...turns.map(t => t.total_tokens), 1);
  document.getElementById('rulerTicks').innerHTML = [0, 0.25, 0.5, 0.75, 1].map(p =>
    `<span style="left:${(p * 100).toFixed(2)}%">${num(Math.round(maxTok * p))}</span>`).join('');

  document.getElementById('flamegraph').innerHTML = turns.map((t, idx) => {
    const segs = Object.entries(t.buckets).filter(([, v]) => v > 0).map(([k, v]) =>
      `<span class="seg" style="width:${((v / maxTok) * 100).toFixed(2)}%;background:${HEAT[k] || 'var(--heat-history)'}"
             title="${ESC(KIND[k] || k)}: ${num(v)} tokens"></span>`).join('');
    const savedHere = (t.tokens_saved || 0);
    return `<div class="strip-row">
      <span class="strip-turn">Turn ${idx + 1}</span>
      <div class="track">${segs}</div>
      <span class="strip-total">${num(t.total_tokens)}${savedHere ? `<small>−${num(savedHere)}</small>` : ''}</span>
    </div>`;
  }).join('');

  const alerts = last.alerts || [];
  document.getElementById('alerts').innerHTML = alerts.length
    ? alerts.map(a => `<div class="alert ${a.severity === 'medium' ? 'medium' : ''}">
        <div class="alert-head">
          <span class="alert-rule">${ESC(a.rule)}</span>
          <span class="alert-sev">${ESC(a.severity)} severity</span>
        </div>
        <div class="alert-msg">${ESC(a.message)}</div>
        ${a.suggestion ? `<div class="alert-fix">${ESC(a.suggestion)}</div>` : ''}
      </div>`).join('')
    : '<div class="quiet">No alerts on the latest turn. Nothing is bloated.</div>';

  const sorted = [...(last.segments || [])].sort((a, b) => b.tokens - a.tokens).slice(0, 10);
  document.getElementById('hogs').innerHTML = sorted.map(s => `<tr>
      <td class="mono">${ESC(s.label)}</td>
      <td>${ESC(KIND[s.category] || s.category)}</td>
      <td class="n">${num(s.tokens)}</td>
      <td class="prev">${ESC(s.preview)}</td>
    </tr>`).join('');
}

async function searchArchive() {
  const q = document.getElementById('ftsInput').value.trim();
  const box = document.getElementById('ftsResults');
  if (!q) { box.innerHTML = '<div class="quiet" style="margin-top:12px">Type a word to search.</div>'; return; }
  const rows = await (await fetch('/api/search?q=' + encodeURIComponent(q))).json();
  box.innerHTML = rows.length
    ? rows.map(r => `<div class="hit">
        <span class="hit-src">${ESC(r.source)}</span><span class="hit-session">${ESC(r.session_id)}</span>
        <span class="hit-snip">${ESC(r.snippet).replace(/\\[\\[([^\\]]*)\\]\\]/g, '<mark>$1</mark>')}</span>
      </div>`).join('')
    : `<div class="quiet" style="margin-top:12px">No archived output matches “${ESC(q)}”.</div>`;
}

function exportSVG() {
  const sid = document.getElementById('sessionSelect').value;
  if (sid) window.open('/api/export.svg?session_id=' + encodeURIComponent(sid), '_blank');
}

document.getElementById('sessionSelect').addEventListener('change', e => loadSession(e.target.value));
loadAll();
</script>
</body>
</html>
"""


SVG_COLORS = {
    "system_prompt": "#55689a",
    "skills_rules": "#8e4f91",
    "tool_definitions": "#c25c2e",
    "tool_outputs": "#d8372c",
    "file_reads": "#e3a33c",
    "history": "#3b3358",
}


def _render_svg(session_id: str, turns: list[dict[str, Any]]) -> str:
    max_tok = max((t["total_tokens"] for t in turns), default=1)
    height = 92 + len(turns) * 36
    rows = []
    for i, t in enumerate(turns):
        y = 74 + i * 36
        x = 96.0
        rows.append(
            f'<text x="20" y="{y + 17}" fill="#a2937f" font-family="monospace" font-size="12">Turn {i + 1}</text>'
        )
        rows.append(f'<rect x="88" y="{y}" width="640" height="24" fill="#120f0c" stroke="#352b21"/>')
        for k, v in t["buckets"].items():
            if v <= 0:
                continue
            w = max(2.0, (v / max_tok) * 640.0)
            rows.append(
                f'<rect x="{x:.1f}" y="{y + 1}" width="{w:.1f}" height="22" fill="{SVG_COLORS.get(k, "#3b3358")}"/>'
            )
            x += w
        rows.append(
            f'<text x="744" y="{y + 17}" fill="#f4ede4" font-family="monospace" font-size="12">{t["total_tokens"]:,}</text>'
        )
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="880" height="{height}" style="background:#17130f">'
        f'<text x="20" y="30" fill="#f4ede4" font-family="sans-serif" font-size="17" font-weight="bold">ContextFlame</text>'
        f'<text x="20" y="50" fill="#a2937f" font-family="monospace" font-size="12">{html.escape(session_id)}</text>'
        + "".join(rows)
        + "</svg>"
    )


def make_ui_handler(store: SessionStore, proxy_config: ProxyConfig | None = None):
    class ContextFlameUIHandler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:
            return

        def _send_json(self, data: Any, status: int = 200) -> None:
            body = json.dumps(data).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _send_bytes(self, body: bytes, content_type: str) -> None:
            self.send_response(200)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _send_font(self, name: str) -> None:
            # Only files listed in the font directory are served, so a crafted
            # path cannot reach the rest of the disk.
            candidate = (FONT_DIR / name).resolve()
            if candidate.parent != FONT_DIR.resolve() or candidate.suffix != ".woff2" or not candidate.is_file():
                self._send_json({"error": "Not found"}, status=404)
                return
            self._send_bytes(candidate.read_bytes(), "font/woff2")

        def do_GET(self) -> None:
            parsed = urlparse(self.path)
            qs = parse_qs(parsed.query)
            if parsed.path == "/":
                self._send_bytes(DASHBOARD_HTML.encode("utf-8"), "text/html; charset=utf-8")
                return
            if parsed.path.startswith("/fonts/"):
                self._send_font(parsed.path[len("/fonts/"):])
                return
            if parsed.path == "/api/config":
                self._send_json({"compress_enabled": bool(proxy_config and proxy_config.compress_enabled)})
                return
            if parsed.path == "/api/sessions":
                self._send_json(store.list_sessions())
                return
            if parsed.path == "/api/turns":
                sid = (qs.get("session_id") or [""])[0]
                self._send_json(store.get_session_turns(sid))
                return
            if parsed.path == "/api/search":
                q = (qs.get("q") or [""])[0]
                sid = (qs.get("session_id") or [None])[0]
                self._send_json(store.search_archive(q, session_id=sid))
                return
            if parsed.path == "/api/export.svg":
                sid = (qs.get("session_id") or [""])[0]
                svg = _render_svg(sid, store.get_session_turns(sid)).encode("utf-8")
                self._send_bytes(svg, "image/svg+xml")
                return
            self._send_json({"error": "Not found"}, status=404)

        def do_POST(self) -> None:
            if self.path == "/api/config" and proxy_config is not None:
                length = int(self.headers.get("Content-Length", "0"))
                raw = self.rfile.read(length) if length > 0 else b"{}"
                data = json.loads(raw.decode("utf-8"))
                if data.get("toggle"):
                    proxy_config.compress_enabled = not proxy_config.compress_enabled
                elif "compress_enabled" in data:
                    proxy_config.compress_enabled = bool(data["compress_enabled"])
                self._send_json({"compress_enabled": proxy_config.compress_enabled})
                return
            self._send_json({"error": "Not found"}, status=404)

    return ContextFlameUIHandler


def start_ui_server(
    port: int,
    store: SessionStore,
    proxy_config: ProxyConfig | None = None,
) -> tuple[ThreadingHTTPServer, threading.Thread]:
    server = ThreadingHTTPServer(("127.0.0.1", port), make_ui_handler(store, proxy_config))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, thread
