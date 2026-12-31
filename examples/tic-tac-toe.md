# Tic-tac-toe: a complete specification

*Worked example, 2026-12-28. The notation is a working proposal; see [the design](../DESIGN.md).*

This document is a program. The blocks marked `spec` are read by the interpreter, which runs the examples and settles the claims:

```sh
python3 -m llment check examples/tic-tac-toe.md
```

The game itself is settled by trying every case and needs only Python. The unbounded parts need the Z3 solver (`pip install z3-solver`); without it they are reported `unresolved`.

The aim is a specification that runs and whose properties can be proved. Three rules serve that:

- **Every statement has a role.** A definition, a requirement, a change, a rule, a claim and an example each impose a different obligation. The section a line sits under gives it its role.
- **Every result carries its evidence.** `proved` means it holds in every case, and says how that is known: by enumeration, by solver or by induction. `checked` means it held in the case an example gives. `unresolved` means it could not be settled. `failed` comes with a case in which it does not hold.
- **Expressions are total and decidable.** Quantifiers range only over declared finite domains. An expression evaluated outside its domain is a failure, never a silent true or false. (The second document, [the user directory](user-directory.md), goes past finite domains and leaves those quantifiers to the solver.)

Each choice the example forced is marked **Decision**. All are proposals until agreed.

## Marks and the board

```spec
concept Mark
  one of: X, O

  derived:
    other:
      X: O
      O: X

concept Board.Position
  fields:
    row: 1..3
    column: 1..3

concept Board
  is: Grid
    positions: Board.Position
    holds: Mark or Nil

  constants:
    lines:
      - for r in 1..3: those p in Board.Position: p.row = r
      - for c in 1..3: those p in Board.Position: p.column = c
      - those p in Board.Position: p.row = p.column
      - those p in Board.Position: p.row + p.column = 4
```

A board is one of 3⁹ = 19,683 values. `Board.lines` is a set of eight lines, each defined by what it contains.

`other` is a table of cases. The interpreter must find a case for every `Mark`; that is its first obligation.

**Decision 1: `Nil` is a value of the cell type.** A cell holds `Mark or Nil`, so `board.<p> = Nil` is an ordinary comparison. That is different from a condition being inapplicable: `game.board.<position>.other` has no value where the cell is `Nil`, and a claim that uses it there fails as not applicable. [The user directory](user-directory.md) takes applicability further, in Decisions 19 to 21.

**Decision 2: types are sets of values, and a fact applies wherever its concept's values do.** `X` is a symbol, `Mark` is the set of two symbols, `Mark or Nil` is a union. `m.other` is found because every value `m` can take is a `Mark`.

## The game

```spec
concept Game
  fields:
    board: Board
    turn: Mark

  values:
    initial:
      board:
        . . .
        . . .
        . . .
      turn: X

  derived:
    marks.<m: Mark>: count p in Board.Position: board.<p> = m
    placed: marks.<X> + marks.<O>
    winner.<m: Mark>: some line in Board.lines: every p in line: board.<p> = m
    won: winner.<X> or winner.<O>
    full: no p in Board.Position: board.<p> = Nil
    drawn: full and not won
    finished: won or full
    winning.<p: Board.Position>: board.<p> ≠ Nil and
      some line in Board.lines: p in line and
        every q in line: board.<q> = board.<p>

  valid:
    balanced: marks.<X> - marks.<O> in 0..1
    turn_matches_counts: turn = X iff marks.<X> = marks.<O>
    winner_moved_last: every m in Mark: winner.<m> implies turn = m.other

  claims:
    one_winner: valid implies not (winner.<X> and winner.<O>)
```

The winner is not stored. It is a relationship that holds of the board, so it cannot fall out of step with it.

**Decision 3: derived facts are indexed with the same `.<…>` spelling as stored locations.** `game.winner.<X>` reads like `game.board.<position>`. A reader does not need to know which facts are stored.

**Decision 4: a type and its validity requirement are separate.** `Game` as a type has 39,366 values. `Game.valid` names the 5,478 that are meaningful. Keeping them apart makes proof local: show the initial state valid and show that one move preserves validity, and every sequence of moves is covered.

