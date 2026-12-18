#!/usr/bin/env python3
"""Exercise the advisory boundary with separate processes and synthetic IDs."""

import argparse
import json
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]


def git(*args):
    return subprocess.check_output(["git", "-C", str(ROOT), *args], text=True).strip()


def worker(code, directory, *args, input=None):
    return subprocess.check_output(
        [sys.executable, "-I", "-B", "-c", code, *args], cwd=directory,
        input=input, text=True,
    ).strip()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reviewed_ref")
    parser.add_argument("later_ref")
    args = parser.parse_args()
    reviewed = git("rev-parse", "--verify", args.reviewed_ref + "^{commit}")
    later = git("rev-parse", "--verify", args.later_ref + "^{commit}")
    if reviewed == later:
        parser.error("provide two distinct commits")
    git("merge-base", "--is-ancestor", reviewed, later)

    with tempfile.TemporaryDirectory(prefix="vince-advisory-smoke-") as temp:
        root = Path(temp)
        implementer, reviewer, consumer = (root / p for p in ("implementer", "reviewer", "consumer"))
        for directory in (implementer, reviewer, consumer):
            directory.mkdir()
        # Each process has its own cwd and receives only its explicit input.
        # Fixture IDs are not provider-authenticated or asserted as real identities.
        handoff = worker(
            "import json,sys; print(json.dumps({'candidate':sys.argv[1]}, sort_keys=True))",
            implementer, reviewed,
        )
        review = worker(
            "import json,sys; r=json.load(sys.stdin); "
            "r.update(reviewer_id='synthetic:reviewer', verdict='PASS'); "
            "print(json.dumps(r, sort_keys=True))",
            reviewer, input=handoff,
        )
        check = """
import json,sys
sys.path.insert(0, sys.argv[1])
from advisory_evidence import advisory_status
print(advisory_status(json.load(sys.stdin), expected_candidate=sys.argv[2],
                      implementer_id=sys.argv[3] or None,
                      authenticated_reviewer_id=sys.argv[4] or None))
"""
        cases = (
            ("same_commit", reviewed, "synthetic:implementer", "synthetic:reviewer", "accepted"),
            ("later_commit", later, "synthetic:implementer", "synthetic:reviewer", "candidate_mismatch"),
            ("self_review", reviewed, "synthetic:reviewer", "synthetic:reviewer", "self_review"),
            ("unverified_reviewer", reviewed, "synthetic:implementer", "", "unverified_identity"),
            ("missing_review", reviewed, "synthetic:implementer", "synthetic:reviewer", "reviewer_mismatch"),
        )
        actual = {}
        for name, sha, author, actor, expected in cases:
            result = worker(check, consumer, str(ROOT / "scripts"), sha, author, actor,
                            input=json.dumps({"candidate": reviewed}) if name == "missing_review" else review)
            if result != expected:
                raise SystemExit(f"{name}: expected {expected}, got {result}")
            actual[name] = result
        print(json.dumps({"identity_source": "synthetic", "reviewed_sha": reviewed,
                          "later_sha": later, "results": actual}, sort_keys=True))


if __name__ == "__main__":
    main()
