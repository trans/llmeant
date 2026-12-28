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