**Decision 5: a claim in a concept holds of every value of it.** `one_winner` is settled over all 39,366 games. It was first written as a fourth validity requirement; checking showed the other three imply it.

## A move

```spec
concept tic-tac-toe.move
  inputs:
    game: Game
    position: Board.Position

  legal:
    not_finished: not game.finished
    vacant: game.board.<position> = Nil

  changes:
    game.board.<position>: game.turn
    game.turn: game.turn.other

  outputs:
    game: Game

  claims:
    places: accepted implies output.game.board.<position> = game.turn
    frame: accepted implies every p in Board.Position: p = position or output.game.board.<p> = game.board.<p>
    fills_one: accepted implies output.game.placed = game.placed + 1

  examples:
    opening:
      given:
        game: Game.initial
        position: (2, 2)
      accepted:
        game:
          board:
            . . .
            . X .
            . . .
          turn: O

    winning_move:
      given:
        game:
          board:
            X X .
            . O .
            . . O
          turn: X
        position: (1, 3)
      accepted:
        game:
          board:
            X X X
            . O .
            . . O
          turn: O
      holds:
        - output.game.winner.<X>
        - output.game.finished
        - not output.game.drawn

    occupied:
      given:
        game: winning_move.given.game
        position: (2, 2)
      rejected: vacant

    after_the_end:
      given:
        game: winning_move.output.game
        position: (3, 1)
      rejected: not_finished

    after_the_end_occupied:
      given:
        game: winning_move.output.game
        position: (1, 1)
      rejected: not_finished, vacant
```

Changes read the input state, jointly establish the output state, and preserve everything else.

**Decision 6: a transition has two outcomes.** It is `accepted` with its output, or `rejected` with the name of every legality condition that failed, leaving the state untouched. The conditions are unordered, so all failures are reported.

**Decision 7: two changes may not write the same location.** This is an obligation on every transition, settled without being asked for. A change to a whole and a change to one of its parts count as the same location.

**Decision 8: a transition must preserve validity.** Given valid inputs, an accepted output must be valid. This too is automatic: it is a proof obligation on the transition, and nothing checks it at run time.

**Decision 9: a claim on a transition holds for every input, and says which outcome it is about.** `output` exists only when the move is accepted. A claim that mentions `output.game` without `accepted implies` fails as not applicable in the first rejected case.

`frame` states the "preserves everything else" convention as a property, and it is settled over every `Game`, valid or not. The turn passes to O after the winning move, as the design chose; `winner_moved_last` depends on that.

## The game as a system

```spec
concept tic-tac-toe
  initial: Game.initial
  transitions: tic-tac-toe.move

  claims:
    initial_valid: Game.initial.valid
    valid_is_reachable: every g in Game: g.valid iff g in reachable
    progress: every g in Game: (some p in Board.Position: tic-tac-toe.move(g, p).accepted) iff not g.finished
    earliest_end: every g in reachable: g.finished implies g.placed >= 5
```

**Decision 10: a system names an initial state and its transitions.** That gives `reachable` a meaning: the states that accepted transitions can produce from the initial one.

`valid_is_reachable` says the three validity requirements are exact. They admit no state that play cannot produce and exclude none that it can. Of those 5,478 states, 958 are finished: X has won 626, O has won 316, and 16 are drawn.

No play exceeds nine moves. That follows from `fills_one`: each accepted move fills one of nine positions.

## A play

```spec
concept tic-tac-toe.play
  inputs:
    game: Game
    positions: List of Board.Position

  sequence:
    for position in positions:
      game: tic-tac-toe.move(game, position)

  outputs:
    game: Game

  examples:
    drawn_game:
      given:
        game: Game.initial
        positions: [(2, 2), (1, 1), (1, 3), (3, 1), (2, 1), (2, 3), (1, 2), (3, 2), (3, 3)]
      accepted:
        game:
          board:
            O X X
            X X O
            O O X
          turn: O
      holds:
        - output.game.drawn

    stops_at_rejection:
      given:
        game: Game.initial
        positions: [(2, 2), (1, 1), (2, 2), (3, 3)]
      rejected: vacant
      at: 3
      state:
        game:
          board:
            O . .
            . X .
            . . .
          turn: X
```

