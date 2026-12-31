"""Discharge a specification's obligations, claims and examples.

Verdicts:
  proved      held in every case
  checked     held in the one case an example gives
  failed      a case was found in which it does not hold
  unresolved  could not be settled: an undefined reference, a domain that
              cannot be enumerated and that the solver cannot handle

How something was proved is recorded with it:
  enumeration  every case was produced and tried
  solver       the cases are unbounded; an SMT solver showed none can fail
  induction    it holds initially and every step preserves it
"""
from collections import Counter
from dataclasses import dataclass
from textwrap import indent

from .core import (
    Inapplicable, Scope, SetT, TypeFailure, Unbounded, WriteConflict, show_fields,
)
from .symbolic import Guarded, Symbolic, z3
from .syntax import SpecError, chain, parse_expr, split_top


@dataclass
class Result:
    concept: str
    kind: str      # obligation, claim, example
    name: str
    verdict: str
    cases: int = 0
    detail: str = ""
    line: int = 0
    method: str = "enumeration"


def show_env(concept, env):
    return show_fields([(n, t, env[n]) for n, t in concept.signature()[0] if n in env])


class Tally:
    """One thing to establish over many cases."""
    def __init__(self, concept, kind, name, line=0, node=None):
        self.result = Result(concept.name, kind, name, "proved", line=line)
        self.open = True
        self.node = node
        self.program = concept.program

    def passed(self):
        self.result.cases += 1

    def settle(self, verdict, detail="", method=None):
        r = self.result
        r.verdict, r.detail, self.open = verdict, str(detail), False
        if method:
            r.method, r.cases = method, 0

    def fail(self, detail):
        self.settle("failed", detail)

    def unresolved(self, why):
        self.settle("unresolved", why)


def solver_for(program):
    if "_solver" not in program.__dict__:
        program._solver = Symbolic(program)
    return program._solver


def claim_tallies(concept, out):
    tallies = [Tally(concept, "claim", node.key or node.text, node.line, node) for node in concept.entries("claims")]
    out.extend(t.result for t in tallies)
    return tallies


def compile_claims(tallies, scope):
    """(tally, fn) for each claim that can be read; the rest become unresolved."""
    claims = []
    for tally in tallies:
        if not tally.open:
            continue
        try:
            P, node = tally.program, tally.node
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


def prove(S, tally, assumptions, goal, needs, where, method="solver"):
    """Settle a tally with the solver. `needs` are conditions for the goal to apply."""
    if not tally.open:
        return
    try:
        reasons = getattr(needs, "why", [None] * len(needs))
        for need, why in list(zip(needs, reasons)) + [(goal, "")]:
            verdict, model = S.prove(assumptions, need)
            if verdict == "unresolved":
                tally.unresolved(model)
                return
            if verdict == "failed":
                what = "does not hold" if why == "" else f"not applicable ({why})" if why else "not applicable"
                tally.settle("failed", f"{what} when\n{indent(where(model), '  ')}", method=method)
                return
        tally.settle("proved", method=method)
    except z3.Z3Exception as e:
        tally.unresolved(f"the solver could not take this: {e}")


def check(program, only=None, engine="auto"):
    """Settle everything in the program, or in the concepts named by `only`.

    engine "auto" enumerates where it can and turns to the solver where it
    cannot. "solver" uses the solver wherever it applies, which checks one
    engine against the other.
    """
    out = [Result(name, "section", message, "unresolved", line=line) for name, line, message in program.problems]
    for concept in program.concepts.values():
        if only is None or concept.name in only:
            out.extend(concept_results(concept, engine))
    return out


def concept_results(concept, engine="auto"):
    cache = concept.program.__dict__.setdefault("_results", {})
    if (concept.name, engine) not in cache:
        out = []
        try:
            {"data": check_data, "transition": check_transition, "sequence": check_transition,
             "view": check_view, "system": check_system}[concept.kind](concept, out, engine)
        except SpecError as e:
            out.append(Result(concept.name, "concept", "definition", "unresolved", detail=str(e), line=e.line or 0))
        cache[concept.name, engine] = out
    return cache[concept.name, engine]


def sym_valid(S, concept, value):
    if not S.has_sym(value):
        return concept.eval_fact("valid", value)
    return concept.fact("valid", S)["fn"]({"self": value})


