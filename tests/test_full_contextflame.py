"""Comprehensive unit & integration tests for ContextFlame v1.0 (hardened)."""

import json
import tempfile
import threading
import unittest
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from contextflame.analyzer import analyze_payload
from contextflame.ci_gate import evaluate_ci_gate
from contextflame.codegraph_hints import extract_symbols_from_file
from contextflame.compressor import compress_text_smart
from contextflame.demo import seed_demo_session
from contextflame.proxy import ProxyConfig, start_proxy_server
from contextflame.storage import SessionStore
from contextflame.ui import start_ui_server


class ContextFlameFullTests(unittest.TestCase):
    def test_smart_compressor_preserves_fatal_lines(self) -> None:
        logs = "\n".join(
            [f"INFO line {i}" for i in range(50)]
            + ["FATAL: database connection refused on port 5432"]
            + [f"DEBUG tail {i}" for i in range(20)]
        )
        comp, did = compress_text_smart(logs, threshold_chars=500)
        self.assertTrue(did)
        self.assertIn("FATAL: database connection refused on port 5432", comp)
        self.assertLess(len(comp), len(logs))

    def test_ast_symbol_extraction_for_codegraph_hints(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "sample.py"
            p.write_text("class Auth:\n    pass\n\ndef verify_token():\n    return True\n", encoding="utf-8")
            syms = extract_symbols_from_file(p)
            names = [s["name"] for s in syms]
            self.assertIn("Auth", names)
            self.assertIn("verify_token", names)

    def test_codegraph_alert_shows_real_symbol_names(self) -> None:
        body = "src/api/auth.py\n" + (
            "class Auth:\n    pass\n\ndef verify_token(token: str) -> bool:\n    return True\n" * 4
        )
        payload = {
            "model": "claude-sonnet-4",
            "messages": [
                {"role": "user", "content": body},
                {"role": "user", "content": body},
            ],
        }
        analysis = analyze_payload("anthropic", payload)
        alerts = [a for a in analysis.alerts if a["rule"] == "repeated_file_read"]
        self.assertEqual(len(alerts), 1)
        alert = alerts[0]
        self.assertIn("src/api/auth.py", alert["message"])
        self.assertIn("verify_token", alert["message"])
        self.assertIn("Auth", alert["message"])
        self.assertEqual(alert["symbols"], ["Auth", "verify_token"])
        self.assertIn("codegraph query src/api/auth.py", alert["suggestion"])
        self.assertIn("for example Auth", alert["suggestion"])

    def test_codegraph_alert_without_symbols_keeps_plain_suggestion(self) -> None:
        body = "notes/plain.txt\n" + ("just some text without code\n" * 20)
        payload = {
            "model": "claude-sonnet-4",
            "messages": [
                {"role": "user", "content": body},
                {"role": "user", "content": body},
            ],
        }
        analysis = analyze_payload("anthropic", payload)
        alerts = [a for a in analysis.alerts if a["rule"] == "repeated_file_read"]
        self.assertEqual(len(alerts), 1)
        self.assertEqual(alerts[0]["symbols"], [])
        self.assertTrue(alerts[0]["suggestion"].startswith("npx @colbymchenry/codegraph query notes/plain.txt"))
        self.assertNotIn("Symbols:", alerts[0]["message"])

    def test_fts5_handles_hyphens_and_paths_safely(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = SessionStore(Path(tmp) / "fts.db")
            seed_demo_session(store, "demo-fts")
            # Previously hyphenated or slash queries could trigger FTS5 syntax errors
            hits = store.search_archive("nav-item")
            self.assertGreaterEqual(len(hits), 1)
            self.assertEqual(store.search_archive("---///"), [])

    def test_end_to_end_proxy_compression_fts5_ui_svg_and_ci_gate(self) -> None:
        received_upstream = {}

        class MockUpstream(BaseHTTPRequestHandler):
            def log_message(self, *args):
                return

            def do_POST(self):
                length = int(self.headers.get("Content-Length", "0"))
                received_upstream["body"] = json.loads(self.rfile.read(length).decode("utf-8"))
                body = json.dumps({"id": "msg_1", "content": [{"type": "text", "text": "ok"}]}).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        upstream = ThreadingHTTPServer(("127.0.0.1", 0), MockUpstream)
        up_port = upstream.server_address[1]
        threading.Thread(target=upstream.serve_forever, daemon=True).start()

        with tempfile.TemporaryDirectory() as tmp:
            store = SessionStore(Path(tmp) / "full.db")
            seed_demo_session(store, "demo<&>s1")

            cfg = ProxyConfig(store=store, anthropic_target=f"http://127.0.0.1:{up_port}", compress_enabled=True)
            proxy_srv, _ = start_proxy_server(0, cfg)
            ui_srv, _ = start_ui_server(0, store, proxy_config=cfg)
            try:
                p_port = proxy_srv.server_address[1]
                u_port = ui_srv.server_address[1]

                big_dom = "<div>" + ("<span class='nav' data-x='1'>Item</span>" * 400) + "</div>"
                req = urllib.request.Request(
                    f"http://127.0.0.1:{p_port}/anthropic/v1/messages",
                    data=json.dumps({
                        "model": "claude-sonnet-4",
                        "messages": [
                            {"role": "assistant", "content": [{"type": "tool_use", "id": "t1", "name": "playwright_snapshot"}]},
                            {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "t1", "content": big_dom}]},
                        ],
                    }).encode("utf-8"),
                    headers={"Content-Type": "application/json", "X-ContextFlame-Session": "live-compressed"},
                    method="POST",
                )
                with urllib.request.urlopen(req, timeout=5) as resp:
                    self.assertEqual(resp.status, 200)

                sent_result = received_upstream["body"]["messages"][1]["content"][0]["content"]
                self.assertLess(len(sent_result), len(big_dom))

                with urllib.request.urlopen(f"http://127.0.0.1:{u_port}/api/search?q=FATAL", timeout=5) as resp:
                    hits = json.loads(resp.read().decode("utf-8"))
                    self.assertGreaterEqual(len(hits), 1)

                with urllib.request.urlopen(f"http://127.0.0.1:{u_port}/api/export.svg?session_id=demo%3C%26%3Es1", timeout=5) as resp:
                    svg = resp.read().decode("utf-8")
                    self.assertIn("demo&lt;&amp;&gt;s1", svg)

                passed, _ = evaluate_ci_gate(store, max_utilization=90.0, max_cost=5.0, fail_on_bloat=False)
                self.assertTrue(passed)

                # Verify CI gate fails when the utilization threshold is below the demo peak (~0.9%)
                tight_passed, fail_report = evaluate_ci_gate(store, max_utilization=0.5, max_cost=5.0, fail_on_bloat=False)
                self.assertFalse(tight_passed)
                self.assertGreaterEqual(len(fail_report["failures"]), 1)
            finally:
                proxy_srv.shutdown()
                proxy_srv.server_close()
                ui_srv.shutdown()
                ui_srv.server_close()
                upstream.shutdown()
                upstream.server_close()


if __name__ == "__main__":
    unittest.main()
