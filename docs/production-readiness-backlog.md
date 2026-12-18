# Vince Gate production-readiness backlog

Dec 18, 2026, Africa/Douala. Local backlog only; V1–V4 are planning IDs, not
GitHub issues. Checkpoint 18:00 WAT; sprint closeout 19:00 WAT. Durations below
are estimates measured from dependency clearance, not promises to ship today.

## Baseline and reuse

- Preserve the local portable status projection at `733b914`, advisory check at
  `4f347ec`, and three-process synthetic smoke at `4cb5729`. The 89-test suite
  passed at `4f347ec`. The smoke accepted the exact candidate and rejected its
  descendant, missing review, self-review and unauthenticated reviewer.
- Reuse `scripts/resume.py --json` for status only, `scripts/advisory_evidence.py`
  for the advisory identity/candidate check, and the existing
  `templates/codex-reviewer-agent.toml` for a fresh Codex review context.
  Keep the opt-in legacy Stop hook and ordinary reviewer flow unchanged.
- Harness installation, separate processes, and two named roles do not prove
  independent authenticated actors. The live GitHub issue inventory could not
  be checked from Karnagev; reconcile remote duplicates read-only before filing.

## V1 · Freeze the portable evidence contract

**Owner:** Vince Gate implementer. **Verifier:** independent maintainer.
**Dependencies:** baseline above. **Deadline:** fixture and card ready for Dec 18
18:00 checkpoint; schema validation and compatibility pass within the next one
working day. **Estimate:** 4–6 hours.

- Specify a versioned review envelope for repository, base and head, policy
  digest, tier and required check outcomes, artifact digests, reviewer/run ID
  and verdict. Keep trusted actor/candidate context out of the untrusted
  envelope. Exclude credentials, machine paths and free-form ledger text.
- **Acceptance:** canonically encode the same fixture twice and compare SHA-256;
  record exact source SHA, command output and retained fixtures covering valid,
  missing field, wrong repo/head, wrong policy, unsupported version, tampered
  digest, and self-review. Preserve the existing suite and smoke results.
- **Stop:** reject unknown schemas and unverifiable checks; do not rewrite
  legacy ledgers or wire merge enforcement.
- **Started:** the version-labelled replay fixture below is local and
  synthetic. It pins the real Git commits and expected negative outcomes;
  it is not yet a production evidence-envelope schema.

## V2 · Map one trusted provider

**Owner:** provider integration engineer. **Verifier:** security reviewer.
**Dependencies:** V1 frozen. **Deadline:** two working days after V1 acceptance.
**Estimate:** 6–10 hours, excluding live-pilot approval.

- First candidate: GitHub-hosted advisory workflow, with Codex CLI as one
  supported reviewer harness. Let the trusted orchestrator resolve immutable
  repository ID and exact PR head, bind implementer and reviewer canonical
  provider actor IDs to separately authorized runs, and verify the reviewer
  artifact digest and run identity from authenticated provider metadata.
  Workflow definition/policy must come from a trusted baseline, not PR content.
  A fresh Codex subagent by itself authenticates neither actor nor artifact.
- **Acceptance:** mapping table identifies source and trust level per field;
  mock shows successful translation and blocks spoofed actor, same actor,
  untrusted fork-supplied context, unverifiable run and changed candidate. Keep
  payload fixtures and exact build/test output. Genuine live pilot prerequisite:
  owner-approved disposable repo, two independently authorized principals plus
  trusted workflow/artifact access. Do not collect credentials for this sprint.
- **Stop:** no provider writes, merge checks, or successful attestation claims
  without this approved setup. Record unavailable authority as blocked.

## V3 · Run and rehearse an advisory pilot

**Owner:** pilot operator. **Verifier:** separate reviewer not implementing the
candidate. **Dependencies:** V2 plus genuine live-pilot approval.
**Deadline:** two working days after pilot access is ready. **Estimate:** 1–2 days.

- Exercise handoff across fresh contexts using an immutable candidate and a
  retained manifest; repeat after worker/session loss. Test stale SHA and
  policy, artifact tamper, self-review, missing reviewer, timeout and retry.
- **Acceptance:** retained redacted run IDs and SHA-256 manifest; exact repo,
  candidate and policy identities; independently traceable actor and reviewer
  provenance; one accepted same-candidate review, all invalid cases blocked,
  and deterministic resume. Runbook sets an initial 30-minute timeout,
  advisory-only status, 14-day redacted retention pending owner review, and
  named operator for failed runs and artifact deletion.
- **Stop:** no genuine identity provenance means the run is a fixture, not
  live proof. Abort and investigate stale/self/tampered evidence accepted
  or a timeout incorrectly reported as PASS.

## V4 · Stage rollout, then consider enforcement

**Owner:** repository owner/release engineer. **Verifier:** independent security
reviewer. **Dependencies:** V3 genuinely passed and owner explicitly approves
each promotion. **Deadline:** first review after five working days in advisory
mode, not before. **Estimate:** half-day setup plus observation window.

- Pilot one opt-in repository in advisory mode, collect false-pass/false-block,
  timeout and bypass counts; rehearse disable/rollback and document any human
  waiver. Protect the trusted workflow and release configuration.
- **Acceptance:** zero false passes in the pilot; investigated false blocks;
  recorded kill-switch and rollback test; exact-candidate rules recheck after
  HEAD changes; owner-approved policy and required human approval before a
  required status check. No enforcement in this sprint.
- **Stop:** revert to advisory on false PASS, unverifiable actor or artifact,
  missing trusted workflow, broken CI, or inability to roll back without
  weakening existing controls.

## Replay V1’s preparation fixture

From this checkout, run:

```sh
python3 -B tests/smoke_advisory_handoff.py 4f347ec1bc75bccb251605a55c6965ad8b4f7746 4cb572981c756caa6e5a7aec5cb221367208de4a
```

Compare the output against
[`tests/fixtures/advisory-handoff/v1.json`](../tests/fixtures/advisory-handoff/v1.json).
No provider access, install, push, release or branch-protection change is needed.

### V1 local format prototype (#10)

`scripts/evidence_envelope.py` now freezes the local version-one core:
exact repo/base/candidate/policy, required check outcomes and independently
verified artifact digests. Output bytes are deterministically encoded.
`tests/test_evidence_envelope.py` covers ordering and the negative contract.
Actor, run, tier and verdict remain in the separate advisory/provider review
boundary (#11); a caller must bind that trusted review and the verified artifact
bytes to the same candidate. Hash equality alone is not provenance. The
prototype is not integrated in the legacy ledger or any host approval flow.
