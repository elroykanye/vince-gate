from dataclasses import replace
import json
from pathlib import Path
from unittest import TestCase

from scripts.github_advisory import ProviderRecord, github_review_status


class GitHubAdvisoryTests(TestCase):
    def test_synthetic_provider_mapping(self):
        fixture = json.loads((Path(__file__).parent / "fixtures/advisory-handoff/github-v2.json").read_text())
        repo, number = fixture["repository_id"], fixture["pull_number"]
        review = ProviderRecord(repo, number, fixture["review"])
        pull = ProviderRecord(repo, number, fixture["pull"])
        args = dict(pull=pull, review=review, repository_id=repo, pull_number=number,
                    implementer_ids=frozenset(fixture["implementer_ids"]))
        claims_only = replace(review, body={"body": json.dumps(fixture["review"])})
        cases = (
            ("affirmative", {}, "accepted"),
            ("no provider record", {"review": None}, "unverified_provider_record"),
            ("no verified implementers", {"implementer_ids": None}, "unverified_identity"),
            ("claims only in body", {"review": claims_only}, "unverified_identity"),
            ("later head", {"pull": replace(pull, body={"head": {"sha": "b" * 40}})}, "candidate_mismatch"),
            ("cross repository", {"review": replace(review, repository_id=9999)}, "scope_mismatch"),
            ("cross PR", {"review": replace(review, pull_number=66)}, "scope_mismatch"),
            ("additional implementer", {"review": replace(review, body=review.body | {"user": {"id": 102}})}, "self_review"),
            ("dismissed", {"review": replace(review, body=review.body | {"state": "DISMISSED"})}, "review_not_passed"),
        )
        for name, overrides, expected in cases:
            with self.subTest(case=name):
                self.assertEqual(github_review_status(**(args | overrides)), expected)

    def test_snapshot_disallows_cherry_picking_stale_approval(self):
        from scripts.github_advisory import github_current_review_status

        head = "a" * 40
        pull = ProviderRecord(1, 2, {"head": {"sha": head}})
        approved = ProviderRecord(1, 2, {
            "id": 7, "user": {"id": 22}, "state": "APPROVED", "commit_id": head,
            "submitted_at": "2026-12-18T12:30:00Z",
        })
        newer = replace(approved, body=approved.body | {
            "id": 8, "state": "CHANGES_REQUESTED", "submitted_at": "2026-12-18T12:31:00Z",
        })
        params = dict(pull=pull, assigned_reviewer_id=22, repository_id=1,
                      pull_number=2, implementer_ids=frozenset({11}))
        cases = (
            ((approved,), "accepted"),
            ((newer, approved), "review_not_passed"),
            ((approved, newer), "review_not_passed"),
            (None, "unverified_review_snapshot"),
            ((), "missing_assigned_review"),
            ((approved, approved), "unverified_review_snapshot"),
            ((approved, replace(newer, repository_id=3)), "scope_mismatch"),
            ((approved, replace(newer, body=newer.body | {
                "submitted_at": approved.body["submitted_at"],
            })), "ambiguous_latest_review"),
        )
        for records, expected in cases:
            with self.subTest(expected=expected):
                self.assertEqual(github_current_review_status(complete_reviews=records, **params), expected)
