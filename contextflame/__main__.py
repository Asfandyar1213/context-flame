"""Unified CLI for ContextFlame v1.0 (serve, search, check)."""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

from .ci_gate import evaluate_ci_gate
from .demo import seed_demo_session
from .proxy import ProxyConfig, start_proxy_server
from .storage import SessionStore
from .ui import start_ui_server


DEFAULT_DB = str(Path.home() / ".contextflame" / "sessions.db")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="contextflame", description="ContextFlame v1.0 — AI Agent Context Profiler")
    sub = parser.add_subparsers(dest="cmd")

    serve_p = sub.add_parser("serve", help="Start local proxy and Flamegraph UI")
    serve_p.add_argument("--port", type=int, default=8787)
    serve_p.add_argument("--ui-port", type=int, default=8788)
    serve_p.add_argument("--db", type=str, default=DEFAULT_DB)
    serve_p.add_argument("--demo", action="store_true")
    serve_p.add_argument("--compress", action="store_true", help="Enable Auto-Shrink compression on startup")
    serve_p.add_argument("--headroom-url", type=str, default=None, help="Optional headroom-ai sidecar URL")

    search_p = sub.add_parser("search", help="Search archived raw tool outputs via SQLite FTS5")
    search_p.add_argument("query", type=str)
    search_p.add_argument("--db", type=str, default=DEFAULT_DB)
    search_p.add_argument("--session", type=str, default=None)

    check_p = sub.add_parser("check", help="Run CI/CD context-rot regression gate")
    check_p.add_argument("--db", type=str, default=DEFAULT_DB)
    check_p.add_argument("--max-utilization", type=float, default=70.0)
    check_p.add_argument("--max-cost", type=float, default=2.00)
    check_p.add_argument("--fail-on-bloat", action="store_true")

    args = parser.parse_args(argv)
    if args.cmd is None:
        args = serve_p.parse_args(argv or [])
        args.cmd = "serve"

    store = SessionStore(args.db)

    if args.cmd == "search":
        results = store.search_archive(args.query, session_id=args.session)
        print(json.dumps(results, indent=2))
        return 0

    if args.cmd == "check":
        passed, report = evaluate_ci_gate(
            store,
            max_utilization=args.max_utilization,
            max_cost=args.max_cost,
            fail_on_bloat=args.fail_on_bloat,
        )
        print(json.dumps(report, indent=2))
        return 0 if passed else 1

    if args.demo:
        seed_demo_session(store)

    cfg = ProxyConfig(store=store, compress_enabled=args.compress, headroom_url=args.headroom_url)
    proxy_srv, _ = start_proxy_server(args.port, cfg)
    ui_srv, _ = start_ui_server(args.ui_port, store, proxy_config=cfg)

    print("ContextFlame v1.0 running:")
    print(f"  Proxy:       http://127.0.0.1:{args.port}")
    print(f"  Dashboard:   http://127.0.0.1:{args.ui_port}")
    print(f"  Auto-Shrink: {'ON' if args.compress else 'OFF'}")
    print(f"  Database:    {args.db}")
    print("Press Ctrl+C to stop.")

    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        proxy_srv.shutdown()
        ui_srv.shutdown()
    return 0


if __name__ == "__main__":
    sys.exit(main())
