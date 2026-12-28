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

    def test_only_the_unbounded_play_is_unresolved(self):
        unresolved = [k for k, r in self.results.items() if r.verdict == "unresolved"]
        self.assertEqual(unresolved, [("tic-tac-toe.play", "preserves Game.valid")])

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
  observations:
    - full
""", "Game")
        self.assertEqual(rs[("Game", "'observations' is not understood in a data concept")].verdict, "unresolved")

    def test_other_is_not_defined_on_a_cell(self):
        r = results("""
within tic-tac-toe.move
  claims:
    confused: game.board.<position>.other = X
""", "tic-tac-toe.move")[("tic-tac-toe.move", "confused")]
        self.assertEqual(r.verdict, "unresolved")
        self.assertIn("'other' is not defined on Mark or Nil", r.detail)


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
