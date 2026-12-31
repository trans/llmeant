# Design journal

Explore a programming language for LLMs in which people maintain meaning and constraints, and machines derive executable implementations. Record agreements, tentative proposals, and unresolved questions separately. Examples are sketches, not an established grammar.

## 2026-10-26 — Specifications as the primary program

### Agreed direction

The user wants a language that LLMs use to realize structured specifications. The specification is the primary expression of the program; implementation code remains operationally important but is derived from it.

Natural language explains intent. Named terms, relationships, and checkable constraints give the specification precise meaning. Input names must be valid identifiers. A claim such as “this array is always sorted” needs a defined, testable interpretation.

High-level specifications should leave room for different implementation paradigms. We should explore relations, properties, and other forms of specification before committing to a conventional expression language. The earlier indexed-loop formulation of sorting pushed too much implementation structure into the specification.

Concepts can be applied as components of other concepts. The user identified this composition as central: shared concepts should help the specification become a coherent system, rather than a collection of isolated descriptions. Precisely how obligations propagate remains to be designed.

Development can proceed with unresolved concept references. For example, `directory: UserDirectory` can be written before `UserDirectory` is defined. Processing should report the unresolved reference and its location. An LLM may propose the missing definition; it should become an explicit specification decision rather than a hidden implementation assumption.

One LLM can help write the specification and another implement it. Consequential decisions about meaning should return to the specification. Separate models can still share misunderstandings; executable checks and review remain necessary. Checking examples is distinct from proving a property for every valid case.

### Working proposals

- Concepts may describe entities, collections, relations, properties, and behavior. Whether one mechanism serves all these roles remains open.
- A declaration such as `directory: UserDirectory` could mean that `directory` must satisfy the `UserDirectory` concept. We have not committed to a separate conventional type system.
- Applying a concept needs a way to connect its terms and relations to the surrounding specification. A separate `bindings` section added machinery in the retrieval sketch; a direct connection at the application site may be clearer. Neither notation is settled.
- Keep a substantial concept in its own file, allowing small supporting concepts together. Resolve references through declared names so file moves do not change program meaning. File extension, namespaces, visibility, and imports remain open.
- Keep descriptions, constraints, and examples with the concepts they explain. This journal records language design reasoning separately.

### Reference