**Decision 11: sequencing is its own interface.** Under `sequence`, each step reads the previous step's output. Under `changes`, every expression reads the input. A sequence stops at its first rejection and reports the step, the reasons and the state reached before it.

A `List` has no bound, so the cases of `play` cannot be enumerated. That it preserves `Game.valid` is proved by induction instead; see Decision 18.

## How a cell looks

Presentation is contextual. Rules written separately each say what holds under some circumstance, and together they establish the view.

```spec
concept Settings
  fields:
    high_contrast: Bool

concept tic-tac-toe.cell_view
  inputs:
    game: Game
    position: Board.Position
    settings: Settings

  requires:
    valid_game: game.valid

  establishes:
    glyph: Mark or one of blank
    color: one of ink, accent, faint
    weight: one of regular, bold

  rules:
    blank:
      when: game.board.<position> = Nil
      glyph: blank

    mark:
      when: game.board.<position> ≠ Nil
      glyph: game.board.<position>

    plain:
      color: ink
      weight: regular

    winning:
      priority: 10
      when: game.winning.<position>
      color: accent
      weight: bold

    high_contrast:
      priority: 20
      when: settings.high_contrast
      color: ink

  examples:
    winning_cell_high_contrast:
      given:
        game: tic-tac-toe.move.examples.winning_move.output.game
        position: (1, 1)
        settings:
          high_contrast: true
      establishes:
        glyph: X
        color: ink
        weight: bold
```

These are views in HYMNAL's sense: they hold while their conditions hold. Reset the board and `winning` stops applying; there is nothing to undo.

**Decision 12: `requires` states what a concept assumes of its inputs.** The view is specified for valid games only, and its obligations range over the 98,604 circumstances that meet that: every valid game, position and setting.

**Decision 13: rules and changes resolve the same way.** Both are conditional contributions to destinations. For each destination, in each circumstance:

- Contributions to different destinations combine.
- Among contributions to the same destination, the highest priority prevails. A rule with no `priority` has priority 0.
- Contributions at the same priority must never apply together, or must agree. Otherwise the specification is refused, with a circumstance in which they compete. This holds even where a higher priority overrides both, so that removing a rule cannot expose a conflict.
- Every destination must receive a value of its type.

Priority is therefore per destination. `high_contrast` overrides the colour that `winning` gives and leaves its weight alone. Decision 7 is the case in which no priorities are given. `blank` and `mark` share a priority and a destination, and never apply together.

## A rule added elsewhere

```spec
within tic-tac-toe.cell_view
  rules:
    open_cell:
      priority: 10
      when: not game.finished and game.board.<position> = Nil
      color: faint
```

**Decision 14: `within` contributes to a concept from elsewhere.** This rule dims the cells that can still be played. It could sit in another file. Its author did not edit the rules above, and the obligation that every destination settles is discharged again over the whole set.

## What the editor shows

These are the interpreter's own output.

### One concrete result

```sh
python3 -m llment explain examples/tic-tac-toe.md tic-tac-toe.cell_view winning_cell_high_contrast
```

```text
  game:
    board:
      X X X
      . O .
      . . O
    turn: O
  position: (1, 1)
  settings:
    high_contrast: true

  glyph   X         mark              0   X        prevails
                    blank             0            does not apply

  color   ink       high_contrast    20   ink      prevails
                    winning          10   accent   overridden
                    plain             0   ink      overridden
                    open_cell        10            does not apply

  weight  bold      winning          10   bold     prevails
                    plain             0   regular  overridden
```

Every value is traced to the rule that gave it. Every rule that could give that destination is listed, with what it would have given.

### The whole rule set

```sh
python3 -m llment effect examples/tic-tac-toe.md tic-tac-toe.cell_view
```

