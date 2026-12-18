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

## Issue #12: redacted replay, recovery and retention

From the exact committed runner revision, run
`python3 -B tests/replay_advisory_audit.py <reviewed-commit> <later-descendant> --record <new-private-receipt.json>`.
To recover after interruption, restart with the two full refs and
`--verify <existing-receipt.json>`. It creates fresh implementer, reviewer,
and consumer processes twice and checks that both results match byte for
byte and exactly reproduce the retained receipt. Use the same runner commit
when verifying. An existing receipt is never overwritten. Missing checkout,
timeout, dirty replay source, or malformed/altered receipt is a blocked
result, not permission to continue. If an interrupted write left a partial
receipt, retain it for the operator and record to a new path.

The receipt contains only the runner and candidate SHAs, synthetic mode, replay
count and normalized outcomes. Store it and the printed SHA-256 privately for
up to 14 days for this local pilot unless the owner changes retention. Operator
removes only that identified receipt, not the checkout or other artifacts.
The digest detects differences when compared against an independently retained
copy; it is not a signature. Do not put raw ledgers, credentials, or real
identities in these files. Genuine provider-authenticated evidence and
production enforcement remain outside this runner.

## Issue #13: offline rollback rehearsal

Run `python3 -B tests/rehearse_advisory_rollback.py <reviewed> <later> <receipt>`.
The receipt must be created by `replay_advisory_audit.py` at the same runner
revision. The rehearsal verifies it, records that synthetic-only proof blocks
promotion, invalidates the stale review, and traces the kill switch from
advisory to disabled and back to advisory. No branch setting is read or changed.
This is a dry run, not evidence that a live kill switch works. An approved live
pilot must independently rehearse rollback and prove that existing branch
controls remain intact before the owner considers enforcement.
