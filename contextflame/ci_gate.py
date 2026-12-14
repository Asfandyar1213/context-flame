"""v1.0 CI/CD Context-Rot Regression Gate."""

from __future__ import annotations

import json
from typing import Any

from .storage import SessionStore


def evaluate_ci_gate(
    store: SessionStore,
    max_utilization: float = 70.0,
    max_cost: float = 2.00,
    fail_on_bloat: bool = True,
) -> tuple[bool, dict[str, Any]]:
    sessions = store.list_sessions()
    failures: list[str] = []

    for s in sessions:
        sid = s["session_id"]
        if s["peak_utilization_pct"] > max_utilization:
            failures.append(f"{sid}: peak utilization {s['peak_utilization_pct']}% > {max_utilization}%")
        if s["total_cost_usd"] > max_cost:
            failures.append(f"{sid}: total cost ${s['total_cost_usd']:.4f} > ${max_cost:.2f}")
        if fail_on_bloat:
            turns = store.get_session_turns(sid)
            for idx, t in enumerate(turns, 1):
                high_alerts = [a for a in t["alerts"] if a["severity"] == "high"]
                if high_alerts:
                    failures.append(f"{sid} turn {idx}: {high_alerts[0]['rule']} — {high_alerts[0]['message']}")

    report = {
        "passed": len(failures) == 0,
        "sessions_checked": len(sessions),
        "failures": failures,
    }
    return len(failures) == 0, report
