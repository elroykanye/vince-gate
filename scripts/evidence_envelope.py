"""Canonical fixture envelope for #10; does not establish provider provenance."""

import json
import re


def canonical_envelope(
    record, *, repository, base, candidate, policy_digest, required_artifacts
) -> bytes:
    """Validate exact trusted context and serialize the version-one envelope.

    required_artifacts maps required check IDs to independently verified
    SHA-256 values. A supplied digest is not evidence the bytes were verified.
    """
    fields = {"schema_version", "repository", "base", "candidate", "policy_digest", "checks"}
    if not isinstance(record, dict) or set(record) != fields:
        raise ValueError("invalid envelope fields")
    if type(record["schema_version"]) is not int or record["schema_version"] != 1:
        raise ValueError("unsupported schema")
    for name, expected, pattern in (
        ("repository", repository, r"[a-zA-Z0-9_.:-]+/[a-zA-Z0-9_.:-]+"),
        ("base", base, r"(?:[0-9a-f]{40}|[0-9a-f]{64})"),
        ("candidate", candidate, r"(?:[0-9a-f]{40}|[0-9a-f]{64})"),
        ("policy_digest", policy_digest, r"[0-9a-f]{64}"),
    ):
        if not isinstance(expected, str) or not re.fullmatch(pattern, expected) or record[name] != expected:
            raise ValueError(f"{name} mismatch or unverified")
    checks = record["checks"]
    if not required_artifacts or not isinstance(checks, dict) or checks.keys() != required_artifacts.keys():
        raise ValueError("required checks mismatch or unverified")
    for name, digest in required_artifacts.items():
        if not isinstance(name, str) or not re.fullmatch(r"[a-z0-9_.-]+", name):
            raise ValueError("invalid check ID")
        if not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest):
            raise ValueError("unverified artifact digest")
        if checks[name] != {"artifact_sha256": digest, "outcome": "PASS"}:
            raise ValueError("required check failed or artifact digest mismatch")
    return (json.dumps(record, sort_keys=True, separators=(",", ":")) + "\n").encode()