# --- data ----------------------------------------------------------------

def check_data(c, out, engine):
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
    try:
        c.triggers()
    except SpecError as e:
        out.append(Result(c.name, "definition", "triggers", "unresolved", detail=str(e), line=e.line or 0))
    duty = None
    if c.describes_values and c.has_valid:
        # A requirement that cannot be evaluated of some value says nothing of it.
        duty = Tally(c, "obligation", f"valid applies to every {c.name}")
        out.append(duty.result)
    tallies = claim_tallies(c, out)
    if not tallies and duty is None:
        return
    try:
        if engine == "solver":
            raise Unbounded("")
        values = c.type.all()
    except Unbounded as e:
        try:
            S = solver_for(c.program)
            S.reset()
            me, types = S.fresh(c.type, "self")
            if duty is not None:
                try:
                    c.fact("valid", S)["fn"]({"self": me})
                    prove(S, duty, types, True, S.take_needs(), lambda m: c.type.show(S.concrete(me, m)))
                except (SpecError, Inapplicable) as e2:
                    duty.unresolved(e2)
            for tally, fn in compile_claims(tallies, c.claim_scope(S)):
                try:
                    goal = fn({"self": me})
                    prove(S, tally, types, goal, S.take_needs(), lambda m: c.type.show(S.concrete(me, m)))
                except (SpecError, Inapplicable) as e2:
                    tally.unresolved(e2)
        except SpecError as e2:
            for tally in tallies + ([duty] if duty else []):
                if tally.open:
                    tally.unresolved(f"{e}; {e2}" if str(e) else e2)
        return
    claims = compile_claims(tallies, c.claim_scope())
    for v in values:
        env = {"self": v}
        if duty is not None and duty.open:
            try:
                c.eval_fact("valid", v)
                duty.passed()
            except Inapplicable as e:
                duty.fail(f"not applicable ({e}) when\n{indent(c.type.show(v), '  ')}")
        for tally, fn in claims:
            evaluate(tally, fn, env, lambda: c.type.show(v))


# --- transitions and sequences ------------------------------------------

def check_transition(c, out, engine):
    inputs, outputs = c.signature()
    validated_in = [(n, t.concept) for n, t in inputs if t.concept and t.concept.has_valid]
    validated_out = [(n, t.concept) for n, t in outputs if t.concept and t.concept.has_valid]
    duties = {}
    if c.kind == "transition":
        duties["distinct"] = Tally(c, "obligation", "changes write distinct locations")
        duties["typed"] = Tally(c, "obligation", "outputs belong to their types")
        if c.entries("legal"):
            # Every legality condition is evaluated, so each must apply whatever the others say.
            duties["legal"] = Tally(c, "obligation", "legality conditions apply to every input")
    if validated_out:
        what = ", ".join(sorted({k.name + ".valid" for _, k in validated_out}))
        duties["valid"] = Tally(c, "obligation", f"preserves {what}")
    out.extend(t.result for t in duties.values())
    tallies = claim_tallies(c, out)
    c.prepare()
    try:
        if engine == "solver" and c.kind == "transition":
            raise Unbounded("")
        cases = c.cases()
        first = next(cases, None)
    except Unbounded as e:
        if c.kind == "sequence":
            if "valid" in duties:
                sequence_rule(c, duties["valid"], engine)
            for tally in tallies:
                tally.unresolved(e)
        else:
            try:
                solve_transition(c, duties, tallies, validated_in, validated_out)
            except SpecError as e2:
                for tally in list(duties.values()) + tallies:
                    if tally.open:
                        tally.unresolved(f"{e}; {e2}" if str(e) else e2)
        cases, first = iter(()), None
    claims = compile_claims(tallies, c.claim_scope()) if first is not None else []
    while first is not None:
        env, first = first, next(cases, None)
        where = lambda: show_env(c, env)
        if "legal" in duties and duties["legal"].open:
            try:
                for _, f in c.legal:
                    f(env)
                duties["legal"].passed()
            except Inapplicable as e:
                duties["legal"].fail(f"not applicable ({e}) when\n{indent(where(), '  ')}")
                continue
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
            env["observed"] = r.get("observed", {})
        for tally, fn in claims:
            evaluate(tally, fn, env, where)
    for name in c.example_nodes:
        out.append(check_example(c, name))


