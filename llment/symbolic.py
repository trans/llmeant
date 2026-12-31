"""Symbolic evaluation, for proof by an SMT solver.

The same compiled specification runs on symbolic values: a record or grid
is still a tuple, but its leaves may be solver terms standing for every
value at once. Values stay ordinary Python data wherever they are known,
so quantifiers over declared finite domains unfold into plain formulas.

An expression that exists only under a condition (a transition's output,
a location given by a computed index) records that condition as a need.
A proof must discharge its needs: this is how "not applicable" is kept
from passing silently.

A value that may be one of several shapes (a number or Nil, a member or
Nil) is a Variant. A directory whose members are not all known is a Table:
a rule giving the member, or Nil, at any key. Quantifying over its members,
or over an unbounded type, produces a quantified formula.
"""
from .core import (
    NIL, AnyT, BoolT, CountT, DirT, EnumT, GridT, Inapplicable, IntT, RangeT, RecordT, TypeDomain,
    Unbounded, UnionT, Unsupported,
)

try:
    import z3
except ImportError:  # the solver is optional; enumeration works without it
    z3 = None

_MISSING = object()


class Guarded:
    """A value that exists only when `cond` holds."""
    def __init__(self, cond, value):
        self.cond, self.value = cond, value


class Variant:
    """One of several values of different shapes, each under its condition.
    The conditions exclude one another and together cover every case."""
    def __init__(self, alts):
        self.alts = alts


class Table:
    """A directory given by a rule: `at(key)` is the member there, or Nil."""
    def __init__(self, t, at):
        self.t, self.at = t, at


class Needs(list):
    """Conditions a proof must discharge, with the reason each is needed."""
    def __init__(self, items=(), why=()):
        list.__init__(self, items)
        self.why = list(why)


