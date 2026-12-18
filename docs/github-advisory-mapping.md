# V2: GitHub review metadata mapping (local prototype)

The fixture is synthetic. `ProviderRecord` is a trust-boundary marker, **not**
proof of origin. This module is not wired to any runtime or merge gate. Do not
construct records from ledger text, artifact claims, webhook text or PR input.

| Required input | Live adapter must obtain it from |
| --- | --- |
| Immutable repository ID and PR number | Trusted configuration plus an authenticated GitHub REST repository response; verify `id` and exact configured repo. |
| Exact candidate | `GET /repos/{owner}/{repo}/pulls/{pull_number}`: `head.sha` from the authenticated response. |
| Review author and reviewed commit | `GET /repos/{owner}/{repo}/pulls/{pull_number}/reviews/{review_id}`: numerical `user.id`, `commit_id`, and current `state`. Bind the API request route to the verified repository/PR. Verify unique review ID and current, non-superseded approval; do not allow a caller to pick an obsolete review. |
| Implementer identities | Trusted orchestrator’s complete contributor-principal record for the candidate. PR opener, Git author strings, reviewer body text and stable actor labels from the request are not sufficient. Unknown or incomplete inventory blocks. |

The adapter must authenticate responses, use the configured GitHub origin and
right repository, prove the contributor inventory, and re-read current head
and review state at decision time. Signed run/artifact provenance, policy
digest binding, and genuinely separate human/agent contexts are outside this
prototype. In particular a GitHub APPROVED state is not proof an independent
Codex reviewer produced a particular payload.

For a real advisory trial, obtain owner approval for a disposable repository,
a read-only provider integration and two independently authorized principals.
Run a trusted implementation/reviewer pair and retain redacted evidence IDs,
candidate SHA, review state, identity source and the negative-case results.
Fail closed if any of these prerequisites cannot be demonstrated. No provider
interaction was performed for this fixture.

Run `python3 -B -m unittest tests.test_github_advisory -v`.

Use `github_current_review_status` at the future trusted adapter boundary, not
the single-record helper. It requires a complete authenticated snapshot of
`GET /repos/{owner}/{repo}/pulls/{pull_number}/reviews` and the assigned reviewer
ID from a trusted assignment record. Follow all pagination; pass no snapshot
on timeout, ambiguous pagination, or failed scope/freshness checks. The mapper
selects the latest submitted review, blocks timestamp ties, and never falls
back to an older approval after changes requested. This conservative policy also
fails closed when an undecidable pending or malformed assigned review appears.
Complete snapshot retrieval is still unimplemented; never pass a subset as a
complete snapshot.
