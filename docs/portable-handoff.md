# Offline portable handoff inspection

`python3 scripts/vince.py handoff-inspect --bundle bundle.json --context context.json` checks whether a versioned offline handoff agrees with separately supplied expectations. It does not authenticate either file. A consistent result is `unverified_provenance`, never a verified review, a test attestation, or merge authorization. Rejections print a JSON reason and exit nonzero. Inputs must be UTF-8 JSON, no larger than 1 MiB each; duplicate fields are rejected.

The version-one bundle has exactly `schema_version`, `handoff`, and `metadata`. The handoff contains `envelope`, `projection`, `projection_source`, `review`, and `review_source` in the existing `scripts.portable_intake` format; both sources must be `caller_supplied`. The envelope binds a repository name, base and candidate hashes, policy digest, and PASS check claims. The projection is the version-one `resume.py --json` result. The review claim carries candidate, reviewer ID and verdict. Metadata contains `reviewer_role` (currently `reviewer`) and a nonempty `evidence_references` array, each entry containing a unique check `id` and `artifact_sha256`. These identifiers and digests are references to claimed artifacts, not artifact locations or proof of their contents.

The context must contain exactly `repository`, `base`, `candidate`, `policy_digest`, `required_artifacts`, `implementer_id` and `reviewer_id`. It is provided separately by the consumer and must include a digest for every referenced check plus `resume-projection`, `review-claim`, and `handoff-metadata`. The projection digest covers the projection; the review digest covers the review and its source; the metadata digest covers role and evidence references. To calculate any of these digests, encode the corresponding JSON object with Python `json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=True) + '\n'` as UTF-8, then SHA-256 it. Envelope checks must contain exactly the same IDs and digests, each with outcome `PASS`. Actor IDs and context are assertions supplied by the caller; matching them and rejecting self-review does not establish identity or independence.

Run the fictional end-to-end example from the repository root:

```sh
python3 tests/smoke_portable_cli.py
```

It invokes `resume.py --json` as an implementer process, creates a fictional review in another process, and invokes the normal Vince CLI from a separate consumer directory. Two runs assert identical canonical bundle bytes and output. The matching case returns `unverified_provenance`; missing evidence, a different candidate and caller-asserted self-review are rejected. The pinned candidate hash is an opaque example and is not shown to belong to the fictional repository. The artifact bytes are fictional; the contract does not retrieve them or verify that tests ran.

Version one supports only the exact fields and formats described above. Unknown schema, sources, missing expected checks, conflicting digests and malformed data are rejected. It does not establish Git membership, a trusted clock or freshness, source authenticity, independent reviewer identity, artifact availability, test-run origin, or cross-machine compatibility. Provider trust and authenticated two-principal review are separate prerequisites; this offline command is advisory only.
