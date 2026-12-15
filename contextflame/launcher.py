"""Zero-config launcher: start the proxy, inject agent env vars, open the dashboard, run the agent."""

from __future__ import annotations

import os
import shutil
import subprocess
import time
import webbrowser
from pathlib import Path

from .proxy import DEFAULT_TARGETS, ProxyConfig, start_proxy_server
from .storage import SessionStore
from .ui import start_ui_server


def detect_session_name(cwd: str | Path | None = None) -> str:
    """Name the session from the current git branch, or fall back to a timestamped name."""
    cwd_path = Path(cwd) if cwd else Path.cwd()
    try:
        branch = subprocess.run(
            ["git", "branch", "--show-current"],
            cwd=cwd_path,
            capture_output=True,
            text=True,
            timeout=5,
        )
        if branch.returncode == 0:
            name = branch.stdout.strip()
            if name:
                return name
            sha = subprocess.run(
                ["git", "rev-parse", "--short", "HEAD"],
                cwd=cwd_path,
                capture_output=True,
                text=True,
                timeout=5,
            )
            if sha.returncode == 0 and sha.stdout.strip():
                return f"detached-{sha.stdout.strip()}"
    except (OSError, subprocess.SubprocessError):
        pass
    return f"session-{time.strftime('%Y%m%d-%H%M%S')}"


def build_agent_env(agent: str, proxy_port: int, session: str, base_env: dict[str, str] | None = None) -> dict[str, str]:
    """Return the environment for the child agent process, with base URLs pointed at the local proxy."""
    env = dict(os.environ if base_env is None else base_env)
    base = f"http://127.0.0.1:{proxy_port}"
    name = Path(agent).name.lower()
    if name.endswith(".exe"):
        name = name[:-4]
    if name.endswith(".cmd") or name.endswith(".bat") or name.endswith(".ps1"):
        name = Path(name).stem
    if name in ("codex", "openai"):
        env["OPENAI_BASE_URL"] = f"{base}/openai/v1"
    elif name in ("claude", "anthropic"):
        env["ANTHROPIC_BASE_URL"] = f"{base}/anthropic"
    else:
        env["ANTHROPIC_BASE_URL"] = f"{base}/anthropic"
        env["OPENAI_BASE_URL"] = f"{base}/openai/v1"
    env["CONTEXTFLAME_SESSION"] = session
    return env


def resolve_command(agent: str, agent_args: list[str]) -> list[str]:
    """Find the agent binary on PATH and build the command line."""
    path = shutil.which(agent)
    if path is None:
        raise FileNotFoundError(
            f"Command not found: {agent}. Install it first, or pass its full path."
        )
    return [path, *agent_args]


def _start_with_fallback(start, port: int):
    try:
        server = start(port)
    except OSError:
        if port == 0:
            raise
        server = start(0)
    return server, server.server_address[1]


def run_agent(
    agent: str,
    agent_args: list[str],
    store: SessionStore,
    *,
    port: int = 8787,
    ui_port: int = 8788,
    compress: bool = False,
    headroom_url: str | None = None,
    session: str | None = None,
    open_browser: bool = True,
    cwd: str | Path | None = None,
    anthropic_target: str = DEFAULT_TARGETS["anthropic"],
    openai_target: str = DEFAULT_TARGETS["openai"],
) -> int:
    """Start proxy and dashboard, run the agent under them, then shut down. Returns the agent exit code."""
    session_name = session or detect_session_name(cwd)
    command = resolve_command(agent, agent_args)

    cfg = ProxyConfig(
        store=store,
        anthropic_target=anthropic_target,
        openai_target=openai_target,
        compress_enabled=compress,
        headroom_url=headroom_url,
        default_session=session_name,
    )
    proxy_srv, actual_port = _start_with_fallback(lambda p: start_proxy_server(p, cfg)[0], port)
    try:
        ui_srv, actual_ui_port = _start_with_fallback(
            lambda p: start_ui_server(p, store, proxy_config=cfg)[0], ui_port
        )
    except Exception:
        proxy_srv.shutdown()
        proxy_srv.server_close()
        raise

    dashboard_url = f"http://127.0.0.1:{actual_ui_port}"
    env = build_agent_env(agent, actual_port, session_name)

    for line in (
        "ContextFlame run",
        f"  Session:   {session_name}",
        f"  Proxy:     http://127.0.0.1:{actual_port}",
        f"  Dashboard: {dashboard_url}",
        f"  Agent:     {agent}",
    ):
        print(line, flush=True)
    if port != 0 and actual_port != port:
        print(f"  Note: port {port} was busy, used {actual_port}.", flush=True)
    print("Press Ctrl+C to stop. The agent keeps the same proxy.", flush=True)

    if open_browser:
        try:
            webbrowser.open(dashboard_url)
        except Exception:
            pass

    exit_code = 0
    try:
        try:
            exit_code = subprocess.call(command, cwd=str(cwd) if cwd else None, env=env)
        except KeyboardInterrupt:
            exit_code = 130
        except FileNotFoundError as exc:
            print(f"Error: {exc}")
            exit_code = 127
    finally:
        proxy_srv.shutdown()
        proxy_srv.server_close()
        ui_srv.shutdown()
        ui_srv.server_close()

    turns = store.get_session_turns(session_name)
    print(f"Session '{session_name}' recorded {len(turns)} turn(s). Dashboard was at {dashboard_url}")
    return exit_code
