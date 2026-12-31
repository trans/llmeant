# A user directory: the second domain

*Worked example, 2026-12-30. The notation is a working proposal; see [the design](../DESIGN.md) and [the tic-tac-toe specification](tic-tac-toe.md), whose decisions 1 to 18 this document builds on.*

This document is a program, like the first:

```sh
python3 -m llment check examples/user-directory.md
```

Tic-tac-toe is total: every expression in it can be evaluated of every value. This domain was chosen because it is not. A user may have no recorded age, a directory may hold no user under an identity, and a load may find nothing. The questions it puts to the language are the ones the design left open:

- When does a condition **apply**, and what follows where it does not?
- What makes two values the **same entity**?
- What is an **observation**, as against a requirement?

Nothing here can be enumerated: ids and ages have no bound, and neither has a directory. Every verdict below is the solver's, so this document needs Z3 (`pip install z3-solver`). Each choice the example forced is marked **Decision**, numbered on from the first document. All are proposals until agreed.

## Users

```spec
concept Tenant
  one of: acme, globex

concept User
  fields:
    tenant: Tenant
    id: Count
    age: Count or Nil

  identity:
    tenant:
      id

  derived:
    unusually_high_age: age > 120

  valid:
    age_plausible: age = Nil or age <= 150

  observations:
    - unusually_high_age

  claims:
    needs_an_age: unusually_high_age applies iff age ≠ Nil
    reported_yet_valid: age ≠ Nil and age > 120 and age <= 150 implies valid and unusually_high_age
```

**Decision 19: an expression applies where its parts do.** `age > 120` compares numbers, and `age` is a `Count or Nil`. Nobody declares the domain of `unusually_high_age`: it is the users that have an age, because that is where the comparison can be made. The same holds for a field or fact that only one part of a union has: `directory.<who>.age` applies where a user is there. `and`, `or` and `implies` read left to right, so `age = Nil or age <= 150` applies to every user; the right side is only consulted where the left has not settled it.

This changes one thing in the first document. There, `game.board.<position>.other` was refused outright. It is now read as applying where the cell holds a mark, and whoever uses it must show that it does.

**Decision 20: `applies` says where.** `e applies` is true where `e` can be evaluated. `needs_an_age` states the domain of the observation as a claim, and the solver proves it.

**Decision 21: the role decides what "does not apply" means.** A condition that does not apply is neither true nor false, and no role may quietly pick one:

| Role | Where the condition does not apply |
| --- | --- |
| requirement (`valid`) | The specification is refused. A requirement must apply to every value of its type. |
| legality (`legal`) | Refused. Every legality condition is evaluated, so each must apply to every input. |
| claim | The claim fails, with the case. |
| change | Refused: the destination must exist and the value must belong there. |
| observation | Nothing is reported, and the outcome records "does not apply" as distinct from "clear". |

Written as the design first had it, the requirement is refused:

```text
valid:
  age_plausible: age <= 150
```

```text
User
  failed     obligation valid applies to every User                        by solver
      not applicable (a value is not a number) when
        (acme, 0, Nil)
```

Requiring an age would be a separate requirement, `age ≠ Nil`. This specification does not make it.

**Decision 22: identity is declared, and is not equality.** `identity` names the fields that say which entity a value describes. `u.identity` is the record of those fields, here `(tenant, id)`, and `User.identity` is its type. Two users with the same identity are two accounts of one entity; they are equal only if every field agrees. The nesting says that an `id` identifies a user within a tenant. For now it only fixes the order of the fields: what else scoping should mean is open.

## The directory

```spec
concept UserDirectory
  is: Directory
    of: User

  values:
    empty: []
```

**Decision 23: a directory has a location for every identity.** `directory.<k>` is the user whose identity is `k`, or `Nil`. Three things follow without further notation:

- Two members cannot share an identity. It is how the structure is built, with nothing left to prove.
- Adding a member is replacing `Nil`, and removing one is replacing it with `Nil`. Insertion and removal need no concepts of their own.
- A value can only be put where its identity says, and a change inside a member cannot touch an identity field. A change can alter what is known of an entity, never which entity it is.

