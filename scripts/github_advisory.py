"""Map already-authenticated GitHub REST review records to advisory status.

No authentication or network I/O happens here. Untrusted payloads must never
be passed as ProviderRecord instances. The embedding adapter must establish
binding to the repository/PR and complete implementer identity beforehand.
"""

from dataclasses import dataclass
from datetime import datetime

from scripts.advisory_evidence import advisory_status


@dataclass(frozen=True)
class ProviderRecord:
    repository_id: int
    pull_number: int
    body: dict


def _id(value):
    return type(value) is int and value > 0


def github_review_status(
    *,
    pull: ProviderRecord | None,
    review: ProviderRecord | None,
    repository_id: int,
    pull_number: int,
    implementer_ids: frozenset[int] | None,
) -> str:
    """Evaluate provider metadata only; review body text carries no authority."""
    if not _id(repository_id) or not _id(pull_number):
        return "unverified_scope"
    if pull is None or review is None:
        return "unverified_provider_record"
    if any(
        (record.repository_id, record.pull_number) != (repository_id, pull_number)
        for record in (pull, review)
    ):
        return "scope_mismatch"
    if not isinstance(pull.body, dict) or not isinstance(review.body, dict):
        return "unverified_provider_record"
    data = review.body
    user = data.get("user")
    actor = user.get("id") if isinstance(user, dict) else None
    head = pull.body.get("head")
    sha = head.get("sha") if isinstance(head, dict) else None
    if not _id(actor) or not implementer_ids or not all(map(_id, implementer_ids)):
        return "unverified_identity"
    if actor in implementer_ids:
        return "self_review"
    return advisory_status(
        {
            "candidate": data.get("commit_id"),
            "reviewer_id": f"github:{actor}",
            "verdict": "PASS" if data.get("state") == "APPROVED" else "FAIL",
        },
        expected_candidate=sha,
        implementer_id=f"github:{min(implementer_ids)}",
        authenticated_reviewer_id=f"github:{actor}",
    )


def github_current_review_status(
    *,
    pull: ProviderRecord | None,
    complete_reviews: tuple[ProviderRecord, ...] | None,
    assigned_reviewer_id: int | None,
    repository_id: int,
    pull_number: int,
    implementer_ids: frozenset[int] | None,
) -> str:
    """Select an assigned review from a complete trusted provider snapshot.

    Completeness is an upstream obligation: None means pagination, retrieval,
    credentials, or freshness could not be verified. The caller must not allow
    untrusted input to designate the reviewer or select individual reviews.
    """
    if complete_reviews is None:
        return "unverified_review_snapshot"
    if not _id(assigned_reviewer_id):
        return "unverified_identity"
    selected = []
    seen = set()
    for record in complete_reviews:
        if (record.repository_id, record.pull_number) != (repository_id, pull_number):
            return "scope_mismatch"
        if not isinstance(record.body, dict):
            return "unverified_review_snapshot"
        row = record.body
        user = row.get("user")
        actor = user.get("id") if isinstance(user, dict) else None
        if not _id(actor) or not _id(row.get("id")) or row["id"] in seen:
            return "unverified_review_snapshot"
        seen.add(row["id"])
        if actor != assigned_reviewer_id:
            continue
        try:
            stamp = row.get("submitted_at")
            timestamp = datetime.strptime(stamp, "%Y-%m-%dT%H:%M:%SZ")
            if timestamp.strftime("%Y-%m-%dT%H:%M:%SZ") != stamp:
                return "unverified_review_snapshot"
        except (TypeError, ValueError):
            return "unverified_review_snapshot"
        selected.append((timestamp, record))
    if not selected:
        return "missing_assigned_review"
    selected.sort(key=lambda pair: pair[0], reverse=True)
    if len(selected) > 1 and selected[0][0] == selected[1][0]:
        return "ambiguous_latest_review"
    return github_review_status(
        pull=pull, review=selected[0][1], repository_id=repository_id,
        pull_number=pull_number, implementer_ids=implementer_ids,
    )
