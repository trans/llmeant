"""Run with `python3 -m unittest discover tests` from the repository root."""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from llment.check import check, effect  # noqa: E402
from llment.core import Program  # noqa: E402
from llment.syntax import SpecError, parse_expr, spec_lines  # noqa: E402

DOC = os.path.join(ROOT, "examples", "tic-tac-toe.md")
with open(DOC, encoding="utf-8") as f:
    BASE = "\n".join(line for _, line in spec_lines(f.read(), markdown=True))


def results(extra, *only):
    """Check the named concepts of the document's program with `extra` added."""
    return {(r.concept, r.name): r for r in check(Program.from_text(BASE + "\n" + extra), only=only)}


class TheDocument(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.program = Program.from_file(DOC)
        cls.results = {(r.concept, r.name): r for r in check(cls.program)}

    def test_nothing_fails(self):
        self.assertEqual([k for k, r in self.results.items() if r.verdict == "failed"], [])

    def test_nothing_is_unresolved(self):
        self.assertEqual([k for k, r in self.results.items() if r.verdict == "unresolved"], [])

    def test_case_counts_match_the_hand_model(self):
        r = self.results
        self.assertEqual(r[("Game", "one_winner")].cases, 39366)
        self.assertEqual(r[("tic-tac-toe.move", "preserves Game.valid")].cases, 49302)
        self.assertEqual(r[("tic-tac-toe.move", "frame")].cases, 354294)
        self.assertEqual(r[("tic-tac-toe.cell_view", "every destination has one prevailing value")].cases, 98604)

    def test_reachable_states(self):
        reachable = self.program.concepts["tic-tac-toe"].reachable()
        game = self.program.concepts["Game"]
        self.assertEqual(len(reachable), 5478)
        finished = [g for g in reachable if game.eval_fact("finished", g)]
        self.assertEqual(len(finished), 958)
        self.assertEqual(sum(game.eval_fact("winner", g, "X") for g in finished), 626)
        self.assertEqual(sum(game.eval_fact("winner", g, "O") for g in finished), 316)
        self.assertEqual(sum(game.eval_fact("drawn", g) for g in finished), 16)

    def test_set_effect_of_open_cell(self):
        s = effect(self.program.concepts["tic-tac-toe.cell_view"])["rules"]["open_cell"]["color"]
        self.assertEqual((s["applies"], s["prevails"]), (32334, 16167))
        self.assertEqual(s["overridden"]["high_contrast"], 16167)
        self.assertEqual(s["tied"]["winning"]["together"], 0)


class WhatMustBeRefused(unittest.TestCase):
    def test_a_rule_that_competes_at_the_same_priority(self):
        r = results("""
within tic-tac-toe.cell_view
  rules:
    corner:
      priority: 10
      when: position.row ≠ 2 and position.column ≠ 2
      color: faint
""", "tic-tac-toe.cell_view")[("tic-tac-toe.cell_view", "every destination has one prevailing value")]
        self.assertEqual(r.verdict, "failed")
        self.assertIn("winning (accent) competes with corner (faint)", r.detail)

    def test_two_changes_to_one_location(self):
        r = results("""
concept swap
  inputs:
    game: Game
    first: Board.Position
    second: Board.Position
  changes:
    game.board.<first>: X
    game.board.<second>: O
  outputs:
    game: Game
""", "swap")[("swap", "changes write distinct locations")]
        self.assertEqual(r.verdict, "failed")
        self.assertIn("write the same location", r.detail)

    def test_a_change_to_a_whole_and_to_its_part(self):
        r = results("""
concept restart
  inputs:
    game: Game
  changes:
    game: Game.initial
    game.turn: O
  outputs:
    game: Game
""", "restart")[("restart", "changes write distinct locations")]
        self.assertEqual(r.verdict, "failed")

    def test_a_transition_that_breaks_validity(self):
        r = results("""
concept place_only
  inputs:
    game: Game
    position: Board.Position
  legal:
    vacant: game.board.<position> = Nil
  changes:
    game.board.<position>: game.turn
  outputs:
    game: Game
""", "place_only")[("place_only", "preserves Game.valid")]
        self.assertEqual(r.verdict, "failed")
        self.assertIn("Game.turn_matches_counts", r.detail)

    def test_a_claim_outside_its_domain(self):
        r = results("""
within tic-tac-toe.move
  claims:
    careless: output.game.placed = game.placed + 1
""", "tic-tac-toe.move")[("tic-tac-toe.move", "careless")]
        self.assertEqual(r.verdict, "failed")
        self.assertIn("not applicable", r.detail)

    def test_a_false_claim_gives_a_counterexample(self):
        r = results("""
within Game
  claims:
    never_full: not full
""", "Game")[("Game", "never_full")]
        self.assertEqual(r.verdict, "failed")
        self.assertIn("board:", r.detail)

    def test_a_case_table_with_a_missing_case(self):
        r = results("""
concept Shade
  one of: light, dark, grey
  derived:
    opposite:
      light: dark
      dark: light
""", "Shade")[("Shade", "opposite has a case for every value")]
        self.assertEqual(r.verdict, "failed")

    def test_a_wrong_example(self):
        r = results("""
within tic-tac-toe.move
  examples:
    wrong:
      given:
        game: Game.initial
        position: (1, 1)
      rejected: vacant
""", "tic-tac-toe.move")[("tic-tac-toe.move", "wrong")]
        self.assertEqual(r.verdict, "failed")


class WhatIsReportedUnresolved(unittest.TestCase):
    def test_an_undefined_concept(self):
        rs = results("""
concept load_user
  inputs:
    directory: UserDirectory
  changes:
    directory: directory
  outputs:
    directory: UserDirectory
""", "load_user", "Game")
        r = rs[("load_user", "definition")]
        self.assertEqual(r.verdict, "unresolved")
        self.assertIn("UserDirectory is not defined", r.detail)
        # and the rest of the program is still checked
        self.assertEqual(rs[("Game", "one_winner")].verdict, "proved")

    def test_an_undefined_name_in_a_claim(self):
        r = results("""
within Game
  claims:
    odd: stalemate implies full
""", "Game")[("Game", "odd")]
        self.assertEqual(r.verdict, "unresolved")
        self.assertIn("stalemate is not defined", r.detail)

    def test_a_section_that_is_not_understood(self):
        rs = results("""
within Game
  schedule:
    - full
""", "Game")
        self.assertEqual(rs[("Game", "'schedule' is not understood in a data concept")].verdict, "unresolved")

    def test_other_does_not_apply_to_an_empty_cell(self):
        rs = results("""
within tic-tac-toe.move
  claims:
    confused: game.board.<position>.other ≠ game.board.<position>
    careful: game.board.<position> ≠ Nil implies game.board.<position>.other ≠ game.board.<position>
    nonsense: game.board.other = X
""", "tic-tac-toe.move")
        r = rs[("tic-tac-toe.move", "confused")]
        self.assertEqual(r.verdict, "failed")
        self.assertIn("not applicable (Nil has no other)", r.detail)
        self.assertEqual(rs[("tic-tac-toe.move", "careful")].verdict, "proved")
        self.assertEqual(rs[("tic-tac-toe.move", "nonsense")].verdict, "unresolved")
        self.assertIn("'other' is not defined on Board", rs[("tic-tac-toe.move", "nonsense")].detail)


def without(text, start, end):
    """The document's program with the lines from `start` up to `end` removed."""
    i = BASE.index(start)
    return BASE[:i] + BASE[BASE.index(end, i):] + "\n" + text


def solved(program_text, *only, engine="auto"):
    return {(r.concept, r.name): r for r in check(Program.from_text(program_text), only=only, engine=engine)}


class TheSolver(unittest.TestCase):
    def test_it_agrees_with_enumeration_on_the_finite_game(self):
        program = Program.from_file(DOC)
        names = ["Game", "tic-tac-toe.move"]
        by_cases = {(r.concept, r.name): r.verdict for r in check(program, only=names)}
        by_solver = {(r.concept, r.name): r for r in check(program, only=names, engine="solver")}
        self.assertEqual(by_cases, {k: r.verdict for k, r in by_solver.items()})
        self.assertEqual(by_solver[("tic-tac-toe.move", "frame")].method, "solver")

    def test_it_agrees_on_what_must_be_refused(self):
        extra = """
concept place_only
  inputs:
    game: Game
    position: Board.Position
  legal:
    vacant: game.board.<position> = Nil
  changes:
    game.board.<position>: game.turn
  outputs:
    game: Game
  claims:
    careless: output.game.placed = game.placed + 1

concept swap
  inputs:
    game: Game
    first: Board.Position
    second: Board.Position
  changes:
    game.board.<first>: X
    game.board.<second>: O
  outputs:
    game: Game
"""
        for engine in ("auto", "solver"):
            r = solved(BASE + extra, "place_only", engine=engine)
            self.assertEqual(r[("place_only", "preserves Game.valid")].verdict, "failed", engine)
            self.assertIn("not applicable", r[("place_only", "careless")].detail, engine)
        r = solved(BASE + extra, "swap", engine="solver")
        self.assertEqual(r[("swap", "changes write distinct locations")].verdict, "failed")
        self.assertEqual(r[("swap", "preserves Game.valid")].verdict, "failed")

    def test_match_is_proved_without_enumeration(self):
        r = solved(BASE, "Match.move", "Match.reset", "tic-tac-toe.match", "tic-tac-toe.play")
        self.assertEqual({v.verdict for v in r.values()}, {"proved", "checked"})
        self.assertEqual(r[("Match.move", "preserves Match.valid")].method, "solver")
        self.assertEqual(r[("tic-tac-toe.match", "always_valid")].method, "induction")
        self.assertEqual(r[("tic-tac-toe.play", "preserves Game.valid")].method, "induction")

    def test_without_the_trigger_validity_is_broken(self):
        text = without("", "  triggers:\n    score:", "concept Match.move")
        r = solved(text, "Match.move")
        broken = r[("Match.move", "preserves Match.valid")]
        self.assertEqual(broken.verdict, "failed")
        self.assertIn("wins:", broken.detail)
        self.assertEqual(r[("Match.move", "scores_exactly_the_win")].verdict, "failed")

    def test_a_trigger_that_takes_a_score_below_zero(self):
        text = BASE.replace("wins.<m>: wins.<m> + 1", "wins.<m>: wins.<m> - 1")
        r = solved(text, "Match.move")
        self.assertEqual(r[("Match.move", "outputs belong to their types")].verdict, "failed")
        self.assertEqual(r[("Match.move", "never_loses_a_win")].verdict, "failed")

    def test_a_trigger_that_collides_with_a_change(self):
        r = solved(BASE + """
concept Match.forfeit
  inputs:
    match: Match
    position: Board.Position
  changes:
    match.game: tic-tac-toe.move(match.game, position)
    match.wins.<X>: 0
  outputs:
    match: Match
""", "Match.forfeit")
        self.assertEqual(r[("Match.forfeit", "changes write distinct locations")].verdict, "failed")

    def test_a_false_claim_about_an_unbounded_value(self):
        r = solved(BASE + """
within Match.reset
  claims:
    wipes: accepted implies output.match.wins.<X> = 0
""", "Match.reset")[("Match.reset", "wipes")]
        self.assertEqual((r.verdict, r.method), ("failed", "solver"))
        self.assertIn("does not hold", r.detail)

    def test_a_claim_no_transition_preserves(self):
        r = solved(BASE + """
within tic-tac-toe.match
  claims:
    low_scoring: every s in reachable: s.wins.<X> <= 3
""", "tic-tac-toe.match")[("tic-tac-toe.match", "low_scoring")]
        self.assertEqual(r.verdict, "failed")
        self.assertIn("not preserved by Match.move", r.detail)

    def test_a_claim_false_at_the_start(self):
        r = solved(BASE + """
within tic-tac-toe.match
  claims:
    someone_leads: every s in reachable: s.wins.<X> ≠ s.wins.<O>
""", "tic-tac-toe.match")[("tic-tac-toe.match", "someone_leads")]
        self.assertEqual(r.verdict, "failed")
        self.assertIn("does not hold initially", r.detail)

    def test_a_sequence_of_a_transition_that_breaks_validity(self):
        r = solved(BASE + """
concept place_only
  inputs:
    game: Game
    position: Board.Position
  legal:
    vacant: game.board.<position> = Nil
  changes:
    game.board.<position>: game.turn
  outputs:
    game: Game

concept scribble
  inputs:
    game: Game
    positions: List of Board.Position
  sequence:
    for position in positions:
      game: place_only(game, position)
  outputs:
    game: Game
""", "scribble")[("scribble", "preserves Game.valid")]
        self.assertEqual(r.verdict, "unresolved")
        self.assertIn("place_only is not proved to preserve validity", r.detail)


USERS_DOC = os.path.join(ROOT, "examples", "user-directory.md")
with open(USERS_DOC, encoding="utf-8") as f:
    USERS = "\n".join(line for _, line in spec_lines(f.read(), markdown=True))


def users(old=None, new=None, *only):
    """Check the user directory, with one piece of its text replaced."""
    text = USERS
    if old is not None:
        assert text.count(old) == 1, old
        text = text.replace(old, new)
    return {(r.concept, r.name): r for r in check(Program.from_text(text), only=only or None)}


class TheUserDirectory(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.results = users()

    def test_everything_is_proved_or_checked(self):
        self.assertEqual({r.verdict for r in self.results.values()}, {"proved", "checked"})
        self.assertEqual(len(self.results), 45)

    def test_nothing_is_enumerated(self):
        methods = {r.method for r in self.results.values() if r.verdict == "proved"}
        self.assertEqual(methods, {"solver", "induction"})

    def test_an_observation_has_three_outcomes(self):
        c = Program.from_file(USERS_DOC).concepts["load_user"]
        states = {name: c.example(name)["outcome"]["findings"][("user", "unusually_high_age")]
                  for name in ("ordinary", "very_old", "no_age")}
        self.assertEqual(states, {"ordinary": "clear", "very_old": "reported", "no_age": "does not apply"})

    def test_a_requirement_must_apply_to_every_value(self):
        r = users("age_plausible: age = Nil or age <= 150", "age_plausible: age <= 150", "User")
        r = r[("User", "valid applies to every User")]
        self.assertEqual(r.verdict, "failed")
        self.assertIn("not applicable (a value is not a number)", r.detail)
        self.assertIn("Nil)", r.detail)

    def test_applies_states_a_domain(self):
        r = users("unusually_high_age applies iff age ≠ Nil", "unusually_high_age applies", "User")
        self.assertEqual(r[("User", "needs_an_age")].verdict, "failed")

    def test_a_claim_outside_its_domain_fails(self):
        r = users("(observed.unusually_high_age iff output.user.age ≠ Nil and output.user.age > 120)",
                  "(observed.unusually_high_age iff output.user.age > 120)", "load_user")
        r = r[("load_user", "reports_high_age")]
        self.assertEqual(r.verdict, "failed")
        self.assertIn("not applicable", r.detail)

    def test_a_wrong_claim_about_an_observation(self):
        r = users("output.user.age ≠ Nil and output.user.age > 120)",
                  "output.user.age ≠ Nil and output.user.age > 121)", "load_user")
        r = r[("load_user", "reports_high_age")]
        self.assertEqual(r.verdict, "failed")
        self.assertIn("121)", r.detail)

    def test_a_change_to_a_member_that_may_not_be_there(self):
        r = users("    known: directory.<who> ≠ Nil\n    plausible", "    plausible", "UserDirectory.set_age")
        r = r[("UserDirectory.set_age", "outputs belong to their types")]
        self.assertEqual(r.verdict, "failed")
        self.assertIn("not applicable (a change is to a part of something that is not there)", r.detail)

    def test_an_attempted_violation_must_be_rejected(self):
        r = users("    plausible: age = Nil or age <= 150\n", "", "UserDirectory.set_age", "user-directory")
        broken = r[("UserDirectory.set_age", "preserves UserDirectory.valid")]
        self.assertEqual(broken.verdict, "failed")
        self.assertIn("age: 151", broken.detail)
        self.assertEqual(r[("user-directory", "always_valid")].verdict, "failed")

    def test_a_change_cannot_alter_identity(self):
        r = users("directory.<who>.age: age", "directory.<who>.id: 3", "UserDirectory.set_age")
        r = r[("UserDirectory.set_age", "definition")]
        self.assertEqual(r.verdict, "unresolved")
        self.assertIn("'id' is part of the identity of User", r.detail)

    def test_a_value_put_where_its_identity_does_not_belong(self):
        r = users("  changes:\n    directory.<user.identity>: user", "  changes:\n    directory.<(acme, 1)>: user",
                  "UserDirectory.register")
        typed = r[("UserDirectory.register", "outputs belong to their types")]
        self.assertEqual(typed.verdict, "failed")
        self.assertIn("identity does not belong", typed.detail)
        self.assertEqual(r[("UserDirectory.register", "first")].verdict, "failed")

    def test_a_load_that_may_find_nobody(self):
        r = users("    known: directory.<who> ≠ Nil\n\n  changes:\n    user", "    always: true\n\n  changes:\n    user",
                  "load_user")
        typed = r[("load_user", "outputs belong to their types")]
        self.assertEqual(typed.verdict, "failed")
        self.assertIn("output 'user' is not a User", typed.detail)
        self.assertEqual(r[("load_user", "nobody_there")].verdict, "failed")

    def test_a_false_claim_about_every_identity(self):
        r = users("k ≠ who implies output.directory.<k> = directory.<k>", "output.directory.<k> = directory.<k>",
                  "UserDirectory.set_age")
        self.assertEqual(r[("UserDirectory.set_age", "others_untouched")].verdict, "failed")

    def test_identity_is_not_only_the_id(self):
        r = users("accepted iff some u in directory: u.identity = who",
                  "accepted iff some u in directory: u.id = who.id", "load_user")
        r = r[("load_user", "found_iff_known")]
        self.assertEqual(r.verdict, "failed")
        self.assertIn("who: (", r.detail)

    def test_a_reachable_claim_that_registering_breaks(self):
        r = users("every u in d: u.age = Nil or u.age <= 150", "every u in d: u.age = Nil or u.age <= 100",
                  "user-directory")
        r = r[("user-directory", "ages_plausible")]
        self.assertEqual(r.verdict, "failed")
        self.assertIn("not preserved by UserDirectory.register", r.detail)

    def test_two_members_with_one_identity(self):
        r = users("          - (acme, 7, 34)\n          - (globex, 7, Nil)\n\n    taken",
                  "          - (acme, 7, 34)\n          - (acme, 7, Nil)\n\n    taken", "UserDirectory.register")
        r = r[("UserDirectory.register", "same_id_in_another_tenant")]
        self.assertEqual(r.verdict, "unresolved")
        self.assertIn("same identity", r.detail)

    def test_a_wrong_expectation_of_an_observation(self):
        r = users("observed: unusually_high_age", "observed: nothing", "load_user")
        r = r[("load_user", "very_old")]
        self.assertEqual(r.verdict, "failed")
        self.assertIn("observed unusually_high_age, not nothing", r.detail)


class Syntax(unittest.TestCase):
    def test_binder_body_runs_to_the_end(self):
        ast = parse_expr("a implies every p in S: b or c")
        self.assertEqual(ast[0:2], ("bin", "implies"))
        self.assertEqual(ast[3][4][0:2], ("bin", "or"))

    def test_index_then_comparison(self):
        ast = parse_expr("marks.<X> >= 5")
        self.assertEqual(ast[1], ">=")

    def test_kebab_names_and_subtraction(self):
        self.assertEqual(parse_expr("tic-tac-toe.move")[0], "field")
        self.assertEqual(parse_expr("a - b")[1], "-")

    def test_nonsense_is_an_error(self):
        with self.assertRaises(SpecError):
            parse_expr("a and and b")


if __name__ == "__main__":
    unittest.main()
