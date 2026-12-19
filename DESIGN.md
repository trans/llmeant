# Programming through concepts and context

*Exploratory design, 2026-10-30*

A concept is a **behavior-under-circumstances implementation**. It connects meaning, applicability, obligations, and executable behavior. Programs compose concepts into a system whose behavior can be examined as a whole, even when its definitions are distributed across files.

The primary artifact is a structured specification. Natural language explains intent; defined names, types, relationships, and constraints make that intent precise. An LLM can help develop the specification and another can realize it in code. Decisions that affect meaning belong back in the specification.

This is content and context oriented programming. Content describes the values and entities involved. Context establishes which concepts apply and how their effects combine. The editor should show that combined behavior, including the consequences of adding a rule, rather than leave the author to reconstruct it from scattered definitions.

## Concepts compose through defined interfaces

A concept can describe data, a relationship, a condition, or a transition. Concepts also define the attachment points through which other concepts participate:

```text
concept changes
  accepts:
    replace
```

Here, `changes` accepts applications of `replace`. This constrains program structure: arbitrary entries do not acquire behavior just because they appear under that key. Insertion, removal, and application of another transition are candidates for additional accepted concepts, not yet established members.

A definition establishes general meaning; an application supplies bindings; the enclosing interface establishes the application's role. For example:

```text
changes:
  - replace:
      structure: game.board
      location: position
      value: game.turn
```

The compact form uses assignment notation for the same replacement:

```text
changes:
  game.board.<position>: game.turn
```

`.board` designates a named component. `.<position>` designates the location supplied by an expression. This distinction avoids confusing a field named `position` with a variable containing a position.

The notation throughout this document is illustrative. We have not settled a grammar, YAML compatibility, or the exact definitions of interfaces such as `accepts`.

## Data concepts specify commitments

A specification can describe abstract values or deliberately require a concrete representation. An integer range constrains permitted values without necessarily requiring a particular storage width. A `List` describes a positional collection with repetition; a `Vec` can additionally require contiguous storage. A grid specifies dimensions and positions and may leave its underlying representation open.

March provides a useful example of type composition:

```text
Mark: < O' X' or > ;
Grid: < Type >. < 3 3 _ Vec^2 > ;
```

In March, applying the signature with `.` establishes what this definition accepts. The `Vec` construction makes a concrete representation commitment. An abstract collection constructor could leave more implementation freedom. These examples inform the design without settling this language's notation.

Set-theoretic types are a direction to explore: types denote permitted values, with union, intersection, and subtyping by inclusion. Integers, floats, symbols, strings, lists, records, references, and `Nil` are foundational candidates. Their exact primitive status remains open.

Identity and equality are concept-dependent. Equal sets may have different stored orders. Two snapshots can describe the same person while containing different fields. A reference may designate a value, a snapshot, or a persistent entity; copying must specify what remains shared and what becomes independent.

A record can declare fields establishing identity. Nesting can express identity within a context:

```text
identity:
  tenant_id:
    user_id
```

Here, the proposed reading is that `user_id` identifies an entity within its tenant. Composite keys, identity stability, and uniqueness within a collection require further definition.

## Conditions are named and reusable

A condition can be defined independently of the role in which it is applied:

```text
concept User

  unusually_high_age: fields.age > 120

  observations:
    - unusually_high_age
```

`User.unusually_high_age` names the condition. Referencing it under `observations` gives it an observation role; merely defining it causes no event or checking behavior. The same condition can participate in a report, a validation rule, or another concept.

Applicability matters. Under the proposed semantics, an integer age comparison does not apply to `Nil`. Requiring an age is a separate rule. Conditions need defined domains so that inapplicability does not silently become success or failure.

A validity requirement and an observation differ in obligation. A validity requirement may prohibit committing a change. An observation may permit the state while reporting a finding. Attempted violations and invalid existing data are different circumstances: rejecting a proposed change preserves the old state, while discovered invalid data may require quarantine or repair.

Observation activation can itself be conceptual: access, a schedule, or a domain event. A scheduled check must establish which records it examines. The meaning of access, repeated reporting, and activation defaults remain unresolved.

## Changes describe state transitions

Tic-tac-toe exposed a compact state-machine interpretation:

