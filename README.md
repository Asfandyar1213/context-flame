<div align="center">

<img src="https://raw.githubusercontent.com/Asfandyar1213/context-flame/main/assets/mascot.jpg" alt="ContextFlame mascot" width="140" />

# ContextFlame

**Chrome DevTools for your AI agent's context window.**

Profile token burn · Auto-Shrink bloated tool outputs · Search what you compressed in SQLite FTS5 · Get CodeGraph hints · Gate context rot in CI/CD

[![Python](https://img.shields.io/badge/python-3.10%2B-3776AB?logo=python&logoColor=white)](https://www.python.org)
[![Dependencies](https://img.shields.io/badge/dependencies-zero-brightgreen)](https://github.com/Asfandyar1213/context-flame/blob/main/pyproject.toml)
[![License](https://img.shields.io/badge/license-MIT-blue)](https://github.com/Asfandyar1213/context-flame/blob/main/LICENSE)
[![Version](https://img.shields.io/badge/version-1.1.0-orange)](https://github.com/Asfandyar1213/context-flame/blob/main/pyproject.toml)
[![Tests](https://img.shields.io/badge/tests-4%20passing-brightgreen)](https://github.com/Asfandyar1213/context-flame/blob/main/tests/test_full_contextflame.py)
[![PyPI](https://img.shields.io/badge/pypi-contextflame--cli-blue)](https://pypi.org/project/contextflame-cli/)

<img src="https://raw.githubusercontent.com/Asfandyar1213/context-flame/main/assets/ui-preview.png" alt="ContextFlame dashboard: summary figures, one burn strip per turn, bloat alerts and FTS5 archive search" width="880" />

<img src="https://raw.githubusercontent.com/Asfandyar1213/context-flame/main/assets/demo.gif" alt="Searching the archive for FATAL and finding the raw log line that was compressed out of the prompt" width="880" />

</div>

---

## The problem

AI coding agents fail quietly. They do not crash, they just get worse. Three things cause it:

| Problem | What it looks like |
| --- | --- |
| **Oversized tool output** | One Playwright DOM snapshot or SQL result adds 30,000–40,000 tokens in a single turn. |
| **Repeated file reads** | The agent reads the same file four times instead of looking up one function. |
| **Context rot** | Past ~65% window use, instruction adherence drops and cost goes up, even if the prompt still fits. |

You cannot fix what you cannot see. ContextFlame sits between your agent and the model API, shows you exactly where the tokens go, and shrinks the waste without losing the raw text.

## How it works

```
┌──────────────┐        ┌───────────────────────────────┐        ┌──────────────┐
│  AI agent    │  POST  │         ContextFlame          │  POST  │ Model API    │
│ Claude Code  │───────►│  1. analyze  (token buckets)  │───────►│ Anthropic    │
│ Codex        │        │  2. compress (Auto-Shrink)    │        │ OpenAI       │
│ Cursor       │◄───────│  3. archive  (SQLite FTS5)    │◄───────│ (SSE passes │
│ Gemini CLI   │  reply │  4. record   (turns table)    │  reply │  through)    │
└──────────────┘        └───────────────┬───────────────┘        └──────────────┘
                                        │
                                ┌───────▼────────┐
                                │  Dashboard     │  flamegraph · alerts · search · SVG
                                │  127.0.0.1     │
                                └────────────────┘
```

Everything runs on `127.0.0.1`. The database is a local SQLite file. No account, no cloud, no telemetry.

## Features

| Feature | What it does |
| --- | --- |
| **Token flamegraph** | Splits every request into buckets: system prompt, skills/`CLAUDE.md`, tool schemas, tool outputs, file reads, history. One bar per turn. |
| **Cost + savings** | Prices each turn for the detected model and shows dollars saved by compression. |
| **Bloat alerts** | Fires on oversized tool output (≥3,000 tokens), repeated file reads (2+), and the 65% context-rot line. |
| **Auto-Shrink** | Compresses JSON, HTML/DOM and logs before the request leaves your machine. `ERROR`/`FATAL` lines are kept byte-for-byte. |
| **FTS5 archive** | Every compressed chunk is stored in SQLite FTS5, so `contextflame search "FATAL"` still finds the raw text. |
| **CodeGraph hints** | Lists the symbols in a file the agent keeps re-reading, so it can query one function instead of the whole file. |
| **CI gate** | `contextflame check` fails the build when a session breaks your token, cost or bloat budget. |
| **Zero dependencies** | Pure Python 3.10+ standard library. `urllib`, `http.server`, `sqlite3`, `ast`. Nothing to install. |
| **SSE streaming** | Streaming model responses pass through untouched, chunk by chunk. |

## Install

Requires **Python 3.10 or newer**. Nothing else.

```bash
# From source, works today
git clone https://github.com/Asfandyar1213/context-flame.git
cd context-flame && pip install -e .

# From PyPI, once the first release lands
pip install contextflame-cli
```

Either way the command is `contextflame`. You can also skip installing and run `python3 -m contextflame` in the repository folder.

## Quickstart

### 1. Look at the demo (30 seconds)

```bash
python3 -m contextflame serve --demo
```

Open <http://127.0.0.1:8788>. You get a seeded 3-turn session: a log dump, a Playwright DOM dump, and a file read twice. Toggle **Auto-Shrink**, search the archive, export the SVG.

### 2. Profile your real agent

One command starts the proxy, points the agent at it, names the session from your current git branch, opens the dashboard, and runs the agent:

```bash
contextflame run claude          # Claude Code
contextflame run codex           # Codex
contextflame run claude -- --resume
```

Put ContextFlame flags before the agent name: `--session NAME` sets the session name, `--compress` turns on Auto-Shrink, and `--no-open` skips the browser. Everything after the agent name goes to the agent.

Or start the servers yourself:

```bash
python3 -m contextflame serve --port 8787 --ui-port 8788 --compress
```

Point your agent at the local proxy:

```bash
# Anthropic clients (Claude Code and others)
export ANTHROPIC_BASE_URL=http://127.0.0.1:8787/anthropic

# OpenAI-compatible clients (Codex, Cursor, Gemini CLI, local models)
export OPENAI_BASE_URL=http://127.0.0.1:8787/openai/v1
```

Name the session so turns group together:

```
X-ContextFlame-Session: my-refactor-branch
```

Open <http://127.0.0.1:8788> and watch the flamegraph fill up.

### 3. Search what you compressed

```bash
python3 -m contextflame search "FATAL"
python3 -m contextflame search "nav-item" --session my-refactor-branch
```

### 4. Gate it in CI

```bash
python3 -m contextflame check --max-utilization 70 --max-cost 1.00 --fail-on-bloat
```

Exit code `0` means pass, `1` means fail. The repository already ships this as a GitHub Action in [`.github/workflows/contextflame-gate.yml`](https://github.com/Asfandyar1213/context-flame/blob/main/.github/workflows/contextflame-gate.yml).

## Command reference

```
contextflame serve  [--port 8787] [--ui-port 8788] [--db PATH]
                    [--demo] [--compress] [--headroom-url URL]
contextflame run    [claude|codex] [--session NAME] [--no-open] [--port 8787]
                    [--ui-port 8788] [--db PATH] [--compress] [--demo] [-- AGENT_ARGS...]
contextflame search QUERY [--db PATH] [--session ID]
contextflame check  [--db PATH] [--max-utilization 70] [--max-cost 2.00] [--fail-on-bloat]
```

| Flag | Default | Meaning |
| --- | --- | --- |
| `--port` | `8787` | Proxy port. Your agent talks to this. |
| `--ui-port` | `8788` | Dashboard port. |
| `--db` | `~/.contextflame/sessions.db` | SQLite file for turns and the FTS5 archive. |
| `--demo` | off | Seed a realistic 3-turn session before serving. |
| `--compress` | off | Start with Auto-Shrink on. You can toggle it later in the dashboard. |
| `--headroom-url` | off | Use a running [`headroom-ai`](https://github.com/headroomlabs-ai/headroom) sidecar for compression. Falls back to the built-in compressor. |
| `--max-utilization` | `70` | CI gate: fail above this share of the context window. |
| `--max-cost` | `2.00` | CI gate: fail above this session cost in USD. |
| `--fail-on-bloat` | off | CI gate: fail on any high-severity bloat alert. |

## What Auto-Shrink does

Compression only runs on text above 2,000 characters, and only on tool output. Your system prompt, skills and conversation are never touched.

| Input type | What happens |
| --- | --- |
| **JSON list > 8 items** | Keeps the first 3 and last 3 items, replaces the middle with `{"_contextflame_omitted": "N items archived in FTS5"}`. |
| **JSON object** | Long lists get the same treatment. String values over 1,500 chars keep 600 head + 300 tail. Applied only if the result is under 85% of the original size. |
| **HTML / DOM dump** | Removes `<script>`, `<style>`, `<svg>` blocks and `class`/`style`/`data-*`/`aria-*` attributes, then keeps 1,400 head + 400 tail characters. |
| **Logs / text > 40 lines** | Keeps 10 head lines, 10 tail lines, and **every line matching** `error`, `fatal`, `exception`, `traceback`, `fail`, `warn`, `panic`, `critical`. The rest becomes one `archived` marker line. |
| **Any other long blob** | 1,200 head + 400 tail characters, with a marker showing how much was archived. |

The full original text always goes to the FTS5 archive first. Compression never loses data, it only moves it out of the prompt.

Measured on the built-in demo session: **7,206 tokens saved** on the heaviest turn, which went from **9,007 raw tokens to 1,801** (80% smaller) while the `FATAL` line stayed intact.

## Bloat alert rules

| Rule | Severity | Trigger | Suggestion shown |
| --- | --- | --- | --- |
| `oversized_tool_output` | high | One tool output ≥ 3,000 tokens | Turn on Auto-Shrink |
| `repeated_file_read` | medium | Same file loaded 2+ times in one turn | `npx @colbymchenry/codegraph query <file>` |
| `context_rot_threshold` | high | Window use ≥ 65% | Compact older turns or enable Auto-Shrink |

## Dashboard

The dashboard is served on `127.0.0.1` and reads only the local database.

- **Summary figures** — context in the window, share of the window used, tokens Auto-Shrink kept out, and session cost with the dollars it saved.
- **Burn strips** — one bar per turn on a shared scale, split into system, skills, tool schemas, tool output, file reads and history.
- **Bloat alerts & CodeGraph hints** — the alerts for the latest turn, each with a fix command.
- **FTS5 archive search** — full-text search over the raw tool output that was compressed away.
- **Top token hogs** — the 10 largest segments of the latest turn, with a preview.
- **Auto-Shrink toggle** — flips live compression on or off without a restart.
- **Export SVG** — a shareable flamegraph for the selected session.

Dashboard API:

| Route | Purpose |
| --- | --- |
| `GET /` | The dashboard page |
| `GET /api/sessions` | All sessions with turn count, peak tokens, cost, peak utilization |
| `GET /api/turns?session_id=ID` | Every turn of one session, with buckets, segments and alerts |
| `GET /api/search?q=TEXT[&session_id=ID]` | FTS5 search over archived tool output |
| `GET /api/config`, `POST /api/config` | Read or toggle Auto-Shrink |
| `GET /api/export.svg?session_id=ID` | SVG flamegraph export |
| `GET /health` | Proxy health check |

## Why this matters

These are not guesses. Published measurements from 2026:

- **Quality drops long before the window is full.** In a five-model run of one long coding session, the task "count three failed test runs across this session" fell from **67% correct at ~20K tokens to 40% at ~80K and 27% at ~600K**. Dropping old turns to fit a budget made it worse: **49/60 down to 9/60** correct. ([OpenRouter](https://openrouter.ai/blog/tutorials/context-rot), [Thoughtworks](https://www.thoughtworks.com/en-us/insights/blog/generative-ai/what-is-context-rot))
- **Tool schemas alone are not small.** Six small MCP servers with 95 tools cost **15,950 tokens** before the first message. Anthropic has seen tool definitions reach 134K tokens. ([Doccraft](https://doccraft.dev/blog/mcp-context-cost))
- **One snapshot can cost more than a whole page fetch.** A Playwright snapshot of a Wikipedia article measured **31,565 tokens**; a plain fetch of the same page was 1,067. ([Doccraft](https://doccraft.dev/blog/mcp-context-cost))
- **Context handling is where the money goes.** One 2026 cost study attributes **87.8% of agent spend to context handling**, with re-reading context costing 4.59× all generated output. ([Zenodo](https://zenodo.org/records/22759216))
- **Real apps see 96%+ waste.** A published before/after of one agent request: code context 55,315 → 801 tokens, tool results 10,663 → 222, total **68,731 → 2,246 tokens (96.7%)**. ([howtodoinjava](https://howtodoinjava.com/ai/context-bloat-ai-agents))

ContextFlame gives you the same three levers — measure, shrink, verify — in one local tool.

## Builds on

ContextFlame combines ideas from three 2026 open-source agent tools, and stays compatible with the first:

- **[headroomlabs-ai/headroom](https://github.com/headroomlabs-ai/headroom)** — compresses heavy tool output while keeping `ERROR`/`FATAL` lines byte-for-byte. ContextFlame uses it as an optional sidecar (`--headroom-url`) or its own built-in compressor.
- **[mksglu/context-mode](https://github.com/mksglu/context-mode)** — keeps raw tool output out of the prompt and indexes it in **SQLite FTS5**. ContextFlame does the same, locally.
- **[colbymchenry/codegraph](https://github.com/colbymchenry/codegraph)** — suggests surgical symbol lookups instead of full-file dumps. ContextFlame detects the repeated reads and prints the command.

## Project structure

```
contextflame/
├── __main__.py         CLI: serve, run, search, check
├── launcher.py         Zero-config launcher for claude / codex
├── analyzer.py         Token attribution, model pricing, bloat rules
├── compressor.py       Auto-Shrink (JSON, DOM, logs) + headroom sidecar bridge
├── storage.py          SQLite: turns table + FTS5 archive
├── proxy.py            Reverse proxy with SSE passthrough
├── ui.py               Dashboard, JSON API, SVG export
├── ci_gate.py          Budget gate for CI/CD
├── codegraph_hints.py  AST / regex symbol extraction
├── demo.py             Seeded demo session
└── fonts/              Archivo + IBM Plex Mono (SIL OFL 1.1)
tests/
├── test_full_contextflame.py
└── test_run_launcher.py
assets/
├── mascot.jpg
├── ui-preview.png
├── demo.gif
└── social-preview.png
.github/workflows/contextflame-gate.yml
LICENSE
```

## Development

```bash
git clone https://github.com/Asfandyar1213/context-flame.git
cd context-flame
python3 -m unittest discover -s tests -v
```

The suite runs in about 1.5 seconds and covers the compressor (error lines kept verbatim), AST symbol extraction, FTS5 query safety, and a full end-to-end run: proxy → compression → FTS5 → dashboard API → SVG export → CI gate.

Build the distribution packages:

```bash
python -m build
```

## Notes and limits

- Token counts are **estimates** (`characters / 4`), not exact tokenizer counts. They are consistent and fast, and good enough for relative comparison and budgets.
- Each turn is a full API request, so the system prompt and tool schemas appear in every turn. Read per-turn numbers as "what is in the window now", not as a bill you can add up.
- Auto-Shrink changes what the model sees. Check any critical debug session before you trust a compressed result. The raw text is always in the archive.
- Response bodies are passed through unchanged. ContextFlame profiles the **request** side only.
- `check` reads whatever database you point it at. In CI, commit a fixture database or run the agent under the proxy in the same job.
- The dashboard bundles Archivo and IBM Plex Mono so it looks the same offline. Both are under the SIL Open Font License; the license files sit next to the fonts in `contextflame/fonts/`.

## Roadmap

- [ ] Exact tokenizer counts behind an optional extra
- [ ] Response-side token and cache accounting
- [ ] Per-tool compression rules loaded from a config file
- [ ] Comparison view across sessions and branches

## Contributing

Issues and pull requests are welcome. Keep it zero-dependency, keep the tests green, and keep the raw text recoverable.

## License

MIT. See [LICENSE](https://github.com/Asfandyar1213/context-flame/blob/main/LICENSE).

<div align="center">
<sub>Built by <a href="https://github.com/Asfandyar1213">Asfandyar1213</a></sub>
</div>
