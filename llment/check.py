"""Discharge a specification's obligations, claims and examples.

Verdicts:
  proved      held in every case; the cases were all enumerated
  checked     held in the one case an example gives
  failed      a case was found in which it does not hold
  unresolved  could not be settled: an undefined reference, or a domain
              that cannot be enumerated
"""
from collections import Counter
from dataclasses import dataclass
from textwrap import indent

from .core import Inapplicable, Scope, SetT, TypeFailure, Unbounded, WriteConflict, show_fields
from .syntax import SpecError, split_top


@dataclass
class Result:
    concept: str
    kind: str      # obligation, claim, example
    name: str
    verdict: str
    cases: int = 0
    detail: str = ""
    line: int = 0


def show_env(concept, env):
    return show_fields([(n, t, env[n]) for n, t in concept.inputs if n in env])


class Tally:
    """One thing to establish over many cases."""
    def __init__(self, concept, kind, name, line=0):
        self.result = Result(concept.name, kind, name, "proved", line=line)
        self.open = True

    def passed(self):
        self.result.cases += 1

    def fail(self, detail):
        self.result.verdict, self.result.detail, self.open = "failed", detail, False

    def unresolved(self, why):
        self.result.verdict, self.result.detail, self.open = "unresolved", str(why), False


def compile_claims(concept, out):
    """(tally, fn) for each claim that can be read; the rest are unresolved."""
    P, claims = concept.program, []
    for node in concept.entries("claims"):
        tally = Tally(concept, "claim", node.key or node.text, node.line)
        out.append(tally.result)
        try:
            scope = concept.claim_scope()
            if concept.kind == "system":
                scope = Scope(vars={"reachable": SetT(concept.state_type)})
            fn, t = P.compile_text(node.expr_text(), scope, node.line)
            P.need_bool(t, scope.at(node.line))
            claims.append((tally, fn))
        except SpecError as e:
            tally.unresolved(e)
    return claims


def evaluate(tally, fn, env, where):
    if not tally.open:
        return
    try:
        ok = fn(env)
    except (Inapplicable, KeyError) as e:
        what = e.args[0] if isinstance(e, Inapplicable) else f"there is no {e.args[0]} here"
        tally.fail(f"not applicable ({what}) when\n{indent(where(), '  ')}")
        return
    if ok:
        tally.passed()
    else:
        tally.fail(f"does not hold when\n{indent(where(), '  ')}")


def check(program, only=None):
    """Settle everything in the program, or in the concepts named by `only`."""
    out = []
    for name, line, message in program.problems:
        out.append(Result(name, "section", message, "unresolved", line=line))
    for concept in program.concepts.values():
        if only is not None and concept.name not in only:
            continue
        try:
            {"data": check_data, "transition": check_transition, "sequence": check_transition,
             "view": check_view, "system": check_system}[concept.kind](concept, out)
        except SpecError as e:
            out.append(Result(concept.name, "concept", "definition", "unresolved", detail=str(e), line=e.line or 0))
    return out


def check_data(c, out):
    # Every definition must at least be readable.
    for name in c.fact_names():
        try:
            d = c.fact(name)
        except SpecError as e:
            out.append(Result(c.name, "definition", name, "unresolved", detail=str(e), line=e.line or 0))
            continue
        if d["table"] is not None:
            tally = Tally(c, "obligation", f"{name} has a case for every value")
            out.append(tally.result)
            for v in c.type.all():
                if v in d["table"]:
                    tally.passed()
                else:
                    tally.fail(f"no case for {c.type.show(v)}")
                    break
    for name in c.named:
        try:
            c.named_value(name)
        except SpecError as e:
            out.append(Result(c.name, "definition", name, "unresolved", detail=str(e), line=e.line or 0))
    claims = compile_claims(c, out)
    if not claims:
        return
    try:
        values = c.type.all()
    except Unbounded as e:
        for tally, _ in claims:
            tally.unresolved(e)
        return
    for v in values:
        env = {"self": v}
        for tally, fn in claims:
            evaluate(tally, fn, env, lambda: c.type.show(v))


