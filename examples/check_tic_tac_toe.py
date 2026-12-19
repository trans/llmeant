#!/usr/bin/env python3
"""Hand-written model of examples/tic-tac-toe.md.

This is not an interpreter for the specification language: no grammar is
settled yet. It restates the specification's definitions in Python, one for
one, and checks every claim and example in the document by enumeration.
Run it with `python3 examples/check_tic_tac_toe.py`; it exits non-zero if
any check fails.
"""
from itertools import product

X, O, NIL = "X", "O", "."
POSITIONS = [(r, c) for r in (1, 2, 3) for c in (1, 2, 3)]
LINES = (
    [[(r, c) for c in (1, 2, 3)] for r in (1, 2, 3)]
    + [[(r, c) for r in (1, 2, 3)] for c in (1, 2, 3)]
    + [[(i, i) for i in (1, 2, 3)], [(i, 4 - i) for i in (1, 2, 3)]]
)


def other(m):
    return O if m == X else X


def at(board, p):
    return board[(p[0] - 1) * 3 + (p[1] - 1)]


# --- Game: derived conditions -------------------------------------------

def winner(g, m):
    return any(all(at(g[0], p) == m for p in line) for line in LINES)


def won(g):
    return winner(g, X) or winner(g, O)


def full(g):
    return all(v != NIL for v in g[0])


def finished(g):
    return won(g) or full(g)


def drawn(g):
    return full(g) and not won(g)


def winning(g, p):
    return any(
        p in line and at(g[0], p) != NIL and all(at(g[0], q) == at(g[0], p) for q in line)
        for line in LINES
    )


def count(g, m):
    return sum(1 for v in g[0] if v == m)


INITIAL = ((NIL,) * 9, X)

# --- Game.valid ----------------------------------------------------------

VALID = {
    "balanced": lambda g: count(g, X) - count(g, O) in (0, 1),
    "turn_matches_counts": lambda g: (g[1] == X) == (count(g, X) == count(g, O)),
    "winner_moved_last": lambda g: all(not winner(g, m) or g[1] == other(m) for m in (X, O)),
}


def valid(g):
    return all(f(g) for f in VALID.values())


# --- tic-tac-toe.move ----------------------------------------------------

LEGAL = {
    "not_finished": lambda g, p: not finished(g),
    "vacant": lambda g, p: at(g[0], p) == NIL,
}


def move(g, p):
    failed = [name for name, f in LEGAL.items() if not f(g, p)]
    if failed:
        return ("rejected", failed)
    board = list(g[0])
    board[(p[0] - 1) * 3 + (p[1] - 1)] = g[1]  # game.board.<position>: game.turn
    return ("accepted", (tuple(board), other(g[1])))  # game.turn: game.turn.other


def play(g, positions):
    for i, p in enumerate(positions, 1):
        result = move(g, p)
        if result[0] == "rejected":
            return ("rejected", i, result[1], g)
        g = result[1]
    return ("accepted", g)


# --- tic-tac-toe.cell_view ----------------------------------------------
# (name, priority, applies, contributions)

RULES = [
    ("blank", 0, lambda g, p, hc: at(g[0], p) == NIL, lambda g, p: {"glyph": "blank"}),
    ("mark", 0, lambda g, p, hc: at(g[0], p) != NIL, lambda g, p: {"glyph": at(g[0], p)}),
    ("plain", 0, lambda g, p, hc: True, lambda g, p: {"color": "ink", "weight": "regular"}),
    ("winning", 10, lambda g, p, hc: winning(g, p), lambda g, p: {"color": "accent", "weight": "bold"}),
    ("high_contrast", 20, lambda g, p, hc: hc, lambda g, p: {"color": "ink"}),
]
OPEN_CELL = (
    "open_cell", 10,
    lambda g, p, hc: not finished(g) and at(g[0], p) == NIL,
    lambda g, p: {"color": "faint"},
)
DESTINATIONS = ("glyph", "color", "weight")


def contributions(rules, g, p, hc):
    """destination -> [(priority, rule, value)], highest priority first."""
    out = {d: [] for d in DESTINATIONS}
    for name, priority, applies, gives in rules:
        if applies(g, p, hc):
            for d, v in gives(g, p).items():
                out[d].append((priority, name, v))
    for d in out:
        out[d].sort(key=lambda t: -t[0])
    return out


