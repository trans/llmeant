# Tic-tac-toe: a complete specification

*Worked example, 2026-12-19. Notation is still illustrative; see [the design](../DESIGN.md).*

This is the first whole program written in the language. Its job is to force the open questions: each one it had to answer is marked **Decision** and is a proposal until agreed.

The aim is a specification that runs and whose properties can be proved. Three things follow from that, and this document tries them out:

- **Every statement has a role.** A definition, a requirement, a change, a rule, a claim and an example each impose a different obligation, so a reader always knows what a line commits the program to.
- **Every claim carries its evidence.** `proved` means established for every case. `checked` means it held on the cases tried. `unresolved` means nothing stands behind it yet.
- **Expressions are total and decidable.** Quantifiers range only over declared finite domains, so every claim here can be settled by enumeration.

The evidence in this document comes from [a hand-written model](check_tic_tac_toe.py), not from an interpreter: there is no grammar to interpret yet. The model restates each definition in Python and enumerates. Every `proved` below is a check that passes there.

## Marks and the board

```text
concept Mark
  one of: X, O

  other:
    X: O
    O: X
```

```text
concept Board
  is: Grid
    positions: Position
    holds: Mark or Nil

  Position:
    row: 1..3
    column: 1..3

  Line: Set of Position
  lines:
    - row r:        every Position with row = r           for r in 1..3
    - column c:     every Position with column = c        for c in 1..3
    - diagonal:     every Position with row = column
    - antidiagonal: every Position with row + column = 4
```

A board is one of 3⁹ = 19,683 values. `lines` is a fixed set of eight lines, defined by what they contain, with no listing of coordinates.

**Decision 1: `Nil` is a value of the cell type.** A cell holds `Mark or Nil`, so `board.<p> = Nil` is an ordinary comparison within the condition's domain. This is different from a condition being inapplicable. Nothing in this program is ever inapplicable, because every expression is defined on every value of its inputs.

## The game

```text
concept Game
  fields:
    board: Board
    turn: Mark

  initial:
    board: every position Nil
    turn: X

  derived:
    winner.<m: Mark>:        some line in Board.lines has board.<p> = m for every p in line
    won:                     winner.<X> or winner.<O>
    full:                    no Position p has board.<p> = Nil
    drawn:                   full and not won
    finished:                won or full
    winning.<p: Position>:   board.<p> ≠ Nil and some line in Board.lines contains p
                             and has board.<q> = board.<p> for every q in line

  valid:
    balanced:             count(X) - count(O) is 0 or 1
    turn_matches_counts:  turn = X exactly when count(X) = count(O)
    winner_moved_last:    for every m: Mark, winner.<m> implies turn = m.other
```

The winner is not stored. It is a relationship that holds of the board, so it cannot fall out of step with it.

**Decision 2: derived facts are indexed with the same `.<…>` spelling as stored locations.** `game.winner.<X>` reads like `game.board.<position>`. A reader does not need to know which facts are stored and which are computed; a realization may cache them.

**Decision 3: a type and its validity requirement are separate.** `Game` as a type has 39,366 values. `Game.valid` names the 5,478 that are meaningful. Keeping them apart is what makes proof local: instead of reasoning about every sequence of moves, we prove that the initial state is valid and that one move preserves validity.

```text
claims:
  initial_valid:        Game.initial is valid                              proved
  valid_is_reachable:   a Game is valid exactly when some play reaches it  proved  (5,478 states)
  one_winner:           valid implies not (winner.<X> and winner.<O>)      proved
```

`valid_is_reachable` says the three requirements are exact: they admit no state that play cannot produce, and exclude none that it can. `one_winner` was first written as a fourth requirement; the check showed that the other three imply it, so it became a claim. Each of the three remaining requirements is independent of the other two.

Of the valid states, 958 are finished: X has won 626, O has won 316, and 16 are drawn.

## A move

```text
concept tic-tac-toe.move

  inputs:
    game: Game
    position: Board.Position

  legal:
    not_finished: not game.finished
    vacant:       game.board.<position> = Nil

  changes:
    game.board.<position>: game.turn
    game.turn:             game.turn.other

  outputs:
    game: Game
```

The three working conventions hold: changes read the input state, jointly establish the output state, and preserve everything else.

**Decision 4: a transition has two outcomes.** It is `accepted` with the output state, or `rejected` with the names of every legality condition that failed. A rejection leaves the state untouched. Legality conditions are named so that a rejection can say why, and they are unordered, so all failures are reported, not the first.

