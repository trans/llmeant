"""Realizations: the two in examples/, and ones that are wrong in one place."""
import os
import sqlite3
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from llment.core import Program  # noqa: E402
from llment.realize import (  # noqa: E402
    ACCEPTS, OUTPUTS, REPORTS, REST, Disagreement, Realization, Unspecified, contract, load, plain, unplain,
)
from llment.syntax import SpecError  # noqa: E402

GAME = os.path.join(ROOT, "examples", "tic-tac-toe.md")
USERS = os.path.join(ROOT, "examples", "user-directory.md")
GAME_PY = os.path.join(ROOT, "examples", "realizations", "tic_tac_toe.py")
USERS_PY = os.path.join(ROOT, "examples", "realizations", "user_directory.py")


def verdicts(program, binding, *only, cases=300):
    results = Realization(program, binding, cases=cases).check(only=only or None)
    return {(r.concept, r.name): r for r in results}


class TheGame(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.program = Program.from_file(GAME)

    def setUp(self):
        self.m = load(GAME_PY)
        self.binding = dict(self.m.REALIZES)

    def test_the_realization_agrees(self):
        real = Realization(self.program, self.binding, cases=300)
        r = {(x.concept, x.name): x for x in real.check()}
        self.assertEqual([k for k, x in r.items() if x.verdict not in ("proved", "checked")], [])
        self.assertEqual(real.unrealized(), [])
        every = r[("tic-tac-toe.move", ACCEPTS)]
        self.assertEqual((every.verdict, every.cases), ("proved", 49302))
        self.assertEqual(r[("Game", "abstract undoes represent")].cases, 5478)
        self.assertEqual(r[("tic-tac-toe", "every reachable state is reached as specified")].cases, 5478)
        self.assertEqual(r[("tic-tac-toe.cell_view", "establishes what the rules establish")].cases, 98604)
        # A Match has no bound, so agreement there is checked on generated cases, not proved.
        self.assertEqual(r[("Match.move", OUTPUTS)].verdict, "checked")
        self.assertEqual(r[("tic-tac-toe.match", "walks from the initial state stay in step")].verdict, "checked")

    def test_a_wrong_line_is_found(self):
        self.m.LINES = self.m.LINES[:-1] + (0o126,)
        r = verdicts(self.program, self.binding, "Game", "tic-tac-toe.move")
        self.assertEqual(r[("Game", "winner is the fact specified")].verdict, "failed")
        self.assertEqual(r[("tic-tac-toe.move", ACCEPTS)].verdict, "failed")
        self.assertIn("specified rejected (not_finished", r[("tic-tac-toe.move", ACCEPTS)].detail)

    def test_every_failed_condition_must_be_named(self):
        m = self.m

        def move(game, position):
            if m.finished(game):
                raise m.Rejected("not_finished")
            m.move(game, position)
        self.binding["tic-tac-toe.move"] = move
        r = verdicts(self.program, self.binding, "tic-tac-toe.move")[("tic-tac-toe.move", ACCEPTS)]
        self.assertEqual(r.verdict, "failed")
        self.assertIn("specified rejected (not_finished, vacant), realized rejected (not_finished)", r.detail)

    def test_a_rejection_must_change_nothing(self):
        m = self.m

        def move(game, position):
            b = m.bit(position["row"], position["column"])
            over, taken = m.finished(game), (game.x | game.o) & b
            if not taken:
                game.x |= b
            if over or taken:
                raise m.Rejected(*["not_finished"] * over, *["vacant"] * bool(taken))
            game.x &= ~b
            m.move(game, position)
        self.binding["tic-tac-toe.move"] = move
        r = verdicts(self.program, self.binding, "tic-tac-toe.move", "tic-tac-toe")
        self.assertEqual(r[("tic-tac-toe.move", ACCEPTS)].verdict, "proved")
        self.assertEqual(r[("tic-tac-toe.move", REST)].verdict, "failed")
        self.assertIn("game is changed by a rejection", r[("tic-tac-toe.move", REST)].detail)
        self.assertEqual(r[("tic-tac-toe", "every reachable state is reached as specified")].verdict, "failed")

    def test_a_representation_must_keep_the_value(self):
        class Lossy(self.m.Game):
            def abstract(self):
                return dict(super().abstract(), turn="X")
        self.binding["Game"] = Lossy
        r = verdicts(self.program, self.binding, "Game")[("Game", "abstract undoes represent")]
        self.assertEqual(r.verdict, "failed")
        self.assertIn("a value comes back as another", r.detail)

    def test_a_forgotten_trigger_is_found(self):
        m = self.m
        self.binding["Match.move"] = lambda match, position: m.move(match.game, position)
        r = verdicts(self.program, self.binding, "Match.move", "tic-tac-toe.match", cases=2000)
        self.assertEqual(r[("Match.move", OUTPUTS)].verdict, "failed")
        self.assertIn("match differs", r[("Match.move", OUTPUTS)].detail)
        self.assertEqual(r[("Match.move", "x_scores")].verdict, "failed")

    def test_a_view_that_ignores_a_rule_is_found(self):
        m = self.m
        self.binding["tic-tac-toe.cell_view"] = lambda game, position, settings: m.cell_view(
            game, position, {"high_contrast": False})
        r = verdicts(self.program, self.binding, "tic-tac-toe.cell_view")
        self.assertEqual(r[("tic-tac-toe.cell_view", "establishes what the rules establish")].verdict, "failed")
        self.assertEqual(r[("tic-tac-toe.cell_view", "winning_cell_high_contrast")].verdict, "failed")

    def test_a_crash_is_a_disagreement(self):
        self.binding["Match.reset"] = lambda match: 1 // 0
        r = verdicts(self.program, self.binding, "Match.reset")[("Match.reset", ACCEPTS)]
        self.assertEqual(r.verdict, "failed")
        self.assertIn("the realization raised ZeroDivisionError", r.detail)

    def test_what_is_not_bound_is_reported(self):
        del self.binding["tic-tac-toe.play"], self.binding["Match.reset"]
        real = Realization(self.program, self.binding)
        self.assertEqual(real.unrealized(), ["tic-tac-toe.play", "Match.reset", "tic-tac-toe.match"])

    def test_a_binding_must_name_something_specified(self):
        for key, thing in (("Game.score", len), ("tic-tac-toe.undo", len), ("Game", len), ("tic-tac-toe", len)):
            with self.assertRaises(SpecError):
                Realization(self.program, {key: thing})

    def test_values_cross_as_plain_data(self):
        game = self.program.concepts["Game"]
        value = game.named_value("initial")[0]
        crossed = plain(game.type, value)
        self.assertEqual(crossed["turn"], "X")
        self.assertIsNone(crossed["board"][(2, 2)])
        self.assertEqual(unplain(game.type, crossed), value)

    def test_the_contract_names_every_behaviour(self):
        text = contract(self.program)
        for name in ("tic-tac-toe.move(game, position)", "Match.reset(match)", "naming every one that fails of not_finished, vacant"):
            self.assertIn(name, text)


class TheUserDirectory(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.program = Program.from_file(USERS)

    def setUp(self):
        self.m = load(USERS_PY)
        self.binding = dict(self.m.REALIZES)

    def test_the_realization_agrees(self):
        real = Realization(self.program, self.binding, cases=500)
        r = {(x.concept, x.name): x for x in real.check()}
        self.assertEqual([k for k, x in r.items() if x.verdict not in ("proved", "checked")], [])
        self.assertEqual(real.unrealized(), [])
        # Nothing here has a bound: all of it is checked, none of it proved, but for the one named value.
        self.assertEqual([k for k, x in r.items() if x.verdict == "proved"], [("UserDirectory", "empty is the value specified")])
        self.assertIn("rejected in 3 ways", r[("UserDirectory.set_age", ACCEPTS)].detail)

    def test_an_uncommitted_insert_is_found(self):
        # The realization as first written. A rejected `register` rolled back rows nothing had committed.
        m = self.m

        class Uncommitted(m.Directory):
            @classmethod
            def represent(cls, value):
                directory = cls()
                directory.db.executemany("insert into users values (:tenant, :id, :age)", value)
                return directory
        self.binding["UserDirectory"] = Uncommitted
        r = verdicts(self.program, self.binding, "UserDirectory.register")
        self.assertEqual(r[("UserDirectory.register", REST)].verdict, "failed")
        self.assertEqual(r[("UserDirectory.register", "taken")].verdict, "failed")

    def test_a_missing_report_is_found(self):
        m = self.m
        self.binding["load_user"] = lambda directory, who: m.load_user(directory, who, lambda name: None)
        r = verdicts(self.program, self.binding, "load_user")
        self.assertEqual(r[("load_user", OUTPUTS)].verdict, "checked")
        self.assertEqual(r[("load_user", REPORTS)].verdict, "failed")
        self.assertIn("specified unusually_high_age, realized nothing", r[("load_user", REPORTS)].detail)
        self.assertEqual(r[("load_user", "very_old")].verdict, "failed")

    def test_a_report_where_the_condition_does_not_apply_is_found(self):
        def load_user(directory, who, report):
            row = directory.find(who)
            if row is None:
                raise self.m.Rejected("known")
            if not row[2] or row[2] > 120:
                report("unusually_high_age")
            return dict(zip(("tenant", "id", "age"), row))
        self.binding["load_user"] = load_user
        r = verdicts(self.program, self.binding, "load_user")[("load_user", REPORTS)]
        self.assertEqual(r.verdict, "failed")
        self.assertIn("specified nothing, realized unusually_high_age", r.detail)

    def test_nil_in_place_of_a_rejection_is_found(self):
        def load_user(directory, who):
            row = directory.find(who)
            return row and dict(zip(("tenant", "id", "age"), row))
        self.binding["load_user"] = load_user
        r = verdicts(self.program, self.binding, "load_user")[("load_user", ACCEPTS)]
        self.assertEqual(r.verdict, "failed")
        self.assertIn("specified rejected (known), realized accepted", r.detail)

    def test_an_attempted_violation_committed_is_found(self):
        m = self.m

        def set_age(directory, who, age):
            m.set_age(directory, who, None)
            with directory.db:
                directory.db.execute("update users set age = :age where tenant = :tenant and id = :id", dict(who, age=age))
        self.binding["UserDirectory.set_age"] = set_age
        r = verdicts(self.program, self.binding, "UserDirectory.set_age", "user-directory", cases=2000)
        self.assertEqual(r[("UserDirectory.set_age", ACCEPTS)].verdict, "failed")
        self.assertEqual(r[("UserDirectory.set_age", "implausible")].verdict, "failed")
        self.assertEqual(r[("user-directory", "walks from the initial state stay in step")].verdict, "failed")

    def test_a_change_to_something_that_is_not_an_output_is_found(self):
        m = self.m

        def load_user(directory, who, report):
            user = m.load_user(directory, who, report)
            m.remove(directory, who)
            return user
        self.binding["load_user"] = load_user
        r = verdicts(self.program, self.binding, "load_user")[("load_user", REST)]
        self.assertEqual(r.verdict, "failed")
        self.assertIn("directory is changed, and is not an output", r.detail)

    def test_a_guarded_call_is_compared_as_it_happens(self):
        m = self.m
        real = Realization(self.program, self.binding)
        register, load_user = real.guard("UserDirectory.register"), real.guard("load_user")
        directory, seen = m.Directory(), []
        register(directory, {"tenant": "acme", "id": 9, "age": 130})
        self.assertEqual(load_user(directory, {"tenant": "acme", "id": 9}, seen.append)["age"], 130)
        self.assertEqual(seen, ["unusually_high_age"])
        with self.assertRaises(m.Rejected):
            register(directory, {"tenant": "acme", "id": 9, "age": 20})

        broken = Realization(self.program, dict(self.binding, load_user=lambda directory, who: None))
        with self.assertRaises(Disagreement):
            broken.guard("load_user")(directory, {"tenant": "acme", "id": 9})

    def test_a_guard_says_when_the_specification_does_not_cover_a_call(self):
        m = self.m
        real = Realization(self.program, self.binding)
        directory = m.Directory()
        with directory.db:  # written behind the specification's back: no transition allows this age
            directory.db.execute("insert into users values ('acme', 1, 400)")
        with self.assertRaises(Unspecified) as raised:
            real.guard("load_user")(directory, {"tenant": "acme", "id": 1}, lambda name: None)
        self.assertIn("not a valid UserDirectory", str(raised.exception))
        self.assertIsInstance(directory.db, sqlite3.Connection)


if __name__ == "__main__":
    unittest.main()
