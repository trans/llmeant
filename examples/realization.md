# Realization: what code must be shown to satisfy

*Worked example, 2026-12-31. A working proposal; see [the design](../DESIGN.md). It builds on [the tic-tac-toe specification](tic-tac-toe.md) and [the user directory](user-directory.md), and numbers its decisions on from theirs.*

A specification runs, but it is not how the program will run in use. The interpreter finds a winner by quantifying over eight sets of positions, and keeps a directory as a set it rebuilds on every change. A realization is the code that does the work: written by a person or an LLM, in a host language, with its own data structures.

This document takes up the question both earlier ones left open: what must a realization be shown to satisfy, and how? It has no `spec` blocks. Its programs are two realizations of the existing specifications, and a command that checks each against its specification:

```sh
python3 -m llment conform examples/tic-tac-toe.md examples/realizations/tic_tac_toe.py
python3 -m llment conform examples/user-directory.md examples/realizations/user_directory.py
```

Each choice is marked **Decision**. All are proposals until agreed.

## Two realizations

[`tic_tac_toe.py`](realizations/tic_tac_toe.py) keeps a game as two nine-bit masks and changes them in place. The eight lines are eight constants. Whose turn it is is not stored at all. The rules of the cell view are an `if` and an `elif`, and the trigger that keeps the score is two lines inside the function that moves.

```python
def move(game, position):
    b = bit(position["row"], position["column"])
    failed = []
    if finished(game):
        failed.append("not_finished")
    if (game.x | game.o) & b:
        failed.append("vacant")
    if failed:
        raise Rejected(*failed)
    if turn(game) == "X":
        game.x |= b
    else:
        game.o |= b
```

[`user_directory.py`](realizations/user_directory.py) keeps the directory in SQLite. That no two users share an identity is the table's primary key, and `register` learns that an identity is taken from the database refusing the row.

Neither file imports the checker or mentions the specification, except in one table at the end:

```python
REALIZES = {
    "Game": Game,
    "Game.initial": Game,
    "Game.winner": winner,
    "tic-tac-toe.move": move,
    ...
}
```

## What must be shown

**Decision 27: a realization is shown to agree with the specification, and the claims come with it.** A transition in this language has one outcome for each input: its changes jointly establish the output, and its legality conditions name every reason for rejection. So the specification is a complete account of what the code must do, and the obligation is agreement: on every input the specification covers, the realization does what the specification does.

Nothing about claims is asked of a realization. `fills_one`, `others_untouched` and `always_valid` were proved of the specification. Each is a statement about inputs, outcomes and outputs, and a realization that agrees on those cannot make one false. That is what the proofs are for: they are done once, on the short text that people read, and every realization inherits them.

**Decision 28: a representation means what its `abstract` says.** A data concept may be bound to a representation: any host type, with two functions.

| Function | What it does |
| --- | --- |
| `abstract(representation)` | Says which value of the specification this stands for. It is the whole meaning of the representation. |
| `represent(value)` | Makes a representation of a value, so that the checker can put the realization in any state. |

The one obligation is that `abstract` undoes `represent`. Everything else is free: mutation, sharing, layout, a database. A concept with no representation crosses the boundary as plain data: a symbol is a string, `Nil` is `None`, a record is a dict, a grid is a dict by position, a directory is a list.

**Decision 29: agreement is these things.** For a transition, on each input:

| Agreement | What the realization must do |
| --- | --- |
| accepts and rejects as specified | Accept exactly when the specification does. When it rejects, name the same conditions, all of them (Decision 6). |
| outputs are those specified | What it returns, or the input it changed in place, stands for the specified output. |
| leaves the rest as it was | After a rejection every input stands for the value it did before. After an acceptance, so does every input that is not an output. |
| reports the observations specified | It reports exactly the observations the outcome carries (Decision 26). |

The realization of a sequence must also name the step at which it stopped and leave the state the earlier steps made. The realization of a view must return what the rules establish. A named value or a derived fact may be bound too, and must then be the value or the fact specified: `Game.winner` is, so a caller can ask who won without abstracting the game.

"Leaves the rest as it was" is a statement that the specification never makes, because its values cannot be changed. It becomes an obligation only when a representation can be.

**Decision 30: a realization answers only for what the specification covers.** That is inputs that are valid and meet `requires`. Outside them nothing is specified and nothing is checked.

This is what lets the game's realization drop the turn. Among valid games `turn_matches_counts` holds, so the marks decide whose turn it is and storing it would be redundant. The representation cannot hold an invalid game at all, and need not. A validity requirement is therefore something a realization may lean on, and weakening one in a specification can break realizations that agreed with it before.

**Decision 31: the binding belongs to the realization.** The specification does not say that it is realized, by what, or in which language. `REALIZES` maps names of the specification to pieces of code, and the checker reports any behaviour left out as `not realized`. A specification can have several realizations, or a partial one.

`python3 -m llment contract FILE` prints what a realizer is handed: the plain form of every type, and for each behaviour its inputs, outcomes, reasons for rejection and reports.

```text
load_user(directory, who)
  given     directory: UserDirectory, valid
            who: User.identity
  accepted  user: User, returned
  rejected  by raising something whose .failed is a list, naming every one that fails of known
            and then nothing is changed
  reports   unusually_high_age of user, by calling report("unusually_high_age") where it applies and holds
```

## How it is shown

**Decision 32: the evidence keeps its words.** The checker runs the specification and the realization on the same inputs and compares. The verdict says how far that went, as it does for claims:

