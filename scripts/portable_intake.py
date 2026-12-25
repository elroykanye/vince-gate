"""Prototype an offline handoff consistency check, never an authenticated verdict.

Every source and expected value supplied here is an assertion by the caller. This
module does not authenticate actors, retrieve provider records, verify test runs,
or authorize a merge. No input can make it return an authenticated PASS.
"""
from __future__ import annotations

import hashlib
import json

from .advisory_evidence import advisory_status
from .evidence_envelope import canonical_envelope


PROJECTION_FIELDS = {'schema_version', 'status', 'criteria_total', 'criteria_proven',
                     'gap_count', 'recorded_review'}
BUNDLE_FIELDS = {'envelope', 'projection', 'projection_source', 'review', 'review_source'}
REVIEW_FIELDS = {'candidate', 'reviewer_id', 'verdict'}


def inspect_handoff(bundle, *, repository, base, candidate, policy_digest,
                    required_artifacts, implementer_id, reviewer_id):
    """Check supplied claims for consistency and label their provenance honestly.

    `required_artifacts` is caller-supplied, not an attestation. It must include
    `resume-projection` and `review-claim`, SHA-256 digests of canonical claims.
    The caller must independently establish expected context and artifact bytes.
    Until a separately reviewed trust adapter exists, consistent claims return
    only `unverified_provenance`, never a verified review or release verdict.
    """
    rejected = {'status': 'rejected'}
    try:
        if not isinstance(bundle, dict) or set(bundle) != BUNDLE_FIELDS:
            return rejected
        if bundle['projection_source'] != 'caller_supplied' or bundle['review_source'] != 'caller_supplied':
            return rejected
        projection = bundle['projection']
        if not isinstance(projection, dict) or set(projection) != PROJECTION_FIELDS:
            return rejected
        if type(projection['schema_version']) is not int or projection['schema_version'] != 1:
            return rejected
        if projection['status'] not in ('resumable', 'incomplete'):
            return rejected
        for field in ('criteria_total', 'criteria_proven', 'gap_count'):
            if type(projection[field]) is not int or projection[field] < 0:
                return rejected
        if projection['criteria_proven'] > projection['criteria_total'] or projection['recorded_review'] != 'PASS':
            return rejected
        if (projection['status'] == 'resumable') != (projection['gap_count'] == 0):
            return rejected
        if projection['criteria_total'] == 0 and projection['gap_count'] == 0:
            return rejected
        projection_bytes = (json.dumps(projection, sort_keys=True, separators=(',', ':')) + '\n').encode('utf-8')
        digest = hashlib.sha256(projection_bytes).hexdigest()
        if not isinstance(required_artifacts, dict) or required_artifacts.get('resume-projection') != digest:
            return rejected
        review = bundle['review']
        if not isinstance(review, dict) or set(review) != REVIEW_FIELDS:
            return rejected
        review_bytes = (json.dumps({'review': review, 'review_source': bundle['review_source']},
                                   sort_keys=True, separators=(',', ':')) + '\n').encode('utf-8')
        if required_artifacts.get('review-claim') != hashlib.sha256(review_bytes).hexdigest():
            return rejected
        canonical_envelope(bundle['envelope'], repository=repository, base=base,
                           candidate=candidate, policy_digest=policy_digest,
                           required_artifacts=required_artifacts)
        if advisory_status(review, expected_candidate=candidate, implementer_id=implementer_id,
                           authenticated_reviewer_id=reviewer_id) != 'accepted':
            return rejected
    except (ValueError, TypeError, KeyError, UnicodeError, RecursionError):
        return rejected
    return {'status': 'unverified_provenance', 'envelope': 'consistent',
            'review_source': 'caller_supplied', 'projection_source': 'caller_supplied'}