def resolve(rules, g, p, hc):
    """Return (view, problems). A destination needs exactly one prevailing value."""
    view, problems = {}, []
    for d, cs in contributions(rules, g, p, hc).items():
        if not cs:
            problems.append((d, "unestablished"))
            continue
        top = [c for c in cs if c[0] == cs[0][0]]
        if len({v for _, _, v in top}) > 1:
            problems.append((d, "competing", top))
        view[d] = (cs[0][2], cs[0][1])
    return view, problems


# --- checks --------------------------------------------------------------

failures = []


def check(name, ok, detail=""):
    print(("ok    " if ok else "FAIL  ") + name + (f"  [{detail}]" if detail else ""))
    if not ok:
        failures.append(name)


def parse(rows, turn):
    return (tuple("".join(rows.split())), turn)


ALL = [(b, t) for b in product((X, O, NIL), repeat=9) for t in (X, O)]

reachable, frontier = {INITIAL}, [INITIAL]
depth = {INITIAL: 0}
while frontier:
    g = frontier.pop()
    for p in POSITIONS:
        r = move(g, p)
        if r[0] == "accepted" and r[1] not in reachable:
            reachable.add(r[1])
            depth[r[1]] = depth[g] + 1
            frontier.append(r[1])

valid_states = [g for g in ALL if valid(g)]
print(f"Game values: {len(ALL)}; valid: {len(valid_states)}; reachable: {len(reachable)}")
terminal = [g for g in reachable if finished(g)]
print(
    f"finished reachable: {len(terminal)} "
    f"(X won {sum(winner(g, X) for g in terminal)}, "
    f"O won {sum(winner(g, O) for g in terminal)}, drawn {sum(drawn(g) for g in terminal)})"
)

# Claims about Game.valid
check("initial_valid", valid(INITIAL))
check(
    "move_preserves_valid (every valid Game, every Position)",
    all(move(g, p)[0] == "rejected" or valid(move(g, p)[1]) for g in valid_states for p in POSITIONS),
    f"{len(valid_states) * 9} cases",
)
check("valid_is_exactly_reachable", set(valid_states) == reachable)
check("one_winner (implied by Game.valid)",
      all(not (winner(g, X) and winner(g, O)) for g in valid_states))
for name, f in VALID.items():
    rest = [h for n, h in VALID.items() if n != name]
    check(f"requirement {name} is independent of the others",
          any(not f(g) and all(h(g) for h in rest) for g in ALL))

# Claims about move
def frame(g, p):
    r = move(g, p)
    if r[0] == "rejected":
        return True
    b2, t2 = r[1]
    changed = [q for q in POSITIONS if at(b2, q) != at(g[0], q)]
    return changed == [p] and at(b2, p) == g[1] and t2 == other(g[1])


check("move.frame (only the named cell and the turn change)",
      all(frame(g, p) for g in ALL for p in POSITIONS), f"{len(ALL) * 9} cases")
check("move.fills_one (one fewer vacant position)",
      all(move(g, p)[0] == "rejected" or count(move(g, p)[1], NIL) == count(g, NIL) - 1
          for g in ALL for p in POSITIONS))
check("progress (a legal move exists exactly when not finished)",
      all(any(move(g, p)[0] == "accepted" for p in POSITIONS) == (not finished(g)) for g in ALL))
check("play.ends (no accepted play is longer than 9 moves)", max(depth.values()) <= 9,
      f"longest {max(depth.values())}")
check("earliest finish is move 5", min(depth[g] for g in terminal) == 5)
check("rejection reasons are exactly the failed legal conditions",
      all(move(g, p)[0] == "accepted" or set(move(g, p)[1]) ==
          {n for n, f in LEGAL.items() if not f(g, p)} for g in ALL for p in POSITIONS))
check("winning cells exist exactly when won",
      all(any(winning(g, p) for p in POSITIONS) == won(g) for g in ALL))

# Examples
opening = move(INITIAL, (2, 2))
check("example opening", opening == ("accepted", parse("... .X. ...", O)))

mid = parse("XX. .O. ..O", X)
check("example given state is reachable", mid in reachable)
check("example winning_move", move(mid, (1, 3)) == ("accepted", parse("XXX .O. ..O", O)))
x_won = move(mid, (1, 3))[1]
check("example winning_move: winner X, finished, not drawn",
      winner(x_won, X) and not winner(x_won, O) and finished(x_won) and not drawn(x_won))
