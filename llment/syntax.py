"""Source structure and expression syntax.

A specification is a tree of lines nested by indentation. Each line is
`key: value`, `key:` with nested lines, or bare text. The tree carries no
meaning of its own: the interface a line sits under decides how it is read.

Expressions, loosest binding first:

    every|some|no|count|those x in D: body     body runs to the end
    a iff b
    a implies b
    a or b
    a and b
    not a
    a = b   a ≠ b   a < b   a <= b   a > b   a >= b   a in s
    a applies                                  a can be evaluated here
    a .. b
    a + b   a - b                              spaces are required
    a.name   a.<index>   f(args)
    name   123   true   false   (expression)   (a, b)
"""
import re


class SpecError(Exception):
    def __init__(self, message, line=None):
        super().__init__(message)
        self.message = message
        self.line = line

    def __str__(self):
        return f"line {self.line}: {self.message}" if self.line else self.message


class Unresolved(SpecError):
    """A reference to something the specification does not define."""


# --- lines and nesting ---------------------------------------------------

def split_key(text):
    """Split `key: value` at the first colon outside brackets."""
    depth = angle = 0
    i, n = 0, len(text)
    while i < n:
        c = text[i]
        if text.startswith(".<", i):
            angle += 1
            i += 2
            continue
        if c == ">" and angle:
            angle -= 1
        elif c in "([":
            depth += 1
        elif c in ")]":
            depth -= 1
        elif c == ":" and not depth and not angle and (i + 1 == n or text[i + 1] == " "):
            return text[:i].strip(), (text[i + 1:].strip() or None)
        i += 1
    return None, text


def split_top(text, sep=","):
    """Split at separators outside brackets."""
    parts, depth, start = [], 0, 0
    for i, c in enumerate(text):
        if c in "([<":
            depth += 1
        elif c in ")]>":
            depth -= 1
        elif c == sep and depth == 0:
            parts.append(text[start:i].strip())
            start = i + 1
    last = text[start:].strip()
    if last:
        parts.append(last)
    return parts


class Node:
    __slots__ = ("text", "line", "children", "_kv")

    def __init__(self, text, line, children=None):
        self.text = text
        self.line = line
        self.children = children if children is not None else []
        self._kv = None

    def _split(self):
        if self._kv is None:
            self._kv = split_key(self.text)
        return self._kv

    @property
    def key(self):
        return self._split()[0]

    @property
    def value(self):
        return self._split()[1]

    def child(self, key):
        for c in self.children:
            if c.key == key:
                return c
        return None

    def expr_text(self):
        """The value, with nested lines read as its continuation."""
        def flat(n):
            return " ".join([n.text] + [flat(c) for c in n.children])
        return " ".join([self.value or ""] + [flat(c) for c in self.children]).strip()


def spec_lines(text, markdown):
    """Yield (line number, text). In markdown, only ```spec blocks count."""
    inside = not markdown
    for number, line in enumerate(text.splitlines(), 1):
        if markdown:
            stripped = line.strip()
            if not inside and stripped == "```spec":
                inside = True
                continue
            if inside and stripped == "```":
                inside = False
                continue
        if inside:
            yield number, line


def parse_tree(lines):
    root = Node("", 0)
    stack = [(-1, root)]
    for number, line in lines:
        if "\t" in line:
            raise SpecError("indent with spaces, not tabs", number)
        text = line.strip()
        if not text or text.startswith("#"):
            continue
        indent = len(line) - len(line.lstrip(" "))
        while stack[-1][0] >= indent:
            stack.pop()
        node = Node(text, number)
        stack[-1][1].children.append(node)
        stack.append((indent, node))
    return root


def parse_source(text, markdown=False):
    return parse_tree(spec_lines(text, markdown))


# --- expressions ---------------------------------------------------------

BINDERS = ("every", "some", "no", "count", "those", "for")
KEYWORDS = set(BINDERS) | {"in", "and", "or", "not", "implies", "iff", "true", "false", "applies"}
COMPARE = {"=", "≠", "!=", "<", "<=", ">", ">=", "in"}

_TOKEN = re.compile(
    r"\s*(?:(?P<num>\d+)"
    r"|(?P<id>[A-Za-z_][A-Za-z0-9_]*(?:-[A-Za-z][A-Za-z0-9_]*)*)"
    r"|(?P<op>\.<|\.\.|!=|<=|>=|≠|[.()\[\],:=<>+\-]))"
)