**Decision 5: two changes may not write the same location.** For each pair of changes in one transition, their destinations must be proved distinct in every circumstance. Here `game.board.<position>` and `game.turn` are different components, so this holds by structure alone. Where it cannot be proved, the author must say which prevails (Decision 8) or sequence them (Decision 6).

**Decision 6: the output must be valid, and that is a proof obligation on the transition.** It is not a runtime check.

```text
claims:
  preserves_valid:  a valid game and any position give a rejection or a valid game   proved  (49,302 cases)
  frame:            an accepted move changes board.<position> and turn, nothing else proved  (354,294 cases)
  fills_one:        an accepted move leaves one fewer vacant position                proved
  progress:         some position is legal exactly when not game.finished            proved
  reasons_exact:    a rejection names exactly the legal conditions that failed       proved
```

`frame` is the "preserves unspecified content" convention stated as a property and checked, over every `Game` value and not only the valid ones.

### Examples

Boards are drawn row by row, with `.` for `Nil`.

```text
example opening
  given: Game.initial
  move: (2, 2)
  accepted:
    board:
      . . .
      . X .
      . . .
    turn: O

example winning_move
  given:
    board:
      X X .
      . O .
      . . O
    turn: X
  move: (1, 3)
  accepted:
    board:
      X X X
      . O .
      . . O
    turn: O
  then: winner.<X>, finished, not drawn

example occupied
  given: winning_move.given
  move: (2, 2)
  rejected: vacant

example after_the_end
  given: winning_move.accepted
  move: (3, 1)
  rejected: not_finished
  move: (1, 1)
  rejected: not_finished, vacant
```

All four are `checked`. An example is evidence for one case and also a readable statement of intent; a claim is the general fact. The turn passes to O after the winning move, as the design chose; `winner_moved_last` depends on that.

## A play

```text
concept tic-tac-toe.play

  inputs:
    game: Game
    positions: List of Board.Position

  sequence:
    for each position in positions, in order:
      game: tic-tac-toe.move(game, position)

  outputs:
    game: Game
```

**Decision 7: sequencing is its own concept.** Under `sequence`, each step reads the previous step's output. Under `changes`, every expression reads the input. The list notation is the same in both; the enclosing interface decides. A sequence stops at its first rejection and reports the step, the reasons and the state reached before it.

```text
claims:
  ends:           no accepted play from Game.initial is longer than 9 moves   proved
  earliest_end:   no play from Game.initial finishes before move 5            proved

example drawn_game
  given: Game.initial
  play: (2,2) (1,1) (1,3) (3,1) (2,1) (2,3) (1,2) (3,2) (3,3)
  accepted:
    board:
      O X X
      X X O
      O O X
    turn: O
  then: drawn

example stops_at_rejection
  given: Game.initial
  play: (2,2) (1,1) (2,2) (3,3)
  rejected: at step 3, vacant
  state:
    board:
      O . .
      . X .
      . . .
    turn: X
```

`ends` follows from `fills_one`: each accepted move removes one of nine vacant positions.

## How a cell looks

Presentation is contextual. Several rules, written separately, each say what holds under some circumstance, and together they establish the view.

```text
concept tic-tac-toe.cell_view

  inputs:
    game: Game
    position: Board.Position
    settings: Settings

  establishes:
    glyph:  Mark or blank
    color:  ink, accent or faint
    weight: regular or bold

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
```

These are views in HYMNAL's sense: they hold while their conditions hold. Reset the board and `winning` stops applying; there is nothing to undo.

**Decision 8: rules and changes resolve the same way.** Both are conditional contributions to destinations. For each destination, in each circumstance:

- Contributions to different destinations combine.
- Among contributions to the same destination, the highest priority prevails. A rule with no `priority` has priority 0.
- Contributions at the same priority must be proved never to apply together, or to agree. Otherwise the specification is rejected, with the circumstances in which they compete.
- Every destination must receive a value.

Priority is therefore per destination. `high_contrast` overrides the colour that `winning` gives and leaves its weight alone. Decision 5 is the special case in which no priorities are given.

```text
claims:
  settles:  every destination has exactly one prevailing value in every circumstance   proved  (98,604 cases)
```

The cases are every valid game, position and `high_contrast` setting. `blank` and `mark` share a priority and a destination, and are proved never to apply together.

## What the editor shows

### One concrete result

The author selects the cell at (1, 1) after `winning_move`, with high contrast on.

```text
cell_view   game: winning_move.accepted   position: (1, 1)   settings.high_contrast: true

  glyph   X         mark            0   prevails
                    blank               does not apply: board.<(1,1)> = X

  color   ink       high_contrast  20   prevails
                    winning        10   accent    overridden by high_contrast
                    plain           0   ink       overridden by winning

  weight  bold      winning        10   prevails
                    plain           0   regular   overridden by winning
```