- **`proved`**, where every valid input can be listed and was tried.
- **`checked`**, where the inputs have no bound and a number of generated ones were tried. This is evidence, and the word says so.

A system is checked a second way. Starting from the realization's own initial state, the checker takes the realization's own steps and compares each with the specification's. No state on such a walk was put there by `represent`.

For the game, everything about `Game` is proved:

```text
Game
  proved     agreement  abstract undoes represent                        5,478 cases
  proved     agreement  initial is the value specified                        1 case
  proved     agreement  winner is the fact specified                    10,956 cases
  proved     agreement  finished is the fact specified                   5,478 cases
  proved     agreement  winning is the fact specified                   49,302 cases

tic-tac-toe.move
  proved     agreement  accepts and rejects as specified                49,302 cases
      16,167 accepted, 33,135 rejected in 3 ways
  proved     agreement  outputs are those specified                     16,167 cases
  proved     agreement  leaves the rest as it was                       33,135 cases
  checked    example    opening                                               1 case
  ...

tic-tac-toe
  proved     agreement  every reachable state is reached as specified    5,478 cases
      5,478 states and 49,302 steps from them, each state reached by the realization's own steps

tic-tac-toe.cell_view
  proved     agreement  establishes what the rules establish            98,604 cases
```

`Match` has an unbounded score and `play` an unbounded list, so those are checked on 2,000 generated cases each. The whole run reports `11 proved, 21 checked`.

The user directory has no bound anywhere. Its realization is checked, not proved:

```text
UserDirectory.set_age
  checked    agreement  accepts and rejects as specified                 2,000 cases
      1,012 accepted, 988 rejected in 3 ways
  checked    agreement  outputs are those specified                      1,012 cases
  checked    agreement  leaves the rest as it was                          988 cases

load_user
  checked    agreement  accepts and rejects as specified                 2,000 cases
      1,094 accepted, 906 rejected in 1 way
  checked    agreement  outputs are those specified                      1,094 cases
  checked    agreement  leaves the rest as it was                        2,000 cases
  checked    agreement  reports the observations specified               1,094 cases

user-directory
  checked    agreement  walks from the initial state stay in step        2,000 cases
      50 walks of 40 steps, 922 of them accepted
```

The line under each first agreement says how the cases fell, so a reader can see that rejections were exercised and in how many ways. Generated numbers are the ones the specification writes and their neighbours (119, 120, 121, 149, 150, 151), since that is where its conditions change. A generated identity is often one already in the directory, so that lookups find someone about half the time. `--cases N` and `--seed N` change the number and the draw.

### What it caught

The SQLite realization as first written failed:

```text
UserDirectory.register
  failed     agreement  leaves the rest as it was
      directory is changed by a rejection when
        directory:
          (globex, 7, Nil)
        user: (globex, 7, Nil)
      specified
        directory:
          (globex, 7, Nil)
      realized
        directory:
          (empty)
```

`represent` inserted its rows without committing them. A rejected `register` rolled its transaction back, and the uncommitted rows went with it. No claim in the specification is about this: it is a fact about the representation, and "leaves the rest as it was" is the agreement that covers it. The walk from the initial state did not catch it, because every step the realization itself takes commits. The two ways of reaching a state find different faults.

The tests break each realization in one place and check that it is refused: a wrong line constant, a rejection that names only its first reason, a mark placed before a rejection, a forgotten trigger, a view that ignores a rule, a missing report, a report where the condition does not apply, `None` returned in place of a rejection, an implausible age committed, and a load that deletes what it loaded.

### In use

Where agreement was only checked, a call that disagrees can still be caught when it happens. `Realization.guard(name)` wraps the realization of a transition: it abstracts the inputs, runs the specification beside the realization, and raises if they differ. It costs an `abstract` before and after each call.

A guard also marks the boundary of Decision 30. Given a directory holding a user aged 400, which no transition could have produced, it says that the specification does not cover the call. That is the "invalid data that already exists" of the design, detected. What should then be done about it is still open.

## What is trusted, and what is open

A verdict of `proved` here rests on more than one in the specification does:

- **The interpreter is the oracle.** Agreement is with what the interpreter computes, so its code is trusted as before.
- **`abstract` shows everything that matters.** A realization whose behaviour depended on something `abstract` does not show (a stale cache, a counter) could agree on every listed value and still differ in use. The walk from the initial state reduces this without removing it.
- **The realization is deterministic.** It is run once on each input.
- **Only what crosses the boundary is seen.** Time, memory, other effects and concurrent callers are outside the specification and outside the check.

Open:

- **Proof where inputs have no bound.** Agreement over every directory needs the realization's code to be read by something that can reason about it, as the solver reads the specification. That means a realization in a language with a stated meaning, or a verifier for the host. Nothing here attempts it. Until then, unbounded agreement is `checked`.
- **How good generated cases are.** The checker shows how they fell but does not measure what they missed. Asking the solver for an input in each region the specification distinguishes would be stronger.
- **Rejections must match exactly.** A realization that stops at the first failed condition is refused. Decision 6 could be loosened for realizations, to naming at least one.
- **Representation commitments.** The design allows a specification to require a representation, as `Vec` does. Nothing here lets it.
- **Observations are reported through one callback.** Where a report goes, and whether it may be repeated, is the open question of Decision 26 again.
- **A host other than Python.** The binding and the plain form of values are Python's. A Rust realization needs the same boundary as a process or a foreign interface.
- **Nested representations.** A representation is used only for whole inputs and outputs. `Match` holds a `Game` and represents it as it likes.
