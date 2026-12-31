# Where things stand

*Updated 2026-12-31*

## What the project is

A runnable specification language that is very easy for an LLM, and perhaps
a person, to read and understand. Provability is the key goal (the user,
2026-12-19). The specification is the primary program; code is derived from
it. `DESIGN.md` is the user's design and `DESIGN-JOURNAL.md` the dated
record of what was agreed, proposed and left open.

## State

`main` is at `1ded7b6`, clean, and pushed to `origin`, the public GitHub
repository `trans/llmeant` (2026-12-31). The repository is named `llmeant`
while the directory, package and handle are `llment`: the user has not
settled on a final name. The order of work the user accepted on 2026-12-20
is **finished**:

1. Make the specification run: `llment/`, an interpreter and checker (`63ca346`).
2. Proof beyond enumeration: a second engine over Z3, and induction (`c9bb689`).
3. A second domain: `examples/user-directory.md` (`c9bb689`).
4. Realization: `llment/realize.py`, two realizations in
   `examples/realizations/`, `examples/realization.md` (`1ded7b6`).

Results at that commit: tic-tac-toe 28 proved, 11 checked; user directory
35 proved, 10 checked; the game's realization 11 proved, 21 checked; the
SQLite one 1 proved, 25 checked; 69 tests pass.

## Open: the decisions are unreviewed

The three documents in `examples/` number **32 decisions**. The user has
never commented on any of them individually, so **all are proposals**, and
later ones build on earlier ones. The natural next step is the user's
review, reading tic-tac-toe, then the user directory, then realization.
Do not write of any decision as agreed until the user says so.

Nothing else was requested. Each document ends with its own list of what is
open; the journal's entries repeat the main ones.

## What the user has decided

- The order of work above (2026-12-20).
- The host language is Python for now. The user expects to move to Rust
  later and may eventually use March, their own language, which is not far
  enough along yet (2026-12-20).

## How to run it

The solver parts need Z3. Use a virtual environment with `z3-solver`
installed (`.venv/`, ignored by git; made with `uv` on Python 3.11):

    .venv/bin/python -m unittest discover tests        # about 2.5 minutes
    .venv/bin/python -m llment check examples/tic-tac-toe.md [--solver]
    .venv/bin/python -m llment check examples/user-directory.md
    .venv/bin/python -m llment conform examples/tic-tac-toe.md examples/realizations/tic_tac_toe.py
    .venv/bin/python -m llment contract examples/user-directory.md

Without Z3 everything still runs; what needs the solver is reported
`unresolved`. The realization checks do not need it.

## How the work has been done

- The documents in `examples/` are literate programs: only their `spec`
  blocks are read. Output quoted in a document is real output, so re-run
  and update it when behaviour changes.
- `DESIGN.md` is the user's and has not been edited. The journal is only
  appended to, one dated entry per step, keeping agreed direction, working
  proposals and open questions apart.
- Commit only when the user asks. Each time so far: a new branch, one
  commit, then a fast-forward merge into `main` and the branch deleted,
  each step on the user's say.
- Tests that break a specification or a realization in one place, and
  check that it is refused with an apt message, have been worth their cost:
  they found real gaps each time.

## Lessons

- A check that only ever sees accepted cases proves little. The generated
  cases for realizations are biased so that rejections and lookups that hit
  are common, and the output says how the cases fell.
- Reaching a state two ways finds different faults: the SQLite realization's
  uncommitted insert showed only when a state was set by `represent`, never
  on a walk by the realization's own steps.
- A true claim that no single transition preserves fails induction with a
  valid but unreachable state. The remedy has been a stronger `valid`.