Every value is traced to the rule that gave it, and every rule that lost is shown with what it would have given and what beat it.

### The whole rule set

The same resolution, over all 98,604 circumstances instead of one:

```text
color and weight                          circumstances
  plain, plain                                   46,432   not winning, high contrast off
  high_contrast, plain                           46,432   not winning, high contrast on
  winning, winning                                2,870   winning, high contrast off
  high_contrast, winning                          2,870   winning, high contrast on
```

These are established results, not samples: the table is exhaustive.

### Adding a rule

The author writes a rule to dim the cells that can still be played:

```text
    open_cell:
      priority: 10
      when: not game.finished and game.board.<position> = Nil
      color: faint
```

The editor reports its set effect before it is saved:

```text
open_cell   applies in 32,334 circumstances

  color
    prevails                     16,167   high contrast off
    overridden by high_contrast  16,167   high contrast on
    overrides plain              32,334

  shares priority 10 with winning on color
    never apply together         proved: a winning cell is not Nil
```

The same priority is acceptable here because the two rules are proved disjoint. Had the author instead written a rule for corner cells at priority 10 giving `color: faint`, the editor would refuse it: it competes with `winning` in 1,460 circumstances, each a winning corner cell with high contrast off, and it would show one.

## A persistent change

A view lasts as long as its condition. A score has to outlast the game that produced it, so it is state, changed by a trigger.

```text
concept tic-tac-toe.Match

  fields:
    game: Game
    wins: Mark -> Count

  transitions:
    move:  tic-tac-toe.move on game
    reset:
      changes:
        game: Game.initial

  triggers:
    score:
      for: m: Mark
      when: game.winner.<m> becomes true
      changes:
        wins.<m>: wins.<m> + 1

example score
  given:
    game: winning_move.given
    wins: { X: 0, O: 0 }
  move: (1, 3)
  accepted:
    wins: { X: 1, O: 0 }
  reset:
  accepted:
    game: Game.initial
    wins: { X: 1, O: 0 }
```

**Decision 9: a trigger is part of the transition that fires it.** `becomes true` means false in the transition's input and true in its output. The trigger's changes join that transition's changes, so the whole result is established at once and Decision 5 covers them: `wins.<m>` and the move's destinations are distinct by structure.

The example is `checked`. Nothing about `Match` is `proved`. `Count` is unbounded, so `Match` has infinitely many states and enumeration no longer settles its claims. A claim such as "the total of `wins` equals the number of games won" needs induction over transitions, the method `preserves_valid` used, carried out symbolically. That is the first thing the provability goal requires that this example does not supply.

## Unresolved

Processing this specification should report the following; none has a definition yet.

| Reference | Used by | What is missing |
|---|---|---|
| `Grid` | `Board` | A foundation concept: positions, cell type, replacement at a location. Needs a trusted realization. |
| `Set`, `List`, `Count`, integer ranges | `Board`, `play`, `Match` | Foundation concepts. `List` and `Count` are unbounded. |
| `count(m)` | `Game.valid` | Counting cells that hold a value; belongs to `Grid`. |
| `Settings` | `cell_view` | Where `high_contrast` comes from and who may change it. |
| `blank`, `ink`, `accent`, `faint`, `regular`, `bold` | `cell_view` | Presentation values with no stated meaning. |
| `becomes` | `Match` | Stated for one transition; undefined for conditions that depend on something outside the state. |

## What this settled, and what it did not

The five areas the design asked this example to exercise:

1. **Interfaces and replacement.** `changes`, `legal`, `rules`, `sequence` and `triggers` each accept specific things and give them a role. Replacement has a checked frame property. `Grid` is still only a name.
2. **Locations and equality.** `.<position>` works for stored and derived facts. Destinations were proved distinct only where structure makes it obvious; two computed locations in one grid would need real reasoning.
3. **Joint changes, conflict, priority, sequence.** One resolution rule covers changes and rules (Decision 8). Ties are an error unless proved harmless. Priority is a bare number with one scope; named orderings and scoping are open.
4. **Derived facts, persistent changes, applicability.** Winner and view are derived; the score is a trigger. Applicability was not exercised, because nothing here is partial.
5. **The editor view.** Shown for one result, for the whole rule set, and for an added rule.

What the example cannot tell us, because the game is finite:

- How claims are proved when enumeration is impossible, and what the language must restrict to keep that tractable.
- What `satisfies` means for a realization: which of these claims generated code must be shown to meet, and how.
- How conditions with real domains of inapplicability behave. The `User.age` example in the design is the place to try that.