```text
concept tic-tac-toe.move

  inputs:
    game: Game
    position: Board.Position

  legal:
    - not game.finished
    - game.board.<position> = Nil

  changes:
    game.board.<position>: game.turn
    game.turn: game.turn.other

  outputs:
    game: Game
```

The input and output are states of the same game. The working conventions agreed in discussion are:

- Change expressions read the input state.
- The changes jointly establish the output state.
- Content not specified as changing is preserved.

The example chooses to alternate the turn even after a final move; `finished` prevents further play. The convention can be changed explicitly.

Replacement becomes a primitive with conceptual meaning: the designated location takes the supplied value and unaffected content is preserved. Realizations can mutate storage or rebuild immutable structures while satisfying that meaning.

An interface checks more than accepted concept names. A replacement needs a valid destination, a location in that structure's domain, and a compatible value. Combined changes need a defined treatment of overlapping destinations. The resulting state must satisfy applicable validity requirements. Some checks can be established statically; others depend on the input state.

These semantics need an executable foundation. We have not chosen a host language, WebAssembly boundary, or complete runtime contract. Foundational concepts will need explicit trusted realizations; giving them names alone does not ground their meaning.

## Derived facts and persistent changes

The board and turn are state. A winner is a relationship derived from the board: some valid line contains the same nonempty mark at every position. Storing and separately updating a winner is unnecessary if that relationship is available directly.

This distinction also governs presentation. A rule can specify that X marks receive a winning style while X is the winner. Resetting the board removes the condition and therefore removes the presentation effect. Alternatively, a trigger can make a persistent change when the condition becomes true; that change requires its own lifecycle.

HYMNAL's distinction between views and updates supplies a concrete reference: views hold while their conditions hold, and event-driven updates persist. It is relevant to this design without committing us to its entire execution model. See the [HYMNAL project](../axiomatic/hymnal/docs/EVENTS-EXAMPLES.md) for its tic-tac-toe walkthrough.

## Contextual rules compose into behavior

An author should be able to add a rule elsewhere in the program without finding the branch where an existing implementation made a choice. A rule identifies its circumstances and contributes behavior through defined interfaces.

For a move request, different circumstances may permit placing a mark, reject an occupied position, or report that the game has ended. A conditional change that does not apply contributes no change; failing a legality requirement rejects a requested transition. Those meanings must remain distinct.

Priority can establish which applicable rule wins when effects compete. Its ordering is explicit data that the editor can sort and present. Physical file placement need not determine precedence. The direction is agreed; tie handling, priority scope, and the relationship between precedence and conflicting state changes remain open.

Collection notation alone does not settle execution order. A list can hold multiple concept applications without requiring each to see the previous one's output. A distinct sequencing concept could establish that dependency. Similarly, an unordered mapping does not prove effects are safe to run in parallel. Different paths can resolve to the same location.

## The editor shows the set effect

The defining tooling goal is to see the full **set effect** when writing a contextual condition: what the applicable rule set establishes together.

For an added rule, the editor should expose:

- Other rules that may apply under the same circumstances.
- Effects that combine and assignments that compete.
- Rules it overrides and the circumstances in which it overrides them.
- Higher-priority rules that override it.
- The resulting behavior, with each contribution traceable to its definition.

For example, winning-X styling can be shown together with ordinary mark rendering and a higher-priority accessibility rule. The author can inspect the resolved presentation for a concrete game state and examine the conditional regions where different rules prevail.

This is a semantic view of the program, not merely sorted source. Exact overlap analysis will not always be possible. The editor should distinguish established results, results for a supplied example, and interactions it cannot yet resolve. It must also account for dependencies between derived conditions; priority alone does not guarantee that evaluation settles.

Local definitions provide modularity. The composed view provides understanding across them. That combination is part of the language design, especially for LLMs that need a bounded, relevant account of the consequences of an edit.

## Next design questions

The next useful artifact is a complete tic-tac-toe specification, including example states and moves, with unresolved concepts reported explicitly. It should exercise:

1. Defined interfaces and the foundational semantics of replacement.
2. Location resolution, equality, and compatibility across data structures.
3. Joint changes, conflict handling, priority, and sequential composition.
4. Derived conditions, persistent changes, and conditional applicability.
5. A sample editor view showing which rules contribute to one concrete result.

The goal is to establish enough precise meaning to implement and check this small program, then test whether the same concepts compose naturally in other domains.
