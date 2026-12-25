# Local advisory dashboard

Run `python3 scripts/vince.py dashboard --workspace /path/to/workspace --port 8765` and open the printed address. `--port 0` selects an available port; `--open` opts into opening a browser. The command runs in the foreground until Ctrl+C. Select a workspace explicitly; it reads only `.vince/tasks/active/*/verification-ledger.md` beneath that workspace. Missing ledgers result in an empty view. No command in a ledger is executed.

The interface intentionally returns anonymous task labels, restricted criterion identifiers and statuses, a gap count, an exact 40-character revision when explicitly recorded, and a recorded PASS/FAIL when present. It withholds task names, requirements, commands, notes and paths. Timestamps are currently unavailable. A recorded verdict is a ledger claim: it does not establish that the verdict applies to the recorded revision, nor that an independent reviewer verified it. Resumability describes the existing resume projection, not readiness to merge. Task labels can change as records change.

The server binds IPv4 loopback only, serves no external assets, rejects unexpected Host headers, and does not accept a workspace path over HTTP. It is intended for a trusted local machine, not a multi-user security boundary. Stop the process when the preview is no longer needed.
