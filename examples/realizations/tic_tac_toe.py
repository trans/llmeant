"""A realization of the tic-tac-toe specification.

    python3 -m llment conform examples/tic-tac-toe.md examples/realizations/tic_tac_toe.py

A game is two nine-bit masks, changed in place. Whose turn it is is not
stored: in a valid game the marks decide it, and a realization answers only
for valid games. The winning lines are eight constants, the rules of the cell
view are branches, and the score's trigger is two lines in `match_move`.

None of that is in the specification, and nothing here imports the checker.
`REALIZES`, at the end, says which name each piece answers to.
"""

LINES = (0o007, 0o070, 0o700, 0o111, 0o222, 0o444, 0o421, 0o124)
FULL = 0o777


class Rejected(Exception):
    def __init__(self, *failed, at=None):
        super().__init__(", ".join(failed))
        self.failed, self.at = failed, at


def bit(row, column):
    return 1 << (3 * (row - 1) + column - 1)


class Game:
    def __init__(self):
        self.x = self.o = 0

    @classmethod
    def represent(cls, value):
        game = cls()
        for (row, column), mark in value["board"].items():
            if mark == "X":
                game.x |= bit(row, column)
            elif mark == "O":
                game.o |= bit(row, column)
        return game

    def abstract(self):
        def cell(b):
            return "X" if self.x & b else "O" if self.o & b else None
        board = {(r, c): cell(bit(r, c)) for r in (1, 2, 3) for c in (1, 2, 3)}
        return {"board": board, "turn": turn(self)}


def turn(game):
    return "X" if game.x.bit_count() == game.o.bit_count() else "O"


def winner(game, mark):
    held = game.x if mark == "X" else game.o
    return any(held & line == line for line in LINES)


def finished(game):
    return winner(game, "X") or winner(game, "O") or game.x | game.o == FULL


def winning(game, position):
    b = bit(position["row"], position["column"])
    held = game.x if game.x & b else game.o
    return any(line & b and held & line == line for line in LINES)


def move(game, position):
    b = bit(position["row"], position["column"])
    failed = []
    if finished(game):
        failed.append("not_finished")
    if (game.x | game.o) & b:
        failed.append("vacant")
    if failed:
        raise Rejected(*failed)
    if turn(game) == "X":
        game.x |= b
    else:
        game.o |= b


def play(game, positions):
    for step, position in enumerate(positions, 1):
        try:
            move(game, position)
        except Rejected as no:
            raise Rejected(*no.failed, at=step)


def cell_view(game, position, settings):
    b = bit(position["row"], position["column"])
    glyph = "X" if game.x & b else "O" if game.o & b else "blank"
    color, weight = "ink", "regular"
    if winning(game, position):
        color, weight = "accent", "bold"
    elif glyph == "blank" and not finished(game):
        color = "faint"
    if settings["high_contrast"]:
        color = "ink"
    return {"glyph": glyph, "color": color, "weight": weight}


class Match:
    def __init__(self):
        self.game = Game()
        self.wins = {"X": 0, "O": 0}

    @classmethod
    def represent(cls, value):
        match = cls()
        match.game = Game.represent(value["game"])
        match.wins = dict(value["wins"])
        return match

    def abstract(self):
        return {"game": self.game.abstract(), "wins": dict(self.wins)}


def match_move(match, position):
    mover = turn(match.game)
    move(match.game, position)
    if winner(match.game, mover):
        match.wins[mover] += 1


def match_reset(match):
    match.game = Game()


REALIZES = {
    "Game": Game,
    "Game.initial": Game,
    "Game.winner": winner,
    "Game.finished": finished,
    "Game.winning": winning,
    "tic-tac-toe.move": move,
    "tic-tac-toe.play": play,
    "tic-tac-toe.cell_view": cell_view,
    "Match": Match,
    "Match.initial": Match,
    "Match.move": match_move,
    "Match.reset": match_reset,
}
