"""Types, concepts and evaluation.

Values are plain immutable Python data: symbols are strings, records and
grids are tuples, sets are frozensets, lists are tuples. A value does not
carry its type; the specification's declarations do.

`Grid`, `Set`, `List`, `Bool`, `Count` and integer ranges are foundation
concepts. Their meaning is this file, which is the trusted part.
"""
import re
from itertools import product
from textwrap import indent

from .syntax import Node, SpecError, Unresolved, chain, parse_expr, parse_source, split_top

NIL = "Nil"
_MISSING = object()


class Unbounded(SpecError):
    """A domain that cannot be enumerated."""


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
        block = "\n" in s or isinstance(t, GridT) or (isinstance(t, RecordT) and not t.compact)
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
    def __init__(self, vars=None, self_concept=None, examples_of=None, line=None):
        self.vars = dict(vars or {})
        self.self_concept = self_concept
        self.examples_of = examples_of
        self.line = line

    def child(self, name, type):
        s = Scope(self.vars, self.self_concept, self.examples_of, self.line)
        s.vars[name] = type
        return s

    def at(self, line):
        s = Scope(self.vars, self.self_concept, self.examples_of, line)
        return s


def const(v):
    return lambda env: v


# --- the program ---------------------------------------------------------

SECTIONS = {
    "data": {"one of", "is", "fields", "values", "constants", "derived", "valid", "claims"},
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
            t = EnumT((NIL,))
            t.label = NIL
            return t
        if text in self.concepts:
            return self.concepts[text].type
        raise Unresolved(f"{text} is not defined", line)

    # reading literal values

    def read(self, node, t, scope):
        """The value written at `node`, which must belong to type `t`."""
        if node.value is None:
            if not node.children:
                raise SpecError(f"'{node.key}' has no value", node.line)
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
            if c.has_fact(name):
                return self.member(me, name, scope)
        c = scope.examples_of
        if c is not None and name in c.example_nodes:
            return (lambda env: c.example(name)), c.example_type
        return None

    def concept_member(self, c, rest, scope):
        """What `Concept` or `Concept.name` denotes; returns it and the unused path."""
        if not rest:
            t = c.type
            return ((lambda env: t.all()), SetT(t)), rest
        name = rest[0]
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
            def get(env):
                try:
                    return fn(env)[name]
                except KeyError:
                    raise Inapplicable(f"there is no {name} here")
            return get, t.fields[name]
        owner = self.fact_owner(t, name)
        if owner is None:
            raise SpecError(f"'{name}' is not defined on {t}", scope.line)
        d = owner.fact(name)
        if d["param"]:
            return fn, FamilyT(owner, name)
        return (lambda env: owner.eval_fact(name, fn(env))), d["type"]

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
            index = t.index

            def cell(env):
                try:
                    return fn(env)[index[arg(env)]]
                except KeyError:
                    raise Inapplicable("not a position of this grid")
            return cell, t.cell
        if isinstance(t, FamilyT):
            owner, name = t.owner, t.name
            return (lambda env: owner.eval_fact(name, fn(env), arg(env))), owner.fact(name)["type"]
        raise SpecError(f"{t} has no locations to index", scope.line)

    def c_call(self, ast, scope):
        segments = chain(ast[1])
        c = self.concepts.get(".".join(segments)) if segments else None
        if c is None or c.kind not in ("transition", "sequence"):
            raise Unresolved(f"{'.'.join(segments or ['this'])} cannot be applied", scope.line)
        c.prepare()
        if len(ast[2]) != len(c.inputs):
            raise SpecError(f"{c.name} takes {len(c.inputs)} inputs", scope.line)
        args = [(n, self.compile(a, scope)[0]) for (n, _), a in zip(c.inputs, ast[2])]
        return (lambda env: c.run({n: f(env) for n, f in args})), c.outcome_type

    def need_bool(self, t, scope):
        if t is not BOOL and t is not ANY:
            raise SpecError(f"expected a condition, found {t}", scope.line)

    def c_not(self, ast, scope):
        fn, t = self.compile(ast[1], scope)
        self.need_bool(t, scope)
        return (lambda env: not fn(env)), BOOL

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
        if op == "and":
            return (lambda env: a(env) and b(env)), BOOL
        if op == "or":
            return (lambda env: a(env) or b(env)), BOOL
        if op == "implies":
            return (lambda env: (not a(env)) or b(env)), BOOL
        if op == "iff":
            return (lambda env: a(env) == b(env)), BOOL
        if op == "=":
            return (lambda env: a(env) == b(env)), BOOL
        if op == "≠":
            return (lambda env: a(env) != b(env)), BOOL
        if op == "in":
            if not hasattr(tb, "elem"):
                raise SpecError(f"{tb} is not a collection", scope.line)
            return (lambda env: a(env) in b(env)), BOOL
        for t in (ta, tb):
            if not isinstance(t, (IntT, AnyT)):
                raise SpecError(f"'{op}' needs numbers, found {t}", scope.line)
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
            return (lambda env: not falsified(env)), BOOL
        if kind == "some":
            return satisfied, BOOL
        if kind == "no":
            return (lambda env: not satisfied(env)), BOOL
        if kind == "count":
            return (lambda env: sum(1 for _ in matching(env))), INT
        return (lambda env: frozenset(matching(env))), SetT(dt.elem)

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
        self._ready = False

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
    def requirements(self):
        return [c.key for c in self.entries("valid")]

    @property
    def has_valid(self):
        return "valid" in self.sections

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

    def fact(self, name):
        if name not in self._facts:
            self._facts[name] = self._compile_fact(name)
        return self._facts[name]

    def _compile_fact(self, name):
        P = self.program
        scope = Scope(self_concept=self)
        if name == "valid" and name not in self._derived_nodes():
            fns = [self.fact(n)["fn"] for n in self.requirements]
            return dict(param=None, fn=lambda env: all(f(env) for f in fns), type=BOOL, table=None)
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

            def case(env):
                try:
                    return table[env["self"]]
                except KeyError:
                    raise Inapplicable(f"{self.name}.{name} has no case for {env['self']}")
            return dict(param=None, fn=case, type=join(types), table=table)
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

    # behaviour concepts: shared parts

    def prepare(self):
        if self._ready:
            return
        P, s = self.program, self.sections

        def typed(section):
            return [(c.key, P.type_expr(c.value, c.line)) for c in self.entries(section)]

        self.inputs = typed("inputs")
        self.outputs = typed("outputs")
        self.scope = Scope(vars=dict(self.inputs), examples_of=self)
        self.requires = self._conditions("requires")
        if self.kind == "transition":
            self._prepare_transition()
        elif self.kind == "sequence":
            self._ready = True  # a sequence may apply itself or later concepts
            self.steps = [self._step(c, self.scope) for c in self.entries("sequence")]
        elif self.kind == "view":
            self._prepare_view()
        self._ready = True

    def _conditions(self, section):
        P, out = self.program, []
        for c in self.entries(section):
            if c.key is None:
                raise SpecError(f"a condition under '{section}' needs a name", c.line)
            fn, t = P.compile_text(c.expr_text(), self.scope, c.line)
            P.need_bool(t, self.scope.at(c.line))
            out.append((c.key, fn))
        return out

    @property
    def outcome_type(self):
        if "_ot" not in self.__dict__:
            P = self.program
            outs = [(c.key, P.type_expr(c.value, c.line)) for c in self.entries("outputs")]
            fields = {"accepted": BOOL, "rejected": BOOL, "output": StructT(outs)}
            fields.update(outs)
            self._ot = StructT(fields)
        return self._ot

    def claim_scope(self):
        self.prepare()
        if self.kind == "data":
            return Scope(self_concept=self)
        if self.kind == "system":
            return Scope()
        vars = dict(self.inputs)
        if self.kind in ("transition", "sequence"):
            vars.update(accepted=BOOL, rejected=BOOL, output=StructT(self.outputs))
        return Scope(vars=vars, examples_of=self)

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

    def _prepare_transition(self):
        P = self.program
        self.legal = self._conditions("legal")
        self.changes = []
        for c in self.entries("changes"):
            if c.key is None or c.value is None:
                raise SpecError("a change is written 'destination: value'", c.line)
            root, steps, _ = self._destination(parse_expr(c.key, c.line), c.line)
            fn, _ = P.compile_text(c.value, self.scope, c.line)
            self.changes.append((root, steps, fn, c))
        ins = dict(self.inputs)
        for name, t in self.outputs:
            if name not in ins:
                raise SpecError(f"output '{name}' is not an input, so nothing establishes it", self.node.line)

    def _destination(self, ast, line):
        P = self.program
        if ast[0] == "name":
            outs = dict(self.outputs)
            if ast[1] not in outs or ast[1] not in dict(self.inputs):
                raise SpecError(f"'{ast[1]}' is not a state this transition outputs", line)
            return ast[1], [], outs[ast[1]]
        if ast[0] == "field":
            root, steps, t = self._destination(ast[1], line)
            if not isinstance(t, RecordT) or ast[2] not in t.names:
                raise SpecError(f"{t} has no component '{ast[2]}' to replace", line)
            i = t.names.index(ast[2])
            return root, steps + [("f", i, None)], t.fields[i][1]
        if ast[0] == "index":
            root, steps, t = self._destination(ast[1], line)
            if not isinstance(t, GridT):
                raise SpecError(f"{t} has no locations to replace", line)
            arg, _ = P.compile(ast[2], self.scope.at(line))
            return root, steps + [("i", arg, t)], t.cell
        raise SpecError("a destination is a path such as game.board.<position>", line)

    def writes(self, env):
        """The concrete (root, location, value, source) of each change."""
        out = []
        for root, steps, fn, node in self.changes:
            try:
                loc = tuple(a if kind == "f" else t.index[a(env)] for kind, a, t in steps)
            except KeyError:
                raise Inapplicable(f"'{node.key}' is not a location")
            out.append((root, loc, fn(env), node))
        return out

    def _run_transition(self, env):
        failed = tuple(n for n, f in self.legal if not f(env))
        if failed:
            return {"accepted": False, "rejected": failed}
        writes = self.writes(env)
        for i, (root, loc, _, node) in enumerate(writes):
            for root2, loc2, _, node2 in writes[:i]:
                n = min(len(loc), len(loc2))
                if root == root2 and loc[:n] == loc2[:n]:
                    raise WriteConflict(node2, node)
        out = {}
        for name, t in self.outputs:
            v = env[name]
            for root, loc, new, _ in writes:
                if root == name:
                    v = _put(v, loc, new)
            if not t.contains(v):
                raise TypeFailure(f"output '{name}' is not a {t}")
            out[name] = v
        result = {"accepted": True, "rejected": (), "output": out}
        result.update(out)
        return result

    # sequences

    def _step(self, node, scope):
        P = self.program
        m = re.match(r"for\s+([\w-]+)\s+in\s+(.+)$", node.key or "")
        if m and node.value is None:
            dom, dt = P.compile_text(m.group(2), scope, node.line)
            if not hasattr(dt, "elem"):
                raise SpecError(f"{dt} is not a collection to step through", node.line)
            inner = scope.child(m.group(1), dt.elem)
            return ("for", m.group(1), dom, [self._step(c, inner) for c in node.children])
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

    def _prepare_view(self):
        P = self.program
        self.establishes = [(c.key, P.type_expr(c.value, c.line)) for c in self.entries("establishes")]
        dests = dict(self.establishes)
        self.rules = []
        for r in self.entries("rules"):
            rule = dict(name=r.key, priority=0, when=None, when_text=None, gives=[], line=r.line)
            for c in r.children:
                if c.key == "priority":
                    rule["priority"] = int(c.value)
                elif c.key == "when":
                    fn, t = P.compile_text(c.expr_text(), self.scope, c.line)
                    P.need_bool(t, self.scope.at(c.line))
                    rule["when"], rule["when_text"] = fn, c.expr_text()
                elif c.key in dests:
                    rule["gives"].append((c.key, P.compile_text(c.expr_text(), self.scope, c.line)[0], c.expr_text()))
                else:
                    raise SpecError(f"rule '{r.key}' gives '{c.key}', which {self.name} does not establish", c.line)
            self.rules.append(rule)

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

    def _system(self):
        if "_sys" not in self.__dict__:
            P, s = self.program, self.sections
            fn, t = P.compile_text(s["initial"].expr_text(), Scope(), s["initial"].line)
            moves = []
            for name in split_top(s["transitions"].value or ""):
                if name not in P.concepts or P.concepts[name].kind != "transition":
                    raise Unresolved(f"{name} is not a transition", s["transitions"].line)
                c = P.concepts[name]
                c.prepare()
                state = [n for n, it in c.inputs if n in dict(c.outputs) and it is t]
                if len(state) != 1:
                    raise SpecError(f"{name} does not take and return one {t}", s["transitions"].line)
                moves.append((c, state[0]))
            self._sys = (fn({}), t, moves)
        return self._sys

    @property
    def state_type(self):
        return self._system()[1]

    def reachable(self):
        if "_reach" not in self.__dict__:
            initial, t, moves = self._system()
            seen, frontier = {initial}, [initial]
            while frontier:
                state = frontier.pop()
                for c, state_name in moves:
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
        self.prepare()
        out = self.establishes if self.kind == "view" else self.outputs
        return StructT({"given": StructT(self.inputs), "output": StructT(out)})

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
    items = list(value)
    items[loc[0]] = _put(value[loc[0]], loc[1:], new)
    return tuple(items)
