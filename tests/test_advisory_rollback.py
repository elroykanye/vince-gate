from unittest import TestCase

from tests.rehearse_advisory_rollback import rehearse


class AdvisoryRollbackTests(TestCase):
    def test_transitions_never_enforce(self):
        trace = rehearse({"mode": "synthetic-advisory", "results": {"later_commit": "candidate_mismatch"}})
        self.assertEqual([event["mode"] for event in trace],
                         ["advisory", "advisory", "advisory", "disabled", "advisory"])
        self.assertFalse(any(event["enforcement"] for event in trace))
        self.assertEqual(trace[1]["decision"], "blocked")

    def test_unexpected_pilot_or_stale_acceptance_aborts(self):
        for receipt in (
            {"mode": "provider", "results": {"later_commit": "candidate_mismatch"}},
            {"mode": "synthetic-advisory", "results": {"later_commit": "accepted"}},
        ):
            with self.assertRaises(ValueError):
                rehearse(receipt)
