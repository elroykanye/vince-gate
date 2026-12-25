# Portable intake prototype for issue #10

`scripts.portable_intake.inspect_handoff` is a source-agnostic Python API for checking internal consistency of a candidate, a version-one evidence envelope, a version-one resume projection and a review claim. It is not an integrated host approval flow or a provider adapter.

The envelope must include the SHA-256 digest of the canonical projection bytes as a required `resume-projection` check and the digest of the canonical review claim plus its source as a `review-claim` check. These digests bind the claims but do not authenticate them. The caller supplies the expected repository, base, full candidate SHA, policy digest, required artifact digests and claimed actor IDs. The consumer uses the existing envelope and advisory APIs to reject mismatches, missing values and self-review. Both review and projection sources must be explicitly `caller_supplied`. Unknown sources are rejected; no caller-selected label establishes authenticated provenance. A consistent input returns `unverified_provenance`, never a verified pass or merge authorization. No raw ledger, command, path or actor identifier is returned.

This checks only the supplied envelope and claims. It does not retrieve a Git commit, verify repository membership, establish that an artifact digest came from a real test, authenticate a reviewer, or demonstrate independent principals. It does not consume raw files or execute commands. The caller must obtain and verify candidate, policy, artifact bytes and identity through an appropriate trust boundary. No such boundary is implemented here.

A future provider adapter needs an explicit owner-reviewed decision about trusted provider records, identity and run provenance, projection/artifact binding, freshness, and failure handling. This prototype must remain advisory and fail closed until that contract is designed and independently verified. The separately approved two-principal exercise and subsequent pilot and rollout in #11–#13 remain open.

Run `python3 -m unittest tests.test_portable_intake -v` from the repository. These are synthetic tests; they are not live-provider evidence.
