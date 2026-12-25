import copy
import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from tests.test_portable_intake import fixture

CLI = Path(__file__).resolve().parents[1] / 'scripts' / 'vince.py'

def encoded(value):
    return (json.dumps(value, sort_keys=True, separators=(',', ':')) + '\n').encode()

def example():
    handoff, expected = fixture()
    metadata = {'reviewer_role': 'reviewer', 'evidence_references': [
        {'id': 'unit-tests', 'artifact_sha256': 'e' * 64}]}
    metadata_digest = hashlib.sha256(encoded(metadata)).hexdigest()
    expected['required_artifacts']['handoff-metadata'] = metadata_digest
    expected['required_artifacts']['unit-tests'] = 'e' * 64
    for name, digest in [('handoff-metadata', metadata_digest), ('unit-tests', 'e' * 64)]:
        handoff['envelope']['checks'][name] = {'artifact_sha256': digest, 'outcome': 'PASS'}
    return {'schema_version': 1, 'handoff': handoff, 'metadata': metadata}, expected

class PortableCLITests(unittest.TestCase):
    def invoke(self, bundle, context):
        with tempfile.TemporaryDirectory() as td:
            b, c = Path(td)/'bundle.json', Path(td)/'context.json'
            b.write_bytes(encoded(bundle)); c.write_bytes(encoded(context))
            result = subprocess.run([sys.executable, str(CLI), 'handoff-inspect', '--bundle', str(b), '--context', str(c)], capture_output=True, text=True)
            return result.returncode, json.loads(result.stdout)

    def test_consistent_unverified_output_is_deterministic(self):
        bundle, context = example()
        first = self.invoke(bundle, context)
        self.assertEqual(first, self.invoke(bundle, context))
        self.assertEqual(first[0], 0)
        self.assertEqual(first[1]['status'], 'unverified_provenance')
        self.assertEqual(first[1]['review_source'], 'caller_supplied')

    def test_missing_stale_self_review_and_unsupported_are_rejected(self):
        bundle, context = example()
        cases = [
            (bundle, context | {'candidate': 'd'*40}, 'candidate_mismatch'),
            (bundle, context | {'reviewer_id': None}, 'missing_identity'),
            (bundle, context | {'implementer_id': context['reviewer_id']}, 'self_review'),
            (bundle | {'schema_version': 2}, context, 'unsupported_schema'),
        ]
        missing = copy.deepcopy(context); missing['required_artifacts'].pop('unit-tests')
        cases.append((bundle, missing, 'missing_evidence'))
        for value, expected, reason in cases:
            with self.subTest(reason=reason):
                code, result = self.invoke(value, expected)
                self.assertNotEqual(code, 0)
                self.assertEqual(result, {'status': 'rejected', 'reason': reason})

    def test_metadata_and_evidence_digest_tampering_is_rejected(self):
        bundle, context = example()
        for mutate in ('role', 'artifact'):
            changed = copy.deepcopy(bundle)
            if mutate == 'role': changed['metadata']['reviewer_role'] = 'other'
            else: changed['metadata']['evidence_references'][0]['artifact_sha256'] = 'f'*64
            with self.subTest(mutate=mutate):
                code, result = self.invoke(changed, context)
                self.assertNotEqual(code, 0)
                self.assertEqual(result['status'], 'rejected')

    def test_reference_order_is_bound_to_expected_metadata_digest(self):
        bundle, context = example()
        second = {'id': 'integration-tests', 'artifact_sha256': 'f' * 64}
        bundle['metadata']['evidence_references'].append(second)
        context['required_artifacts'][second['id']] = second['artifact_sha256']
        context['required_artifacts']['handoff-metadata'] = hashlib.sha256(encoded(bundle['metadata'])).hexdigest()
        checks = bundle['handoff']['envelope']['checks']
        checks[second['id']] = {'artifact_sha256': second['artifact_sha256'], 'outcome': 'PASS'}
        checks['handoff-metadata']['artifact_sha256'] = context['required_artifacts']['handoff-metadata']
        self.assertEqual(self.invoke(bundle, context)[0], 0)
        bundle['metadata']['evidence_references'].reverse()
        code, result = self.invoke(bundle, context)
        self.assertEqual(code, 1)
        self.assertEqual(result, {'status': 'rejected', 'reason': 'metadata_mismatch'})

    def test_metadata_key_order_does_not_change_cli_result(self):
        bundle, context = example()
        metadata = bundle['metadata']
        bundle['metadata'] = {'reviewer_role': metadata['reviewer_role'],
                              'evidence_references': metadata['evidence_references']}
        with tempfile.TemporaryDirectory() as td:
            b, c = Path(td)/'bundle.json', Path(td)/'context.json'
            b.write_text(json.dumps(bundle, sort_keys=False)); c.write_bytes(encoded(context))
            run = subprocess.run([sys.executable, str(CLI), 'handoff-inspect', '--bundle', str(b), '--context', str(c)], capture_output=True, text=True)
            self.assertEqual(run.returncode, 0)
            self.assertEqual(json.loads(run.stdout)['status'], 'unverified_provenance')

    def test_duplicate_json_and_unavailable_files_are_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            bundle, context = root/'bundle.json', root/'context.json'
            context.write_text('{}')
            for contents in ('{"schema_version":1,"schema_version":1}', 'not-json'):
                bundle.write_text(contents)
                run = subprocess.run([sys.executable, str(CLI), 'handoff-inspect', '--bundle', str(bundle), '--context', str(context)], capture_output=True, text=True)
                self.assertEqual(run.returncode, 1)
                self.assertEqual(json.loads(run.stdout), {'status': 'rejected', 'reason': 'invalid_input'})
            bundle.unlink()
            run = subprocess.run([sys.executable, str(CLI), 'handoff-inspect', '--bundle', str(bundle), '--context', str(context)], capture_output=True, text=True)
            self.assertEqual(json.loads(run.stdout), {'status': 'rejected', 'reason': 'invalid_input'})

if __name__ == '__main__': unittest.main()
