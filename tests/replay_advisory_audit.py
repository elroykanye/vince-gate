#!/usr/bin/env python3
"""Create or verify a redacted synthetic advisory replay receipt for #12."""

import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
SMOKE = "tests/smoke_advisory_handoff.py"
CODE = (SMOKE, "scripts/advisory_evidence.py", "tests/replay_advisory_audit.py")
EXPECTED = {
    "same_commit": "accepted",
    "later_commit": "candidate_mismatch",
    "self_review": "self_review",
    "unverified_reviewer": "unverified_identity",
    "missing_review": "reviewer_mismatch",
}


def git(*args):
    return subprocess.check_output(["git", "-C", str(ROOT), *args], text=True).strip()


def state():
    if git("status", "--porcelain", "--untracked-files=all", "--", *CODE):
        raise SystemExit("commit the replay source before producing a receipt")
    return git("rev-parse", "HEAD")


def replay(reviewed, later):
    tool_sha = state()
    def invoke():
        return subprocess.check_output(
            [sys.executable, "-I", "-B", str(ROOT / SMOKE), reviewed, later],
            text=True, cwd=ROOT, timeout=30,
        )

    first, second = invoke(), invoke()
    if first != second or tool_sha != state():
        raise SystemExit("replay output or runner revision changed")
    observed = json.loads(first)
    if observed["identity_source"] != "synthetic" or observed["results"] != EXPECTED:
        raise SystemExit("unexpected advisory replay output")
    record = {
        "schema_version": 1,
        "mode": "synthetic-advisory",
        "runner_sha": tool_sha,
        "reviewed_sha": observed["reviewed_sha"],
        "later_sha": observed["later_sha"],
        "results": observed["results"],
        "byte_identical_local_replays": 2,
    }
    return (json.dumps(record, sort_keys=True, separators=(",", ":")) + "\n").encode()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reviewed_ref")
    parser.add_argument("later_ref")
    modes = parser.add_mutually_exclusive_group(required=True)
    modes.add_argument("--record", type=Path)
    modes.add_argument("--verify", type=Path)
    args = parser.parse_args()
    try:
        receipt = replay(args.reviewed_ref, args.later_ref)
        if args.verify:
            if args.verify.read_bytes() != receipt:
                raise SystemExit("receipt mismatch")
        else:
            with args.record.open("xb") as target:
                target.write(receipt)
    except (OSError, subprocess.SubprocessError, ValueError) as exc:
        raise SystemExit(f"audit replay blocked: {type(exc).__name__}") from None
    print(f"sha256:{hashlib.sha256(receipt).hexdigest()}")


if __name__ == "__main__":
    main()
