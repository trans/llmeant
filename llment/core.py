"""Types, concepts and evaluation.

Values are plain immutable Python data: symbols are strings, records and
grids are tuples, sets are frozensets, lists are tuples. A value does not
carry its type; the specification's declarations do.

`Grid`, `Directory`, `Set`, `List`, `Bool`, `Count` and integer ranges are
foundation concepts. Their meaning is this file, which is the trusted part.
"""
import re
from itertools import product
from textwrap import indent
from types import SimpleNamespace

from .syntax import Node, SpecError, Unresolved, chain, parse_expr, parse_source, split_top

NIL = "Nil"
_MISSING = object()


class Unbounded(SpecError):
    """A domain that cannot be enumerated."""


class Unsupported(SpecError):
    """Something this engine cannot evaluate."""


class Inapplicable(Exception):
    """An expression was evaluated outside its domain."""


class WriteConflict(Exception):
    def __init__(self, first, second):
        super().__init__(f"'{first.key}' and '{second.key}' write the same location")
        self.first, self.second = first, second


class TypeFailure(Exception):
    pass


# --- types ---------------------------------------------------------------

class Type:
    concept = None
    scalar = True
    label = None

    def values(self):
        raise Unbounded(f"{self} is unbounded")

    def all(self):
        if "_all" not in self.__dict__:
            self._all = tuple(self.values())
        return self._all

    def contains(self, v):
        return False

    def show(self, v):
        return str(v)

    def __str__(self):
        return self.concept.name if self.concept else self.label


class AnyT(Type):
    label = "a value"

    def contains(self, v):
        return True


class BoolT(Type):
    label = "Bool"

    def values(self):
        return (False, True)

    def contains(self, v):
        return isinstance(v, bool)

    def show(self, v):
        return "true" if v else "false"


class IntT(Type):
    label = "Integer"

    def contains(self, v):
        return isinstance(v, int) and not isinstance(v, bool)


class CountT(IntT):
    label = "Count"

    def contains(self, v):
        return IntT.contains(self, v) and v >= 0


ANY, BOOL, INT, COUNT = AnyT(), BoolT(), IntT(), CountT()


class EnumT(Type):
    def __init__(self, symbols):
        self.symbols = tuple(symbols)
        self._set = frozenset(self.symbols)
        self.label = "one of " + ", ".join(self.symbols)

    def values(self):
        return self.symbols

    def contains(self, v):
        return isinstance(v, str) and v in self._set

    def show(self, v):
        return v


NILT = EnumT((NIL,))
NILT.label = NIL


class RangeT(IntT):
    def __init__(self, lo, hi):
        self.lo, self.hi = lo, hi
        self.label = f"{lo}..{hi}"

    def values(self):
        return range(self.lo, self.hi + 1)

    def contains(self, v):
        return IntT.contains(self, v) and self.lo <= v <= self.hi


class UnionT(Type):
    def __init__(self, parts):
        self.parts = parts
        self.label = " or ".join(str(p) for p in parts)
        self.scalar = all(p.scalar for p in parts)

    def values(self):
        seen = []
        for p in self.parts:
            for v in p.all():
                if v not in seen:
                    seen.append(v)
        return seen

    def contains(self, v):
        return any(p.contains(v) for p in self.parts)

    def show(self, v):
        for p in self.parts:
            if p.contains(v):
                return p.show(v)
        return str(v)


class RecordT(Type):
    def __init__(self, fields):
        self.fields = fields
        self.names = [n for n, _ in fields]
        self.compact = len(fields) > 1 and all(t.scalar for _, t in fields)
        self.scalar = False
        self.label = "a record"

    def values(self):
        return product(*[t.all() for _, t in self.fields])

    def contains(self, v):
        return (isinstance(v, tuple) and len(v) == len(self.fields)
                and all(t.contains(x) for (_, t), x in zip(self.fields, v)))

    def show(self, v):
        if self.compact:
            return "(" + ", ".join(t.show(x) for (_, t), x in zip(self.fields, v)) + ")"
        return show_fields([(n, t, x) for (n, t), x in zip(self.fields, v)])


class GridT(Type):
    scalar = False

    def __init__(self, positions, cell):
        self.positions, self.cell = positions, cell
        self.index = {p: i for i, p in enumerate(positions.all())}
        self.size = len(self.index)
        self.label = f"Grid of {cell} at {positions}"
        fields = getattr(positions, "fields", [])
        self.shape = None
        if len(fields) == 2 and all(isinstance(t, RangeT) for _, t in fields):
            self.shape = (len(fields[0][1].all()), len(fields[1][1].all()))

    def values(self):
        return product(self.cell.all(), repeat=self.size)

    def contains(self, v):
        return isinstance(v, tuple) and len(v) == self.size and all(self.cell.contains(c) for c in v)

    def cell_text(self, c):
        return "." if c == NIL else self.cell.show(c)

    def show(self, v):
        cells = [self.cell_text(c) for c in v]
        if not self.shape:
            return " ".join(cells)
        width = self.shape[1]
        return "\n".join(" ".join(cells[i:i + width]) for i in range(0, len(cells), width))

    def read(self, node):
        rows = [c.text.split() for c in node.children]
        if self.shape and (len(rows) != self.shape[0] or any(len(r) != self.shape[1] for r in rows)):
            raise SpecError(f"expected {self.shape[0]} rows of {self.shape[1]} cells", node.line)
        cells = tuple(NIL if c == "." else c for r in rows for c in r)
        if not self.contains(cells):
            raise SpecError(f"these cells are not a {self}", node.line)
        return cells


class MapT(GridT):
    """`Key -> Value`: a value for every key. A grid is a map from positions."""
    def __init__(self, keys, value):
        GridT.__init__(self, keys, value)
        self.shape = None
        self.label = f"{keys} -> {value}"

    def show(self, v):
        return "\n".join(f"{self.positions.show(k)}: {self.cell.show(v[i])}" for k, i in self.index.items())

    def read(self, node):
        given = {}
        for c in node.children:
            if c.key is None or c.value is None:
                raise SpecError("an entry is written 'key: value'", c.line)
            given[c.key] = c
        missing = [self.positions.show(k) for k in self.index if self.positions.show(k) not in given]
        if missing or len(given) != self.size:
            raise SpecError(f"expected an entry for each of {', '.join(self.positions.show(k) for k in self.index)}", node.line)
        return tuple(given[self.positions.show(k)] for k in self.index)


class DirT(Type):
    """`Directory of T`: a location for every identity a T can have, holding
    the member with that identity, or Nil. So no two members share one."""
    scalar = False

    def __init__(self, elem):
        owner = elem.concept
        self.elem = elem
        self.key = owner.identity_type
        self.ids = [elem.names.index(n) for n in owner.identity_fields]
        self.cell = UnionT([elem, NILT])
        self.label = f"Directory of {elem}"

    def key_of(self, member):
        if len(self.ids) == 1:
            return member[self.ids[0]]
        return tuple(member[i] for i in self.ids)

    def key_parts(self, key):
        return (key,) if len(self.ids) == 1 else key

    def contains(self, v):
        return (isinstance(v, frozenset) and all(self.elem.contains(m) for m in v)
                and len({self.key_of(m) for m in v}) == len(v))

    def lookup(self, d, key):
        for m in d:
            if self.key_of(m) == key:
                return m
        return NIL

    def show(self, v):
        return "\n".join(sorted(self.elem.show(m) for m in v)) or "(empty)"