def solve_transition(c, duties, tallies, validated_in, validated_out):
    """Settle a transition's obligations and claims for every input at once."""
    S = solver_for(c.program)
    S.reset()
    part = c.parts(S)
    env, base = {}, []
    for n, t in part.inputs:
        env[n], conds = S.fresh(t, n)
        base += conds
    base += [f(env) for _, f in part.requires]
    accepted, output, collide = S.run(c, env, split=True)
    run_needs = S.take_needs()

    def where(model):
        return show_env(c, {n: S.concrete(v, model) for n, v in env.items()})

    if "legal" in duties:
        prove(S, duties["legal"], base, True, S.legal_needs, where)
    prove(S, duties["distinct"], base + [accepted], S.not_v(collide), [], where)
    typed = S.all_(S.member(t, output[n]) for n, t in part.outputs)
    prove(S, duties["typed"], base + [accepted], typed, run_needs, where)
    if "valid" in duties:
        before = [sym_valid(S, k, env[n]) for n, k in validated_in]
        after = S.all_(sym_valid(S, k, output[n]) for n, k in validated_out)
        prove(S, duties["valid"], base + before + [accepted], after, S.take_needs(), where)
    env2 = dict(env, accepted=accepted, rejected=S.not_v(accepted), output=Guarded(accepted, output),
                observed=Guarded(accepted, S.observed(c, output)))
    for tally, fn in compile_claims(tallies, c.claim_scope(S)):
        try:
            S.take_needs()
            goal = fn(dict(env2))
            prove(S, tally, base, goal, S.take_needs(), where)
        except (SpecError, Inapplicable) as e:
            tally.unresolved(e)


def sequence_rule(c, tally, engine):
    """A sequence preserves validity if every step applies a transition that does."""
    used = []

    def walk(steps):
        for step in steps:
            if step[0] == "for":
                if step[4].concept is not None and step[4].concept.has_valid:
                    return f"the items stepped through are not known to be valid {step[4]}s"
                reason = walk(step[3])
                if reason:
                    return reason
                continue
            ast = parse_expr(step[3].value, step[3].line)
            t = c.program.concepts[".".join(chain(ast[1]))]
            if any(a[0] != "name" for a in ast[2]):
                return f"a step computes an input of {t.name}"
            if t.entries("requires"):
                return f"{t.name} has requirements the sequence would have to establish"
            duty = next((r for r in concept_results(t, engine)
                         if r.kind == "obligation" and r.name.startswith("preserves")), None)
            if duty is None or duty.verdict != "proved":
                return f"{t.name} is not proved to preserve validity"
            if t.name not in used:
                used.append(t.name)
        return None

    reason = walk(c.parts().steps)
    if reason:
        tally.unresolved(reason)
    else:
        tally.settle("proved", f"every step applies {', '.join(used)}, which preserves it", method="induction")


# --- views ---------------------------------------------------------------

def check_view(c, out, engine):
    c.prepare()
    settles = Tally(c, "obligation", "every destination has one prevailing value")
    out.append(settles.result)
    tallies = claim_tallies(c, out)
    try:
        claims = compile_claims(tallies, c.claim_scope())
        for env in c.cases():
            _, problems = c.resolve(env)
            if problems and settles.open:
                settles.fail(f"{problems[0]} when\n{indent(show_env(c, env), '  ')}")
            elif settles.open:
                settles.passed()
            for tally, fn in claims:
                evaluate(tally, fn, env, lambda: show_env(c, env))
    except Unbounded as e:
        for tally in [settles] + tallies:
            tally.unresolved(e)
    for name in c.example_nodes:
        out.append(check_example(c, name))


# --- systems -------------------------------------------------------------

def mentions(ast, name):
    if ast == ("name", name):
        return True
    return any(mentions(x, name) for x in ast if isinstance(x, tuple)) or any(
        mentions(y, name) for x in ast if isinstance(x, list) for y in x)


