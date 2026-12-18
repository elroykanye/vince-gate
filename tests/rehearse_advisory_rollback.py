#!/usr/bin/env python3
"""Offline, synthetic rollout rehearsal for #13. Never changes settings."""

import json
import sys
from pathlib import Path

try:
    from .replay_advisory_audit import replay
except ImportError:  # Running directly as a script.
    from replay_advisory_audit import replay


def rehearse(receipt):
    """Model advisory transitions without any production control surface."""
    if receipt.get("mode") != "synthetic-advisory":
        raise ValueError("invalid fixture mode")
    if receipt["results"].get("later_commit") != "candidate_mismatch":
        raise ValueError("stale review was not rejected")

    mode, trace = "disabled", []
    for event in ("start_opt_in_rehearsal", "request_enforcement",
                  "later_candidate", "rehearse_kill_switch", "restore_advisory_only"):
        result = {}
        if event in ("start_opt_in_rehearsal", "restore_advisory_only"):
            if mode != "disabled":
                raise ValueError("advisory requires disabled starting state")
            mode = "advisory"
        elif event == "rehearse_kill_switch":
            if mode != "advisory":
                raise ValueError("kill switch expects advisory state")
            mode = "disabled"
        elif event == "request_enforcement":
            # Synthetic evidence never enters the live promotion path.
            result = {"decision": "blocked", "provider_proof": "synthetic_only"}
        else:
            result = {"review": receipt["results"]["later_commit"]}
        trace.append({"event": event, "mode": mode, "enforcement": False, **result})
    return trace


def main():
    reviewed, later, receipt_path = sys.argv[1:]
    reproduced = replay(reviewed, later)
    if Path(receipt_path).read_bytes() != reproduced:
        raise SystemExit("rollback rehearsal blocked: receipt mismatch")
    try:
        trace = rehearse(json.loads(reproduced))
    except ValueError as exc:
        raise SystemExit(f"rollback rehearsal blocked: {exc}") from None
    print(json.dumps({"issue": 13, "mode": "synthetic-rehearsal",
                      "settings_changed": False, "trace": trace}, sort_keys=True))


if __name__ == "__main__":
    main()
