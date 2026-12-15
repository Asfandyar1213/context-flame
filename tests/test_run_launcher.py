"""Tests for the zero-config launcher (contextflame run)."""

import json
import os
import subprocess
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from contextflame.launcher import build_agent_env, detect_session_name, resolve_command, run_agent
from contextflame.storage import SessionStore


class LauncherTests(unittest.TestCase):
    def test_session_name_uses_git_branch(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            try:
                subprocess.run(["git", "init", "-q"], cwd=repo, check=True, capture_output=True)
                subprocess.run(["git", "checkout", "-q", "-b", "feature/proxy-run"], cwd=repo, check=True, capture_output=True)
            except (OSError, subprocess.CalledProcessError):
                self.skipTest("git is not available")
            self.assertEqual(detect_session_name(repo), "feature/proxy-run")

    def test_session_name_falls_back_without_git(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            name = detect_session_name(tmp)
            self.assertTrue(name.strip())
            self.assertNotIn("\n", name)

    def test_agent_env_points_at_proxy(self) -> None:
        claude = build_agent_env("claude", 9000, "feat", base_env={})
        self.assertEqual(claude["ANTHROPIC_BASE_URL"], "http://127.0.0.1:9000/anthropic")
        self.assertNotIn("OPENAI_BASE_URL", claude)
        self.assertEqual(claude["CONTEXTFLAME_SESSION"], "feat")

        codex = build_agent_env("codex", 9001, "feat", base_env={})
        self.assertEqual(codex["OPENAI_BASE_URL"], "http://127.0.0.1:9001/openai/v1")
        self.assertNotIn("ANTHROPIC_BASE_URL", codex)

        other = build_agent_env("my-agent", 9002, "feat", base_env={})
        self.assertIn("ANTHROPIC_BASE_URL", other)
        self.assertIn("OPENAI_BASE_URL", other)

    def test_resolve_command_missing(self) -> None:
        with self.assertRaises(FileNotFoundError):
            resolve_command("definitely-not-a-real-agent-binary-xyz", [])

    def test_run_agent_injects_env_and_records_turn(self) -> None:
        received = {}

        class MockUpstream(BaseHTTPRequestHandler):
            def log_message(self, *args):
                return

            def do_POST(self):
                length = int(self.headers.get("Content-Length", "0"))
                received["body"] = json.loads(self.rfile.read(length).decode("utf-8"))
                body = json.dumps({"id": "msg_1"}).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        upstream = ThreadingHTTPServer(("127.0.0.1", 0), MockUpstream)
        up_port = upstream.server_address[1]
        threading.Thread(target=upstream.serve_forever, daemon=True).start()

        # Fake agent: posts one Anthropic-style request through the injected base URL.
        fake_agent = (
            "import json, os, urllib.request\n"
            "base = os.environ['ANTHROPIC_BASE_URL']\n"
            "assert os.environ['CONTEXTFLAME_SESSION'] == 'branch-test'\n"
            "payload = {'model': 'claude-sonnet-4', 'messages': [{'role': 'user', 'content': 'hello'}]}\n"
            "req = urllib.request.Request(base + '/v1/messages', data=json.dumps(payload).encode('utf-8'),\n"
            "    headers={'Content-Type': 'application/json'}, method='POST')\n"
            "with urllib.request.urlopen(req, timeout=10) as r:\n"
            "    assert r.status == 200\n"
        )

        with tempfile.TemporaryDirectory() as tmp:
            store = SessionStore(Path(tmp) / "run.db")
            try:
                code = run_agent(
                    sys.executable,
                    ["-c", fake_agent],
                    store,
                    port=0,
                    ui_port=0,
                    session="branch-test",
                    open_browser=False,
                    anthropic_target=f"http://127.0.0.1:{up_port}",
                    openai_target=f"http://127.0.0.1:{up_port}",
                )
            finally:
                upstream.shutdown()
                upstream.server_close()

            self.assertEqual(code, 0)
            self.assertIn("messages", received["body"])
            sessions = [s["session_id"] for s in store.list_sessions()]
            self.assertEqual(sessions, ["branch-test"])


if __name__ == "__main__":
    unittest.main()