class TypeDomain:
    """Every value of a type, as a collection to range over or test."""
    def __init__(self, t):
        self.t = t

    def __iter__(self):
        return iter(self.t.all())

    def __contains__(self, v):
        return self.t.contains(v)


class SetT(Type):
    scalar = False

    def __init__(self, elem):
        self.elem = elem
        self.label = f"Set of {elem}"

    def contains(self, v):
        return isinstance(v, (frozenset, tuple, range)) and all(self.elem.contains(x) for x in v)

    def show(self, v):
        return "{" + ", ".join(sorted(self.elem.show(x) for x in v)) + "}"


class ListT(Type):
    scalar = False

    def __init__(self, elem):
        self.elem = elem
        self.label = f"List of {elem}"

    def contains(self, v):
        return isinstance(v, tuple) and all(self.elem.contains(x) for x in v)

    def show(self, v):
        return "[" + ", ".join(self.elem.show(x) for x in v) + "]"


class StructT(Type):
    """Named parts that are not a declared record: an outcome, an example."""
    scalar = False
    label = "an outcome"

    def __init__(self, fields):
        self.fields = dict(fields)

    def show(self, v):
        return show_fields([(n, t, v[n]) for n, t in self.fields.items() if n in v])


class FamilyT(Type):
    """A derived fact that still needs its index: `winner` before `.<X>`."""
    def __init__(self, concept, name):
        self.owner, self.name = concept, name
        self.label = f"{concept.name}.{name}.<…>"


def show_fields(triples):
    out = []
    for name, t, x in triples:
        s = t.show(x)
        block = "\n" in s or isinstance(t, (GridT, DirT)) or (isinstance(t, RecordT) and not t.compact)
        out.append(f"{name}:\n{indent(s, '  ')}" if block else f"{name}: {s}")
    return "\n".join(out)


def is_sub(t, u):
    if t is u or isinstance(u, AnyT):
        return True
    if isinstance(t, UnionT):
        return all(is_sub(p, u) for p in t.parts)
    if isinstance(u, UnionT):
        return any(is_sub(t, p) for p in u.parts)
    if isinstance(t, EnumT) and isinstance(u, EnumT):
        return t._set <= u._set
    if isinstance(t, RangeT) and isinstance(u, RangeT):
        return u.lo <= t.lo and t.hi <= u.hi
    return False


def join(types):
    if all(isinstance(t, EnumT) for t in types):
        symbols = []
        for t in types:
            symbols += [s for s in t.symbols if s not in symbols]
        return EnumT(symbols)
    if all(isinstance(t, SetT) for t in types):
        return SetT(join([t.elem for t in types]))
    if all(isinstance(t, IntT) for t in types):
        return INT
    return types[0] if all(t is types[0] for t in types) else ANY


# --- scopes --------------------------------------------------------------

class Scope:
    def __init__(self, vars=None, self_concept=None, examples_of=None, line=None, alg=None):
        self.vars = dict(vars or {})
        self.self_concept = self_concept
        self.examples_of = examples_of
        self.line = line
        self.alg = alg or CONCRETE

    def child(self, name, type):
        s = Scope(self.vars, self.self_concept, self.examples_of, self.line, self.alg)
        s.vars[name] = type
        return s

    def at(self, line):
        return Scope(self.vars, self.self_concept, self.examples_of, line, self.alg)


class Concrete:
    """Evaluation on actual values. The other engine is symbolic.Symbolic."""
    name = "enumeration"

    def not_(self, f):
        return lambda env: not f(env)

    def logic(self, op, a, b):
        if op == "and":
            return lambda env: a(env) and b(env)
        if op == "or":
            return lambda env: a(env) or b(env)
        if op == "implies":
            return lambda env: (not a(env)) or b(env)
        return lambda env: a(env) == b(env)

    def equal(self, a, b, negate=False):
        if negate:
            return lambda env: a(env) != b(env)
        return lambda env: a(env) == b(env)

    def contains(self, a, b):
        return lambda env: a(env) in b(env)

    def struct(self, fn, name):
        def get(env):
            try:
                return fn(env)[name]
            except KeyError:
                raise Inapplicable(f"there is no {name} here")
        return get

    def grid(self, fn, arg, t):
        index = t.index

        def cell(env):
            try:
                return fn(env)[index[arg(env)]]
            except KeyError:
                raise Inapplicable("not a location of this structure")
        return cell

    def fact(self, owner, name, fn, arg=None):
        if arg is None:
            return lambda env: owner.eval_fact(name, fn(env))
        return lambda env: owner.eval_fact(name, fn(env), arg(env))

    def case(self, table, label):
        def case(env):
            try:
                return table[env["self"]]
            except KeyError:
                raise Inapplicable(f"{label} has no case for {env['self']}")
        return case

    def lookup(self, fn, arg, t):
        def member(env):
            key = arg(env)
            if not t.key.contains(key):
                raise Inapplicable("not a location of this structure")
            return t.lookup(fn(env), key)
        return member

    def narrow(self, fn, part, why):
        """The value, where it is a `part`; elsewhere the expression does not apply."""
        def get(env):
            v = fn(env)
            if not part.contains(v):
                raise Inapplicable(f"{v if isinstance(v, (str, int)) else 'the value'} {why}")
            return v
        return get

    def applies(self, fn):
        def test(env):
            try:
                fn(env)
            except Inapplicable:
                return False
            return True
        return test

    def apply(self, c, args):
        return lambda env: c.run({n: f(env) for n, f in args})

    def quant(self, kind, var, dom, test):
        def matching(env):
            old = env.get(var, _MISSING)
            try:
                for v in dom(env):
                    env[var] = v
                    if test(env):
                        yield v
            finally:
                if old is _MISSING:
                    env.pop(var, None)
                else:
                    env[var] = old

        def falsified(env):
            old = env.get(var, _MISSING)
            try:
                for v in dom(env):
                    env[var] = v
                    if not test(env):
                        return True
                return False
            finally:
                if old is _MISSING:
                    env.pop(var, None)
                else:
                    env[var] = old

        def satisfied(env):
            for _ in matching(env):
                return True
            return False

        if kind == "every":
            return lambda env: not falsified(env)
        if kind == "some":
            return satisfied
        if kind == "no":
            return lambda env: not satisfied(env)
        if kind == "count":
            return lambda env: sum(1 for _ in matching(env))
        return lambda env: frozenset(matching(env))


CONCRETE = Concrete()


def const(v):
    return lambda env: v


# --- the program ---------------------------------------------------------