def check_system(c, out, engine):
    initial, t, moves = c.system()
    try:
        t.all()
        finite = True
    except Unbounded:
        finite = False
    for tally in claim_tallies(c, out):
        node = tally.node
        try:
            ast = parse_expr(node.expr_text(), node.line)
            about_reachable = mentions(ast, "reachable")
            if about_reachable and (not finite or engine == "solver"):
                induction(c, tally, ast)
                continue
            scope = Scope(vars={"reachable": SetT(t)})
            for tally, fn in compile_claims([tally], scope):
                evaluate(tally, fn, {"reachable": c.reachable()} if about_reachable else {}, lambda: "(no inputs)")
                tally.result.cases = 0  # the claim ranges over its own domains
        except SpecError as e:
            tally.unresolved(e)


def induction(c, tally, ast):
    """Prove `every x in reachable: P` by showing P initially and after every transition."""
    initial, t, moves = c.system()
    if not (ast[0] == "quant" and ast[1] == "every" and ast[3] == ("name", "reachable")):
        tally.unresolved("without enumerating the reachable states, only 'every x in reachable: …' can be proved, by induction")
        return
    P, var, body = c.program, ast[2], ast[4]
    holds, _ = P.compile(body, Scope(vars={var: t}))
    kind = t.concept if t.concept is not None and t.concept.has_valid else None
    if kind is not None and not kind.eval_fact("valid", initial):
        tally.settle("failed", f"the initial state is not a valid {t}", method="induction")
        return
    if not holds({var: initial}):
        tally.settle("failed", f"does not hold initially:\n{indent(t.show(initial), '  ')}", method="induction")
        return
    S = solver_for(P)
    sym_holds, _ = P.compile(body, Scope(vars={var: t}, alg=S))
    for move, state in moves:
        S.reset()
        part = move.parts(S)
        env, base = {}, []
        for n, it in part.inputs:
            env[n], conds = S.fresh(it, n)
            base += conds
            if it.concept is not None and it.concept.has_valid:
                base.append(sym_valid(S, it.concept, env[n]))
        base += [f(env) for _, f in part.requires]
        base.append(sym_holds({var: env[state]}))
        accepted, output, _ = S.run(move, env)
        S.take_needs()
        goal = sym_holds({var: output[state]})
        needs = S.take_needs()
        if kind is not None:
            goal = S.and_v(goal, sym_valid(S, kind, output[state]))
        step = Tally(c, "claim", tally.result.name)
        prove(S, step, base + [accepted], goal, needs,
              lambda m: show_env(move, {n: S.concrete(v, m) for n, v in env.items()}))
        if step.result.verdict != "proved":
            detail = step.result.detail
            if step.result.verdict == "failed":
                detail = (f"not preserved by {move.name}: {'it ' if detail.startswith('does') else ''}{detail}\n"
                          f"(the state shown is valid but may be unreachable; if so, {t}.valid is too weak)")
            tally.settle(step.result.verdict, detail, method="induction")
            return
    names = ", ".join(m.name for m, _ in moves)
    tally.settle("proved", f"holds initially and is preserved by {names}", method="induction")


# --- examples ------------------------------------------------------------

def check_example(c, name):
    node = c.example_nodes[name]
    result = Result(c.name, "example", name, "checked", cases=1, line=node.line)

    def fail(detail):
        result.verdict, result.detail, result.cases = "failed", detail, 0
        return result

    try:
        P = c.program
        scope = Scope(examples_of=c)
        allowed = {"given", "establishes"} if c.kind == "view" else {
            "given", "accepted", "rejected", "at", "state", "holds", "observed"}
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
        if node.child("observed") is not None:
            if not outcome["accepted"]:
                return fail("rejected, so nothing is observed")
            want = set(split_top(node.child("observed").value or "")) - {"nothing"}
            got = {o for o, reported in outcome["observed"].items() if reported}
            for o in want - {o for _, _, o in c.observing()}:
                raise SpecError(f"'{o}' is not an observation of an output", node.child("observed").line)
            if want != got:
                return fail(f"observed {', '.join(sorted(got)) or 'nothing'}, not {', '.join(sorted(want)) or 'nothing'}")
        holds = node.child("holds")
        if holds is not None:
            env = dict(record["given"])
            env["accepted"], env["rejected"] = outcome["accepted"], not outcome["accepted"]
            if outcome["accepted"]:
                env["output"] = outcome["output"]
                env["observed"] = outcome.get("observed", {})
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
