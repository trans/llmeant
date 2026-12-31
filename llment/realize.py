"""Show that a realization agrees with its specification.

A realization is ordinary code. A table, `REALIZES`, binds names of the
specification to it:

    a data concept                 a representation: `represent(value)` gives
                                   one, `abstract(representation)` says which
                                   value it stands for
    a transition or a sequence     a function of its inputs, by name
    a view                         a function returning what it establishes
    Concept.name, a named value    a function of no arguments that makes it
    Concept.name, a derived fact   a function of a value, and of its index

Values cross as plain data: a symbol is a string, Nil is None, a record is a
dict by field name, a grid or map is a dict by key (a record used as a key is
the tuple of its fields), a directory or list is a list. An input or output
whose concept has a representation crosses in that representation instead.

A function accepts by returning: its one output, a dict of several, or
nothing where its outputs are inputs it changed in place. It rejects by
raising something whose `failed` names every condition that fails. It reports
an observation by calling `report(name)`, if it takes a `report` argument.

The specification is run on the same inputs and the two must agree. Claims
are not looked at: they were proved of the specification, and hold of
anything that agrees with it.

Verdicts are those of `check`: `proved` where every valid input was tried,
`checked` where they have no bound and a number of generated ones were.
"""
import importlib.util
import inspect
import random
import re
from collections import Counter
from itertools import product
from textwrap import indent

from .check import Result, show_env
from .core import (
    NIL, NILT, BoolT, CountT, DirT, EnumT, GridT, Inapplicable, IntT, ListT, RangeT, RecordT, SetT,
    TypeFailure, UnionT, WriteConflict, show_fields,
)
from .syntax import SpecError

LIMIT = 500_000  # the most cases that are tried one by one

ACCEPTS = "accepts and rejects as specified"
OUTPUTS = "outputs are those specified"
REST = "leaves the rest as it was"
REPORTS = "reports the observations specified"
DUTIES = (ACCEPTS, OUTPUTS, REST, REPORTS)


class NotAValue(Exception):
    """Something a realization returned or holds is not a value of the type expected."""


class Unspecified(Exception):
    """The specification gives no outcome for these inputs."""


class Disagreement(Exception):
    """A guarded call did something other than the specification says."""


# --- plain data ----------------------------------------------------------

def plain(t, v):
    """A value as it is handed to a realization."""
    if isinstance(v, str) and v == NIL:
        return None
    if isinstance(t, UnionT):
        return plain(next(p for p in t.parts if p.contains(v)), v)
    if isinstance(t, RecordT):
        return {n: plain(ft, x) for (n, ft), x in zip(t.fields, v)}
    if isinstance(t, GridT):
        return {as_key(t.positions, k): plain(t.cell, v[i]) for k, i in t.index.items()}
    if isinstance(t, DirT):
        return [plain(t.elem, m) for m in sorted(v, key=repr)]
    if isinstance(t, ListT):
        return [plain(t.elem, x) for x in v]
    if isinstance(t, SetT):
        return {as_key(t.elem, x) for x in v}
    return v


def as_key(t, v):
    if isinstance(v, str) and v == NIL:
        return None
    if isinstance(t, UnionT):
        return as_key(next(p for p in t.parts if p.contains(v)), v)
    if isinstance(t, RecordT):
        return tuple(as_key(ft, x) for (_, ft), x in zip(t.fields, v))
    return v


def unplain(t, x, key=False):
    """The value that plain data from a realization stands for."""
    bad = NotAValue(f"{x!r} is not a {t}")
    if isinstance(t, UnionT):
        for p in t.parts:
            try:
                return unplain(p, x, key)
            except NotAValue:
                pass
        raise bad
    if x is None:
        if t.contains(NIL):
            return NIL
        raise bad
    if isinstance(t, RecordT):
        if key:
            if not isinstance(x, tuple) or len(x) != len(t.fields):
                raise bad
            return tuple(unplain(ft, y, True) for (_, ft), y in zip(t.fields, x))
        if not isinstance(x, dict) or set(x) != set(t.names):
            raise bad
        return tuple(unplain(ft, x[n]) for n, ft in t.fields)
    if isinstance(t, GridT):
        if not isinstance(x, dict) or len(x) != t.size:
            raise bad
        try:
            return tuple(unplain(t.cell, x[as_key(t.positions, k)]) for k in t.index)
        except KeyError:
            raise bad
    if isinstance(t, DirT):
        if not isinstance(x, (list, tuple, set, frozenset)):
            raise bad
        members = frozenset(unplain(t.elem, m) for m in x)
        if len(members) != len(x) or not t.contains(members):
            raise NotAValue(f"two members of a {t} share an identity")
        return members
    if isinstance(t, ListT):
        if not isinstance(x, (list, tuple)):
            raise bad
        return tuple(unplain(t.elem, y) for y in x)
    if isinstance(t, SetT):
        if not isinstance(x, (list, tuple, set, frozenset)):
            raise bad
        return frozenset(unplain(t.elem, y, True) for y in x)
    if not t.contains(x):
        raise bad
    return x


