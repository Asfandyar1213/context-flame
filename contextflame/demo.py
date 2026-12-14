"""Seed a realistic multi-turn coding-agent session with Auto-Shrink + FTS5 + CodeGraph hints."""

from __future__ import annotations

from .analyzer import analyze_payload
from .compressor import compress_payload
from .storage import SessionStore


def seed_demo_session(store: SessionStore, session_id: str = "demo-claude-code-session") -> None:
    store.clear_session(session_id)
    big_dom = "<div>" + ("<span class='nav-item' data-testid='nav'>Menu Item</span>" * 500) + "</div>"
    big_logs = "\n".join(
        [f"INFO step {i}: checking auth middleware" for i in range(60)]
        + ["FATAL: JWT signature verification failed at src/api/auth.py:42"]
        + [f"INFO cleanup {i}" for i in range(30)]
    )
    sample_file = "src/api/auth.py\n" + ("def verify_token(token: str) -> bool:\n    return True\n" * 40)

    raw_turns = [
        {
            "model": "claude-sonnet-4-20260514",
            "system": "You are an expert coding assistant. Follow CLAUDE.md strictly.",
            "tools": [{"name": "read_file"}, {"name": "playwright_snapshot"}, {"name": "bash"}],
            "messages": [{"role": "user", "content": "Fix the login redirect bug in src/api/auth.py"}],
        },
        {
            "model": "claude-sonnet-4-20260514",
            "system": "You are an expert coding assistant. Follow CLAUDE.md strictly.",
            "tools": [{"name": "read_file"}, {"name": "playwright_snapshot"}, {"name": "bash"}],
            "messages": [
                {"role": "user", "content": "Fix the login redirect bug in src/api/auth.py"},
                {"role": "assistant", "content": [{"type": "tool_use", "id": "t1", "name": "bash"}]},
                {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "t1", "content": big_logs}]},
            ],
        },
        {
            "model": "claude-sonnet-4-20260514",
            "system": "You are an expert coding assistant. Follow CLAUDE.md strictly.",
            "tools": [{"name": "read_file"}, {"name": "playwright_snapshot"}, {"name": "bash"}],
            "messages": [
                {"role": "user", "content": "Fix the login redirect bug in src/api/auth.py"},
                {"role": "assistant", "content": [{"type": "tool_use", "id": "t1", "name": "bash"}]},
                {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "t1", "content": big_logs}]},
                {"role": "assistant", "content": [{"type": "tool_use", "id": "t2", "name": "playwright_snapshot"}]},
                {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "t2", "content": big_dom}]},
                {"role": "user", "content": sample_file},
                {"role": "user", "content": sample_file},
            ],
        },
    ]

    for idx, payload in enumerate(raw_turns):
        raw_analysis = analyze_payload("anthropic", payload)
        if idx == 2:
            # Show Auto-Shrink + FTS5 in action on the heaviest turn
            comp_payload, archived = compress_payload("anthropic", payload)
            final_analysis = analyze_payload("anthropic", comp_payload, raw_tokens_override=raw_analysis.total_tokens)
            store.record_turn(session_id, final_analysis.to_dict(), archived_chunks=archived)
        else:
            store.record_turn(session_id, raw_analysis.to_dict())
