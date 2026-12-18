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
