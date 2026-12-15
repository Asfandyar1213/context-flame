"""Local HTTP reverse proxy with live Auto-Shrink compression and SSE streaming passthrough."""

from __future__ import annotations

import json
import threading
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

from .analyzer import analyze_payload, estimate_tokens, stringify
from .compressor import compress_payload
from .storage import SessionStore


DEFAULT_TARGETS = {
    "anthropic": "https://api.anthropic.com",
    "openai": "https://api.openai.com",
}


class ProxyConfig:
    def __init__(
        self,
        store: SessionStore,
        anthropic_target: str = DEFAULT_TARGETS["anthropic"],
        openai_target: str = DEFAULT_TARGETS["openai"],
        compress_enabled: bool = False,
        headroom_url: str | None = None,
        default_session: str = "default-session",
    ):
        self.store = store
        self.anthropic_target = anthropic_target.rstrip("/")
        self.openai_target = openai_target.rstrip("/")
        self.compress_enabled = compress_enabled
        self.headroom_url = headroom_url
        self.default_session = default_session or "default-session"


def make_proxy_handler(config: ProxyConfig):
    class ContextFlameProxyHandler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, format: str, *args: Any) -> None:
            return

        def _resolve_upstream(self, path: str) -> tuple[str, str]:
            if path.startswith("/anthropic/"):
                return "anthropic", config.anthropic_target + path[len("/anthropic"):]
            if path.startswith("/openai/"):
                return "openai", config.openai_target + path[len("/openai"):]
            if path.startswith("/v1/messages"):
                return "anthropic", config.anthropic_target + path
            return "openai", config.openai_target + path

        def do_POST(self) -> None:
            length = int(self.headers.get("Content-Length", "0"))
            raw_body = self.rfile.read(length) if length > 0 else b""
            provider, upstream_url = self._resolve_upstream(self.path)
            session_id = self.headers.get("X-ContextFlame-Session") or config.default_session

            outbound_body = raw_body
            try:
                payload = json.loads(raw_body.decode("utf-8"))
                raw_analysis = analyze_payload(provider, payload)
                archived = []

                if config.compress_enabled:
                    compressed_payload, archived = compress_payload(provider, payload, headroom_url=config.headroom_url)
                    analysis = analyze_payload(provider, compressed_payload, raw_tokens_override=raw_analysis.total_tokens)
                    outbound_body = json.dumps(compressed_payload, ensure_ascii=False).encode("utf-8")
                else:
                    analysis = raw_analysis

                config.store.record_turn(session_id, analysis.to_dict(), archived_chunks=archived)
            except Exception:
                pass

            forward_headers = {}
            for k, v in self.headers.items():
                if k.lower() in ("host", "content-length", "connection", "accept-encoding"):
                    continue
                forward_headers[k] = v
            forward_headers["Content-Length"] = str(len(outbound_body))

            req = urllib.request.Request(upstream_url, data=outbound_body, headers=forward_headers, method="POST")
            try:
                with urllib.request.urlopen(req, timeout=120) as resp:
                    ctype = resp.headers.get("Content-Type", "")
                    self.send_response(resp.status)
                    for k, v in resp.headers.items():
                        if k.lower() in ("transfer-encoding", "connection", "content-length"):
                            continue
                        self.send_header(k, v)

                    if "text/event-stream" in ctype.lower():
                        self.send_header("Cache-Control", "no-cache")
                        self.end_headers()
                        while True:
                            chunk = resp.read(1024)
                            if not chunk:
                                break
                            self.wfile.write(chunk)
                            self.wfile.flush()
                    else:
                        resp_body = resp.read()
                        self.send_header("Content-Length", str(len(resp_body)))
                        self.end_headers()
                        self.wfile.write(resp_body)
            except urllib.error.HTTPError as e:
                err_body = e.read()
                self.send_response(e.code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(err_body)))
                self.end_headers()
                self.wfile.write(err_body)
            except Exception as e:
                msg = json.dumps({"error": str(e)}).encode("utf-8")
                self.send_response(502)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(msg)))
                self.end_headers()
                self.wfile.write(msg)

        def do_GET(self) -> None:
            if self.path == "/health":
                body = json.dumps({"status": "ok", "compress_enabled": config.compress_enabled}).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            self.send_response(404)
            self.send_header("Content-Length", "0")
            self.end_headers()

    return ContextFlameProxyHandler


def start_proxy_server(port: int, config: ProxyConfig) -> tuple[ThreadingHTTPServer, threading.Thread]:
    server = ThreadingHTTPServer(("127.0.0.1", port), make_proxy_handler(config))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, thread
