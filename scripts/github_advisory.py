"""Map already-authenticated GitHub REST review records to advisory status.

No authentication or network I/O happens here. Untrusted payloads must never
be passed as ProviderRecord instances. The embedding adapter must establish
binding to the repository/PR and complete implementer identity beforehand.
"""

from dataclasses import dataclass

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
