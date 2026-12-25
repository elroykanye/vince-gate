"""Check an authenticated review against the caller's trusted candidate context.

Callers must obtain the candidate and actor IDs from a trusted runtime, and
authenticate the reviewer of this evidence before calling. Neither a ledger nor
an evidence object's claimed identity establishes provenance. This module does
not authenticate callers, verify signatures, or authorize merges.
"""

from __future__ import annotations

import re
from collections.abc import Mapping


def _sha(value: object) -> bool:
    return isinstance(value, str) and bool(re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", value))


def _actor(value: object) -> bool:
    return isinstance(value, str) and bool(value) and value == value.strip()


def advisory_status(
    review: Mapping[str, object],
    *,
    expected_candidate: str,
    implementer_id: str | None,
    authenticated_reviewer_id: str | None,
) -> str:
    """Return the first reason to reject, or 'accepted' for advisory use only.

    IDs must be canonical and drawn from the same trusted identity namespace.
    Pass None when the runtime cannot establish either actor's identity.
    """
    if not _actor(implementer_id) or not _actor(authenticated_reviewer_id):
        return "unverified_identity"
    if implementer_id == authenticated_reviewer_id:
        return "self_review"
    if not _sha(expected_candidate) or review.get("candidate") != expected_candidate:
        return "candidate_mismatch"
    if review.get("reviewer_id") != authenticated_reviewer_id:
        return "reviewer_mismatch"
    if review.get("verdict") != "PASS":
        return "review_not_passed"
    return "accepted"