def check_transition(c, out):
    c.prepare()
    validated_in = [(n, t.concept) for n, t in c.inputs if t.concept and t.concept.has_valid]
    validated_out = [(n, t.concept) for n, t in c.outputs if t.concept and t.concept.has_valid]
    duties = {}
    if c.kind == "transition":
        duties["distinct"] = Tally(c, "obligation", "changes write distinct locations")
        duties["typed"] = Tally(c, "obligation", "outputs belong to their types")
    if validated_out:
        what = ", ".join(sorted({k.name + ".valid" for _, k in validated_out}))
        duties["valid"] = Tally(c, "obligation", f"preserves {what}")
    out.extend(t.result for t in duties.values())
    claims = compile_claims(c, out)
    try:
        cases = c.cases()
        first = next(cases, None)
    except Unbounded as e:
        for tally in list(duties.values()) + [t for t, _ in claims]:
            tally.unresolved(e)
        cases, first = iter(()), None
    while first is not None:
        env, first = first, next(cases, None)
        where = lambda: show_env(c, env)
        try:
            r = c.run(env)
        except WriteConflict as e:
            if duties["distinct"].open:
                duties["distinct"].fail(f"{e} when\n{indent(where(), '  ')}")
            continue
        except (TypeFailure, Inapplicable) as e:
            if duties["typed"].open:
                duties["typed"].fail(f"{e} when\n{indent(where(), '  ')}")
            continue
        if r["accepted"] and c.kind == "transition":
            for key in ("distinct", "typed"):
                if duties[key].open:
                    duties[key].passed()
        if "valid" in duties and duties["valid"].open and all(k.eval_fact("valid", env[n]) for n, k in validated_in):
            if r["accepted"] and not all(k.eval_fact("valid", r[n]) for n, k in validated_out):
                broken = [f"{k.name}.{req}" for n, k in validated_out for req in k.requirements
                          if not k.eval_fact(req, r[n])]
                duties["valid"].fail(f"the output breaks {', '.join(broken)} when\n{indent(where(), '  ')}")
            else:
                duties["valid"].passed()
        env["accepted"], env["rejected"] = r["accepted"], not r["accepted"]
        if r["accepted"]:
            env["output"] = r["output"]
        for tally, fn in claims:
            evaluate(tally, fn, env, where)
    for name in c.example_nodes:
        out.append(check_example(c, name))


def check_view(c, out):
    c.prepare()
    settles = Tally(c, "obligation", "every destination has one prevailing value")
    out.append(settles.result)
    claims = compile_claims(c, out)
    try:
        for env in c.cases():
            _, problems = c.resolve(env)
            if problems and settles.open:
                settles.fail(f"{problems[0]} when\n{indent(show_env(c, env), '  ')}")
            elif settles.open:
                settles.passed()
            for tally, fn in claims:
                evaluate(tally, fn, env, lambda: show_env(c, env))
    except Unbounded as e:
        for tally in [settles] + [t for t, _ in claims]:
            tally.unresolved(e)
    for name in c.example_nodes:
        out.append(check_example(c, name))


def check_system(c, out):
    claims = compile_claims(c, out)
    for tally, fn in claims:
        try:
            env = {"reachable": c.reachable()}
            evaluate(tally, fn, env, lambda: "(no inputs)")
            tally.result.cases = 0  # the claim ranges over its own domains
        except SpecError as e:
            tally.unresolved(e)


