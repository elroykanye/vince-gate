import hashlib
import json
import unittest

from scripts.portable_intake import inspect_handoff

CANDIDATE = 'a' * 40
BASE = 'b' * 40
POLICY = 'c' * 64
PROJECTION = {'schema_version': 1, 'status': 'resumable', 'criteria_total': 1,
              'criteria_proven': 1, 'gap_count': 0, 'recorded_review': 'PASS'}


def projection_bytes(value):
    return (json.dumps(value, sort_keys=True, separators=(',', ':')) + '\n').encode()


def fixture():
    digest = hashlib.sha256(projection_bytes(PROJECTION)).hexdigest()
    review = {'candidate': CANDIDATE, 'reviewer_id': 'fictional:reviewer', 'verdict': 'PASS'}
    review_digest = hashlib.sha256(projection_bytes({'review': review, 'review_source': 'caller_supplied'})).hexdigest()
    envelope = {'schema_version': 1, 'repository': 'fictional/demo', 'base': BASE,
                'candidate': CANDIDATE, 'policy_digest': POLICY,
                'checks': {'resume-projection': {'artifact_sha256': digest, 'outcome': 'PASS'},
                           'review-claim': {'artifact_sha256': review_digest, 'outcome': 'PASS'}}}
    bundle = {'envelope': envelope, 'projection': dict(PROJECTION),
              'projection_source': 'caller_supplied',
              'review': review,
              'review_source': 'caller_supplied'}
    expected = {'repository': 'fictional/demo', 'base': BASE, 'candidate': CANDIDATE,
                'policy_digest': POLICY, 'required_artifacts': {'resume-projection': digest, 'review-claim': review_digest},
                'implementer_id': 'fictional:author', 'reviewer_id': 'fictional:reviewer'}
    return bundle, expected


class PortableIntakeTests(unittest.TestCase):
    def test_matching_caller_assertions_are_never_verified(self):
        bundle, expected = fixture()
        self.assertEqual(inspect_handoff(bundle, **expected),
                         {'status': 'unverified_provenance', 'envelope': 'consistent',
                          'review_source': 'caller_supplied', 'projection_source': 'caller_supplied'})

    def test_exact_candidate_and_projection_binding(self):
        bundle, expected = fixture()
        self.assertEqual(inspect_handoff(bundle, **(expected | {'candidate': 'd'*40}))['status'], 'rejected')
        bundle['projection']['gap_count'] = 1
        self.assertEqual(inspect_handoff(bundle, **expected)['status'], 'rejected')

    def test_missing_provenance_and_self_review_fail_closed(self):
        bundle, expected = fixture()
        for source in ('unavailable', 'provider_authenticated', ''):
            candidate = bundle | {'review_source': source}
            self.assertNotEqual(inspect_handoff(candidate, **expected)['status'], 'verified')
            self.assertEqual(inspect_handoff(candidate, **expected)['status'], 'rejected')
        self.assertEqual(inspect_handoff(bundle, **(expected | {'reviewer_id': None}))['status'], 'rejected')
        self.assertEqual(inspect_handoff(bundle, **(expected | {'implementer_id': 'fictional:reviewer'}))['status'], 'rejected')

    def test_review_claim_and_projection_consistency_are_bound(self):
        bundle, expected = fixture()
        bundle['review']['reviewer_id'] = 'fictional:other'
        self.assertEqual(inspect_handoff(bundle, **(expected | {'reviewer_id': 'fictional:other'}))['status'], 'rejected')
        bundle, expected = fixture()
        bundle['projection']['gap_count'] = 7
        digest = hashlib.sha256(projection_bytes(bundle['projection'])).hexdigest()
        bundle['envelope']['checks']['resume-projection']['artifact_sha256'] = digest
        expected['required_artifacts']['resume-projection'] = digest
        self.assertEqual(inspect_handoff(bundle, **expected)['status'], 'rejected')

    def test_unexpected_projection_or_review_sources_reject(self):
        bundle, expected = fixture()
        self.assertEqual(inspect_handoff(bundle | {'projection_source': 'unavailable'}, **expected)['status'], 'rejected')
        self.assertEqual(inspect_handoff(bundle | {'projection_source': 'provider_authenticated'}, **expected)['status'], 'rejected')
        bundle['review']['candidate'] = 'd' * 40
        self.assertEqual(inspect_handoff(bundle, **expected)['status'], 'rejected')

    def test_review_and_projection_disagreement_and_malformed_data_fail_closed(self):
        bundle, expected = fixture()
        bundle['review']['verdict'] = 'FAIL'
        self.assertEqual(inspect_handoff(bundle, **expected)['status'], 'rejected')
        for invalid in (None, [], {}, {'envelope': None}):
            self.assertEqual(inspect_handoff(invalid, **expected)['status'], 'rejected')

if __name__ == '__main__': unittest.main()