**Decision 24: a directory is valid when its members are.** `UserDirectory.valid` is not written. It means that every user in the directory satisfies `User.valid`.

## Registering, correcting and removing

```spec
concept UserDirectory.register
  inputs:
    directory: UserDirectory
    user: User

  legal:
    new: directory.<user.identity> = Nil

  changes:
    directory.<user.identity>: user

  outputs:
    directory: UserDirectory

  claims:
    registered: accepted implies output.directory.<user.identity> = user
    refuses_a_taken_identity: rejected iff directory.<user.identity> ≠ Nil
    others_untouched: accepted implies every k in User.identity:
      k ≠ user.identity implies output.directory.<k> = directory.<k>
    can_be_loaded: accepted implies load_user(output.directory, user.identity).user = user

  examples:
    first:
      given:
        directory: UserDirectory.empty
        user: (acme, 7, 34)
      accepted:
        directory:
          - (acme, 7, 34)

    same_id_in_another_tenant:
      given:
        directory:
          - (acme, 7, 34)
        user: (globex, 7, Nil)
      accepted:
        directory:
          - (acme, 7, 34)
          - (globex, 7, Nil)

    taken:
      given:
        directory:
          - (acme, 7, 34)
        user: (acme, 7, 51)
      rejected: new
```

`others_untouched` quantifies over every identity there could be. No enumeration can settle that; the solver proves it for an arbitrary one.

```spec
concept UserDirectory.set_age
  inputs:
    directory: UserDirectory
    who: User.identity
    age: Count or Nil

  legal:
    known: directory.<who> ≠ Nil
    plausible: age = Nil or age <= 150

  changes:
    directory.<who>.age: age

  outputs:
    directory: UserDirectory

  claims:
    same_user: accepted implies output.directory.<who>.identity = who
    takes_the_age: accepted implies output.directory.<who>.age = age
    a_different_account: accepted and age ≠ directory.<who>.age implies
      output.directory.<who> ≠ directory.<who>
    others_untouched: accepted implies every k in User.identity:
      k ≠ who implies output.directory.<k> = directory.<k>

  examples:
    birthday:
      given:
        directory:
          - (acme, 7, 34)
          - (globex, 7, Nil)
        who: (acme, 7)
        age: 35
      accepted:
        directory:
          - (acme, 7, 35)
          - (globex, 7, Nil)

    implausible:
      given:
        directory:
          - (acme, 7, 34)
        who: (acme, 7)
        age: 200
      rejected: plausible

    nobody_there:
      given:
        directory:
          - (acme, 7, 34)
        who: (acme, 8)
        age: 200
      rejected: known, plausible
```

`same_user` and `a_different_account` together are Decision 22 at work: after the change the directory holds the same user, in a different account of them.

Each legality condition is there because the checker refuses the transition without it. Without `known`, the change has nowhere to go:

```text
  failed     obligation outputs belong to their types                      by solver
      not applicable (a change is to a part of something that is not there) when
        directory:
          (empty)
        who: (globex, 8365)
        age: 0
```

Without `plausible`, an attempted violation would be committed:

```text
  failed     obligation preserves UserDirectory.valid                      by solver
      does not hold when
        directory:
          (acme, 0, 0)
        who: (acme, 0)
        age: 151
```

With both, an implausible age is rejected and the directory is left as it was. That is the difference the design drew between a requirement and an observation: 200 cannot be recorded, while 130 can be and is remarked on.

```spec
concept UserDirectory.remove
  inputs:
    directory: UserDirectory
    who: User.identity

  legal:
    known: directory.<who> ≠ Nil

  changes:
    directory.<who>: Nil

  outputs:
    directory: UserDirectory

  claims:
    gone: accepted implies output.directory.<who> = Nil
    cannot_be_loaded: accepted implies load_user(output.directory, who).rejected
```

## Loading a user