The user suggested [Rubyworks QED](https://github.com/rubyworks/qed) as a source of ideas without making it a template. Its combination of descriptive documents and executable examples is relevant. Its applique mechanism also connects descriptive phrases to supporting behavior. No QED mechanism has been adopted.

### Open questions

- What does it formally mean to satisfy a concept?
- How are high-level relations grounded in checks with defined semantics?
- How do application, composition, and refinement differ, if they need distinct mechanisms?
- How do we detect incompatible obligations and identify the effects of changing a shared concept?
- How do we specify state, effects, time, and failure without assuming every concept is a function?
- Which unresolved obligations prevent implementation or verification, and which allow useful partial work?

### Next exploration

Develop a small connected family around `load_user`, `UserDirectory`, identity, and retrieval. Use it to discover the composition mechanism rather than treating the earlier sketches as settled syntax. Then try different domains to test whether the design generalizes.

## 2026-10-30 — Content and context oriented programming

### Agreed direction

The user characterized a concept as a behavior-under-circumstances implementation. Concepts compose at defined interface points as well as through data and relationships. For example, `changes` accepts `replace` applications; assignment notation can express that primitive compactly.

The tic-tac-toe move sketch established three working conventions: changes read the input state, jointly establish the output state, and preserve unspecified content. Input and output are states of the same game rather than separate before/after concepts.

Conditions can be named separately from their applications. Validity requirements, observations, and contextual behaviors impose different obligations. A condition outside its defined domain is inapplicable; handling `Nil` or requiring a present value needs its own rule.

The user emphasized that priority can be an explicit ordering presented by the editor. The larger goal is to show the full set effect of a contextual rule: applicable rules, combined effects, overrides in either direction, and the resulting behavior. This makes physically distributed definitions understandable as a whole.

### Working proposals and open details

`List` is the preferred candidate for an abstract positional collection; `Vec` in March commits to contiguous storage. Set-theoretic types, explicit identity fields, scoped identity nesting, and representation commitments remain design directions rather than a completed type system.

The path spelling `game.board.<position>` distinguishes an expression-provided location from a literal field name. YAML-like mappings and sequences are notation candidates; neither automatically determines execution order. Priority ties, overlapping writes, sequencing, activation rules, and the executable foundation remain open.

### Written synthesis and next step

[Programming through concepts and context](DESIGN.md) develops these ideas, the tic-tac-toe example, HYMNAL's relevance, and the proposed editor experience. It is an exploratory design, not a finalized language specification. The current next step is a complete tic-tac-toe specification and a concrete example of its composed rule view; this supersedes the earlier choice of `load_user` as the immediate exercise.

## 2026-12-19 — A complete tic-tac-toe specification

### Agreed direction

The user stated the project's aim: a runnable specification language that is very easy for an LLM, and perhaps a person, to read and understand. Provability is key.

### Working proposals

[The tic-tac-toe specification](examples/tic-tac-toe.md) is the first whole program. It makes nine decisions, all proposals until the user agrees:

1. `Nil` is a value of a cell's type, distinct from a condition being inapplicable.
2. Derived facts are indexed with the same `.<…>` spelling as stored locations.
3. A type and its validity requirement are separate, so validity is proved by showing the initial state valid and each transition preserving it.
4. A transition is accepted with its output, or rejected with the names of every failed legality condition and the state unchanged.
5. Two changes in one transition must be proved to write distinct locations.
6. Output validity is a proof obligation on the transition, not a runtime check.
7. Sequencing is its own interface: steps read the previous output, where changes read the input.
8. Rules and changes resolve the same way, per destination: highest priority prevails, equal priorities must be proved disjoint or agreeing, every destination must receive a value.
9. A trigger fires on a condition that is false in a transition's input and true in its output, and its changes join that transition.

Each claim carries its evidence: `proved`, `checked` or `unresolved`. Expressions are total and quantify only over declared finite domains, so every claim in the example is settled by enumeration.

### Evidence

[A hand-written Python model](examples/check_tic_tac_toe.py) restates the definitions and checks every claim and example. It is not an interpreter; no grammar exists. Findings: the three validity requirements admit exactly the 5,478 reachable states; a fourth, that at most one mark has won, proved redundant and became a claim.

### Open questions

- How are claims proved over unbounded domains? `Match`, with an unbounded score, is the first case enumeration cannot settle.
- What must a realization be shown to satisfy, and how?
- Applicability was not exercised: nothing in tic-tac-toe is partial.
- Priority is a bare number with one scope. Named orderings and scoping are open.
- `Grid`, `Set`, `List`, `Count` and `Settings` are names without definitions.

## 2026-12-20 — An interpreter for the finite fragment

### Agreed direction

The user accepted the proposed order of work: make the specification run, then take on proof beyond enumeration, then try a second domain, and leave realization until the checker's reach is known. The host language is Python for now. The user expects to move to Rust later and may eventually use March, which is not yet far enough along.

The user did not comment on the individual decisions of 2026-12-19. They remain proposals.

### What was built

`llment/` is an interpreter and checker. It reads the `spec` blocks of [the tic-tac-toe document](examples/tic-tac-toe.md), runs its examples and settles its claims by enumeration, with a verdict of `proved`, `checked`, `unresolved` or `failed` for each. `explain` traces one example to the rules and changes that produced it; `effect` shows how a view's rules combine over every circumstance, and the set effect of one rule. It reproduces the counts of the earlier hand model, which is kept as an independent check.

### Working proposals

The document now numbers fifteen decisions. Those added or changed by making the notation formal:

- Types are sets of values, and a derived fact applies wherever its concept's values do.
- A claim in a data concept holds of every value of it. A claim on a transition holds for every input and must say which outcome it concerns: mentioning `output` in a rejected case is a failure, not a pass.
- Distinct writes, well-typed outputs and preservation of validity are obligations on every transition, settled without being stated.
- A system concept names an initial state and transitions, which gives `reachable` a meaning.
- `requires` states what a concept assumes of its inputs.
- `within` contributes rules or other entries to a concept from elsewhere.
- Contributions at one priority must never apply together or must agree, even where a higher priority overrides both.

Notation: structure is indentation, read according to the enclosing section, and is not YAML. Binders (`every`, `some`, `no`, `count`, `those`) take `x in D: body` and run to the end. Names may contain hyphens, so subtraction needs spaces. Symbols are declared by `one of`; an undefined name is reported.

### Open questions

- `tic-tac-toe.play` preserves validity, but the checker reports it `unresolved` because `List` is unbounded. `Match` is not yet executable for the same reason. Both need symbolic proof by induction.
- The foundation concepts (`Grid`, `Set`, `List`, `Count`, ranges) are defined only by the interpreter's code.
- The long form of a change (`- replace:`), observations, triggers and named priority orderings are not implemented.

## 2026-12-28 — Proof beyond enumeration

### What was built

The interpreter evaluates a specification in two ways. The first, on actual values, enumerates every case. The second, in `llment/symbolic.py`, runs the same compiled specification on symbolic values and hands the result to the Z3 solver, which shows that no case can fail or produces one that does. Enumeration is used where the cases are finite, the solver where they are not, and `--solver` forces the solver so that each engine checks the other. Z3 lives in a project `.venv` (`uv pip install z3-solver`); without it the unbounded parts are reported `unresolved`.

`Match`, with an unbounded score kept by a trigger, is now executable and proved: its transitions by solver, and claims about every reachable state by induction. `tic-tac-toe.play` is proved by induction over its steps. Nothing in the document is unresolved.

A verdict of `proved` records its method: enumeration, solver or induction.

### Working proposals

Decisions 15 to 18 in [the tic-tac-toe document](examples/tic-tac-toe.md):

- A trigger belongs to the data it watches and joins every transition that outputs that data. Its condition compares the transition's input with the output of the transition's own changes. A trigger does not fire another.
- A change may apply another transition; a rejection there rejects the whole.
- Where cases cannot be enumerated, a solver settles them.
- `every x in reachable: P` over an unbounded system is proved by induction, with the state's validity as part of the hypothesis. A sequence preserves validity if every step applies a transition proved to.

In symbolic evaluation, anything that exists only under a condition (a transition's output, a location given by a computed index, a case of a table) records that condition, and the proof must discharge it. This is what keeps "not applicable" from passing silently when no concrete case is ever evaluated.

### Open questions

- The symbolic engine does not cover views, lists or sets with unknown members.
- A true claim that is not inductive fails with a valid but unreachable state. Reporting that well, or finding the strengthening, is unsolved.
- The trusted base is now two evaluators and Z3. They agree on the finite game, which is evidence and not proof.
- Whether triggers may cascade.

## 2026-12-30 — A second domain: the user directory

### Agreed direction

The user said to proceed to the second domain. No decision of the earlier entries, or of this one, has been commented on individually. All remain proposals.

### What was built

[The user directory](examples/user-directory.md) is a second literate program: a `User` with a declared identity and an age that may be absent, a `UserDirectory`, transitions to register, correct and remove, and `load_user`. It exercises what tic-tac-toe could not: conditions that do not apply everywhere, identity as distinct from equality, and observations. Nothing in it can be enumerated. Every verdict is by solver or induction: 35 proved, 10 examples checked.

The interpreter gained a `Directory` foundation concept, values that may be one of several shapes, and quantifiers over unbounded domains, which become quantified formulas for Z3.

### Working proposals

Decisions 19 to 26 in the document:

- An expression applies where its parts do. A domain is inferred, never declared. This replaces the outright refusal of `board.<p>.other` in the first document with a need that must be proved.
- `e applies` states where an expression can be evaluated.
- The role decides what "does not apply" means. A requirement, a legality condition and a change must apply everywhere, and the specification is refused if one does not. A claim fails. An observation reports nothing, and records "does not apply" apart from "clear".
- `identity` names the fields that say which entity a value describes. Identity is not equality.
- A directory has a location for every identity, holding a member or `Nil`. Uniqueness holds by construction, insertion and removal are replacement, and a change inside a member cannot touch its identity.
- A directory is valid when its members are.
- An output that is not an input is given whole by a change. `load_user` is such a concept, and a load that finds nobody is a rejection.
- An observation is reported when a concept yields a value of its type as an output, as `observed.<name>`. It never affects acceptance.

Two obligations were added to every specification: `valid` applies to every value of its type, and legality conditions apply to every input. Both appear in the tic-tac-toe results too.

### Open questions

- What nesting in `identity` means beyond a composite key. The design's reading, an id within a tenant, suggests `directory.<tenant>` as a directory in its own right.
- Other activations of an observation: schedules, writes, each member of a directory.
- Invalid data that already exists. Every transition starts from a valid directory, so quarantine and repair have no place to happen yet.
- Whether legality conditions should be ordered, so that a later one may rely on an earlier one.
- `count` and `those` over a directory are beyond the solver.
- A counterexample shows only the directory members that the specification looked at or the solver chose.
- No second method checks the solver here, as enumeration did for the game.

## 2026-12-31 — Realization

### Agreed direction

The user said to go ahead with realization, the last item of the order agreed on 2026-12-20. No decision of this or any earlier entry has been commented on individually. All remain proposals.

### What was built

[Realization](examples/realization.md) answers what a realization must be shown to satisfy, with two realizations in `examples/realizations/`: tic-tac-toe as two bit masks changed in place, and the user directory in SQLite. `llment/realize.py` runs a specification and a realization on the same inputs and compares them. `python -m llment conform SPEC REALIZATION` reports the result, and `python -m llment contract SPEC` prints what a realizer is handed.

The game's realization is proved to agree on every valid game, and the unbounded parts (`Match`, `play`, the whole user directory) are checked on generated cases. The check found a real fault in the SQLite realization as first written: a rejected `register` rolled back rows that `represent` had not committed.

### Working proposals

Decisions 27 to 32 in the document:

- A realization is shown to agree with the specification. Claims are not asked of it: they were proved of the specification and hold of anything that agrees with it.
- A representation is any host type with `abstract`, which is its whole meaning, and `represent`. `abstract` must undo `represent`.
- Agreement for a transition is four things: it accepts and rejects as specified, naming the same conditions; its outputs are those specified; it leaves the rest as it was; it reports the observations specified.
- A realization answers only for valid inputs that meet `requires`. A representation may rely on validity, as the game's does by not storing the turn.
- The binding is a table kept with the realization. The specification does not mention it.
- The verdict words are kept: `proved` where every valid input was tried, `checked` where generated ones were. A guard compares calls in use.

### Open questions

- Proving agreement where inputs have no bound. It needs the realization's code to be read by something that reasons about it.
- What generated cases miss. The solver could supply an input for each region the specification distinguishes.
- Whether a realization must name every failed condition or may stop at the first.
- A host other than Python, and representation commitments stated in a specification.
- What to do with invalid data once a guard has detected it.
