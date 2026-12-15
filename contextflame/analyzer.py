"""Token attribution, cost estimation, and bloat detection for LLM payloads."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, asdict, field
from pathlib import Path
from typing import Any

from .codegraph_hints import extract_symbols_from_file, extract_symbols_from_text


MODEL_CONTEXT_WINDOWS = {
    "claude-sonnet-4": 200_000,
    "claude-3-7-sonnet": 200_000,
    "claude-3-5-sonnet": 200_000,
    "claude-opus-4": 200_000,
    "gpt-4o": 128_000,
    "gpt-4.1": 1_000_000,
    "o3": 200_000,
    "deepseek": 128_000,
    "gemini": 1_000_000,
}

MODEL_INPUT_COST_PER_M = {
    "claude-sonnet-4": 3.00,
    "claude-3-7-sonnet": 3.00,
    "claude-3-5-sonnet": 3.00,
    "claude-opus-4": 15.00,
    "gpt-4o": 2.50,
    "gpt-4.1": 2.00,
    "o3": 10.00,
    "deepseek": 0.27,
    "gemini": 1.25,
}

FILE_PATH_RE = re.compile(r"(?:[\w.-]+/)+[\w.-]+\.[a-zA-Z0-9]+")


def estimate_tokens(text: str) -> int:
    if not text:
        return 0
    return max(1, (len(text) + 3) // 4)


def stringify(content: Any) -> str:
    if content is None:
        return ""
    if isinstance(content, str):
        return content
    return json.dumps(content, ensure_ascii=False)


def lookup_model_value(model: str, table: dict[str, float | int], default: float | int) -> float | int:
    lower = (model or "").lower()
    for prefix, val in table.items():
        if prefix in lower:
            return val
    return default


@dataclass
class Segment:
    category: str
    label: str
    tokens: int
    chars: int
    preview: str


@dataclass
class BloatAlert:
    severity: str
    rule: str
    message: str
    tokens_wasted: int
    suggestion: str = ""
    symbols: list[str] = field(default_factory=list)


@dataclass
class TurnAnalysis:
    provider: str
    model: str
    total_tokens: int
    raw_tokens: int
    tokens_saved: int
    dollars_saved: float
    context_window: int
    utilization_pct: float
    estimated_cost_usd: float
    buckets: dict[str, int]
    segments: list[dict[str, Any]]
    alerts: list[dict[str, Any]]
    file_reads: dict[str, int]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _classify_text_source(text: str) -> tuple[str, str]:
    lower = text.lower()
    if any(k in lower for k in ("claude.md", "skill.md", "<skill>", "## instructions", "agents.md")):
        return "skills_rules", "Skills / CLAUDE.md"
    match = FILE_PATH_RE.search(text[:300])
    if match and (len(text) > 250 or "```" in text or "def " in text or "function " in text or "class " in text):
        return "file_reads", match.group(0)
    return "history", "Conversation"


def analyze_payload(
    provider: str,
    payload: dict[str, Any],
    raw_tokens_override: int | None = None,
) -> TurnAnalysis:
    model = str(payload.get("model", "unknown"))
    segments: list[Segment] = []

    if provider == "anthropic" and payload.get("system"):
        sys_text = stringify(payload["system"])
        cat = "skills_rules" if any(k in sys_text.lower() for k in ("claude.md", "skill")) else "system_prompt"
        label = "System + Skills" if cat == "skills_rules" else "System Prompt"
        segments.append(Segment(cat, label, estimate_tokens(sys_text), len(sys_text), sys_text[:160]))

    tools = payload.get("tools") or []
    if tools:
        tools_text = stringify(tools)
        segments.append(
            Segment(
                "tool_definitions",
                f"Tool Schemas ({len(tools)} tools)",
                estimate_tokens(tools_text),
                len(tools_text),
                tools_text[:160],
            )
        )

    tool_call_names: dict[str, str] = {}
    file_read_counts: dict[str, int] = {}
    file_read_contents: dict[str, str] = {}

    for msg in payload.get("messages") or []:
        role = msg.get("role", "user")
        content = msg.get("content")

        if role == "system":
            text = stringify(content)
            segments.append(Segment("system_prompt", "System Prompt", estimate_tokens(text), len(text), text[:160]))
            continue

        if isinstance(msg.get("tool_calls"), list):
            for tc in msg["tool_calls"]:
                tc_id = tc.get("id", "")
                fn_name = (tc.get("function") or {}).get("name", "tool")
                if tc_id:
                    tool_call_names[tc_id] = fn_name
            tc_text = stringify(msg["tool_calls"])
            segments.append(Segment("history", "Assistant Tool Calls", estimate_tokens(tc_text), len(tc_text), tc_text[:160]))

        if role == "tool":
            text = stringify(content)
            name = msg.get("name") or tool_call_names.get(msg.get("tool_call_id", ""), "tool_output")
            segments.append(Segment("tool_outputs", f"tool:{name}", estimate_tokens(text), len(text), text[:160]))
            continue

        if isinstance(content, list):
            for block in content:
                if not isinstance(block, dict):
                    t = stringify(block)
                    segments.append(Segment("history", f"{role}:text", estimate_tokens(t), len(t), t[:160]))
                    continue
                btype = block.get("type", "")
                if btype == "tool_use":
                    bid = block.get("id", "")
                    bname = block.get("name", "tool")
                    if bid:
                        tool_call_names[bid] = bname
                    t = stringify(block)
                    segments.append(Segment("history", f"call:{bname}", estimate_tokens(t), len(t), t[:160]))
                elif btype == "tool_result":
                    bid = block.get("tool_use_id", "")
                    bname = tool_call_names.get(bid, "tool_result")
                    t = stringify(block.get("content"))
                    segments.append(Segment("tool_outputs", f"tool:{bname}", estimate_tokens(t), len(t), t[:160]))
                else:
                    t = stringify(block.get("text") or block)
                    cat, lbl = _classify_text_source(t)
                    if cat == "file_reads":
                        file_read_counts[lbl] = file_read_counts.get(lbl, 0) + 1
                        file_read_contents[lbl] = t
                        lbl = f"file:{lbl}"
                    segments.append(Segment(cat, lbl, estimate_tokens(t), len(t), t[:160]))
        else:
            t = stringify(content)
            if t:
                cat, lbl = _classify_text_source(t)
                if cat == "file_reads":
                    file_read_counts[lbl] = file_read_counts.get(lbl, 0) + 1
                    file_read_contents[lbl] = t
                    lbl = f"file:{lbl}"
                segments.append(Segment(cat, lbl, estimate_tokens(t), len(t), t[:160]))

    buckets = {
        "system_prompt": 0,
        "skills_rules": 0,
        "tool_definitions": 0,
        "tool_outputs": 0,
        "file_reads": 0,
        "history": 0,
    }
    for s in segments:
        buckets[s.category] = buckets.get(s.category, 0) + s.tokens

    total_tokens = sum(buckets.values())
    raw_tokens = raw_tokens_override if raw_tokens_override is not None else total_tokens
    tokens_saved = max(0, raw_tokens - total_tokens)

    ctx_window = int(lookup_model_value(model, MODEL_CONTEXT_WINDOWS, 128_000))
    util_pct = round((total_tokens / ctx_window) * 100, 2) if ctx_window else 0.0
    cost_per_m = float(lookup_model_value(model, MODEL_INPUT_COST_PER_M, 3.00))
    est_cost = round((total_tokens / 1_000_000) * cost_per_m, 5)
    dollars_saved = round((tokens_saved / 1_000_000) * cost_per_m, 5)

    alerts: list[BloatAlert] = []
    for s in segments:
        if s.category == "tool_outputs" and s.tokens >= 3_000:
            alerts.append(
                BloatAlert(
                    severity="high",
                    rule="oversized_tool_output",
                    message=f"{s.label} injected {s.tokens:,} tokens in one turn.",
                    tokens_wasted=int(s.tokens * 0.7),
                    suggestion="Enable ContextFlame Auto-Shrink (headroom-style compression + FTS5 archive).",
                )
            )
    for fname, count in file_read_counts.items():
        if count >= 2:
            file_toks = sum(s.tokens for s in segments if s.label == f"file:{fname}")
            symbols: list[str] = []
            try:
                content = file_read_contents.get(fname, "")
                extracted = extract_symbols_from_text(content, Path(fname).suffix)
                if not extracted:
                    extracted = extract_symbols_from_file(fname)
                for sym in extracted:
                    if sym["name"] not in symbols:
                        symbols.append(sym["name"])
            except Exception:
                symbols = []
            message = f"file:{fname} was loaded {count}x ({file_toks:,} tokens)."
            suggestion = f"npx @colbymchenry/codegraph query {fname}"
            if symbols:
                shown = ", ".join(symbols[:8])
                message += f" Symbols: {shown}."
                suggestion += f" (for example {symbols[0]})"
            alerts.append(
                BloatAlert(
                    severity="medium",
                    rule="repeated_file_read",
                    message=message,
                    tokens_wasted=int(file_toks * ((count - 1) / count)),
                    suggestion=suggestion,
                    symbols=symbols[:8],
                )
            )
    if util_pct >= 65.0:
        alerts.append(
            BloatAlert(
                severity="high",
                rule="context_rot_threshold",
                message=f"Context window at {util_pct}% ({total_tokens:,}/{ctx_window:,} tokens). High risk of instruction drift.",
                tokens_wasted=0,
                suggestion="Compact older turns or enable Auto-Shrink.",
            )
        )

    return TurnAnalysis(
        provider=provider,
        model=model,
        total_tokens=total_tokens,
        raw_tokens=raw_tokens,
        tokens_saved=tokens_saved,
        dollars_saved=dollars_saved,
        context_window=ctx_window,
        utilization_pct=util_pct,
        estimated_cost_usd=est_cost,
        buckets=buckets,
        segments=[asdict(s) for s in segments],
        alerts=[asdict(a) for a in alerts],
        file_reads=file_read_counts,
    )