def size(t):
    """How many values a type has, or None where it has no bound."""
    if isinstance(t, EnumT):
        return len(t.symbols)
    if isinstance(t, BoolT):
        return 2
    if isinstance(t, RangeT):
        return t.hi - t.lo + 1
    if isinstance(t, UnionT):
        parts = [size(p) for p in t.parts]
        return None if None in parts else sum(parts)
    if isinstance(t, RecordT):
        n = 1
        for _, ft in t.fields:
            s = size(ft)
            if s is None:
                return None
            n *= s
        return n
    if isinstance(t, GridT):
        s = size(t.cell)
        return None if s is None else s ** t.size
    return None


# --- cases ---------------------------------------------------------------

class Cases:
    """Valid values and inputs: all of them where they can be listed, generated where not.

    Generated numbers are those the specification writes, and their
    neighbours, since those are where its conditions change. A generated
    value often repeats an earlier part of the same case, so that an identity
    asked for is often one that is there.
    """
    def __init__(self, program, seed=0):
        self.rng = random.Random(seed)
        numbers = {0, 1, 2}

        def walk(node):
            for m in re.finditer(r"(?<![\w.])\d+(?![\w.])", node.text):
                n = int(m.group())
                numbers.update((n - 1, n, n + 1))
            for c in node.children:
                walk(c)
        for c in program.concepts.values():
            walk(c.node)
        self.numbers = sorted(n for n in numbers if n >= 0)
        self._valid = {}
        self.fresh()

    def fresh(self):
        self.seen_numbers, self.seen_records = [], []

    @staticmethod
    def is_valid(t, v):
        c = t.concept
        return c is None or c.kind != "data" or not c.has_valid or c.eval_fact("valid", v)

    def all_valid(self, t):
        """Every valid value of a type, or None where they cannot be listed."""
        if t not in self._valid:
            n = size(t)
            self._valid[t] = None if n is None or n > LIMIT else [v for v in t.all() if self.is_valid(t, v)]
        return self._valid[t]

    def note(self, t, v):
        """Remember the parts of a value, to be repeated later in the same case."""
        if isinstance(t, UnionT):
            t = next((p for p in t.parts if p.contains(v)), t)
        if isinstance(t, RecordT):
            self.seen_records.append(dict(zip(t.names, zip([ft for _, ft in t.fields], v))))
            for (_, ft), x in zip(t.fields, v):
                self.note(ft, x)
        elif isinstance(t, (DirT, ListT)):
            for m in v:
                self.note(t.elem, m)
        elif isinstance(t, IntT) and not isinstance(t, RangeT):
            self.seen_numbers.append(v)

    def value(self, t):
        """One valid value of a type."""
        listed = self.all_valid(t)
        if listed is not None:
            if not listed:
                raise SpecError(f"{t} has no valid value")
            v = self.rng.choice(listed)
        else:
            for _ in range(500):
                v = self.draw(t)
                if self.is_valid(t, v):
                    break
            else:
                raise SpecError(f"could not generate a valid {t}")
        self.note(t, v)
        return v

    def draw(self, t):
        rng = self.rng
        if isinstance(t, UnionT):
            return self.value(rng.choice(t.parts))
        if isinstance(t, RecordT):
            like = [r for r in self.seen_records
                    if all(n in r and r[n][0] is ft for n, ft in t.fields)]
            if like and rng.random() < 0.5:
                r = rng.choice(like)
                return tuple(r[n][1] for n in t.names)
            return tuple(self.value(ft) for _, ft in t.fields)
        if isinstance(t, GridT):
            return tuple(self.value(t.cell) for _ in range(t.size))
        if isinstance(t, DirT):
            members = {}
            for _ in range(rng.choice((0, 1, 1, 2, 2, 3, 4))):
                m = self.value(t.elem)
                members[t.key_of(m)] = m
            return frozenset(members.values())
        if isinstance(t, ListT):
            return tuple(self.value(t.elem) for _ in range(rng.randint(0, 10)))
        if isinstance(t, SetT):
            return frozenset(self.value(t.elem) for _ in range(rng.randint(0, 4)))
        if isinstance(t, IntT):
            if self.seen_numbers and rng.random() < 0.5:
                return rng.choice(self.seen_numbers)
            n = rng.choice(self.numbers)
            return n if isinstance(t, CountT) or rng.random() < 0.5 else -n
        raise SpecError(f"cannot generate a {t}")

    def inputs(self, c, n, fixed=None):
        """(cases, whether they are every case): inputs of c that are valid and meet `requires`."""
        c.prepare()
        fixed = fixed or {}
        open_ = [(name, t) for name, t in c.inputs if name not in fixed]
        domains = [self.all_valid(t) for _, t in open_]
        requires = [f for _, f in c.requires]
        total = 1
        for d in domains:
            total = None if d is None or total is None else total * len(d)
        if total is not None and total <= LIMIT:
            def every():
                for combo in product(*domains):
                    env = dict(fixed)
                    env.update(zip([name for name, _ in open_], combo))
                    if all(f(env) for f in requires):
                        yield env
            return every(), True

        def some():
            made = tries = 0
            while made < n:
                tries += 1
                if tries > 50 * n + 1000:
                    raise SpecError(f"could not generate inputs of {c.name} that meet 'requires'")
                env = self.one(c, fixed)
                if env is not None:
                    made += 1
                    yield env
        return some(), False

    def one(self, c, fixed=None):
        """One generated case of c, or None if this draw does not meet `requires`."""
        c.prepare()
        self.fresh()
        env = dict(fixed or {})
        for name, t in c.inputs:
            if name in env:
                self.note(t, env[name])
        for name, t in c.inputs:
            if name not in env:
                env[name] = self.value(t)
        return env if all(f(env) for _, f in c.requires) else None


