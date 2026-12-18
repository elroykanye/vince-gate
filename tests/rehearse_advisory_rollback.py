#!/usr/bin/env python3
"""Offline, synthetic rollout rehearsal for #13. Never changes settings."""

import json
import sys
from pathlib import Path

from replay_advisory_audit import replay


def main():
    reviewed, later, receipt_path = sys.argv[1:]
    reproduced = replay(reviewed, later)
    if Path(receipt_path).read_bytes() != reproduced:
        raise SystemExit("rollback rehearsal blocked: receipt mismatch")
    receipt = json.loads(reproduced)
    if receipt["mode"] != "synthetic-advisory":
        raise SystemExit("rollback rehearsal blocked: invalid fixture mode")
    # A replay receipt is evidence of local behavior only. There is no
    # input or branch in this rehearsal that can enable real enforcement.
    proof = "synthetic_only"
    trace = [
        {"event": "start_opt_in_rehearsal", "mode": "advisory", "enforcement": False},
        {"event": "request_enforcement", "mode": "advisory",
         "enforcement": False, "decision": "blocked", "provider_proof": proof},
        {"event": "later_candidate", "mode": "advisory", "enforcement": False,
         "review": receipt["results"]["later_commit"]},
        {"event": "rehearse_kill_switch", "mode": "disabled", "enforcement": False},
        {"event": "restore_advisory_only", "mode": "advisory", "enforcement": False},
    ]
    print(json.dumps({"issue": 13, "mode": "synthetic-rehearsal",
                      "settings_changed": False, "trace": trace}, sort_keys=True))


if __name__ == "__main__":
    main()