SECTIONS = {
    "data": {"one of", "is", "fields", "identity", "values", "constants", "derived", "valid",
             "observations", "triggers", "claims"},
    "transition": {"inputs", "requires", "legal", "changes", "outputs", "claims", "examples"},
    "sequence": {"inputs", "requires", "sequence", "outputs", "claims", "examples"},
    "view": {"inputs", "requires", "establishes", "rules", "claims", "examples"},
    "system": {"initial", "transitions", "claims"},
}


class Program:
    def __init__(self, root):
        self.concepts = {}
        self.symbols = {NIL}
        self.problems = []  # (concept name, line, message): parts not understood
        within = []
        for node in root.children:
            m = re.match(r"(concept|within)\s+(\S+)$", node.text)
            if not m:
                raise SpecError(f"expected 'concept NAME' or 'within NAME', found '{node.text}'", node.line)
            if m.group(1) == "within":
                within.append((m.group(2), node))
            elif m.group(2) in self.concepts:
                raise SpecError(f"{m.group(2)} is defined twice", node.line)
            else:
                self.concepts[m.group(2)] = Concept(self, m.group(2), node)
        for name, node in within:
            if name not in self.concepts:
                raise Unresolved(f"{name} is not defined", node.line)
            self.concepts[name].extend(node)
        self._collect_symbols(root)
        for c in self.concepts.values():
            for key, node in c.sections.items():
                if key not in SECTIONS[c.kind]:
                    self.problems.append((c.name, node.line, f"'{key}' is not understood in a {c.kind} concept"))

    @classmethod
    def from_text(cls, text, markdown=False):
        return cls(parse_source(text, markdown))

    @classmethod
    def from_file(cls, path):
        with open(path, encoding="utf-8") as f:
            return cls.from_text(f.read(), markdown=str(path).endswith(".md"))

    def _collect_symbols(self, node):
        for m in re.finditer(r"one of:?\s+([A-Za-z_][\w-]*(?:\s*,\s*[A-Za-z_][\w-]*)*)", node.text):
            self.symbols.update(s.strip() for s in m.group(1).split(","))
        for c in node.children:
            self._collect_symbols(c)

    # types

    def type_expr(self, text, line=None):
        text = text.strip()
        if " -> " in text:
            keys, value = text.split(" -> ", 1)
            return MapT(self.type_expr(keys, line), self.type_expr(value, line))
        parts = re.split(r"\s+or\s+", text)
        if len(parts) > 1:
            return UnionT([self.type_expr(p, line) for p in parts])
        if text.startswith("one of "):
            return EnumT(split_top(text[7:]))
        if text.startswith("List of "):
            return ListT(self.type_expr(text[8:], line))
        if text.startswith("Set of "):
            return SetT(self.type_expr(text[7:], line))
        m = re.match(r"(\d+)\.\.(\d+)$", text)
        if m:
            return RangeT(int(m.group(1)), int(m.group(2)))
        if text == "Bool":
            return BOOL
        if text == "Count":
            return COUNT
        if text == NIL:
            return NILT
        if text.endswith(".identity") and text[:-9] in self.concepts:
            return self.concepts[text[:-9]].identity_type
        if text in self.concepts:
            return self.concepts[text].type
        raise Unresolved(f"{text} is not defined", line)

    # reading literal values

    def read(self, node, t, scope):
        """The value written at `node`, which must belong to type `t`."""
        if node.value is None:
            if not node.children:
                raise SpecError(f"'{node.key}' has no value", node.line)
            if isinstance(t, MapT):
                return tuple(self.read(c, t.cell, scope) for c in t.read(node))
            if isinstance(t, DirT):
                for c in node.children:
                    if not c.text.startswith("- "):
                        raise SpecError("a member is written '- value'", c.line)
                v = frozenset(self.read_text(c.text[2:], t.elem, scope, c.line) for c in node.children)
                if not t.contains(v):
                    raise SpecError(f"two of these have the same identity, so they are not a {t}", node.line)
                return v
            if isinstance(t, GridT):
                return t.read(node)
            fields = t.fields if isinstance(t, RecordT) else list(getattr(t, "fields", {}).items())
            if not fields:
                raise SpecError(f"a {t} is not written as nested lines", node.line)
            given = {c.key: c for c in node.children}
            for name in given:
                if name not in dict(fields):
                    raise SpecError(f"{t} has no '{name}'", given[name].line)
            missing = [n for n, _ in fields if n not in given]
            if missing:
                raise SpecError(f"'{node.key}' does not give {', '.join(missing)}", node.line)
            values = [self.read(given[n], ft, scope) for n, ft in fields]
            return tuple(values) if isinstance(t, RecordT) else dict(zip(dict(fields), values))
        return self.read_text(node.value, t, scope, node.line)

    def read_text(self, text, t, scope, line):
        text = text.strip()
        if isinstance(t, RecordT) and text.startswith("(") and len(split_top(text[1:-1])) == len(t.fields) > 1:
            v = tuple(self.read_text(p, ft, scope, line) for p, (_, ft) in zip(split_top(text[1:-1]), t.fields))
        elif isinstance(t, ListT) and text.startswith("["):
            v = tuple(self.read_text(p, t.elem, scope, line) for p in split_top(text[1:-1]))
        elif isinstance(t, DirT) and text.startswith("["):
            v = frozenset(self.read_text(p, t.elem, scope, line) for p in split_top(text[1:-1]))
        else:
            v = self.compile_text(text, scope, line)[0]({})
        if not t.contains(v):
            raise SpecError(f"'{text}' is not a {t}", line)
        return v

    # compiling expressions to closures

    def compile_text(self, text, scope, line=None):
        return self.compile(parse_expr(text, line), scope.at(line))

    def compile(self, ast, scope):
        return getattr(self, "c_" + ast[0])(ast, scope)

    def c_num(self, ast, scope):
        return const(ast[1]), INT

    def c_bool(self, ast, scope):
        return const(ast[1]), BOOL

    def c_name(self, ast, scope):
        return self.compile_chain(chain(ast), scope)

    def c_field(self, ast, scope):
        segments = chain(ast)
        if segments:
            return self.compile_chain(segments, scope)
        return self.member(self.compile(ast[1], scope), ast[2], scope)

    def compile_chain(self, segments, scope):
        head, rest = segments[0], segments[1:]
        base = self.local(head, scope)
        if base is None:
            for k in range(len(segments), 0, -1):
                name = ".".join(segments[:k])
                if name in self.concepts:
                    base, rest = self.concept_member(self.concepts[name], segments[k:], scope)
                    break
            else:
                if head not in self.symbols:
                    raise Unresolved(f"{head} is not defined", scope.line)
                base = const(head), EnumT((head,))
        for seg in rest:
            base = self.member(base, seg, scope)
        return base

    def local(self, name, scope):
        if name in scope.vars:
            return (lambda env: env[name]), scope.vars[name]
        c = scope.self_concept
        if c is not None:
            me = (lambda env: env["self"]), c.type
            if isinstance(c.type, RecordT) and name in c.type.names:
                return self.member(me, name, scope)
            if c.has_fact(name) or (name == "identity" and c.identity_fields):
                return self.member(me, name, scope)
        c = scope.examples_of
        if c is not None and name in c.example_nodes:
            return (lambda env: c.example(name)), c.example_type
        return None

    def concept_member(self, c, rest, scope):
        """What `Concept` or `Concept.name` denotes; returns it and the unused path."""
        if not rest:
            t = c.type
            return (const(TypeDomain(t)), SetT(t)), rest
        name = rest[0]
        if name == "identity" and c.kind == "data" and c.identity_fields:
            t = c.identity_type
            return (const(TypeDomain(t)), SetT(t)), rest[1:]
        if name in c.named:
            v, t = c.named_value(name)
            return (const(v), t), rest[1:]
        if name == "examples" and len(rest) > 1 and rest[1] in c.example_nodes:
            ex = rest[1]
            return ((lambda env: c.example(ex)), c.example_type), rest[2:]
        if name == "reachable" and c.kind == "system":
            return ((lambda env: c.reachable()), SetT(c.state_type)), rest[1:]
        raise Unresolved(f"{c.name}.{name} is not defined", scope.line)

    def member(self, base, name, scope):
        fn, t = base
        if isinstance(t, RecordT) and name in t.names:
            i = t.names.index(name)
            return (lambda env: fn(env)[i]), t.fields[i][1]
        if isinstance(t, StructT) and name in t.fields:
            return scope.alg.struct(fn, name), t.fields[name]
        if isinstance(t, RecordT) and name == "identity" and t.concept is not None and t.concept.identity_fields:
            ids = [t.names.index(n) for n in t.concept.identity_fields]
            if len(ids) == 1:
                return (lambda env: fn(env)[ids[0]]), t.concept.identity_type
            return (lambda env: tuple(fn(env)[i] for i in ids)), t.concept.identity_type
        owner = self.fact_owner(t, name)
        if owner is None and isinstance(t, UnionT):
            # One part of the union has it: the expression applies only where the value is that part.
            fits = [p for p in t.parts if self.has_member(p, name)]
            if len(fits) == 1:
                return self.member((scope.alg.narrow(fn, fits[0], f"has no {name}"), fits[0]), name, scope)
        if owner is None:
            raise SpecError(f"'{name}' is not defined on {t}", scope.line)
        d = owner.fact(name, scope.alg)
        if d["param"]:
            return fn, FamilyT(owner, name)
        return scope.alg.fact(owner, name, fn), d["type"]

    def has_member(self, t, name):
        if isinstance(t, RecordT) and (name in t.names or (name == "identity" and t.concept is not None
                                                           and t.concept.identity_fields)):
            return True
        return self.fact_owner(t, name) is not None

    def fact_owner(self, t, name):
        if t.concept is not None and t.concept.kind == "data" and t.concept.has_fact(name):
            return t.concept
        found = [c for c in self.concepts.values()
                 if c.kind == "data" and c.has_fact(name) and c.describes_values and is_sub(t, c.type)]
        return found[0] if len(found) == 1 else None

    def c_index(self, ast, scope):
        fn, t = self.compile(ast[1], scope)
        arg, _ = self.compile(ast[2], scope)
        if isinstance(t, GridT):
            return scope.alg.grid(fn, arg, t), t.cell
        if isinstance(t, DirT):
            return scope.alg.lookup(fn, arg, t), t.cell
        if isinstance(t, FamilyT):
            return scope.alg.fact(t.owner, t.name, fn, arg), t.owner.fact(t.name, scope.alg)["type"]
        raise SpecError(f"{t} has no locations to index", scope.line)

    def c_call(self, ast, scope):
        segments = chain(ast[1])
        c = self.concepts.get(".".join(segments)) if segments else None
        if c is None or c.kind not in ("transition", "sequence"):
            raise Unresolved(f"{'.'.join(segments or ['this'])} cannot be applied", scope.line)
        inputs, _ = c.signature()
        if len(ast[2]) != len(inputs):
            raise SpecError(f"{c.name} takes {len(inputs)} inputs", scope.line)
        args = [(n, self.compile(a, scope)[0]) for (n, _), a in zip(inputs, ast[2])]
        return scope.alg.apply(c, args), c.outcome_type

    def need_bool(self, t, scope):
        if t is not BOOL and t is not ANY:
            raise SpecError(f"expected a condition, found {t}", scope.line)

    def c_not(self, ast, scope):
        fn, t = self.compile(ast[1], scope)
        self.need_bool(t, scope)
        return scope.alg.not_(fn), BOOL

    def c_record(self, ast, scope):
        parts = [self.compile(a, scope) for a in ast[1]]
        fns = [fn for fn, _ in parts]
        t = RecordT([(str(i + 1), t) for i, (_, t) in enumerate(parts)])
        return (lambda env: tuple(fn(env) for fn in fns)), t

    def c_applies(self, ast, scope):
        fn, _ = self.compile(ast[1], scope)
        return scope.alg.applies(fn), BOOL

    def c_range(self, ast, scope):
        lo, _ = self.compile(ast[1], scope)
        hi, _ = self.compile(ast[2], scope)
        return (lambda env: range(lo(env), hi(env) + 1)), SetT(INT)

    def c_bin(self, ast, scope):
        op = ast[1]
        a, ta = self.compile(ast[2], scope)
        b, tb = self.compile(ast[3], scope)
        if op in ("and", "or", "implies", "iff"):
            self.need_bool(ta, scope)
            self.need_bool(tb, scope)
            return scope.alg.logic(op, a, b), BOOL
        if op in ("=", "≠"):
            return scope.alg.equal(a, b, negate=op == "≠"), BOOL
        if op == "in":
            if not hasattr(tb, "elem"):
                raise SpecError(f"{tb} is not a collection", scope.line)
            return scope.alg.contains(a, b), BOOL
        def number(fn, t):
            if isinstance(t, (IntT, AnyT)):
                return fn
            if isinstance(t, UnionT) and any(isinstance(p, IntT) for p in t.parts):
                return scope.alg.narrow(fn, INT, "is not a number")
            raise SpecError(f"'{op}' needs numbers, found {t}", scope.line)
        a, b = number(a, ta), number(b, tb)
        if op == "+":
            return (lambda env: a(env) + b(env)), INT
        if op == "-":
            return (lambda env: a(env) - b(env)), INT
        if op == "<":
            return (lambda env: a(env) < b(env)), BOOL
        if op == "<=":
            return (lambda env: a(env) <= b(env)), BOOL
        if op == ">":
            return (lambda env: a(env) > b(env)), BOOL
        return (lambda env: a(env) >= b(env)), BOOL

    def c_for(self, ast, scope):
        raise SpecError("'for' produces several items; it belongs in a list", scope.line)

    def c_quant(self, ast, scope):
        _, kind, var, domain, body = ast
        dom, dt = self.compile(domain, scope)
        if not hasattr(dt, "elem"):
            raise SpecError(f"{dt} is not a collection to range over", scope.line)
        test, bt = self.compile(body, scope.child(var, dt.elem))
        self.need_bool(bt, scope)
        fn = scope.alg.quant(kind, var, dom, test)
        if kind == "count":
            return fn, INT
        if kind == "those":
            return fn, SetT(dt.elem)
        return fn, BOOL

    def items(self, node, scope):
        """A list of `- expression` lines, where `for x in D: e` gives several."""
        values, types = [], []
        for c in node.children:
            if not c.text.startswith("- "):
                raise SpecError("expected a list item beginning '- '", c.line)
            ast = parse_expr(c.text[2:], c.line)
            if ast[0] == "for":
                _, var, domain, body = ast
                dom, dt = self.compile(domain, scope.at(c.line))
                fn, t = self.compile(body, scope.at(c.line).child(var, dt.elem))
                values += [fn({var: v}) for v in dom({})]
            else:
                fn, t = self.compile(ast, scope.at(c.line))
                values.append(fn({}))
            types.append(t)
        return values, join(types)