check("example occupied", move(mid, (2, 2)) == ("rejected", ["vacant"]))
check("example after_the_end (vacant cell)", move(x_won, (3, 1)) == ("rejected", ["not_finished"]))
check("example after_the_end (occupied cell)", move(x_won, (1, 1)) == ("rejected", ["not_finished", "vacant"]))

draw_line = [(2, 2), (1, 1), (1, 3), (3, 1), (2, 1), (2, 3), (1, 2), (3, 2), (3, 3)]
d = play(INITIAL, draw_line)
check("example drawn_game", d == ("accepted", parse("OXX XXO OOX", O)) and drawn(d[1]), str(d))
bad = play(INITIAL, [(2, 2), (1, 1), (2, 2), (3, 3)])
check("example play_stops_at_rejection",
      bad == ("rejected", 3, ["vacant"], parse("O.. .X. ...", X)), str(bad[:3]))

# cell_view
cases = [(g, p, hc) for g in reachable for p in POSITIONS for hc in (False, True)]
problems = [(c, resolve(RULES, *c)[1]) for c in cases if resolve(RULES, *c)[1]]
check("cell_view.settles (every destination has one prevailing value)", not problems,
      f"{len(cases)} cases")

ex = resolve(RULES, x_won, (1, 1), True)[0]
check("example cell_view winning cell, high contrast",
      ex == {"glyph": ("X", "mark"), "color": ("ink", "high_contrast"), "weight": ("bold", "winning")}, str(ex))
print("      contributions:", contributions(RULES, x_won, (1, 1), True))

regions = {}
for g, p, hc in cases:
    key = tuple((d, v[1]) for d, v in resolve(RULES, g, p, hc)[0].items() if d != "glyph")
    regions[key] = regions.get(key, 0) + 1
for key, n in sorted(regions.items(), key=lambda kv: -kv[1]):
    print(f"      region {dict(key)}: {n}")
print(f"      winning cells among {len(reachable) * 9} (state, position) pairs:",
      sum(winning(g, p) for g in reachable for p in POSITIONS))

# Adding open_cell at the same priority as winning
with_open = RULES + [OPEN_CELL]
co = sum(1 for g, p, hc in cases if OPEN_CELL[2](g, p, hc) and winning(g, p))
check("open_cell and winning are never both applicable", co == 0)
check("cell_view with open_cell still settles",
      not any(resolve(with_open, *c)[1] for c in cases))
oc = {}
for g, p, hc in cases:
    if OPEN_CELL[2](g, p, hc):
        k = resolve(with_open, g, p, hc)[0]["color"]
        oc[k] = oc.get(k, 0) + 1
print("      open_cell applies in", sum(oc.values()), "cases; color resolves to", oc)
# A variant that does compete: the same rule without `not game.finished`
VARIANT = ("open_cell", 10, lambda g, p, hc: at(g[0], p) == NIL, OPEN_CELL[3])
check("variant without `not finished` also never meets winning (winning cells are occupied)",
      not any(resolve(RULES + [VARIANT], *c)[1] for c in cases))
# A rule that genuinely competes with winning at priority 10
CORNER = ("corner", 10, lambda g, p, hc: p in ((1, 1), (1, 3), (3, 1), (3, 3)), lambda g, p: {"color": "faint"})
clash = [c for c in cases if resolve(RULES + [CORNER], *c)[1]]
check("a corner rule at priority 10 competes with winning", len(clash) > 0, f"{len(clash)} cases")

# Match: a trigger makes a persistent change
def match_move(match, p):
    g, wins = match
    r = move(g, p)
    if r[0] == "rejected":
        return r
    wins = dict(wins)
    for m in (X, O):
        if not winner(g, m) and winner(r[1], m):  # becomes
            wins[m] += 1
    return ("accepted", (r[1], wins))


m1 = match_move((mid, {X: 0, O: 0}), (1, 3))
check("example match score", m1[0] == "accepted" and m1[1][1] == {X: 1, O: 0})
check("example match reset keeps the score", (INITIAL, m1[1][1])[1] == {X: 1, O: 0})

print()
print("all checks passed" if not failures else f"{len(failures)} FAILED: {failures}")
raise SystemExit(1 if failures else 0)