```spec
concept load_user
  inputs:
    directory: UserDirectory
    who: User.identity

  legal:
    known: directory.<who> ≠ Nil

  changes:
    user: directory.<who>

  outputs:
    user: User

  claims:
    the_one_asked_for: accepted implies output.user.identity = who
    found_iff_known: accepted iff some u in directory: u.identity = who
    reports_high_age: accepted implies
      (observed.unusually_high_age iff output.user.age ≠ Nil and output.user.age > 120)

  examples:
    ordinary:
      given:
        directory:
          - (acme, 7, 34)
          - (acme, 9, 130)
          - (globex, 7, Nil)
        who: (acme, 7)
      accepted:
        user: (acme, 7, 34)
      observed: nothing

    very_old:
      given:
        directory: load_user.examples.ordinary.given.directory
        who: (acme, 9)
      accepted:
        user: (acme, 9, 130)
      observed: unusually_high_age

    no_age:
      given:
        directory: load_user.examples.ordinary.given.directory
        who: (globex, 7)
      accepted:
        user: (globex, 7, Nil)
      observed: nothing

    nobody_there:
      given:
        directory: load_user.examples.ordinary.given.directory
        who: (globex, 9)
      rejected: known
```

**Decision 25: an output that is not an input is given whole by a change.** `load_user` changes no state. Its output `user` has no earlier content to preserve, so one change must supply all of it. The value supplied is a `User or Nil`, and the output is a `User`: that the two agree whenever the load is accepted is the ordinary obligation that outputs belong to their types. A load that finds nobody is a rejection, by Decision 6, so no caller receives a `Nil` to forget to test.

**Decision 26: an observation is reported when a value is yielded.** Defining `unusually_high_age` causes nothing. Listing it under `observations` gives it a role: whenever a concept outputs a `User`, the condition is evaluated of that user. The outcome then carries `observed.unusually_high_age`, true exactly where the condition applies and holds. It never affects whether the concept is accepted. Being yielded as an output is the only activation so far: a schedule, a write, or reporting each member of an output directory would be others.

`explain` shows the three outcomes an observation can have:

```text
$ python3 -m llment explain examples/user-directory.md load_user very_old
  ...
  accepted
    user:
      (acme, 9, 130)

  observation  user.unusually_high_age     reported
```

For `ordinary` the last line reads `clear`, and for `no_age` it reads `does not apply`.

`reports_high_age` had to be written with `output.user.age ≠ Nil and` in front. Without it the claim is refused, since it would compare `Nil` with 120:

```text
  failed     claim      reports_high_age                                   by solver
      not applicable (a value is not a number) when
        directory:
          (acme, 0, Nil)
        who: (acme, 0)
```

## The directory as a system

```spec
concept user-directory
  initial: UserDirectory.empty
  transitions: UserDirectory.register, UserDirectory.set_age, UserDirectory.remove

  claims:
    always_valid: every d in reachable: d.valid
    ages_plausible: every d in reachable: every u in d: u.age = Nil or u.age <= 150
```

Both claims are proved by induction (Decision 18). The same proof, read for `load_user`, is the line `preserves User.valid` in the output below: from a valid directory, only valid users are loaded. Invalid data that arrives some other way, from storage that this specification does not govern, is the other circumstance the design named. It is not modelled here.

## What the checker reports

