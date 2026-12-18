# Advisory review handoff smoke test

Run `python3 tests/smoke_advisory_handoff.py <reviewed-commit> <later-descendant>`
in the repository. Use two distinct local commits. The smoke passes an exact
candidate from an implementer process to a reviewer process, then checks the
same review in a third process. Each process runs in a separate temporary
directory. All identities and the review verdict are synthetic fixtures.

Expected outcomes: same candidate accepted; the later candidate blocked without
altering the review; self-review, an unauthenticated reviewer, and an absent
review blocked. The JSON output retains exact refs and expected outcomes for
replay. This checks the local contract, not review quality, engine isolation,
provider identity, artifact integrity, or merge authorization.

The next integration must source canonical actor IDs and the exact candidate
from a trusted provider, bind the review payload to the authenticated reviewer,
and fail closed when that provenance is unavailable. Never take identity from a
ledger or pass a user's claimed reviewer ID as authenticated.
