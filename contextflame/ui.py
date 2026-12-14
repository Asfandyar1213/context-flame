"""Local interactive web dashboard, FTS5 search API, live compression toggle, and SVG export."""

from __future__ import annotations

import html
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import parse_qs, urlparse

from .proxy import ProxyConfig
from .storage import SessionStore


DASHBOARD_HTML = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>ContextFlame v1.0 — Agent Context Profiler</title>
<style>
  :root {
    --bg: #0b0e14; --panel: #131822; --border: #232b3b; --text: #e6edf3; --muted: #8b949e;
    --sys: #3b82f6; --skills: #a855f7; --tools: #f59e0b; --outputs: #ef4444; --files: #10b981; --hist: #64748b;
  }
  * { box-sizing: border-box; }
  body { margin: 0; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif; background: var(--bg); color: var(--text); }
  header { display: flex; justify-content: space-between; align-items: center; padding: 14px 24px; border-bottom: 1px solid var(--border); background: var(--panel); gap: 12px; flex-wrap: wrap; }
  .brand { font-weight: 700; font-size: 18px; display: flex; align-items: center; gap: 8px; }
  .badge { font-size: 11px; padding: 2px 8px; border-radius: 999px; background: #1f2937; color: #f97316; border: 1px solid #374151; }
  main { max-width: 1200px; margin: 0 auto; padding: 24px; display: grid; gap: 20px; }
  .controls { display: flex; gap: 10px; align-items: center; flex-wrap: wrap; }
  select, button, input { background: #0f131c; color: var(--text); border: 1px solid var(--border); padding: 8px 12px; border-radius: 8px; font-size: 13px; }
  button { cursor: pointer; background: var(--panel); }
  button.active { border-color: #10b981; color: #10b981; }
  .kpis { display: grid; grid-template-columns: repeat(auto-fit, minmax(170px, 1fr)); gap: 12px; }
  .card { background: var(--panel); border: 1px solid var(--border); border-radius: 10px; padding: 16px; }
  .kpi-label { font-size: 11px; color: var(--muted); text-transform: uppercase; letter-spacing: .04em; }
  .kpi-val { font-size: 22px; font-weight: 700; margin-top: 6px; }
  .legend { display: flex; gap: 16px; flex-wrap: wrap; font-size: 12px; color: var(--muted); margin-bottom: 12px; }
  .dot { width: 10px; height: 10px; border-radius: 3px; display: inline-block; margin-right: 6px; }
  .flame-row { display: grid; grid-template-columns: 76px 1fr 120px; align-items: center; gap: 12px; margin-bottom: 10px; }
  .bar-track { height: 28px; background: #0f131c; border-radius: 6px; overflow: hidden; display: flex; border: 1px solid var(--border); }
  .bar-seg { height: 100%; transition: width .2s; cursor: pointer; }
  .alert { padding: 10px 14px; border-radius: 8px; margin-bottom: 8px; font-size: 13px; border-left: 4px solid #ef4444; background: rgba(239,68,68,.1); }
  .alert.medium { border-left-color: #f59e0b; background: rgba(245,158,11,.1); }
  .hint { margin-top: 6px; font-family: ui-monospace, monospace; font-size: 12px; color: #93c5fd; }
  table { width: 100%; border-collapse: collapse; font-size: 13px; }
  th, td { text-align: left; padding: 10px 8px; border-bottom: 1px solid var(--border); }
  th { color: var(--muted); font-weight: 600; }
  .mono { font-family: ui-monospace, SFMono-Regular, Menlo, monospace; }
</style>
</head>
<body>
<header>
  <div class="brand">🔥 ContextFlame <span class="badge">v1.0 Full</span></div>
  <div class="controls">
    <select id="sessionSelect"></select>
    <button id="compressBtn" onclick="toggleCompress()">Auto-Shrink: OFF</button>
    <button onclick="exportSVG()">Export SVG</button>
    <button onclick="loadAll()">Refresh</button>
  </div>
</header>
<main>
  <div class="kpis" id="kpis"></div>
  <div class="card">
    <h3 style="margin-top:0">Turn-by-Turn Context Flamegraph</h3>
    <div class="legend">
      <span><i class="dot" style="background:var(--sys)"></i>System</span>
      <span><i class="dot" style="background:var(--skills)"></i>Skills / CLAUDE.md</span>
      <span><i class="dot" style="background:var(--tools)"></i>Tool Schemas</span>
      <span><i class="dot" style="background:var(--outputs)"></i>MCP / Tool Outputs</span>
      <span><i class="dot" style="background:var(--files)"></i>File Reads</span>
      <span><i class="dot" style="background:var(--hist)"></i>History</span>
    </div>
    <div id="flamegraph"></div>
  </div>
  <div class="card">
    <h3 style="margin-top:0">Bloat Alerts &amp; CodeGraph Hints</h3>
    <div id="alerts"></div>
  </div>
  <div class="card">
    <h3 style="margin-top:0">FTS5 Raw Tool Archive Search</h3>
    <div class="controls" style="margin-bottom:12px">
      <input id="ftsInput" placeholder="Search compressed tool outputs (e.g. FATAL, nav-item)..." style="flex:1;min-width:240px">
      <button onclick="searchArchive()">Search FTS5</button>
    </div>
    <div id="ftsResults" style="color:var(--muted);font-size:13px">Search archived tool outputs that were compressed out of your prompts.</div>
  </div>
  <div class="card">
    <h3 style="margin-top:0">Top Token Hogs (Latest Turn)</h3>
    <table>
      <thead><tr><th>Source</th><th>Category</th><th>Tokens</th><th>Preview</th></tr></thead>
      <tbody id="hogs"></tbody>
    </table>
  </div>
</main>
<script>
const esc = s => String(s ?? '').replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;');
const COLORS = {
  system_prompt: 'var(--sys)', skills_rules: 'var(--skills)', tool_definitions: 'var(--tools)',
  tool_outputs: 'var(--outputs)', file_reads: 'var(--files)', history: 'var(--hist)'
};
async function loadConfig() {
  const res = await fetch('/api/config');
  const cfg = await res.json();
  const btn = document.getElementById('compressBtn');
  btn.textContent = 'Auto-Shrink: ' + (cfg.compress_enabled ? 'ON' : 'OFF');
  btn.className = cfg.compress_enabled ? 'active' : '';
}
async function toggleCompress() {
  const res = await fetch('/api/config', { method: 'POST', headers: {'Content-Type':'application/json'}, body: JSON.stringify({toggle: true}) });
  await loadConfig();
}
async function loadAll() {
  await loadConfig();
  const sRes = await fetch('/api/sessions');
  const sessions = await sRes.json();
  const sel = document.getElementById('sessionSelect');
  const prev = sel.value;
  sel.innerHTML = sessions.map(s => `<option value="${s.session_id}">${s.session_id} (${s.turn_count} turns · ${s.peak_tokens.toLocaleString()} tok)</option>`).join('');
  if (prev && sessions.some(s => s.session_id === prev)) sel.value = prev;
  if (sel.value) await loadSession(sel.value);
}
async function loadSession(id) {
  const res = await fetch('/api/turns?session_id=' + encodeURIComponent(id));
  const turns = await res.json();
  if (!turns.length) return;
  const last = turns[turns.length - 1];
  const totalCost = turns.reduce((a, t) => a + t.estimated_cost_usd, 0);
  const totalSaved = turns.reduce((a, t) => a + (t.tokens_saved || 0), 0);
  const dollarsSaved = turns.reduce((a, t) => a + (t.dollars_saved || 0), 0);
  document.getElementById('kpis').innerHTML = `
    <div class="card"><div class="kpi-label">Latest Context</div><div class="kpi-val">${last.total_tokens.toLocaleString()} tok</div></div>
    <div class="card"><div class="kpi-label">Window Used</div><div class="kpi-val">${last.utilization_pct}%</div></div>
    <div class="card"><div class="kpi-label">Tokens Saved</div><div class="kpi-val" style="color:#10b981">${totalSaved.toLocaleString()}</div></div>
    <div class="card"><div class="kpi-label">Session Cost</div><div class="kpi-val">$${totalCost.toFixed(4)} <span style="font-size:12px;color:#10b981">(-$${dollarsSaved.toFixed(4)})</span></div></div>
  `;
  const maxTok = Math.max(...turns.map(t => t.total_tokens), 1);
  document.getElementById('flamegraph').innerHTML = turns.map((t, idx) => {
    const segs = Object.entries(t.buckets).filter(([,v]) => v > 0).map(([k, v]) => {
      const w = ((v / maxTok) * 100).toFixed(2);
      return `<div class="bar-seg" style="width:${w}%;background:${COLORS[k]}" title="${k}: ${v.toLocaleString()} tokens"></div>`;
    }).join('');
    return `<div class="flame-row"><span class="mono">Turn ${idx+1}</span><div class="bar-track">${segs}</div><span class="mono">${t.total_tokens.toLocaleString()}</span></div>`;
  }).join('');
  const alerts = last.alerts || [];
  document.getElementById('alerts').innerHTML = alerts.length
    ? alerts.map(a => `<div class="alert ${a.severity}"><strong>${esc(a.rule)}:</strong> ${esc(a.message)}${a.suggestion ? `<div class="hint">Fix: ${esc(a.suggestion)}</div>` : ''}</div>`).join('')
    : '<div style="color:var(--muted)">No bloat alerts on the latest turn.</div>';
  const sorted = [...(last.segments || [])].sort((a,b) => b.tokens - a.tokens).slice(0, 10);
  document.getElementById('hogs').innerHTML = sorted.map(s =>
    `<tr><td class="mono">${esc(s.label)}</td><td>${esc(s.category)}</td><td class="mono">${s.tokens.toLocaleString()}</td><td style="color:var(--muted)">${esc(s.preview)}</td></tr>`
  ).join('');
}
async function searchArchive() {
  const q = document.getElementById('ftsInput').value.trim();
  if (!q) return;
  const res = await fetch('/api/search?q=' + encodeURIComponent(q));
  const rows = await res.json();
  document.getElementById('ftsResults').innerHTML = rows.length
    ? rows.map(r => `<div style="padding:8px 0;border-bottom:1px solid var(--border)"><strong class="mono">${esc(r.source)}</strong> (${esc(r.session_id)}): <span class="mono">${esc(r.snippet)}</span></div>`).join('')
    : 'No matching archived chunks found.';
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


def _render_svg(session_id: str, turns: list[dict[str, Any]]) -> str:
    colors = {
        "system_prompt": "#3b82f6", "skills_rules": "#a855f7", "tool_definitions": "#f59e0b",
        "tool_outputs": "#ef4444", "file_reads": "#10b981", "history": "#64748b",
    }
    max_tok = max((t["total_tokens"] for t in turns), default=1)
    height = 70 + len(turns) * 34
    rows = []
    for i, t in enumerate(turns):
        y = 50 + i * 34
        x = 90.0
        rows.append(f'<text x="12" y="{y + 16}" fill="#e6edf3" font-family="monospace" font-size="12">Turn {i+1}</text>')
        for k, v in t["buckets"].items():
            if v <= 0:
                continue
            w = max(2.0, (v / max_tok) * 620.0)
            rows.append(f'<rect x="{x:.1f}" y="{y}" width="{w:.1f}" height="22" fill="{colors.get(k, "#64748b")}" rx="2"/>')
            x += w
        rows.append(f'<text x="725" y="{y + 16}" fill="#8b949e" font-family="monospace" font-size="12">{t["total_tokens"]:,} tok</text>')
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="840" height="{height}" style="background:#0b0e14">'
        f'<text x="12" y="28" fill="#e6edf3" font-family="sans-serif" font-size="16" font-weight="bold">ContextFlame — {html.escape(session_id)}</text>'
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

        def do_GET(self) -> None:
            parsed = urlparse(self.path)
            qs = parse_qs(parsed.query)
            if parsed.path == "/":
                body = DASHBOARD_HTML.encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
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
                self.send_response(200)
                self.send_header("Content-Type", "image/svg+xml")
                self.send_header("Content-Length", str(len(svg)))
                self.end_headers()
                self.wfile.write(svg)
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