class Symbolic:
    name = "solver"
    _count = 0

    def __init__(self, program):
        if z3 is None:
            raise Unsupported("needs the z3 solver (pip install z3-solver)")
        Symbolic._count += 1
        names = sorted(program.symbols)
        self.sort, constants = z3.EnumSort(f"Symbol{Symbolic._count}", names)
        self.symbol = dict(zip(names, constants))
        self.program = program
        self.reset()

    def reset(self):
        self.path, self.needs = [], []
        self.keys, self.depth = [], 0   # directory keys looked at, for showing a counterexample
        self.tables = []                # (type, the function saying what is present) of each arbitrary directory
        self.legal_needs = []

    def take_needs(self):
        """The conditions recorded since the last call, each as one formula."""
        needs, self.needs = self.needs, []
        return Needs([self.or_v(self.not_v(self.all_(path)), cond) for path, cond, _ in needs],
                     [why for _, _, why in needs])

    def need(self, cond, why=None):
        if cond is not True:
            self.needs.append((list(self.path), cond, why))

    # values

    def lift(self, v):
        if isinstance(v, str):
            return self.symbol[v]
        if isinstance(v, bool):
            return z3.BoolVal(v)
        if isinstance(v, int):
            return z3.IntVal(v)
        return v

    def has_sym(self, v):
        if isinstance(v, tuple):
            return any(self.has_sym(x) for x in v)
        return z3.is_expr(v) or isinstance(v, (Variant, Table))

    def alts(self, v):
        return v.alts if isinstance(v, Variant) else [(True, v)]

    def shape(self, v):
        if isinstance(v, tuple):
            return ("record", len(v))
        if isinstance(v, (Table, frozenset)):
            return "directory"
        if isinstance(v, bool) or z3.is_bool(v):
            return "bool"
        if isinstance(v, int) or z3.is_int(v):
            return "number"
        return "symbol"

    def merge(self, alts):
        """One value from alternatives, joining those of the same shape."""
        groups = []
        for cond, v in alts:
            if cond is False:
                continue
            for g in groups:
                if g[0] == self.shape(v):
                    g[1], g[2] = self.or_v(g[1], cond), self.ite(cond, v, g[2])
                    break
            else:
                groups.append([self.shape(v), cond, v])
        if not groups:
            raise Unsupported("a value with no possible shape")
        if len(groups) == 1:
            return groups[0][2]
        return Variant([(cond, v) for _, cond, v in groups])

    def flat(self, v):
        if isinstance(v, tuple):
            return [y for x in v for y in self.flat(x)]
        return [v]

    def forall(self, vars, body):
        if body is True or not vars:
            return body
        return z3.ForAll(vars, self.lift(body))

    def exists(self, vars, body):
        if body is False or not vars:
            return body
        return z3.Exists(vars, self.lift(body))

    def bound(self, t):
        """An arbitrary value of t made of variables to quantify over."""
        Symbolic._count += 1
        made, conds = [], []

        def mk(name, sort):
            made.append(z3.Const(name, sort))
            return made[-1]
        return made, conds, self._fresh(t, f"any{Symbolic._count}", conds, mk)

    def cell(self, d, key, t):
        """What directory d holds at key."""
        if isinstance(d, Table):
            return d.at(key)
        if not self.has_sym(key):
            return t.lookup(d, key)
        result = NIL
        for m in d:
            result = self.ite(self.eq(key, t.key_of(m)), m, result)
        return result

    def eq(self, a, b):
        if isinstance(a, Variant) or isinstance(b, Variant):
            return self.any_(self.all_([ca, cb, self.eq(x, y)])
                             for ca, x in self.alts(a) for cb, y in self.alts(b))
        if isinstance(a, Table) or isinstance(b, Table):
            if not isinstance(a, (Table, frozenset)) or not isinstance(b, (Table, frozenset)):
                return False
            t = a.t if isinstance(a, Table) else b.t
            vars, conds, k = self.bound(t.key)
            same = self.eq(self.cell(a, k, t), self.cell(b, k, t))
            return self.forall(vars, self.or_v(self.not_v(self.all_(conds)), same))
        if isinstance(a, tuple) and isinstance(b, tuple):
            return len(a) == len(b) and self.all_([self.eq(x, y) for x, y in zip(a, b)])
        if z3.is_expr(a) or z3.is_expr(b):
            if isinstance(a, (tuple, frozenset)) or isinstance(b, (tuple, frozenset)):
                return False
            la, lb = self.lift(a), self.lift(b)
            return la == lb if la.sort() == lb.sort() else False
        return a == b

    def not_v(self, a):
        return (not a) if isinstance(a, bool) else z3.Not(a)

    def and_v(self, a, b):
        if a is False or b is False:
            return False
        if a is True:
            return b
        if b is True:
            return a
        return z3.And(a, b)

    def or_v(self, a, b):
        if a is True or b is True:
            return True
        if a is False:
            return b
        if b is False:
            return a
        return z3.Or(a, b)

    def all_(self, conds):
        out = True
        for c in conds:
            out = self.and_v(out, c)
        return out

    def any_(self, conds):
        out = False
        for c in conds:
            out = self.or_v(out, c)
        return out

    def ite(self, cond, a, b):
        if cond is True:
            return a
        if cond is False:
            return b
        if a is b:
            return a
        if isinstance(a, tuple) and isinstance(b, tuple) and len(a) == len(b):
            return tuple(self.ite(cond, x, y) for x, y in zip(a, b))
        if isinstance(a, Variant) or isinstance(b, Variant) or self.shape(a) != self.shape(b):
            return self.merge([(self.and_v(cond, c), v) for c, v in self.alts(a)]
                              + [(self.and_v(self.not_v(cond), c), v) for c, v in self.alts(b)])
        if not self.has_sym(a) and not self.has_sym(b) and a == b:
            return a
        if self.shape(a) == "directory":
            t = a.t if isinstance(a, Table) else getattr(b, "t", None)
            if t is None:
                raise Unsupported("a choice between two directories")
            return Table(t, lambda k: self.ite(cond, self.cell(a, k, t), self.cell(b, k, t)))
        return z3.If(cond, self.lift(a), self.lift(b))

    def under(self, cond, f, env):
        """Evaluate f where cond is known to hold."""
        self.path.append(cond)
        try:
            return f(env)
        finally:
            self.path.pop()

    def open(self, v):
        if isinstance(v, Guarded):
            self.need(v.cond, "there is no output where a transition is rejected")
            return v.value
        return v

    def isolate(self, f):
        """(f(), the condition under which it applies), recording no need."""
        n, depth = len(self.needs), len(self.path)
        try:
            value = f()
        except Inapplicable:
            del self.needs[n:]
            return None, False
        inner = self.needs[n:]
        del self.needs[n:]
        return value, self.all_(self.or_v(self.not_v(self.all_(path[depth:])), cond) for path, cond, _ in inner)

    def arbitrary(self, t):
        """A stand-in where no value exists; a need has already ruled the case out."""
        Symbolic._count += 1
        return self._fresh(t, f"undefined{Symbolic._count}", [])

    # the engine interface (see core.Concrete)

    def not_(self, f):
        return lambda env: self.not_v(f(env))

    def logic(self, op, a, b):
        if op == "and":
            def fn(env):
                x = a(env)
                return False if x is False else self.and_v(x, self.under(x, b, env))
        elif op == "or":
            def fn(env):
                x = a(env)
                return True if x is True else self.or_v(x, self.under(self.not_v(x), b, env))
        elif op == "implies":
            def fn(env):
                x = a(env)
                return True if x is False else self.or_v(self.not_v(x), self.under(x, b, env))
        else:
            def fn(env):
                x, y = a(env), b(env)
                if isinstance(x, bool) and isinstance(y, bool):
                    return x == y
                return self.lift(x) == self.lift(y)
        return fn

    def equal(self, a, b, negate=False):
        if negate:
            return lambda env: self.not_v(self.eq(a(env), b(env)))
        return lambda env: self.eq(a(env), b(env))

    def contains(self, a, b):
        def fn(env):
            x, collection = a(env), b(env)
            if not isinstance(collection, (tuple, frozenset, range)):
                raise Unsupported("membership in a collection that is not known")
            if not self.has_sym(x):
                return x in collection
            if isinstance(collection, range) and collection.step == 1:
                return self.and_v(x >= collection.start, x < collection.stop)
            return self.any_(self.eq(x, y) for y in collection)
        return fn

    def struct(self, fn, name):
        def get(env):
            v = self.open(fn(env))
            if name not in v:
                raise Inapplicable(f"there is no {name} here")
            return self.open(v[name])
        return get

    def grid(self, fn, arg, t):
        def cell(env):
            g, a = fn(env), arg(env)
            if not self.has_sym(a):
                if a not in t.index:
                    raise Inapplicable("not a location of this structure")
                return g[t.index[a]]
            self.need(self.member(t.positions, a))
            result = _MISSING
            for p, i in t.index.items():
                result = g[i] if result is _MISSING else self.ite(self.eq(a, p), g[i], result)
            return result
        return cell

    def lookup(self, fn, arg, t):
        def member(env):
            d, key = fn(env), arg(env)
            self.need(self.member(t.key, key), "not a location of this structure")
            self.note(key)
            return self.cell(d, key, t)
        return member

    def note(self, key):
        if self.depth == 0:
            self.keys.append(key)

    def narrow(self, fn, part, why):
        return lambda env: self.as_part(fn(env), part, "a value " + why)

    def as_part(self, v, part, why=None):
        """v where it belongs to `part`, with the need that it does."""
        fits = []
        for cond, x in self.alts(v):
            belongs = self.member(part, x)
            if belongs is not False:
                fits.append((self.and_v(cond, belongs), x))
        self.need(self.any_(c for c, _ in fits), why)
        if not fits:
            return self.arbitrary(part)
        result = fits[-1][1]
        for cond, x in reversed(fits[:-1]):
            result = self.ite(cond, x, result)
        return result

    def applies(self, fn):
        return lambda env: self.isolate(lambda: fn(env))[1]

    def observed(self, c, out):
        """For each observation an output activates, whether it is reported."""
        result = {}
        for name, kind, o in c.observing():
            f = kind.fact(o, self)["fn"] if self.has_sym(out[name]) else (
                lambda env, kind=kind, o=o: kind.eval_fact(o, env["self"]))
            value, applies = self.isolate(lambda: f({"self": out[name]}))
            result[o] = False if applies is False else self.and_v(applies, value)
        return result

    def fact(self, owner, name, fn, arg=None):
        def run(env):
            me = fn(env)
            a = arg(env) if arg is not None else None
            if not self.has_sym(me) and not self.has_sym(a):
                return owner.eval_fact(name, me, a)
            d = owner.fact(name, self)
            inner = {"self": me}
            if d["param"]:
                self.need(self.member(d["param"][1], a))
                inner[d["param"][0]] = a
            return d["fn"](inner)
        return run

    def case(self, table, label):
        def case(env):
            me = env["self"]
            if not self.has_sym(me):
                if me not in table:
                    raise Inapplicable(f"{label} has no case for {me}")
                return table[me]
            self.need(self.any_(self.eq(me, k) for k in table))
            result = _MISSING
            for k, v in table.items():
                result = v if result is _MISSING else self.ite(self.eq(me, k), v, result)
            return result
        return case

    def apply(self, c, args):
        def run(env):
            accepted, out, _ = self.run(c, {n: f(env) for n, f in args})
            result = {"accepted": accepted, "rejected": self.not_v(accepted), "output": Guarded(accepted, out),
                      "observed": Guarded(accepted, self.observed(c, out))}
            result.update({n: Guarded(accepted, v) for n, v in out.items()})
            return result
        return run

    def quant(self, kind, var, dom, test):
        def fn(env):
            values = dom(env)
            if isinstance(values, TypeDomain):
                try:
                    values = values.t.all()
                except Unbounded:
                    return self.quantify(kind, var, values.t, None, test, env)
            if isinstance(values, Table):
                return self.quantify(kind, var, values.t.key, values, test, env)
            if not isinstance(values, (tuple, frozenset, range)):
                raise Unsupported("a quantifier over a collection that is not known")
            results = []
            old = env.get(var, _MISSING)
            try:
                for v in values:
                    env[var] = v
                    results.append((v, test(env)))
            finally:
                if old is _MISSING:
                    env.pop(var, None)
                else:
                    env[var] = old
            conds = [r for _, r in results]
            if kind == "every":
                return self.all_(conds)
            if kind == "some":
                return self.any_(conds)
            if kind == "no":
                return self.not_v(self.any_(conds))
            if kind == "count":
                known = sum(1 for r in conds if r is True)
                open_ = [z3.If(r, 1, 0) for r in conds if not isinstance(r, bool)]
                return known + z3.Sum(open_) if open_ else known
            if all(isinstance(r, bool) for r in conds):
                return frozenset(v for v, r in results if r)
            raise Unsupported("a set whose members are not known")
        return fn

    def quantify(self, kind, var, t, table, test, env):
        """A quantifier over every value of t, or every member of a table keyed by t."""
        if kind not in ("every", "some", "no"):
            raise Unsupported(f"'{kind}' over a collection with no bound")
        vars, conds, value = self.bound(t)
        guard = self.all_(conds)
        if table is not None:
            cell = table.at(value)
            members = [x for _, x in self.alts(cell) if isinstance(x, tuple)]
            if not members:
                return kind != "some"
            guard = self.and_v(guard, self.not_v(self.eq(cell, NIL)))
            value = members[0]
        n, depth = len(self.needs), len(self.path)
        old = env.get(var, _MISSING)
        env[var] = value
        self.depth += 1
        try:
            body = self.under(guard, test, env)
        finally:
            self.depth -= 1
            if old is _MISSING:
                env.pop(var, None)
            else:
                env[var] = old
        inner = self.needs[n:]
        del self.needs[n:]
        for path, cond, why in inner:  # what the body needs, it needs for every value
            local = self.all_(path[depth:])
            self.needs.append((path[:depth], self.forall(vars, self.or_v(self.not_v(local), cond)), why))
        if kind == "every":
            return self.forall(vars, self.or_v(self.not_v(guard), body))
        found = self.exists(vars, self.and_v(guard, body))
        return found if kind == "some" else self.not_v(found)

    # transitions

    def location(self, steps, env):
        return [(kind, a if kind in ("f", "n") else a(env), t) for kind, a, t in steps]

    def same(self, loc1, loc2):
        """The condition under which one location is the other or contains it."""
        conds = []
        for (kind, a, _), (_, b, _) in zip(loc1, loc2):
            conds.append(True if kind == "n" else a == b if kind == "f" else self.eq(a, b))
        return self.all_(conds)

    def belongs_at(self, t, cell, key):
        """The condition under which a value may sit at a directory's key."""
        return self.any_(
            self.and_v(cond, True if not isinstance(x, tuple) and x == NIL else
                       self.and_v(self.member(t.elem, x), self.eq(t.key_of(x), key)) if isinstance(x, tuple) else False)
            for cond, x in self.alts(cell))

    def put(self, value, loc, new, cond=True):
        if not loc:
            return self.ite(cond, new, value)
        kind, a, t = loc[0]
        if kind == "n":  # a location inside one part of a union
            alts, there = [], False
            for c, x in self.alts(value):
                if self.member(a, x) is False:
                    alts.append((c, x))
                else:
                    there = self.or_v(there, c)
                    alts.append((c, self.put(x, loc[1:], new, cond)))
            self.need(self.or_v(self.not_v(cond), there), f"a change is to a part of something that is not there")
            return self.merge(alts)
        if kind == "d":
            self.need(self.or_v(self.not_v(cond), self.member(t.key, a)), "a change is not to a location")
            self.note(a)
            cell = self.put(self.cell(value, a, t), loc[1:], new, cond)
            self.need(self.or_v(self.not_v(cond), self.belongs_at(t, cell, a)),
                      "a change puts a value where its identity does not belong")
            return Table(t, lambda k: self.ite(self.eq(k, a), cell, self.cell(value, k, t)))
        if kind == "f" or not self.has_sym(a):
            i = a if kind == "f" else t.index[a]
            items = list(value)
            items[i] = self.put(value[i], loc[1:], new, cond)
            return tuple(items)
        self.need(self.member(t.positions, a))
        return tuple(self.put(value[i], loc[1:], new, self.and_v(cond, self.eq(a, p)))
                     for p, i in t.index.items())

    def run(self, c, env, split=False):
        """(accepted, outputs, condition under which two changes collide)."""
        part = c.parts(self)
        accepted = self.all_([f(env) for _, f in part.legal])
        if split:  # keep what the legality conditions need apart from what the changes need
            self.legal_needs = self.take_needs()
        self.path.append(accepted)
        try:
            writes = []
            for root, steps, fn, node, applied in part.changes:
                value = fn(env)
                if applied:
                    accepted = self.and_v(accepted, value["accepted"])
                    value = next(iter(value["output"].value.values()))
                writes.append((root, self.location(steps, env), value, True))
            for name, triggers in part.triggers:
                before = after = env[name]
                for root, loc, value, cond in writes:
                    if root == name:
                        after = self.put(after, loc, value, cond)
                for trigger in triggers:
                    for x in trigger.values:
                        old, new = {"self": before}, {"self": after}
                        if trigger.var:
                            old[trigger.var] = new[trigger.var] = x
                        fired = self.and_v(self.not_v(trigger.cond(old)), trigger.cond(new))
                        if fired is False:
                            continue
                        for steps, fn, node in trigger.changes:
                            writes.append((name, self.location(steps, old), fn(old), fired))
            collide = self.any_(
                self.all_([c1, c2, self.same(l1, l2)])
                for i, (r1, l1, _, c1) in enumerate(writes)
                for r2, l2, _, c2 in writes[:i] if r1 == r2
            )
            out = {}
            for name, t in part.outputs:
                v = env.get(name)
                for root, loc, value, cond in writes:
                    if root == name:
                        v = self.put(v, loc, value, cond)
                out[name] = self.as_part(v, t, f"output '{name}' is not a {t}") if isinstance(v, Variant) else v
        finally:
            self.path.pop()
        return accepted, out, collide

    # types

    def fresh(self, t, name):
        """An arbitrary value of type t, and the conditions that make it one."""
        conds = []
        return self._fresh(t, name, conds), conds

    def _fresh(self, t, name, conds, mk=None):
        mk = mk or z3.Const
        if isinstance(t, RecordT):
            return tuple(self._fresh(ft, f"{name}.{fn}", conds, mk) for fn, ft in t.fields)
        if isinstance(t, GridT):
            return tuple(self._fresh(t.cell, f"{name}.<{t.positions.show(p)}>", conds, mk) for p in t.index)
        if isinstance(t, DirT):
            if mk is not z3.Const:
                raise Unsupported("a directory inside a directory")
            return self.fresh_table(t, name, conds)
        if isinstance(t, BoolT):
            return mk(name, z3.BoolSort())
        if isinstance(t, EnumT) and len(t.symbols) == 1:
            return t.symbols[0]
        if isinstance(t, IntT):
            v = mk(name, z3.IntSort())
        elif isinstance(t, (EnumT, UnionT)) and self.finite_symbols(t):
            v = mk(name, self.sort)
        elif isinstance(t, UnionT):
            # which part the value belongs to is itself unknown
            tag = mk(name + " is", z3.IntSort())
            conds.append(z3.And(tag >= 0, tag < len(t.parts)))
            alts = []
            for i, part in enumerate(t.parts):
                sub = []
                v = self._fresh(part, name, sub, mk)
                if self.all_(sub) is not True:
                    conds.append(z3.Implies(tag == i, self.all_(sub)))
                alts += [(self.and_v(tag == i, c), x) for c, x in self.alts(v)]
            return self.merge(alts)
        else:
            raise Unsupported(f"an arbitrary {t} cannot be represented")
        conds.append(self.member(t, v))
        return v

    @staticmethod
    def finite_symbols(t):
        try:
            return all(isinstance(x, str) for x in t.all())
        except Unbounded:
            return False

    def fresh_table(self, t, name, conds):
        """An arbitrary directory: unknown functions of the key say what is there."""
        def at(key, sub):
            leaves = [self.lift(x) for x in self.flat(key)]

            def mk(n, sort):
                return z3.Function(n, *[x.sort() for x in leaves], sort)(*leaves)
            present = mk(name + " has", z3.BoolSort())
            parts, fields = iter(t.key_parts(key)), []
            for i, (fn, ft) in enumerate(t.elem.fields):
                fields.append(None if i in t.ids else self._fresh(ft, f"{name}.{fn}", sub, mk))
            for i in t.ids:
                fields[i] = next(parts)
            return self.merge([(present, tuple(fields)), (self.not_v(present), NIL)])

        vars, _, k = self.bound(t.key)
        self.tables.append((t, z3.Function(name + " has", *[x.sort() for x in self.flat(k)], z3.BoolSort())))
        sub = []
        at(k, sub)
        if self.all_(sub) is not True:  # every member's fields belong to their types
            conds.append(self.forall(vars, self.all_(sub)))
        return Table(t, lambda key: at(key, []))

    def member(self, t, v):
        """The condition under which v belongs to type t."""
        if isinstance(t, AnyT):
            return True
        if isinstance(v, Variant):
            return self.any_(self.and_v(cond, self.member(t, x)) for cond, x in v.alts)
        if isinstance(t, DirT):
            # A table is typed as it is built: each put needs its value to belong there.
            return True if isinstance(v, Table) else t.contains(v)
        if isinstance(v, Table):
            return False
        if isinstance(t, (RecordT, GridT)):
            parts = [ft for _, ft in t.fields] if isinstance(t, RecordT) else [t.cell] * t.size
            if not isinstance(v, tuple) or len(v) != len(parts):
                return False
            return self.all_(self.member(pt, x) for pt, x in zip(parts, v))
        if not self.has_sym(v):
            return t.contains(v)
        if isinstance(t, BoolT):
            return z3.is_bool(v)
        if isinstance(t, IntT):
            if not z3.is_int(v):
                return False
            if isinstance(t, RangeT):
                return z3.And(v >= t.lo, v <= t.hi)
            return v >= 0 if isinstance(t, CountT) else True
        if isinstance(t, EnumT):
            return self.any_(self.eq(v, s) for s in t.symbols) if z3.is_expr(v) and v.sort() == self.sort else False
        if isinstance(t, UnionT):
            return self.any_(self.member(p, v) for p in t.parts)
        raise Unsupported(f"membership of {t} cannot be decided")

    # proof

    def prove(self, assumptions, goal, timeout=30000):
        """('proved', None), ('failed', model) or ('unresolved', reason)."""
        if any(a is False for a in assumptions) or goal is True:
            return "proved", None
        solver = z3.Solver()
        solver.set("timeout", timeout)
        for a in assumptions:
            if a is not True:
                solver.add(a)
        if goal is not False:
            solver.add(z3.Not(goal))
        answer = solver.check()
        if answer == z3.unsat:
            return "proved", None
        if answer == z3.sat:
            return "failed", solver.model()
        return "unresolved", f"the solver gave no answer ({solver.reason_unknown()})"

    def concrete(self, v, model):
        """The value a model assigns."""
        if isinstance(v, tuple):
            return tuple(self.concrete(x, model) for x in v)
        if isinstance(v, Variant):
            for cond, x in v.alts:
                if cond is True or (cond is not False and z3.is_true(model.eval(cond, model_completion=True))):
                    return self.concrete(x, model)
            return self.concrete(v.alts[-1][1], model)
        if isinstance(v, Table):
            # Only the members at keys the specification looked at are shown.
            keys = {self.concrete(k, model) for k in self.keys}
            for t, has in self.tables:  # and those the solver chose to make present
                interp = model[has] if t is v.t else None
                if isinstance(interp, z3.FuncInterp):
                    for entry in interp.as_list()[:-1]:
                        args = [self.concrete(a, model) for a in entry[:-1]]
                        keys.add(args[0] if len(args) == 1 else tuple(args))
            cells = [self.concrete(v.at(k), model) for k in keys if v.t.key.contains(k)]
            return frozenset(c for c in cells if c != NIL)
        if not z3.is_expr(v):
            return v
        r = model.eval(v, model_completion=True)
        if z3.is_int_value(r):
            return r.as_long()
        if z3.is_true(r) or z3.is_false(r):
            return z3.is_true(r)
        return str(r)