# --- a realization -------------------------------------------------------

def load(path):
    """The module at a path, which must have a REALIZES table."""
    spec = importlib.util.spec_from_file_location("realization", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    if not isinstance(getattr(module, "REALIZES", None), dict):
        raise SpecError(f"{path} has no REALIZES table")
    return module


def py(name):
    return name.replace("-", "_")


class Step:
    """One application, by the specification and by the realization."""
    def __init__(self, spec, held):
        self.spec, self.held = spec, held
        self.returned = self.error = None
        self.problems = {}  # duty -> None where it held, (headline, more) where it did not

    @property
    def wrong(self):
        return [(d, p) for d, p in self.problems.items() if p is not None]


class Tally:
    def __init__(self, concept, name, kind="agreement"):
        self.result = Result(concept.name, kind, name, "proved")
        self.open = True

    def held(self):
        if self.open:
            self.result.cases += 1

    def fail(self, detail, verdict="failed"):
        if self.open:
            self.result.verdict, self.result.detail, self.open = verdict, detail, False

    def close(self, out, every, note=""):
        r = self.result
        if self.open:
            if not r.cases:
                return
            r.verdict, r.detail = ("proved" if every else "checked"), note
        out.append(r)


def outcome_text(accepted, failed=()):
    return "accepted" if accepted else "rejected (" + ", ".join(failed) + ")"


class Realization:
    def __init__(self, program, binding, cases=2000, seed=0):
        self.program, self.n = program, cases
        self.cases = Cases(program, seed)
        self.reps, self.ops, self.members = {}, {}, {}
        for key, thing in binding.items():
            c = program.concepts.get(key)
            if c is not None and c.kind == "data":
                if not (hasattr(thing, "represent") and hasattr(thing, "abstract")):
                    raise SpecError(f"{key} is a data concept: it is bound to something with 'represent' and 'abstract'")
                self.reps[key] = thing
            elif c is not None and c.kind == "system":
                raise SpecError(f"{key} is a system: bind its initial value and its transitions")
            elif c is not None:
                self.ops[key] = thing
            else:
                owner, _, name = key.rpartition(".")
                c = program.concepts.get(owner)
                named = c is not None and c.kind == "data" and c.named.get(name, ("",))[0] == "values"
                if not named and not (c is not None and c.kind == "data" and name in c._derived_nodes()):
                    raise SpecError(f"the realization binds '{key}', which the specification does not define")
                self.members[key] = (c, name, thing, named)
            if not (c.kind == "data" and key in self.reps) and not callable(thing):
                raise SpecError(f"'{key}' is bound to something that cannot be called")

    @classmethod
    def from_file(cls, program, path, **options):
        return cls(program, load(path).REALIZES, **options)

    def rep(self, t):
        return self.reps.get(t.concept.name) if t.concept is not None else None

    def enter(self, t, v):
        """A value as the realization is given it."""
        r, p = self.rep(t), plain(t, v)
        return r.represent(p) if r else p

    def leave(self, t, x):
        """The value that something the realization holds or returned stands for."""
        r = self.rep(t)
        try:
            return unplain(t, r.abstract(x) if r else x)
        except NotAValue:
            raise
        except Exception as e:
            raise NotAValue(f"abstract raised {type(e).__name__}: {e}")

    # one application

    def step(self, c, values, held=None, report=None):
        """Apply c to `values` in the specification and in the realization, and compare.

        `held` is what the realization is handed, where that is not simply
        the values represented: a state it reached by its own steps.
        """
        c.prepare()
        fn = self.ops[c.name]
        outs = dict(c.outputs)
        held = dict(held) if held is not None else {}
        for n, t in c.inputs:
            if n not in held:
                held[n] = self.enter(t, values[n])
        try:
            spec = c.run(dict(values))
        except (WriteConflict, Inapplicable, TypeFailure, KeyError) as e:
            raise Unspecified(str(e))
        s = Step(spec, held)
        P, reported = s.problems, []

        def note(name):
            reported.append(name)
            if report is not None:
                report(name)
        args = {py(n): held[n] for n, _ in c.inputs}
        if "report" in inspect.signature(fn).parameters:
            args["report"] = note
        try:
            s.returned = fn(**args)
        except Exception as e:
            s.error = e
        if s.error is not None and not hasattr(s.error, "failed"):
            P[ACCEPTS] = (f"the realization raised {type(s.error).__name__}: {s.error}", "")
            return s
        accepted = s.error is None
        failed = () if accepted else tuple(s.error.failed)
        specified = outcome_text(spec["accepted"], spec["rejected"])
        if "at" in spec:
            specified += f" at step {spec['at']}"
            if not accepted and getattr(s.error, "at", None) != spec["at"]:
                failed += (f"at step {getattr(s.error, 'at', None)}",)
        if accepted != spec["accepted"] or sorted(failed) != sorted(spec["rejected"]):
            P[ACCEPTS] = (f"specified {specified}, realized {outcome_text(accepted, failed)}", "")
            return s
        P[ACCEPTS] = None
        try:
            after = {n: self.leave(t, held[n]) for n, t in c.inputs if self.rep(t)}
        except NotAValue as e:
            P[REST] = (f"what the realization holds afterwards is not a value ({e})", "")
            return s
        if not accepted:
            before = dict(values, **spec.get("state", {}))
            changed = [n for n in after if after[n] != before[n]]
            if after:
                P[REST] = self.differs(c.inputs, changed, before, after, "is changed by a rejection") if changed else None
            return s
        got = {}
        for n, t in c.outputs:
            if s.returned is None:
                if n not in after:
                    P[OUTPUTS] = (f"nothing is returned for '{n}'", "")
                    return s
                got[n] = after[n]
                continue
            piece = s.returned
            if len(c.outputs) > 1:
                if not isinstance(piece, dict) or n not in piece:
                    P[OUTPUTS] = (f"nothing is returned for '{n}'", "")
                    return s
                piece = piece[n]
            try:
                got[n] = self.leave(t, piece)
            except NotAValue as e:
                P[OUTPUTS] = (f"what is returned for '{n}' is not a value ({e})", "")
                return s
            if n in held:
                held[n] = piece
        wrong = [n for n in outs if got[n] != spec["output"][n]]
        P[OUTPUTS] = self.differs(c.outputs, wrong, spec["output"], got, "differs") if wrong else None
        kept = [n for n in after if n not in outs]
        changed = [n for n in kept if after[n] != values[n]]
        if kept:
            P[REST] = self.differs(c.inputs, changed, values, after, "is changed, and is not an output") if changed else None
        if c.kind == "transition" and c.observing():
            want = sorted(o for o, yes in spec["observed"].items() if yes)
            P[REPORTS] = None if sorted(reported) == want else (
                f"specified {', '.join(want) or 'nothing'}, realized {', '.join(sorted(reported)) or 'nothing'}", "")
        return s

    @staticmethod
    def differs(signature, names, specified, realized, how):
        types = dict(signature)
        def show(source):
            return indent(show_fields([(n, types[n], source[n]) for n in names]), "  ")
        return (f"{', '.join(names)} {how}", f"\nspecified\n{show(specified)}\nrealized\n{show(realized)}")

    @staticmethod
    def detail(c, values, problem, before=""):
        headline, more = problem
        return f"{before}{headline} when\n{indent(show_env(c, values), '  ')}{more}"

    # everything

    def check(self, only=None):
        """Settle everything bound, or only what belongs to the concepts named."""
        out = []
        for c in self.program.concepts.values():
            if only is not None and c.name not in only:
                continue
            try:
                if c.kind == "data":
                    self.check_data(c, out)
                elif c.kind == "system":
                    self.check_system(c, out)
                elif c.name in self.ops:
                    (self.check_view if c.kind == "view" else self.check_op)(c, out)
            except SpecError as e:
                out.append(Result(c.name, "agreement", "could be tried", "unresolved", detail=str(e)))
        return out

    def unrealized(self):
        """Behaviour the specification defines and the realization does not bind."""
        missing = []
        for c in self.program.concepts.values():
            if c.kind in ("transition", "sequence", "view") and c.name not in self.ops:
                missing.append(c.name)
            elif c.kind == "system" and self.start(c) is None:
                missing.append(c.name)
        return missing

    def values_of(self, t):
        listed = self.cases.all_valid(t)
        if listed is not None:
            return listed, True

        def some():
            for _ in range(self.n):
                self.cases.fresh()
                yield self.cases.value(t)
        return some(), False

    def check_data(self, c, out):
        if not c.describes_values:
            return
        t = c.type
        if c.name in self.reps:
            tally = Tally(c, "abstract undoes represent")
            values, every = self.values_of(t)
            for v in values:
                try:
                    back = self.leave(t, self.enter(t, v))
                except NotAValue as e:
                    tally.fail(f"{e} for\n{indent(t.show(v), '  ')}")
                    break
                if back == v:
                    tally.held()
                else:
                    tally.fail(f"a value comes back as another\ngiven\n{indent(t.show(v), '  ')}\nreturned\n{indent(t.show(back), '  ')}")
                    break
            tally.close(out, every)
        for key, (owner, name, fn, named) in self.members.items():
            if owner is not c:
                continue
            if named:
                tally = Tally(c, f"{name} is the value specified")
                try:
                    made = self.leave(t, fn())
                    if made == c.named_value(name)[0]:
                        tally.held()
                    else:
                        tally.fail(f"it is\n{indent(t.show(made), '  ')}")
                except NotAValue as e:
                    tally.fail(str(e))
                tally.close(out, True)
                continue
            d = c.fact(name)
            tally = Tally(c, f"{name} is the fact specified")
            values, every = self.values_of(t)
            index = [None]
            if d["param"]:
                index = self.cases.all_valid(d["param"][1])
                if index is None:
                    raise SpecError(f"the index of {c.name}.{name} cannot be listed")
            for v in values:
                for arg in index:
                    try:
                        want = c.eval_fact(name, v, arg)
                    except Inapplicable:
                        continue
                    args = [self.enter(t, v)] + ([plain(d["param"][1], arg)] if d["param"] else [])
                    where = t.show(v) + (f"\nat {d['param'][1].show(arg)}" if d["param"] else "")
                    try:
                        got = unplain(d["type"], fn(*args))
                    except NotAValue as e:
                        tally.fail(f"{e} for\n{indent(where, '  ')}")
                        continue
                    if got == want:
                        tally.held()
                    else:
                        tally.fail(f"specified {d['type'].show(want)}, realized {d['type'].show(got)} for\n{indent(where, '  ')}")
            tally.close(out, every)

    def check_op(self, c, out):
        cases, every = self.cases.inputs(c, self.n)
        tallies = {d: Tally(c, d) for d in DUTIES}
        ways = Counter()
        for env in cases:
            try:
                s = self.step(c, env)
            except Unspecified as e:
                for tally in tallies.values():
                    tally.fail(f"the specification gives no outcome ({e}) when\n{indent(show_env(c, env), '  ')}", "unresolved")
                break
            ways[s.spec["rejected"]] += 1
            for duty, problem in s.problems.items():
                if problem is None:
                    tallies[duty].held()
                else:
                    tallies[duty].fail(self.detail(c, env, problem))
        accepted, rejected = ways.pop((), 0), sum(ways.values())
        note = f"{accepted:,} accepted, {rejected:,} rejected"
        if ways:
            note += f" in {len(ways)} way{'s' if len(ways) > 1 else ''}"
        for duty in DUTIES:
            tallies[duty].close(out, every, note if duty == ACCEPTS else "")
        self.check_examples(c, out)

    def check_examples(self, c, out):
        for name in c.example_nodes:
            tally = Tally(c, name, "example")
            try:
                record = c.example(name)
                if c.kind == "view":
                    problem = self.view_problem(c, record["given"], record["output"])
                    wrong = [("", problem)] if problem else []
                else:
                    wrong = self.step(c, record["given"]).wrong
                if wrong:
                    tally.fail(self.detail(c, record["given"], wrong[0][1]))
                else:
                    tally.held()
            except (SpecError, Unspecified) as e:
                tally.fail(str(e), "unresolved")
            tally.close(out, False)

    def view_problem(self, c, env, want):
        fn = self.ops[c.name]
        types = dict(c.establishes)
        try:
            made = fn(**{py(n): self.enter(t, env[n]) for n, t in c.inputs})
            got = {d: unplain(t, made[d]) for d, t in c.establishes}
        except NotAValue as e:
            return (str(e), "")
        except Exception as e:
            return (f"the realization raised {type(e).__name__}: {e}", "")
        wrong = [d for d in types if got[d] != want[d]]
        return self.differs(c.establishes, wrong, want, got, "differs") if wrong else None

    def check_view(self, c, out):
        cases, every = self.cases.inputs(c, self.n)
        tally = Tally(c, "establishes what the rules establish")
        for env in cases:
            view, problems = c.resolve(env)
            if problems:
                tally.fail(f"the specification settles nothing ({problems[0]}) when\n{indent(show_env(c, env), '  ')}", "unresolved")
                break
            problem = self.view_problem(c, env, {d: v for d, (v, _) in view.items()})
            if problem is None:
                tally.held()
            else:
                tally.fail(self.detail(c, env, problem))
        tally.close(out, every)
        self.check_examples(c, out)

    # systems: the realization's own states, reached by its own steps

    def start(self, c):
        """What makes the realization's initial state, if every part of the system is bound."""
        initial, t, moves = c.system()
        if any(m.name not in self.ops for m, _ in moves):
            return None
        for owner, name, fn, named in self.members.values():
            if named and owner is t.concept and owner.named_value(name)[0] == initial:
                return fn
        return None

    def advance(self, m, state_name, held, env):
        """The realization's next state, unchecked: used to reach a state again."""
        m.prepare()
        fn = self.ops[m.name]
        args = {py(n): held if n == state_name else self.enter(t, env[n]) for n, t in m.inputs}
        if "report" in inspect.signature(fn).parameters:
            args["report"] = lambda name: None
        r = fn(**args)
        if r is None:
            return held
        return r[state_name] if len(m.outputs) > 1 else r

    def check_system(self, c, out):
        start = self.start(c)
        if start is None:
            return
        initial, t, moves = c.system()
        try:
            first = self.leave(t, start())
        except NotAValue as e:
            first = e
        listable = self.cases.all_valid(t) is not None and all(
            self.cases.all_valid(it) is not None for m, s in moves for n, it in m.signature()[0] if n != s)
        tally = Tally(c, "every reachable state is reached as specified" if listable
                      else "walks from the initial state stay in step")
        if first != initial:
            tally.fail(f"the realization does not start in the initial state: {first}"
                       if isinstance(first, NotAValue) else
                       f"the realization starts in\n{indent(t.show(first), '  ')}")
            tally.close(out, listable)
            return
        try:
            note = self.explore(tally, start, initial, moves) if listable else self.walk(tally, start, initial, t, moves)
        except Unspecified as e:
            tally.fail(f"the specification gives no outcome ({e})", "unresolved")
            note = ""
        tally.close(out, listable, note)

    def explore(self, tally, start, initial, moves):
        """Every reachable state, each reached by replaying the realization's own steps."""
        seen, frontier, steps = {initial}, [(initial, ())], 0
        while frontier and tally.open:
            state, path = frontier.pop()
            for m, state_name in moves:
                for env in self.cases.inputs(m, 0, {state_name: state})[0]:
                    held = start()
                    for pm, pn, penv in path:
                        held = self.advance(pm, pn, held, penv)
                    s = self.step(m, env, {state_name: held})
                    steps += 1
                    if s.wrong:
                        tally.fail(self.detail(m, env, s.wrong[0][1], f"after {len(path)} steps, {m.name}: "))
                        return ""
                    new = s.spec.get(state_name) if s.spec["accepted"] else None
                    if new is not None and new not in seen:
                        seen.add(new)
                        frontier.append((new, path + ((m, state_name, env),)))
        tally.result.cases = len(seen)
        return f"{len(seen):,} states and {steps:,} steps from them, each state reached by the realization's own steps"

    def walk(self, tally, start, initial, t, moves, length=40):
        """Generated walks: the realization's state is never set from outside."""
        walks = max(1, self.n // length)
        accepted = 0
        for _ in range(walks):
            held, state = start(), initial
            for i in range(length):
                m, state_name = self.cases.rng.choice(moves)
                env = self.cases.one(m, {state_name: state})
                if env is None:
                    continue
                s = self.step(m, env, {state_name: held})
                if s.wrong:
                    tally.fail(self.detail(m, env, s.wrong[0][1], f"after {i} steps, {m.name}: "))
                    return ""
                tally.held()
                if s.spec["accepted"]:
                    accepted += 1
                    held, state = s.held[state_name], s.spec[state_name]
        return f"{walks:,} walks of {length} steps, {accepted:,} of them accepted"

    # in use

    def guard(self, name):
        """The realization of a transition, with every call compared to the specification.

        Where nothing was proved, this is what remains: a disagreement is
        caught when it happens. It costs an `abstract` before and after.
        """
        c, fn = self.program.concepts[name], self.ops[name]
        c.prepare()
        signature = inspect.signature(fn)

        def guarded(*args, **kwargs):
            given = signature.bind(*args, **kwargs).arguments
            held = {n: given[py(n)] for n, _ in c.inputs}
            try:
                values = {n: self.leave(t, held[n]) for n, t in c.inputs}
            except NotAValue as e:
                raise Unspecified(f"{name} is given something that is not a value: {e}")
            for n, t in c.inputs:
                if not self.cases.is_valid(t, values[n]):
                    raise Unspecified(f"{name} is given a '{n}' that is not a valid {t}")
            for label, f in c.requires:
                if not f(values):
                    raise Unspecified(f"{name} is given inputs that do not meet '{label}'")
            s = self.step(c, values, held, given.get("report"))
            if s.wrong:
                raise Disagreement(f"{name}: " + self.detail(c, values, s.wrong[0][1]))
            if s.error is not None:
                raise s.error
            return s.returned
        return guarded


# --- what a realization is asked for -------------------------------------

def shape(t, top=False):
    """How values of a type are written as plain data."""
    if t.concept is not None and not top:
        return t.concept.name
    if not top and str(t).endswith(".identity"):
        return str(t)
    if t is NILT:
        return "None"
    if isinstance(t, EnumT):
        return " | ".join("None" if s == NIL else f'"{s}"' for s in t.symbols)
    if isinstance(t, UnionT):
        return " | ".join(shape(p) for p in t.parts)
    if isinstance(t, RangeT):
        return f"{t.lo}..{t.hi}"
    if isinstance(t, CountT):
        return "Count"
    if isinstance(t, IntT):
        return "an integer"
    if isinstance(t, BoolT):
        return "True | False"
    if isinstance(t, RecordT):
        return "{" + ", ".join(f'"{n}": {shape(ft)}' for n, ft in t.fields) + "}"
    if isinstance(t, GridT):
        k = t.positions
        key = "(" + ", ".join(k.names) + ")" if isinstance(k, RecordT) else shape(k)
        return "{" + f"{key}: {shape(t.cell)}" + "}" + (", an entry for every key" if top else "")
    if isinstance(t, DirT):
        return f"[{shape(t.elem)}, …]" + (", at most one for each identity" if top else "")
    if isinstance(t, ListT):
        return f"[{shape(t.elem)}, …]"
    if isinstance(t, SetT):
        return "{" + shape(t.elem) + ", …}"
    return str(t)


def contract(program):
    """What a realization of the program is handed, and what it must do with it."""
    lines = ["Values cross to and from a realization as plain data:", ""]
    data = [c for c in program.concepts.values() if c.kind == "data" and c.describes_values]
    rows = []
    for c in data:
        rows.append((c.name, shape(c.type, top=True)))
        if c.identity_fields and isinstance(c.identity_type, RecordT):
            rows.append((c.name + ".identity", shape(c.identity_type, top=True)))
    width = max([len(n) for n, _ in rows] + [0]) + 2
    lines += [f"  {n:<{width}}{s}" for n, s in rows]
    lines += ["", "A Count is an integer, 0 or more. Nil is None.", "",
              "A data concept may be bound to a representation instead. It gives",
              "represent(value) and abstract(representation), and abstract must undo",
              "represent for every valid value. Then inputs and outputs of that concept",
              "cross in the representation.", "",
              "These may be bound as well, and must then give what is specified:", ""]
    for c in data:
        can = [f"{c.name}.{n}()" for n, (section, _) in c.named.items() if section == "values"]
        for n, (_, param) in c._derived_nodes().items():
            can.append(f"{c.name}.{n}(value{', ' + param[0] if param else ''})")
        lines += [f"  {x}" for x in can]
    for c in program.concepts.values():
        if c.kind not in ("transition", "sequence", "view"):
            continue
        c.prepare()
        lines += ["", f"{c.name}({', '.join(py(n) for n, _ in c.inputs)})"]
        for i, (n, t) in enumerate(c.inputs):
            valid = ", valid" if t.concept is not None and t.concept.kind == "data" and t.concept.has_valid else ""
            lines.append(f"  {'given' if i == 0 else '':<10}{n}: {shape(t)}{valid}")
        if c.requires:
            lines.append(f"  {'':<10}meeting {', '.join(n for n, _ in c.requires)}")
        if c.kind == "view":
            for i, (n, t) in enumerate(c.establishes):
                lines.append(f"  {'returns' if i == 0 else '':<10}{n}: {shape(t)}")
            continue
        ins = dict(c.inputs)
        for i, (n, t) in enumerate(c.outputs):
            how = "returned, or changed in place" if n in ins else "returned"
            lines.append(f"  {'accepted' if i == 0 else '':<10}{n}: {shape(t)}, {how}")
        names = [n for n, _ in getattr(c, "legal", [])]
        applied = c.kind == "sequence" or any(a for *_, a in getattr(c, "changes", []))
        why = []
        if names:
            why.append("naming every one that fails of " + ", ".join(names))
        if applied:
            why.append("as the transitions it applies reject")
        if why:
            lines.append(f"  {'rejected':<10}by raising something whose .failed is a list, {'; '.join(why)}")
            lines.append(f"  {'':<10}and then nothing is changed" if c.kind == "transition"
                         else f"  {'':<10}with .at the step, and the state left as the steps before it made it")
        else:
            lines.append(f"  {'rejected':<10}never")
        if c.kind == "transition":
            for n, _, o in c.observing():
                lines.append(f"  {'reports':<10}{o} of {n}, by calling report(\"{o}\") where it applies and holds")
    return "\n".join(lines)
