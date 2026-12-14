"""Auto-Shrink compression layer (headroom-ai sidecar bridge + zero-dep smart compressor)."""

from __future__ import annotations

import copy
import json
import re
import urllib.request
from typing import Any

from .analyzer import estimate_tokens, stringify


IMPORTANT_LINE_RE = re.compile(r"(error|fatal|exception|traceback|fail|warn|panic|critical)", re.I)
TAG_STRIP_RE = re.compile(r"<(script|style|svg)[^>]*>.*?</\1>", re.I | re.S)
ATTR_STRIP_RE = re.compile(r'\s+(?:class|style|data-[\w-]+|aria-[\w-]+)="[^"]*"', re.I)


def compress_text_smart(text: str, threshold_chars: int = 2000) -> tuple[str, bool]:
    """Compress noisy JSON, HTML/DOM, or logs while preserving critical error lines byte-for-byte."""
    if not text or len(text) < threshold_chars:
        return text, False

    stripped = text.strip()

    # 1. JSON array/object compression
    if stripped.startswith(("{", "[")):
        try:
            obj = json.loads(stripped)
            if isinstance(obj, list) and len(obj) > 8:
                kept = obj[:3] + [{"_contextflame_omitted": f"{len(obj) - 6} items archived in FTS5"}] + obj[-3:]
                return json.dumps(kept, ensure_ascii=False), True
            if isinstance(obj, dict):
                compact = {}
                for k, v in obj.items():
                    if isinstance(v, list) and len(v) > 8:
                        compact[k] = v[:3] + [{"_omitted": len(v) - 6}] + v[-3:]
                    elif isinstance(v, str) and len(v) > 1500:
                        compact[k] = v[:600] + f"... [+{len(v)-900} chars in FTS5] ..." + v[-300:]
                    else:
                        compact[k] = v
                out = json.dumps(compact, ensure_ascii=False)
                if len(out) < len(text) * 0.85:
                    return out, True
        except Exception:
            pass

    # 2. HTML / DOM dump compression
    if "<div" in stripped.lower() or "<html" in stripped.lower() or "<span" in stripped.lower():
        cleaned = TAG_STRIP_RE.sub("", text)
        cleaned = ATTR_STRIP_RE.sub("", cleaned)
        cleaned = re.sub(r"\s{2,}", " ", cleaned)
        if len(cleaned) > 2500:
            cleaned = cleaned[:1400] + f"\n... [ContextFlame: {len(text) - 1800:,} DOM chars archived in FTS5] ...\n" + cleaned[-400:]
        return cleaned, True

    # 3. Log / text compression preserving ERROR / FATAL lines byte-for-byte
    lines = text.splitlines()
    if len(lines) > 40:
        head = lines[:10]
        tail = lines[-10:]
        critical = [ln for ln in lines[10:-10] if IMPORTANT_LINE_RE.search(ln)]
        omitted = max(0, len(lines) - 20 - len(critical))
        out_lines = (
            head
            + [f"... [ContextFlame: {omitted} non-critical lines archived in FTS5; {len(critical)} error/warn lines kept] ..."]
            + critical[:40]
            + tail
        )
        return "\n".join(out_lines), True

    # 4. Generic long blob fallback
    return text[:1200] + f"\n... [ContextFlame archived {len(text) - 1600:,} chars in FTS5] ...\n" + text[-400:], True


def try_headroom_sidecar(headroom_url: str | None, text: str) -> str | None:
    """Optional integration with a running headroomlabs-ai/headroom compression server."""
    if not headroom_url:
        return None
    try:
        req = urllib.request.Request(
            headroom_url.rstrip("/") + "/compress",
            data=json.dumps({"text": text}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=3) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            return data.get("compressed") or data.get("text")
    except Exception:
        return None


def compress_payload(
    provider: str,
    payload: dict[str, Any],
    headroom_url: str | None = None,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Return (compressed_payload, archived_chunks) for FTS5 indexing."""
    new_payload = copy.deepcopy(payload)
    archived: list[dict[str, Any]] = []
    tool_names: dict[str, str] = {}

    for msg in new_payload.get("messages") or []:
        role = msg.get("role", "user")
        if isinstance(msg.get("tool_calls"), list):
            for tc in msg["tool_calls"]:
                if tc.get("id"):
                    tool_names[tc["id"]] = (tc.get("function") or {}).get("name", "tool")

        if role == "tool":
            raw = stringify(msg.get("content"))
            name = msg.get("name") or tool_names.get(msg.get("tool_call_id", ""), "tool_output")
            comp = try_headroom_sidecar(headroom_url, raw)
            if comp is None:
                comp, did = compress_text_smart(raw)
            else:
                did = True
            if did:
                archived.append({"source": f"tool:{name}", "raw_text": raw, "raw_tokens": estimate_tokens(raw), "compressed_tokens": estimate_tokens(comp)})
                msg["content"] = comp

        elif isinstance(msg.get("content"), list):
            for block in msg["content"]:
                if not isinstance(block, dict):
                    continue
                if block.get("type") == "tool_use" and block.get("id"):
                    tool_names[block["id"]] = block.get("name", "tool")
                elif block.get("type") == "tool_result":
                    raw = stringify(block.get("content"))
                    name = tool_names.get(block.get("tool_use_id", ""), "tool_result")
                    comp = try_headroom_sidecar(headroom_url, raw)
                    if comp is None:
                        comp, did = compress_text_smart(raw)
                    else:
                        did = True
                    if did:
                        archived.append({"source": f"tool:{name}", "raw_text": raw, "raw_tokens": estimate_tokens(raw), "compressed_tokens": estimate_tokens(comp)})
                        block["content"] = comp

    return new_payload, archived