```text
tic-tac-toe.cell_view   98,604 circumstances

  color
    ink       from high_contrast         49,302
    ink       from plain                 30,265
    faint     from open_cell             16,167
    accent    from winning                2,870

  weight
    regular   from plain                 92,864
    bold      from winning                5,740

  prevailing rule for glyph, color, weight
    mark, plain, plain                              28,285
    mark, high_contrast, plain                      28,285
    blank, high_contrast, plain                     18,147
    blank, open_cell, plain                         16,167
    mark, winning, winning                           2,870
    mark, high_contrast, winning                     2,870
    blank, plain, plain                              1,980
```

(The `glyph` table is omitted here.) These are established results, not samples: the table covers every circumstance.

### The set effect of one rule

```sh
python3 -m llment effect examples/tic-tac-toe.md tic-tac-toe.cell_view open_cell
```

```text
open_cell   line 337   priority 10
  when: not game.finished and game.board.<position> = Nil

  color: faint
    applies                                 32,334   of 98,604
    prevails                                16,167
    overridden by high_contrast             16,167
    overrides plain                         32,334
    same priority as winning            never apply together (proved)
```

`open_cell` shares priority 10 with `winning`. That is acceptable because the two never apply together: a winning cell is not `Nil`.

A rule for corner cells at priority 10 giving `color: faint` is refused instead:

```text
  failed     obligation every destination has one prevailing value
      color: winning (accent) competes with corner (faint) at priority 10 when
        game:
          board:
            X X X
            X O O
            X O O
          turn: O
        position: (1, 1)
        settings:
          high_contrast: false
```

## A persistent change

A view lasts as long as its condition. A score has to outlast the game that produced it, so it is state, changed by a trigger.

```spec
concept Match
  fields:
    game: Game
    wins: Mark -> Count

  values:
    initial:
      game: Game.initial
      wins:
        X: 0
        O: 0

  valid:
    game_valid: game.valid
    winner_scored: every m in Mark: game.winner.<m> implies wins.<m> >= 1

  triggers:
    score:
      for: m in Mark
      when: game.winner.<m> becomes true
      changes:
        wins.<m>: wins.<m> + 1

concept Match.move
  inputs:
    match: Match
    position: Board.Position

  changes:
    match.game: tic-tac-toe.move(match.game, position)

  outputs:
    match: Match

  claims:
    never_loses_a_win: accepted implies every m in Mark: output.match.wins.<m> >= match.wins.<m>
    scores_exactly_the_win: accepted implies every m in Mark:
      output.match.wins.<m> = match.wins.<m> + 1 iff output.match.game.winner.<m> and not match.game.winner.<m>

  examples:
    x_scores:
      given:
        match:
          game: tic-tac-toe.move.examples.winning_move.given.game
          wins:
            X: 0
            O: 0
        position: (1, 3)
      accepted:
        match:
          game: tic-tac-toe.move.examples.winning_move.output.game
          wins:
            X: 1
            O: 0

    still_over:
      given:
        match: x_scores.output.match
        position: (3, 1)
      rejected: not_finished

concept Match.reset
  inputs:
    match: Match

  changes:
    match.game: Game.initial

  outputs:
    match: Match

  claims:
    keeps_the_score: accepted and output.match.wins = match.wins

  examples:
    after_a_win:
      given:
        match: Match.move.examples.x_scores.output.match
      accepted:
        match:
          game: Game.initial
          wins:
            X: 1
            O: 0

concept tic-tac-toe.match
  initial: Match.initial
  transitions: Match.move, Match.reset

  claims:
    always_valid: every s in reachable: s.valid
    a_score_means_a_win: every s in reachable: s.wins.<X> + s.wins.<O> = 0 implies not s.game.won
```

`K -> V` is a value for every key. `Mark -> Count` is a pair of counts, and a `Count` has no upper bound, so a `Match` has infinitely many values and nothing about it can be settled by trying them all.

**Decision 15: a trigger belongs to the data it watches.** `score` is written once, on `Match`. It joins every transition that outputs a `Match`: `Match.move` never mentions the score. `becomes true` means false of the transition's input and true of the output its own changes establish. The trigger's changes read the input, like any change, and join the transition's changes, so Decision 7 covers them. A trigger does not fire another trigger.

