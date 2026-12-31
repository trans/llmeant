"""Command line.

    python -m llment check   FILE [--solver]
    python -m llment explain FILE CONCEPT EXAMPLE
    python -m llment effect  FILE CONCEPT [RULE]
    python -m llment conform  FILE REALIZATION [--cases N] [--seed N]
    python -m llment contract FILE
"""
import sys
from textwrap import indent

from .check import check, effect, show_env, trace
from .core import Program
from .realize import Realization, contract
from .syntax import SpecError


def n(count):
    return f"{count:,}"


def report(results):
    current = None
    for r in results:
        if r.concept != current:
            current = r.concept
            print(f"\n{current}")
        cases = f"{n(r.cases)} case{'' if r.cases == 1 else 's'}" if r.cases else ""
        if r.verdict in ("proved", "failed") and r.method != "enumeration":
            cases = f"by {r.method}"
        print(f"  {r.verdict:<11}{r.kind:<11}{r.name:<46}{cases:>14}")
        if r.detail:
            print(indent(r.detail, "      "))
    counts = {}
    for r in results:
        counts[r.verdict] = counts.get(r.verdict, 0) + 1
    print("\n" + ", ".join(f"{counts[v]} {v}" for v in ("proved", "checked", "unresolved", "failed") if v in counts))
    return 1 if counts.get("failed") else 0


def cmd_check(program, engine="auto"):
    return report(check(program, engine=engine))


def cmd_conform(program, path, **options):
    realization = Realization.from_file(program, path, **options)
    status = report(realization.check())
    missing = realization.unrealized()
    if missing:
        print("not realized: " + ", ".join(missing))
    return status


def cmd_explain(program, concept, example):
    c = program.concepts[concept]
    record = c.example(example)
    print(f"{concept}   example {example}\n")
    print(indent(show_env(c, record["given"]), "  "))
    print()
    if c.kind == "view":
        for dest, value, entries in trace(c, dict(record["given"])):
            first = True
            for name, priority, gives, status in entries:
                left = f"  {dest:<8}{value:<10}" if first else " " * 20
                print(f"{left}{name:<16}{priority:>3}   {gives:<9}{status}")
                first = False
            print()
        return 0
    env = dict(record["given"])
    if c.kind == "transition":
        for name, fn in c.legal:
            print(f"  legal    {name:<16}{'holds' if fn(env) else 'fails'}")
        if record["outcome"]["accepted"]:
            types = dict(c.outputs)
            for root, loc, value, node, trigger in c.effects(env)[1]:
                source = f"   (trigger {trigger})" if trigger else ""
                shown = value if isinstance(value, (str, int)) else "the value shown below"
                if isinstance(value, tuple) and all(isinstance(x, (str, int)) for x in value):
                    shown = "(" + ", ".join(str(x) for x in value) + ")"
                print(f"  change   {node.key:<28}takes {shown}{source}")
            print("\n  accepted")
            for name, value in record["outcome"]["output"].items():
                print(indent(f"{name}:\n{indent(types[name].show(value), '  ')}", "    "))
            findings = record["outcome"]["findings"]
            if findings:
                print()
            for (name, o), state in findings.items():
                print(f"  observation  {name + '.' + o:<28}{state}")
        else:
            print("\n  rejected: " + ", ".join(record["outcome"]["rejected"]))
    else:
        o = record["outcome"]
        print("  accepted" if o["accepted"] else f"  rejected at step {o['at']}: " + ", ".join(o["rejected"]))
        types = dict(c.outputs)
        for name, value in (o["output"] if o["accepted"] else o["state"]).items():
            print(indent(f"{name}:\n{indent(types[name].show(value), '  ')}", "    "))
    return 0


def cmd_effect(program, concept, rule=None):
    c = program.concepts[concept]
    stats = effect(c)
    total = stats["total"]
    if rule is None:
        print(f"{concept}   {n(total)} circumstances\n")
        for dest, counter in stats["by_dest"].items():
            print(f"  {dest}")
            for (name, value), count in counter.most_common():
                print(f"    {value:<10}from {name:<18}{n(count):>10}")
            print()
        dests = [d for d, _ in c.establishes]
        print("  prevailing rule for " + ", ".join(dests))
        for region, count in stats["regions"].most_common():
            print(f"    {', '.join(str(name) for _, name in region):<44}{n(count):>10}")
        return 0
    r = next((r for r in c.rules if r["name"] == rule), None)
    if r is None:
        raise SpecError(f"{concept} has no rule '{rule}'")
    print(f"{rule}   line {r['line']}   priority {r['priority']}")
    if r["when_text"]:
        print(f"  when: {r['when_text']}")
    for dest, _, text in r["gives"]:
        s = stats["rules"][rule][dest]
        print(f"\n  {dest}: {text}")
        print(f"    {'applies':<36}{n(s['applies']):>10}   of {n(total)}")
        print(f"    {'prevails':<36}{n(s['prevails']):>10}")
        for other, count in s["overridden"].most_common():
            print(f"    {'overridden by ' + other:<36}{n(count):>10}")
        for other, count in s["overrides"].most_common():
            print(f"    {'overrides ' + other:<36}{n(count):>10}")
        for other, tie in s["tied"].items():
            label = f"same priority as {other}"
            if tie["together"] == 0:
                print(f"    {label:<36}{'never apply together (proved)':>10}")
            elif tie["disagree"] == 0:
                print(f"    {label:<36}{n(tie['together']):>10}   together, always agreeing (proved)")
            else:
                print(f"    {label:<36}{n(tie['disagree']):>10}   COMPETING, for example when")
                print(indent(tie["witness"], "      "))
    return 0


def main(argv):
    engine = "auto"
    if "--solver" in argv:
        argv = [a for a in argv if a != "--solver"]
        engine = "solver"
    options = {}
    for flag, key in (("--cases", "cases"), ("--seed", "seed")):
        if flag in argv:
            i = argv.index(flag)
            options[key] = int(argv[i + 1])
            del argv[i:i + 2]
    if len(argv) < 2 or argv[0] not in ("check", "explain", "effect", "conform", "contract"):
        print(__doc__.strip())
        return 2
    try:
        program = Program.from_file(argv[1])
        if argv[0] == "check":
            return cmd_check(program, engine)
        if argv[0] == "explain":
            return cmd_explain(program, argv[2], argv[3])
        if argv[0] == "conform":
            return cmd_conform(program, argv[2], **options)
        if argv[0] == "contract":
            print(contract(program))
            return 0
        return cmd_effect(program, *argv[2:4])
    except SpecError as e:
        print(f"{argv[1]}: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
