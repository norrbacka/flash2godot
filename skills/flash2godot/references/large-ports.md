# Large ports: one port over many AI sessions

For a port too large for one session of any coding agent. Each session starts empty and knows only
the files: commit everything a successor needs. What counts as proof: `compare-with-original.md`.

**Contents:** 1 Shared files · 2 The spec · 3 Slices along the player's route · 4 Handover note ·
5 Claim line a grep can check · 6 Verifier on a frozen copy · 7 Session died · 8 Verifier found something

## 1. Shared files

| File | Holds | Written by |
|---|---|---|
| `docs/SPEC.md` | facts about the original, each with a citation | spec session; later dated corrections |
| `docs/DECISIONS.md` | your scope and policy decisions, verbatim, dated, append-only | you |
| `docs/row-status.csv` | one line per spec row: owning slice, status in the port | each slice |
| `docs/PORT-REPORT.md` | claim lines on top, build and test commands, open items | each slice |
| `docs/VERIFY.md` | line 1: the verdict, or `INVALIDATED` after a fix | verdict: a verifier only |
| `docs/progress/<ID>.md` | the handover note of session `<ID>` | that session |

## 2. The spec: the original's behaviour, cited

- Write it from the original only (decompiled code, tag data, media, measured runs), never from
  memory, screenshots or another port. Record an absent mechanic as `N/A` with its evidence.
- Give every rule, state, screen, sound route, save field and asset a stable ID with a prefix
  (`RU-` rule, `N-` literal, `FL-` state, `UI-`, `AU-`, `SV-`, `AS-`, `ME-` measurement). Never
  renumber or reuse an ID: slices, tests and verifiers all key on it.
- Cite what defines each row: a rule by `Class.method:line` in the frozen decompile, with its guard
  and callers; authored media or geometry by input file hash plus tag, character, frame and field; a
  measured behaviour by its `ME-` row and the retained result file.
- Keep each numeric literal in its own `N-` row that the rule using it names: a matching number says
  nothing about the guard, unit or caller around it. Anything only a run of the original can settle
  is a numbered `ME-` item, and it is not "matching" until measured.

```markdown
| RU-014 | Counts down only in PLAYING; ROUND_END once at <= 0 | `RoundTimer.update:88`, `:95` | N-0412, FL-07 |
```

- Check the spec by re-deriving it, not by reading it: a second fresh session builds its own census
  of classes, event sites and initializers from the decompile before it opens the spec, compares,
  and writes its result at the top of `docs/SPEC-VERIFY.md`: verified, or the list of blockers. Port only once it is verified or every blocker has a recorded resolution.
- Never edit the spec to match the port. A session that finds it wrong or silent rereads the source
  and adds a dated note: `<!-- port-fix 2026-01-20 S03: RoundState.pause:63 ignores pause in a fade -->`.

## 3. Slices along the player's route

- Slice 1 is the smallest complete core loop of the original, with its real assets, sound and save,
  played by real input in the Web and the native export. A headless simulation does not count.
- Cut the rest in the order a player meets it (boot, title, first level, later levels, ending); each
  slice carries the menus, pauses, failures and restarts reachable from its part of the route.
- Give each spec row one owning slice; scope each session by row IDs (`Scope: FL-07..FL-09, RU-014,
  UI-22. Nothing else changes.`). One slice per session: the first large session tends to stop early.
- Row statuses: `open`; `implemented` (a test fails when the behaviour is removed); `platform-adapted`
  (with its decision ID); `source-only` (read, never counted as tested); `unused` (unreachable from
  every entry, with `web` and `native` reachability in their own columns). The closing slice claims
  `CANDIDATE-<ID>: READY` only when no row is `open`.

## 4. Handover note and resume clause

The session creates `docs/progress/<ID>.md` first and appends an entry after every finished unit,
committed with the work; it stops only when every row in scope has a status or a named blocker. At
the end it rewrites the top of `PORT-REPORT.md` for a reader who never saw the session: claim lines,
status per spec section, open items, the exact next commands.

```markdown
## 2026-01-14T09:30Z unit 3 done: FL-07, RU-014, UI-22
- Evidence: evidence/S03/unit-3/ (route log, screenshots); `bash tools/test.sh` passes
- Next: unit 4 (AU-05, AU-06); first command `bash tools/test.sh audio`
- Open: spec silent on pause during a fade; added as Q-09 in SPEC.md
```

Every prompt also says what to do on resume: read the progress note from its last entry, rerun its
cheap checks, skip finished units, redo only work whose files were in scratch, and keep going after
writing a checkpoint.

## 5. Claim line a grep can check

Put the current claims at the top of the report, one exact line each, carrying the slice or session
ID so an older line never satisfies a newer check. Read the claim in the file, never the exit code or
the final message (a session exits 0 after a refusal or a stall). Match the whole line:

```sh
grep -qx 'SLICE-S03: CLOSED' docs/PORT-REPORT.md || { echo "S03 not closed"; exit 1; }
# SRC, WEB, NAT: sha256 of the source tree, Web build and native build, computed now, not copied
want="VERDICT-V3: COMPLETE source=$SRC web=$WEB native=$NAT"
[ "$(sed -n 1p docs/VERIFY.md)" = "STATUS: COMPLETE" ] && [ "$(sed -n 2p docs/VERIFY.md)" = "$want" ] ||
  { echo "not verified for these bytes"; exit 1; }
```

- Looser checks pass on failures: `^#` on any report with a heading, `milestone` on
  `Milestone: below the first loop`, `^SLICE-S03: DONE` on `SLICE-S03: DONE-WITH-OPEN-ROWS`.
- Name the honest alternative in the prompt (`SLICE-S03: OPEN` plus the unmet criteria); never pass
  `PARTIAL`. Run the check before launch: if it already passes, a stale claim is in the file. Keep one
  current line per key; rename a superseded one with its ID (`STATUS-V2: INCOMPLETE`).

## 6. Independent verifier on a frozen copy

- Launch it only after `CANDIDATE-<ID>: READY`, as a fresh session that did not write the code and
  never sees the engineers' conversations (the same model is fine). Freeze every input while nothing
  writes to the tree, keep the originals read-only, and have findings written to a persistent folder.

```bash
set -euo pipefail
COPY=$(mktemp -d "${TMPDIR:-/tmp}/verify-V3.XXXXXX")   # fresh; never merge into an old copy
for input in project tools docs; do cp -aL "$input" "$COPY/$input"; done   # -L: copy link targets
[ -z "$(find "$COPY" -type l)" ] || { echo "symlinks left in the copy"; exit 1; }
(cd "$COPY" && find . -type f -print0 | sort -z | xargs -0 -r sha256sum) > "$COPY.SHA256SUMS"
git rev-parse HEAD > "$COPY.head"
git status --porcelain=v1 --untracked-files=all -- project tools docs > "$COPY.status"
```

- It runs the full build and tests first as discovery, not acceptance; spends a fifth to a third of
  its effort source-outward (each source unit compared statement by statement with the port, the
  original running where reading cannot settle it; every unit marked compared, skimmed or not
  reached); draws its own seeded sample with its own script; fixes small and medium defects, each
  with a test that fails before the fix.
- A finding gives a class (PORT-DEFECT, ORIGINAL-BUG, TEST-GAP, SPEC-ERROR), the source line, the
  port line and a reproduction. Extra read-only reviewers, one area each on their own frozen copies,
  use the same format; start each new area from the last one's "not reached".
- Only the verifier writes the verdict: line 1 `STATUS: COMPLETE` or `STATUS: INCOMPLETE`, line 2
  `VERDICT-V3: <same word> source=<sha256> web=<sha256> native=<sha256>`, line 3 the settings modes
  and limits covered. COMPLETE means "nothing we know of" for those bytes; any change retires it.

## 7. Session died or stopped early

- Read the tail of its output log first. A model-service error, a context or output-token limit or a
  killed process means "continue", not "debug the game"; its scratch is gone. Retry only such
  interrupted work: an incomplete verdict, a spec with blockers or an open slice with a named blocker is a result.
- A run that ended in minutes with no file changed is a refusal or a failed start: state the facts it
  lacked (permission, scope) and relaunch once; if it repeats, stop and settle them yourself.
- Launch a short continuation at once with the cut-off session's ID, role, files and claim lines; a
  continued verification still needs a session that did not write the code.

```markdown
# S03 continued (attempt 2) after <cause quoted from the log tail>
Role, scope, exit criteria and claim lines are those of S03 (its prompt is attached for reference).
Done, with evidence: <units, row IDs, paths>. Not started: <units>. Interrupted: <unit> at <step>;
re-run it from its start, never resume a long proof half-way. No new exploration: read only
docs/progress/S03.md (last entry first) and <named files>, and keep appending to it.
```

## 8. The verifier found something

- A fix session's first edit retires the verdict: line 1 of `docs/VERIFY.md` becomes
  `STATUS: INVALIDATED by F4; awaiting verification V4`, the old line renamed `STATUS-V3: ...`.
- Judge each finding against the source first; reviewers can be wrong. A SPEC-ERROR gets a dated
  spec correction; an ORIGINAL-BUG waits for your decision (keep it or fix it as a deviation).
- Repair the class, not the instance: sweep the port for the same pattern, and add per finding a
  test that fails with the fix reverted. After two case-by-case repairs of one mechanism, model the
  source mechanism once and test the whole case matrix. Then verify again on a new frozen copy.