**Decision 16: a change may apply another transition.** `match.game: tic-tac-toe.move(match.game, position)` gives that part of the state to `tic-tac-toe.move`. If it rejects, this transition is rejected for the same reasons, as `still_over` shows.

**Decision 17: where cases cannot be enumerated, a solver settles them.** The interpreter evaluates the same specification on symbolic values that stand for every `Match` at once, and an SMT solver (Z3) shows that no case can fail, or produces one that does. The verdict says how it was reached:

```text
Match.move
  proved     obligation changes write distinct locations                   by solver
  proved     obligation outputs belong to their types                      by solver
  proved     obligation preserves Match.valid                              by solver
  proved     claim      never_loses_a_win                                  by solver
  proved     claim      scores_exactly_the_win                             by solver
```

Remove the trigger and the solver refuses `Match.move`, with a state from which it breaks `winner_scored`:

```text
  failed     obligation preserves Match.valid                              by solver
      does not hold when
        match:
          game:
            board:
              . X .
              . O X
              O O X
            turn: X
          wins:
            X: 0
            O: 0
        position: (1, 3)
```

`python3 -m llment check examples/tic-tac-toe.md --solver` uses the solver for the finite game too. It reaches the same verdicts as enumeration, which checks each engine against the other.

**Decision 18: a claim about every reachable state is proved by induction.** Where the states cannot be explored, `every s in reachable: P` is proved by showing that P holds initially and that every transition, given a valid state where P holds, yields a valid state where P holds. `Match.valid` is what makes this work: `winner_scored` is the fact about the score that every transition preserves.

`tic-tac-toe.play` is settled the same way without the solver. Each of its steps applies `tic-tac-toe.move`, which preserves `Game.valid`, so the whole sequence does, whatever the length of the list.

## Notation

What the interpreter accepts, as proposals:

- **Structure is indentation.** A line is `key: value`, `key:` with nested lines, or bare text such as a row of a board. The enclosing section decides how nested lines are read. It is not YAML.
- **Binders run to the end.** `every`, `some`, `no`, `count` and `those` each take `x in D: body`, and the body extends as far as it can. Parenthesize to stop it.
- **Operators, loosest first:** `iff`, `implies`, `or`, `and`, `not`, comparisons and `in`, `..`, `+` and `-`.
- **Names may contain hyphens**, so subtraction needs spaces: `a - b`.
- **A long expression continues on nested lines**, provided it starts on the line with its key.
- **Symbols are declared** by `one of`. A name that nothing defines is reported, never assumed.
- **A positional record is written `(1, 3)`** where its type is known: an example's inputs, an item of a list.
- **`K -> V` is a value for every key**, written as one `key: value` line each.

## What is trusted, and what is open

`Grid`, `Set`, `List`, `Bool`, `Count`, `->` and integer ranges are foundation concepts. Their meaning is the interpreter's code. That code now evaluates in two ways, on actual values and on symbolic ones, and the solver's verdicts also rest on Z3. All of this is the trusted part. Two things check it: [a hand-written model](check_tic_tac_toe.py) of the game, written before the interpreter existed, reaches the same counts; and on the finite game the two engines reach the same verdicts.

`blank`, `ink`, `accent`, `faint`, `regular` and `bold` are symbols with no stated meaning: nothing says what a renderer must do with them.

What the solver does not yet cover:

- Views, and sequences other than by the rule above, are evaluated only on actual values.
- A value of type `List` or `Set` cannot be arbitrary: there is no symbolic list.
- Induction proves only claims of the form `every x in reachable: P`. A claim that is true but that no single transition preserves fails, with a state that is valid yet unreachable; the remedy is a stronger `valid`.
- Arithmetic beyond addition and comparison may leave the solver without an answer, reported as `unresolved`.

What is still open in the language:

- What a realization must be shown to satisfy is taken up in [realization](realization.md).
- Observations, and conditions over data that may be absent, are taken up in [the user directory](user-directory.md).
- Whether a trigger should be able to fire another, and how that would settle.
