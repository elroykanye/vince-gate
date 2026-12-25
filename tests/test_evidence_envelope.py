from hashlib import sha256
from unittest import TestCase

from scripts.evidence_envelope import canonical_envelope


class EvidenceEnvelopeTests(TestCase):
    def test_contract_and_canonical_digest(self):
        context = dict(repository="fixture/demo", base="a" * 40, candidate="b" * 40,
                       policy_digest="c" * 64, required_artifacts={"unit": "d" * 64})
        record = {key: value for key, value in context.items() if key != "required_artifacts"}
        record.update(schema_version=1, checks={"unit": {"outcome": "PASS", "artifact_sha256": "d" * 64}})
        first = canonical_envelope(record, **context)
        second = canonical_envelope(dict(reversed(list(record.items()))), **context)
        self.assertEqual(sha256(first).hexdigest(), sha256(second).hexdigest())

        cases = (
            record | {"schema_version": 2}, record | {"schema_version": True},
            record | {"repository": "fixture/other"}, record | {"candidate": "e" * 40},
            record | {"policy_digest": "e" * 64}, record | {"checks": {}},
            record | {"checks": {"unit": {"outcome": "FAIL", "artifact_sha256": "d" * 64}}},
            record | {"checks": {"unit": {"outcome": "PASS", "artifact_sha256": "e" * 64}}},
            record | {"claimed_reviewer": "nobody"}, {k: v for k, v in record.items() if k != "base"},
        )
        for bad in cases:
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                canonical_envelope(bad, **context)
