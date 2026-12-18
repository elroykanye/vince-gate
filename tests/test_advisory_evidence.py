from unittest import TestCase

from scripts.advisory_evidence import advisory_status


class AdvisoryEvidenceTests(TestCase):
    def test_advisory_identity_and_candidate_constraints(self):
        candidate = "a" * 40
        review = {"candidate": candidate, "reviewer_id": "reviewer:2", "verdict": "PASS"}
        context = {
            "expected_candidate": candidate, "implementer_id": "implementer:1",
            "authenticated_reviewer_id": "reviewer:2",
        }
        cases = [
            ({}, {}, "accepted"),
            ({"candidate": "b" * 40}, {}, "candidate_mismatch"),
            ({}, {"expected_candidate": candidate[:8]}, "candidate_mismatch"),
            ({}, {"implementer_id": "reviewer:2"}, "self_review"),
            ({}, {"authenticated_reviewer_id": None}, "unverified_identity"),
            ({}, {"implementer_id": None}, "unverified_identity"),
            ({"reviewer_id": "reviewer:3"}, {}, "reviewer_mismatch"),
            ({"verdict": "FAIL"}, {}, "review_not_passed"),
        ]
        for changes, override, result in cases:
            with self.subTest(result=result, review=changes, context=override):
                self.assertEqual(advisory_status(review | changes, **(context | override)), result)