def check_example(c, name):
    node = c.example_nodes[name]
    result = Result(c.name, "example", name, "checked", cases=1, line=node.line)

    def fail(detail):
        result.verdict, result.detail, result.cases = "failed", detail, 0
        return result

    try:
        P = c.program
        scope = Scope(examples_of=c)
        allowed = {"given", "establishes"} if c.kind == "view" else {"given", "accepted", "rejected", "at", "state", "holds"}
        for child in node.children:
            if child.key not in allowed:
                raise SpecError(f"'{child.key}' is not understood in an example", child.line)
        record = c.example(name)
        if c.kind == "view":
            if record["problems"]:
                return fail(record["problems"][0])
            expected = node.child("establishes")
            types = dict(c.establishes)
            for e in expected.children if expected else []:
                want = P.read(e, types[e.key], scope)
                got = record["output"].get(e.key)
                if want != got:
                    return fail(f"{e.key} is {types[e.key].show(got)}, not {types[e.key].show(want)}")
            return result
        outcome, types = record["outcome"], dict(c.outputs)

        def compare(section, actual):
            for e in section.children:
                want = P.read(e, types[e.key], scope)
                if want != actual[e.key]:
                    return f"{e.key} is\n{indent(types[e.key].show(actual[e.key]), '  ')}\nnot\n{indent(types[e.key].show(want), '  ')}"
            return None

        if node.child("accepted") is not None:
            if not outcome["accepted"]:
                return fail("rejected: " + ", ".join(outcome["rejected"]))
            problem = compare(node.child("accepted"), outcome["output"])
            if problem:
                return fail(problem)
        if node.child("rejected") is not None:
            if outcome["accepted"]:
                return fail("accepted, where a rejection was expected")
            want = set(split_top(node.child("rejected").value or ""))
            if want != set(outcome["rejected"]):
                return fail("rejected for " + ", ".join(outcome["rejected"]) + ", not " + ", ".join(sorted(want)))
            if node.child("at") is not None and int(node.child("at").value) != outcome.get("at"):
                return fail(f"rejected at step {outcome.get('at')}, not {node.child('at').value}")
            if node.child("state") is not None:
                problem = compare(node.child("state"), outcome["state"])
                if problem:
                    return fail(problem)
        holds = node.child("holds")
        if holds is not None:
            env = dict(record["given"])
            env["accepted"], env["rejected"] = outcome["accepted"], not outcome["accepted"]
            if outcome["accepted"]:
                env["output"] = outcome["output"]
            for h in holds.children:
                text = h.text[2:] if h.text.startswith("- ") else h.text
                fn, t = P.compile_text(text, c.claim_scope(), h.line)
                try:
                    if not fn(env):
                        return fail(f"'{text}' does not hold")
                except (Inapplicable, KeyError):
                    return fail(f"'{text}' is not applicable")
        return result
    except SpecError as e:
        result.verdict, result.detail, result.cases = "unresolved", str(e), 0
        return result
    except (WriteConflict, TypeFailure, Inapplicable) as e:
        return fail(str(e))


# --- the set effect of a view's rules ------------------------------------

def effect(c):
    """How the rules of a view combine over every circumstance."""
    c.prepare()
    dests = [d for d, _ in c.establishes]
    types = dict(c.establishes)
    rules = {r["name"]: r for r in c.rules}
    stats = {
        "total": 0,
        "regions": Counter(),
        "by_dest": {d: Counter() for d in dests},
        "rules": {
            r["name"]: {
                d: dict(applies=0, prevails=0, overridden=Counter(), overrides=Counter(), tied={})
                for d, _, _ in r["gives"]
            } for r in c.rules
        },
    }
    for r in c.rules:
        for d, _, _ in r["gives"]:
            for s in c.rules:
                if s is not r and s["priority"] == r["priority"] and any(g[0] == d for g in s["gives"]):
                    stats["rules"][r["name"]][d]["tied"][s["name"]] = dict(together=0, disagree=0, witness=None)
    for env in c.cases():
        stats["total"] += 1
        cons = c.contributions(env)
        region = []
        for d in dests:
            cs = cons[d]
            if not cs:
                region.append((d, None))
                continue
            top = cs[0][0]
            region.append((d, cs[0][1]))
            stats["by_dest"][d][(cs[0][1], types[d].show(cs[0][2]))] += 1
            for p, name, v in cs:
                s = stats["rules"][name][d]
                s["applies"] += 1
                if p == top:
                    s["prevails"] += 1
                else:
                    s["overridden"][cs[0][1]] += 1
                for p2, name2, v2 in cs:
                    if p2 < p:
                        s["overrides"][name2] += 1
                    elif p2 == p and name2 != name:
                        tie = s["tied"][name2]
                        tie["together"] += 1
                        if v2 != v:
                            tie["disagree"] += 1
                            tie["witness"] = tie["witness"] or show_env(c, env)
        stats["regions"][tuple(region)] += 1
    return stats


def trace(c, env):
    """Which rules contribute to each destination in one circumstance."""
    c.prepare()
    types = dict(c.establishes)
    cons = c.contributions(env)
    rows = []
    for d, t in c.establishes:
        applying = {name for _, name, _ in cons[d]}
        top = cons[d][0][0] if cons[d] else None
        entries = [(name, p, t.show(v), "prevails" if p == top else "overridden") for p, name, v in cons[d]]
        for r in c.rules:
            if r["name"] not in applying and any(g[0] == d for g in r["gives"]):
                entries.append((r["name"], r["priority"], "", "does not apply"))
        rows.append((d, t.show(cons[d][0][2]) if cons[d] else "(nothing)", entries))
    return rows