# --- concepts ------------------------------------------------------------

class Concept:
    def __init__(self, program, name, node):
        self.program, self.name, self.node = program, name, node
        self.sections = {}
        self.extend(node)
        self._type = None
        self._facts = {}
        self._cache = {}
        self._named = {}
        self._examples = {}
        self._parts = {}
        self._triggers = {}
        self._identity = None

    def extend(self, node):
        for c in node.children:
            if c.key is None:
                raise SpecError(f"expected a section such as 'fields:', found '{c.text}'", c.line)
            if c.key in self.sections and c.children:
                self.sections[c.key].children.extend(c.children)
            else:
                self.sections[c.key] = c

    @property
    def kind(self):
        s = self.sections
        for key, kind in (("changes", "transition"), ("sequence", "sequence"),
                          ("rules", "view"), ("transitions", "system")):
            if key in s:
                return kind
        return "data"

    def entries(self, section):
        node = self.sections.get(section)
        return node.children if node else []

    # data concepts

    @property
    def describes_values(self):
        return any(k in self.sections for k in ("one of", "fields", "is"))

    @property
    def type(self):
        if self._type is None:
            P, s = self.program, self.sections
            if "one of" in s:
                t = EnumT(split_top(s["one of"].value))
            elif "fields" in s:
                t = RecordT([(c.key, P.type_expr(c.value, c.line)) for c in s["fields"].children])
            elif "is" in s and s["is"].value == "Directory":
                n = s["is"]
                of = n.child("of")
                if of is None:
                    raise SpecError("a Directory needs 'of'", n.line)
                elem = P.type_expr(of.value, n.line)
                if not isinstance(elem, RecordT) or elem.concept is None or not elem.concept.identity_fields:
                    raise SpecError(f"a Directory holds things that have an identity, and {elem} declares none", n.line)
                t = DirT(elem)
            elif "is" in s:
                n = s["is"]
                if n.value != "Grid":
                    raise Unresolved(f"{n.value} is not a foundation concept", n.line)
                parts = {k: n.child(k) for k in ("positions", "holds")}
                if None in parts.values():
                    raise SpecError("a Grid needs 'positions' and 'holds'", n.line)
                t = GridT(P.type_expr(parts["positions"].value, n.line), P.type_expr(parts["holds"].value, n.line))
            else:
                raise SpecError(f"{self.name} does not describe values", self.node.line)
            t.concept = self
            self._type = t
        return self._type

    @property
    def identity_fields(self):
        """The fields that say which entity a value describes, outermost first."""
        if self._identity is None:
            node, names = self.sections.get("identity"), []

            def walk(n):
                for c in n.children:
                    names.append(c.key or c.text)
                    walk(c)
            if node is not None:
                names += split_top(node.value or "")
                walk(node)
                fields = self.type.names if isinstance(self.type, RecordT) else []
                for name in names:
                    if name not in fields:
                        raise SpecError(f"identity names '{name}', which is not a field of {self.name}", node.line)
            self._identity = names
        return self._identity

    @property
    def identity_type(self):
        if "_idt" not in self.__dict__:
            fields = [(n, t) for n, t in self.type.fields if n in self.identity_fields]
            fields.sort(key=lambda f: self.identity_fields.index(f[0]))
            for n, t in fields:
                if not t.scalar or isinstance(t, UnionT):
                    raise SpecError(f"'{n}' cannot be part of an identity: it is {t}", self.sections["identity"].line)
            if len(fields) == 1:
                self._idt = fields[0][1]
            else:
                self._idt = RecordT(fields)
                self._idt.label = f"{self.name}.identity"
        return self._idt

    @property
    def observations(self):
        """Conditions that are reported, where they apply and hold, when a value is yielded."""
        names = []
        for c in self.entries("observations"):
            name = c.text[2:].strip() if c.text.startswith("- ") else c.text
            if name not in self._derived_nodes() or self._derived_nodes()[name][1]:
                raise SpecError(f"an observation names a condition of {self.name}; '{name}' is not one", c.line)
            if self.fact(name)["type"] is not BOOL:
                raise SpecError(f"'{name}' is not a condition", c.line)
            names.append(name)
        return names

    @property
    def requirements(self):
        return [c.key for c in self.entries("valid")]

    @property
    def members(self):
        """The concept whose validity a directory's members must have, if any."""
        t = self.type if self.describes_values else None
        return t.elem.concept if isinstance(t, DirT) and t.elem.concept.has_valid else None

    @property
    def has_valid(self):
        return "valid" in self.sections or self.members is not None

    def _derived_nodes(self):
        if "_dn" not in self.__dict__:
            self._dn = {}
            for c in self.entries("derived"):
                m = re.match(r"([\w-]+)(?:\.<\s*([\w-]+)\s*:\s*(.+?)\s*>)?$", c.key or "")
                if not m:
                    raise SpecError(f"cannot read the name '{c.text}'", c.line)
                self._dn[m.group(1)] = (c, (m.group(2), m.group(3)) if m.group(2) else None)
        return self._dn

    def has_fact(self, name):
        if self.kind != "data":
            return False
        return name in self._derived_nodes() or name in self.requirements or (name == "valid" and self.has_valid)

    def fact_names(self):
        return list(self._derived_nodes()) + self.requirements

    def fact(self, name, alg=CONCRETE):
        if (name, alg) not in self._facts:
            self._facts[name, alg] = self._compile_fact(name, alg)
        return self._facts[name, alg]

    def _compile_fact(self, name, alg):
        P = self.program
        scope = Scope(self_concept=self, alg=alg)
        if name == "valid" and name not in self._derived_nodes():
            fn = None
            if self.members is not None:  # a directory is valid only if its members are
                kind = self.members
                if alg is CONCRETE:
                    each = lambda env: kind.eval_fact("valid", env["a member"])
                else:
                    inner = kind.fact("valid", alg)["fn"]
                    each = lambda env: inner({"self": env["a member"]})
                fn = alg.quant("every", "a member", lambda env: env["self"], each)
            for n in self.requirements:
                f = self.fact(n, alg)["fn"]
                fn = f if fn is None else alg.logic("and", fn, f)
            return dict(param=None, fn=fn or const(True), type=BOOL, table=None)
        if name in self.requirements:
            node = self.sections["valid"].child(name)
            fn, t = P.compile_text(node.expr_text(), scope, node.line)
            P.need_bool(t, scope.at(node.line))
            return dict(param=None, fn=fn, type=BOOL, table=None)
        node, param = self._derived_nodes()[name]
        if param:
            ptype = P.type_expr(param[1], node.line)
            fn, t = P.compile_text(node.expr_text(), scope.child(param[0], ptype), node.line)
            return dict(param=(param[0], ptype), fn=fn, type=t, table=None)
        if node.value is None:
            table, types = {}, []
            for c in node.children:
                if c.key is None or c.value is None:
                    raise SpecError("a case is written 'value: result'", c.line)
                k = P.compile_text(c.key, Scope(), c.line)[0]({})
                fn, t = P.compile_text(c.value, Scope(), c.line)
                table[k] = fn({})
                types.append(t)
            return dict(param=None, fn=alg.case(table, f"{self.name}.{name}"), type=join(types), table=table)
        fn, t = P.compile_text(node.expr_text(), scope, node.line)
        return dict(param=None, fn=fn, type=t, table=None)

    def eval_fact(self, name, me, arg=None):
        key = (name, me, arg)
        cache = self._cache
        if key in cache:
            return cache[key]
        d = self.fact(name)
        env = {"self": me}
        if d["param"]:
            if not d["param"][1].contains(arg):
                raise Inapplicable(f"{self.name}.{name} is not defined at {arg}")
            env[d["param"][0]] = arg
        v = cache[key] = d["fn"](env)
        return v

    @property
    def named(self):
        """Names of fixed values: `values:` of this concept, `constants:` of any type."""
        return {c.key: (section, c) for section in ("values", "constants") for c in self.entries(section)}

    def named_value(self, name):
        if name not in self._named:
            P = self.program
            section, node = self.named[name]
            if section == "values":
                self._named[name] = (P.read(node, self.type, Scope()), self.type)
            elif node.value is None:
                values, t = P.items(node, Scope())
                self._named[name] = (frozenset(values), SetT(t))
            else:
                fn, t = P.compile_text(node.expr_text(), Scope(), node.line)
                self._named[name] = (fn({}), t)
        return self._named[name]

    def triggers(self, alg=CONCRETE):
        """Changes that join any transition in which a condition becomes true."""
        if alg not in self._triggers:
            P, out = self.program, []
            for node in self.entries("triggers"):
                scope = Scope(self_concept=self, alg=alg)
                var, values = None, [None]
                for c in node.children:
                    if c.key not in ("for", "when", "changes"):
                        raise SpecError(f"'{c.key}' is not understood in a trigger", c.line)
                each = node.child("for")
                if each is not None:
                    m = re.match(r"([\w-]+)\s+in\s+(.+)$", each.value or "")
                    if not m:
                        raise SpecError("written 'for: name in collection'", each.line)
                    dom, dt = P.compile_text(m.group(2), Scope(), each.line)
                    var, values = m.group(1), list(dom({}))
                    scope = scope.child(var, dt.elem)
                when = node.child("when")
                text = when.expr_text() if when is not None else ""
                if not text.endswith(" becomes true"):
                    raise SpecError("a trigger needs 'when: condition becomes true'", node.line)
                cond, t = P.compile_text(text[:-len(" becomes true")], scope, when.line)
                P.need_bool(t, scope.at(when.line))
                changes = []
                for c in (node.child("changes").children if node.child("changes") else []):
                    _, steps, _ = self._destination(parse_expr(c.key, c.line), c.line, scope, self._own_part)
                    changes.append((steps, P.compile_text(c.value, scope, c.line)[0], c))
                out.append(SimpleNamespace(name=node.key, var=var, values=values, cond=cond, changes=changes))
            self._triggers[alg] = out
        return self._triggers[alg]

    def _own_part(self, name, line):
        t = self.type
        if not isinstance(t, RecordT) or name not in t.names:
            raise SpecError(f"{self.name} has no component '{name}' to replace", line)
        i = t.names.index(name)
        return None, [("f", i, None)], t.fields[i][1]

    # behaviour concepts: shared parts

    def signature(self):
        if "_sig" not in self.__dict__:
            P = self.program
            self._sig = tuple([(c.key, P.type_expr(c.value, c.line)) for c in self.entries(section)]
                              for section in ("inputs", "outputs"))
        return self._sig

    def parts(self, alg=CONCRETE):
        """The concept's conditions and changes, compiled for one engine."""
        if alg in self._parts:
            return self._parts[alg]
        P = self.program
        inputs, outputs = self.signature()
        part = SimpleNamespace(inputs=inputs, outputs=outputs,
                               scope=Scope(vars=dict(inputs), examples_of=self, alg=alg))
        self._parts[alg] = part  # before compiling: a sequence may apply itself
        try:
            part.requires = self._conditions("requires", part.scope)
            if self.kind == "transition":
                self._build_transition(part, alg)
            elif alg is not CONCRETE:
                raise Unsupported(f"a {self.kind} is evaluated only by enumeration", self.node.line)
            elif self.kind == "sequence":
                part.steps = [self._step(c, part.scope) for c in self.entries("sequence")]
            elif self.kind == "view":
                self._build_view(part)
        except Exception:
            del self._parts[alg]
            raise
        return part

    def prepare(self):
        self.__dict__.update(vars(self.parts()))

    def _conditions(self, section, scope):
        P, out = self.program, []
        for c in self.entries(section):
            if c.key is None:
                raise SpecError(f"a condition under '{section}' needs a name", c.line)
            fn, t = P.compile_text(c.expr_text(), scope, c.line)
            P.need_bool(t, scope.at(c.line))
            out.append((c.key, fn))
        return out

    @property
    def outcome_type(self):
        if "_ot" not in self.__dict__:
            outs = self.signature()[1]
            fields = {"accepted": BOOL, "rejected": BOOL, "output": StructT(outs)}
            if self.kind == "transition":
                fields["observed"] = StructT({o: BOOL for _, _, o in self.observing()})
            fields.update(outs)
            self._ot = StructT(fields)
        return self._ot

    def claim_scope(self, alg=CONCRETE):
        if self.kind == "data":
            return Scope(self_concept=self, alg=alg)
        if self.kind == "system":
            return Scope(alg=alg)
        inputs, outputs = self.signature()
        vars = dict(inputs)
        if self.kind in ("transition", "sequence"):
            vars.update(accepted=BOOL, rejected=BOOL, output=StructT(outputs))
            if self.kind == "transition":
                vars["observed"] = StructT({o: BOOL for _, _, o in self.observing()})
        return Scope(vars=vars, examples_of=self, alg=alg)

    def cases(self):
        """Every combination of inputs that meets `requires`."""
        self.prepare()
        names = [n for n, _ in self.inputs]
        domains = [t.all() for _, t in self.inputs]
        requires = [f for _, f in self.requires]
        for combo in product(*domains):
            env = dict(zip(names, combo))
            if all(f(env) for f in requires):
                yield env

    def run(self, inputs):
        self.prepare()
        if self.kind == "transition":
            return self._run_transition(inputs)
        if self.kind == "sequence":
            return self._run_sequence(inputs)
        raise SpecError(f"{self.name} cannot be applied")

    # transitions

    def _build_transition(self, part, alg):
        P = self.program
        ins, outs = dict(part.inputs), dict(part.outputs)

        def root(name, line):
            if name not in outs:
                raise SpecError(f"'{name}' is not a state this transition outputs", line)
            return name, [], outs[name]

        part.legal = self._conditions("legal", part.scope)
        part.changes = []
        for c in self.entries("changes"):
            if c.key is None or c.value is None:
                raise SpecError("a change is written 'destination: value'", c.line)
            name, steps, _ = self._destination(parse_expr(c.key, c.line), c.line, part.scope, root)
            fn, vt = P.compile_text(c.value, part.scope, c.line)
            applied = isinstance(vt, StructT) and "accepted" in vt.fields
            if applied and len(vt.fields["output"].fields) != 1:
                raise SpecError("a transition applied in a change must have one output", c.line)
            part.changes.append((name, steps, fn, c, applied))
        for name in outs:
            if name not in ins and not any(root == name and not steps for root, steps, *_ in part.changes):
                raise SpecError(f"output '{name}' is not an input, and no change gives it whole", self.node.line)
        part.triggers = [(n, t.concept.triggers(alg)) for n, t in part.outputs
                         if n in ins and t.concept is not None and t.concept.entries("triggers")]

    def _destination(self, ast, line, scope, root):
        """(root, steps, type) for a path such as game.board.<position>."""
        P = self.program
        if ast[0] == "name":
            return root(ast[1], line)
        if ast[0] == "field":
            name, steps, t = self._destination(ast[1], line, scope, root)
            if isinstance(t, UnionT):
                # A location inside one part of a union exists only where the value is that part.
                fits = [p for p in t.parts if isinstance(p, RecordT) and ast[2] in p.names]
                if len(fits) == 1:
                    t, steps = fits[0], steps + [("n", fits[0], None)]
            if not isinstance(t, RecordT) or ast[2] not in t.names:
                raise SpecError(f"{t} has no component '{ast[2]}' to replace", line)
            if (any(kind == "d" for kind, _, _ in steps) and t.concept is not None
                    and ast[2] in t.concept.identity_fields):
                raise SpecError(f"'{ast[2]}' is part of the identity of {t}: "
                                "a change inside a directory cannot make one member another", line)
            i = t.names.index(ast[2])
            return name, steps + [("f", i, None)], t.fields[i][1]
        if ast[0] == "index":
            name, steps, t = self._destination(ast[1], line, scope, root)
            arg, _ = P.compile(ast[2], scope.at(line))
            if isinstance(t, DirT):
                return name, steps + [("d", arg, t)], t.cell
            if not isinstance(t, GridT):
                raise SpecError(f"{t} has no locations to replace", line)
            return name, steps + [("i", arg, t)], t.cell
        raise SpecError("a destination is a path such as game.board.<position>", line)

    @staticmethod
    def _location(steps, env, node):
        loc = []
        for kind, a, t in steps:
            if kind in ("f", "n"):
                loc.append((kind, a))
            elif kind == "d":
                key = a(env)
                if not t.key.contains(key):
                    raise Inapplicable(f"'{node.key}' is not a location")
                loc.append((kind, key, t))
            else:
                try:
                    loc.append((kind, t.index[a(env)]))
                except KeyError:
                    raise Inapplicable(f"'{node.key}' is not a location")
        return tuple(loc)

    def effects(self, env):
        """(reasons for rejection, writes). A write is (root, location, value, source line, trigger)."""
        self.prepare()
        failed = tuple(n for n, f in self.legal if not f(env))
        if failed:
            return failed, []
        writes, refused = [], []
        for root, steps, fn, node, applied in self.changes:
            value = fn(env)
            if applied:
                if not value["accepted"]:
                    refused += [r for r in value["rejected"] if r not in refused]
                    continue
                value = next(iter(value["output"].values()))
            writes.append((root, self._location(steps, env, node), value, node, None))
        if refused:
            return tuple(refused), []
        for name, triggers in self.triggers:
            before = after = env[name]
            for root, loc, value, _, _ in writes:
                if root == name:
                    after = _put(after, loc, value)
            for trigger in triggers:
                for x in trigger.values:
                    old, new = {"self": before}, {"self": after}
                    if trigger.var:
                        old[trigger.var] = new[trigger.var] = x
                    if not trigger.cond(old) and trigger.cond(new):
                        for steps, fn, node in trigger.changes:
                            writes.append((name, self._location(steps, old, node), fn(old), node, trigger.name))
        return (), writes

    def _run_transition(self, env):
        failed, writes = self.effects(env)
        if failed:
            return {"accepted": False, "rejected": failed}
        for i, (root, loc, _, node, _) in enumerate(writes):
            for root2, loc2, _, node2, _ in writes[:i]:
                n = min(len(loc), len(loc2))
                if root == root2 and loc[:n] == loc2[:n]:
                    raise WriteConflict(node2, node)
        out = {}
        for name, t in self.outputs:
            v = env.get(name)
            for root, loc, new, node, _ in writes:
                if root == name:
                    try:
                        v = _put(v, loc, new)
                    except Inapplicable as e:
                        raise Inapplicable(f"'{node.key}' is not applicable: {e}")
            if not t.contains(v):
                raise TypeFailure(f"output '{name}' is not a {t}")
            out[name] = v
        findings = self.observe(out)
        result = {"accepted": True, "rejected": (), "output": out, "findings": findings,
                  "observed": {name: state == "reported" for (_, name), state in findings.items()}}
        result.update(out)
        return result

    def observing(self):
        """(output, its concept, observation) for every observation an output activates."""
        if "_obs" not in self.__dict__:
            found = [(n, t.concept, o) for n, t in self.signature()[1]
                     if t.concept is not None and t.concept.kind == "data" for o in t.concept.observations]
            names = [o for _, _, o in found]
            if len(set(names)) != len(names):
                raise SpecError(f"two outputs of {self.name} have an observation of the same name", self.node.line)
            self._obs = found
        return self._obs

    def observe(self, out):
        """(output, observation) -> 'reported', 'clear' or 'does not apply'."""
        findings = {}
        for name, kind, o in self.observing():
            try:
                findings[name, o] = "reported" if kind.eval_fact(o, out[name]) else "clear"
            except Inapplicable:
                findings[name, o] = "does not apply"
        return findings

    # sequences

    def _step(self, node, scope):
        P = self.program
        m = re.match(r"for\s+([\w-]+)\s+in\s+(.+)$", node.key or "")
        if m and node.value is None:
            dom, dt = P.compile_text(m.group(2), scope, node.line)
            if not hasattr(dt, "elem"):
                raise SpecError(f"{dt} is not a collection to step through", node.line)
            inner = scope.child(m.group(1), dt.elem)
            return ("for", m.group(1), dom, [self._step(c, inner) for c in node.children], dt.elem)
        if node.key is None or node.value is None:
            raise SpecError("a step is written 'name: transition(inputs)'", node.line)
        fn, t = P.compile_text(node.value, scope, node.line)
        if node.key not in scope.vars or not isinstance(t, StructT) or node.key not in t.fields:
            raise SpecError(f"'{node.value}' does not produce '{node.key}'", node.line)
        return ("set", node.key, fn, node)

    def _run_sequence(self, inputs):
        env = dict(inputs)
        count = [0]

        class Stop(Exception):
            pass

        def execute(steps):
            for step in steps:
                if step[0] == "for":
                    for v in step[2](env):
                        env[step[1]] = v
                        execute(step[3])
                else:
                    count[0] += 1
                    r = step[2](env)
                    if not r["accepted"]:
                        raise Stop(r["rejected"])
                    env[step[1]] = r[step[1]]

        try:
            execute(self.steps)
        except Stop as stop:
            return {"accepted": False, "rejected": stop.args[0], "at": count[0],
                    "state": {n: env[n] for n, _ in self.outputs}}
        out = {n: env[n] for n, _ in self.outputs}
        result = {"accepted": True, "rejected": (), "output": out}
        result.update(out)
        return result

    # views

    def _build_view(self, part):
        P = self.program
        part.establishes = [(c.key, P.type_expr(c.value, c.line)) for c in self.entries("establishes")]
        dests = dict(part.establishes)
        part.rules = []
        for r in self.entries("rules"):
            rule = dict(name=r.key, priority=0, when=None, when_text=None, gives=[], line=r.line)
            for c in r.children:
                if c.key == "priority":
                    rule["priority"] = int(c.value)
                elif c.key == "when":
                    fn, t = P.compile_text(c.expr_text(), part.scope, c.line)
                    P.need_bool(t, part.scope.at(c.line))
                    rule["when"], rule["when_text"] = fn, c.expr_text()
                elif c.key in dests:
                    rule["gives"].append((c.key, P.compile_text(c.expr_text(), part.scope, c.line)[0], c.expr_text()))
                else:
                    raise SpecError(f"rule '{r.key}' gives '{c.key}', which {self.name} does not establish", c.line)
            part.rules.append(rule)

    def contributions(self, env):
        """destination -> [(priority, rule name, value)], highest priority first."""
        out = {d: [] for d, _ in self.establishes}
        for rule in self.rules:
            if rule["when"] is None or rule["when"](env):
                for dest, fn, _ in rule["gives"]:
                    out[dest].append((rule["priority"], rule["name"], fn(env)))
        for d in out:
            out[d].sort(key=lambda c: -c[0])
        return out

    def resolve(self, env, contributions=None):
        """(destination -> (value, rule), problems)."""
        view, problems = {}, []
        cons = contributions or self.contributions(env)
        for dest, t in self.establishes:
            cs = cons[dest]
            if not cs:
                problems.append(f"nothing establishes {dest}")
                continue
            clash = None
            for priority in sorted({c[0] for c in cs}, reverse=True):
                level = [c for c in cs if c[0] == priority]
                if len({c[2] for c in level}) > 1:
                    clash = f"{dest}: " + " competes with ".join(
                        f"{c[1]} ({t.show(c[2])})" for c in level) + f" at priority {priority}"
                    break
            if clash:
                problems.append(clash)
            elif not t.contains(cs[0][2]):
                problems.append(f"{dest}: {cs[0][1]} gives {cs[0][2]}, which is not a {t}")
            view[dest] = (cs[0][2], cs[0][1])
        return view, problems

    # systems

    def system(self):
        """(initial state, its type, [(transition, name of its state input)])."""
        if "_sys" not in self.__dict__:
            P, s = self.program, self.sections
            fn, t = P.compile_text(s["initial"].expr_text(), Scope(), s["initial"].line)
            moves = []
            for name in split_top(s["transitions"].value or ""):
                if name not in P.concepts or P.concepts[name].kind != "transition":
                    raise Unresolved(f"{name} is not a transition", s["transitions"].line)
                c = P.concepts[name]
                inputs, outputs = c.signature()
                state = [n for n, it in inputs if n in dict(outputs) and it is t]
                if len(state) != 1:
                    raise SpecError(f"{name} does not take and return one {t}", s["transitions"].line)
                moves.append((c, state[0]))
            self._sys = (fn({}), t, moves)
        return self._sys

    @property
    def state_type(self):
        return self.system()[1]

    def reachable(self):
        if "_reach" not in self.__dict__:
            initial, t, moves = self.system()
            t.all()  # an unbounded state type cannot be explored
            seen, frontier = {initial}, [initial]
            while frontier:
                state = frontier.pop()
                for c, state_name in moves:
                    c.prepare()
                    others = [(n, it.all()) for n, it in c.inputs if n != state_name]
                    for combo in product(*[vs for _, vs in others]):
                        env = dict(zip([n for n, _ in others], combo))
                        env[state_name] = state
                        if not all(f(env) for _, f in c.requires):
                            continue
                        r = c.run(env)
                        if r["accepted"] and r[state_name] not in seen:
                            seen.add(r[state_name])
                            frontier.append(r[state_name])
            self._reach = frozenset(seen)
        return self._reach

    # examples

    @property
    def example_nodes(self):
        return {c.key: c for c in self.entries("examples")}

    @property
    def example_type(self):
        inputs, outputs = self.signature()
        if self.kind == "view":
            outputs = [(c.key, self.program.type_expr(c.value, c.line)) for c in self.entries("establishes")]
        return StructT({"given": StructT(inputs), "output": StructT(outputs)})

    def example(self, name):
        """The inputs an example gives and what the concept makes of them."""
        if name not in self._examples:
            self.prepare()
            node = self.example_nodes[name]
            given = node.child("given")
            if given is None:
                raise SpecError(f"example '{name}' has no 'given'", node.line)
            inputs = self.program.read(given, StructT(self.inputs), Scope(examples_of=self))
            record = {"given": inputs}
            if self.kind == "view":
                view, problems = self.resolve(dict(inputs))
                record["output"] = {d: v for d, (v, _) in view.items()}
                record["problems"] = problems
            else:
                outcome = self.run(dict(inputs))
                record["outcome"] = outcome
                if outcome["accepted"]:
                    record["output"] = outcome["output"]
            self._examples[name] = record
        return self._examples[name]


def _put(value, loc, new):
    if not loc:
        return new
    step = loc[0]
    if step[0] == "d":
        _, key, t = step
        cell = _put(t.lookup(value, key), loc[1:], new)
        rest = frozenset(m for m in value if t.key_of(m) != key)
        if cell == NIL:
            return rest
        if not isinstance(cell, tuple) or t.key_of(cell) != key:
            raise Inapplicable("the value's identity is not the location it is put at")
        return rest | {cell}
    if step[0] == "n":
        if not step[1].contains(value):
            raise Inapplicable(f"there is no {step[1]} at the location")
        return _put(value, loc[1:], new)
    items = list(value)
    items[step[1]] = _put(value[step[1]], loc[1:], new)
    return tuple(items)