```text
User
  proved     obligation valid applies to every User                        by solver
  proved     claim      needs_an_age                                       by solver
  proved     claim      reported_yet_valid                                 by solver

UserDirectory
  proved     obligation valid applies to every UserDirectory               by solver

UserDirectory.register
  proved     obligation changes write distinct locations                   by solver
  proved     obligation outputs belong to their types                      by solver
  proved     obligation legality conditions apply to every input           by solver
  proved     obligation preserves UserDirectory.valid                      by solver
  proved     claim      registered                                         by solver
  proved     claim      refuses_a_taken_identity                           by solver
  proved     claim      others_untouched                                   by solver
  proved     claim      can_be_loaded                                      by solver
  checked    example    first                                                 1 case
  checked    example    same_id_in_another_tenant                             1 case
  checked    example    taken                                                 1 case

UserDirectory.set_age
  proved     obligation changes write distinct locations                   by solver
  proved     obligation outputs belong to their types                      by solver
  proved     obligation legality conditions apply to every input           by solver
  proved     obligation preserves UserDirectory.valid                      by solver
  proved     claim      same_user                                          by solver
  proved     claim      takes_the_age                                      by solver
  proved     claim      a_different_account                                by solver
  proved     claim      others_untouched                                   by solver
  checked    example    birthday                                              1 case
  checked    example    implausible                                           1 case
  checked    example    nobody_there                                          1 case

UserDirectory.remove
  proved     obligation changes write distinct locations                   by solver
  proved     obligation outputs belong to their types                      by solver
  proved     obligation legality conditions apply to every input           by solver
  proved     obligation preserves UserDirectory.valid                      by solver
  proved     claim      gone                                               by solver
  proved     claim      cannot_be_loaded                                   by solver

load_user
  proved     obligation changes write distinct locations                   by solver
  proved     obligation outputs belong to their types                      by solver
  proved     obligation legality conditions apply to every input           by solver
  proved     obligation preserves User.valid                               by solver
  proved     claim      the_one_asked_for                                  by solver
  proved     claim      found_iff_known                                    by solver
  proved     claim      reports_high_age                                   by solver
  checked    example    ordinary                                              1 case
  checked    example    very_old                                              1 case
  checked    example    no_age                                                1 case
  checked    example    nobody_there                                          1 case

user-directory
  proved     claim      always_valid                                    by induction
      holds initially and is preserved by UserDirectory.register, UserDirectory.set_age, UserDirectory.remove
  proved     claim      ages_plausible                                  by induction
      holds initially and is preserved by UserDirectory.register, UserDirectory.set_age, UserDirectory.remove

35 proved, 10 checked
```

## How it is proved

Nothing above was enumerated. Three additions to the symbolic engine carry the proofs:

- **A value of several shapes.** An arbitrary `Count or Nil` is a number under one condition and `Nil` under its opposite. Using it as a number records the need that it is one, and the proof must discharge that need (Decision 19).
- **A directory as a rule.** An arbitrary directory is a pair of unknown functions of the key: whether a member is there, and what its other fields are. Its identity fields are the key itself, which is what makes Decision 23 hold by construction. A change yields a new rule that answers differently at one key.
- **Quantifiers the solver keeps.** `every k in User.identity`, `every u in d` and the equality of two directories cannot be unfolded into cases. They become quantified formulas, and Z3 instantiates them.

A counterexample shows only the members of a directory that the specification looked at or the solver chose; an arbitrary directory may have others.

## Notation added

- **`e applies`** is a condition, binding like a comparison.
- **`(a, b)` is a record in any expression**, so a key can be written in place: `directory.<(acme, 7)>`.
- **`identity:`** lists fields, nested or separated by commas. **`observations:`** lists conditions as `- name`.
- **`is: Directory`** takes `of:`, the type of its members. A directory is written as one `- member` line each, or `[]` when empty.
- **An example may say `observed:`**, followed by the observations reported, or `nothing`.

## What is trusted, and what is open

`Directory` joins the foundation concepts: its meaning is the interpreter's code, in both engines. With quantifiers in play the solver may fail to answer, which is reported `unresolved`; it has not happened in this document. Unlike the game, nothing here is checked a second way, because no case can be enumerated. The examples run on actual values, which checks the two engines against each other only at those points.

Open, from this domain:

- **Scoped identity.** `tenant:` over `id` is read as a composite key. Whether `directory.<acme>` should be that tenant's users, a directory in its own right, is not decided.
- **Activation of observations.** Only being yielded activates one. Repeated reporting, schedules, and observing what a transition writes are untouched.
- **Invalid data that already exists.** Every transition here starts from a valid directory. Data read from outside, and what quarantine or repair would mean, need a boundary this specification does not have.
- **Unordered legality.** Each legality condition must apply on its own. A condition about `directory.<who>.age` would have to repeat `directory.<who> ≠ Nil and`. Letting later conditions rely on earlier ones would make their order meaningful.
- **Establishing an output.** `changes: user: …` reads oddly for something that changes nothing. A section of its own may be clearer.
- **Counting.** `count` and `those` over a directory are not supported by the solver, so nothing can yet be said about how many users a tenant has.
- **What a realization must be shown to satisfy** is taken up in [realization](realization.md).