def tokenize(text, line=None):
    tokens, i, angle = [], 0, 0
    text = text.rstrip()
    while i < len(text):
        rest = text[i:].lstrip()
        if angle and rest.startswith(">"):
            i = len(text) - len(rest) + 1
            angle -= 1
            tokens.append(("close", ">"))
            continue
        m = _TOKEN.match(text, i)
        if not m:
            raise SpecError(f"cannot read '{text[i:].strip()}'", line)
        i = m.end()
        if m.group("num"):
            tokens.append(("num", m.group("num")))
        elif m.group("id"):
            tokens.append(("id", m.group("id")))
        else:
            op = m.group("op")
            if op == ".<":
                angle += 1
            tokens.append(("op", op))
    tokens.append(("end", ""))
    return tokens


class Parser:
    def __init__(self, text, line=None):
        self.text, self.line = text, line
        self.tokens = tokenize(text, line)
        self.i = 0

    def peek(self):
        return self.tokens[self.i]

    def at(self, *texts):
        kind, text = self.tokens[self.i]
        return kind != "num" and kind != "end" and text in texts

    def take(self, text=None):
        kind, got = self.tokens[self.i]
        if text is not None and got != text:
            self.fail(f"expected '{text}'")
        self.i += 1
        return got

    def fail(self, why):
        found = self.peek()[1] or "the end"
        raise SpecError(f"{why}, found '{found}' in '{self.text}'", self.line)

    def parse(self):
        e = self.expr()
        if self.peek()[0] != "end":
            self.fail("unexpected text")
        return e

    def expr(self):
        left = self.implies()
        if self.at("iff"):
            self.take()
            return ("bin", "iff", left, self.implies())
        return left

    def implies(self):
        left = self.disjunction()
        if self.at("implies"):
            self.take()
            return ("bin", "implies", left, self.implies())
        return left

    def disjunction(self):
        left = self.conjunction()
        while self.at("or"):
            self.take()
            left = ("bin", "or", left, self.conjunction())
        return left

    def conjunction(self):
        left = self.negation()
        while self.at("and"):
            self.take()
            left = ("bin", "and", left, self.negation())
        return left

    def negation(self):
        if self.peek() == ("id", "not"):
            self.take()
            return ("not", self.negation())
        if self.peek()[0] == "id" and self.peek()[1] in BINDERS:
            return self.binder()
        return self.comparison()

    def binder(self):
        kind = self.take()
        if self.peek()[0] != "id" or self.peek()[1] in KEYWORDS:
            self.fail(f"expected a name after '{kind}'")
        var = self.take()
        self.take("in")
        domain = self.range()
        self.take(":")
        body = self.expr()
        return ("for", var, domain, body) if kind == "for" else ("quant", kind, var, domain, body)

    def comparison(self):
        left = self.range()
        if self.peek() == ("id", "applies"):
            self.take()
            return ("applies", left)
        if self.at(*COMPARE):
            op = self.take()
            return ("bin", "≠" if op == "!=" else op, left, self.range())
        return left

    def range(self):
        left = self.additive()
        if self.at(".."):
            self.take()
            return ("range", left, self.additive())
        return left

    def additive(self):
        left = self.postfix()
        while self.at("+", "-"):
            op = self.take()
            left = ("bin", op, left, self.postfix())
        return left

    def postfix(self):
        e = self.primary()
        while True:
            if self.at("."):
                self.take()
                if self.peek()[0] != "id":
                    self.fail("expected a name after '.'")
                e = ("field", e, self.take())
            elif self.at(".<"):
                self.take()
                index = self.additive()
                if self.peek()[0] != "close":
                    self.fail("expected '>'")
                self.take()
                e = ("index", e, index)
            elif self.at("("):
                self.take()
                args = []
                while not self.at(")"):
                    args.append(self.expr())
                    if not self.at(")"):
                        self.take(",")
                self.take(")")
                e = ("call", e, args)
            else:
                return e

    def primary(self):
        kind, text = self.peek()
        if kind == "num":
            self.take()
            return ("num", int(text))
        if kind == "id":
            if text in ("true", "false"):
                self.take()
                return ("bool", text == "true")
            if text in KEYWORDS:
                self.fail("expected a value")
            self.take()
            return ("name", text)
        if self.at("("):
            self.take()
            items = [self.expr()]
            while self.at(","):
                self.take()
                items.append(self.expr())
            self.take(")")
            return items[0] if len(items) == 1 else ("record", items)
        self.fail("expected a value")


def parse_expr(text, line=None):
    return Parser(text, line).parse()


def chain(ast):
    """The segments of a pure `a.b.c` path, or None."""
    if ast[0] == "name":
        return [ast[1]]
    if ast[0] == "field":
        head = chain(ast[1])
        return head + [ast[2]] if head else None
    return None
