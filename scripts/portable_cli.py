"""Offline, caller-supplied portable handoff inspection; never an attestation."""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

from .portable_intake import inspect_handoff

MAX_INPUT_BYTES = 1024 * 1024
CONTEXT_FIELDS = {'repository', 'base', 'candidate', 'policy_digest', 'required_artifacts',
                  'implementer_id', 'reviewer_id'}
RESERVED = {'handoff-metadata', 'resume-projection', 'review-claim'}


def _unique_pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError('duplicate JSON field')
        result[key] = value
    return result


def read_json(path: Path):
    with path.open('rb') as stream:
        raw = stream.read(MAX_INPUT_BYTES + 1)
    if len(raw) > MAX_INPUT_BYTES:
        raise ValueError('input too large')
    return json.loads(raw.decode('utf-8'), object_pairs_hook=_unique_pairs)


def inspect_portable(bundle, context):
    def reject(reason):
        return {'status': 'rejected', 'reason': reason}
    if not isinstance(bundle, dict) or set(bundle) != {'schema_version', 'handoff', 'metadata'}:
        return reject('invalid_bundle')
    if type(bundle['schema_version']) is not int or bundle['schema_version'] != 1:
        return reject('unsupported_schema')
    if not isinstance(context, dict) or set(context) != CONTEXT_FIELDS:
        return reject('missing_context')
    author, reviewer = context['implementer_id'], context['reviewer_id']
    if any(not isinstance(v, str) or not v or v != v.strip() for v in (author, reviewer)):
        return reject('missing_identity')
    if author == reviewer:
        return reject('self_review')
    handoff = bundle['handoff']
    if not isinstance(handoff, dict) or not isinstance(handoff.get('envelope'), dict):
        return reject('invalid_bundle')
    if handoff['envelope'].get('candidate') != context['candidate']:
        return reject('candidate_mismatch')
    metadata = bundle['metadata']
    if not isinstance(metadata, dict) or set(metadata) != {'reviewer_role', 'evidence_references'} or metadata['reviewer_role'] != 'reviewer':
        return reject('invalid_metadata')
    refs = metadata['evidence_references']
    artifacts = context['required_artifacts']
    if not isinstance(refs, list) or not refs or not isinstance(artifacts, dict) or not RESERVED <= artifacts.keys():
        return reject('missing_evidence')
    seen = set()
    for ref in refs:
        if not isinstance(ref, dict) or set(ref) != {'id', 'artifact_sha256'}:
            return reject('invalid_metadata')
        ident, digest = ref['id'], ref['artifact_sha256']
        if (not isinstance(ident, str) or not re.fullmatch(r'[a-z0-9_.-]+', ident)
                or ident in RESERVED or ident in seen or not isinstance(digest, str)
                or not re.fullmatch(r'[0-9a-f]{64}', digest)):
            return reject('invalid_metadata')
        if ident not in artifacts:
            return reject('missing_evidence')
        if artifacts[ident] != digest:
            return reject('evidence_mismatch')
        seen.add(ident)
    if set(artifacts) != seen | RESERVED:
        return reject('missing_evidence')
    try:
        canonical = (json.dumps(metadata, sort_keys=True, separators=(',', ':'), ensure_ascii=True) + '\n').encode()
        if hashlib.sha256(canonical).hexdigest() != artifacts['handoff-metadata']:
            return reject('metadata_mismatch')
        result = inspect_handoff(handoff, **context)
    except (TypeError, ValueError, UnicodeError, RecursionError):
        return reject('invalid_bundle')
    return result if result.get('status') == 'unverified_provenance' else reject('inconsistent_handoff')
