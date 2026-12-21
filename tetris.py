#!/usr/bin/env python3
"""Classic ASCII Tetris (curses).

Controls:
  Left / Right   move
  Down           soft drop
  Space          hard drop
  Up / X         rotate clockwise
  Z              rotate counter-clockwise
  C              hold piece
  G              toggle ghost piece
  P              pause
  Q              quit
  R              restart (on game-over screen)

Run:  python3 tetris.py
"""
import curses
import random
import sys
import time
from pathlib import Path

WIDTH, HEIGHT = 10, 20
LOCK_DELAY = 0.5
MAX_LOCK_RESETS = 15
SOFT_DROP_INTERVAL = 0.05

# Piece order used for colours / scoring identity.
PIECES = ["I", "O", "T", "S", "Z", "J", "L"]

SHAPES = {
    "I": [[0, 0, 0, 0], [1, 1, 1, 1], [0, 0, 0, 0], [0, 0, 0, 0]],
    "O": [[1, 1], [1, 1]],
    "T": [[0, 1, 0], [1, 1, 1], [0, 0, 0]],
    "S": [[0, 1, 1], [1, 1, 0], [0, 0, 0]],
    "Z": [[1, 1, 0], [0, 1, 1], [0, 0, 0]],
    "J": [[1, 0, 0], [1, 1, 1], [0, 0, 0]],
    "L": [[0, 0, 1], [1, 1, 1], [0, 0, 0]],
}

# curses colour per piece (pair numbers 1..7, set up in init_colors)
COLORS = {"I": 6, "O": 3, "T": 5, "S": 2, "Z": 1, "J": 4, "L": 8}

LINE_SCORES = {0: 0, 1: 100, 2: 300, 3: 500, 4: 800}
HIGH_SCORE_FILE = Path(__file__).resolve().parent / "highscore.txt"


def rotate_cw(matrix):
    return [list(row) for row in zip(*reversed(matrix))]


def rotate_ccw(matrix):
    return [list(row) for row in zip(*matrix)][::-1]


def drop_interval(level):
    """Seconds per gravity step; speeds up with level, floor 0.05s."""
    return max(0.05, 0.8 * (0.85 ** (level - 1)))


class Piece:
    def __init__(self, kind):
        self.kind = kind
        self.shape = [row[:] for row in SHAPES[kind]]
        self.x = 3 if len(self.shape) == 4 else 4
        self.y = 0

    def cells(self, shape=None, x=None, y=None):
        shape = self.shape if shape is None else shape
        x = self.x if x is None else x
        y = self.y if y is None else y
        return [(x + dx, y + dy)
                for dy, row in enumerate(shape)
                for dx, filled in enumerate(row) if filled]


class TetrisGame:
    """Pure game logic (no curses) — unit-testable."""

    def __init__(self, rng=None):
        self.rng = rng or random.Random()
        self.grid = [[0] * WIDTH for _ in range(HEIGHT)]  # 0 empty, else PIECES index+1
        self.bag = []
        self.current = None
        self.next_kind = None
        self.hold_kind = None
        self.can_hold = True
        self.score = 0
        self.lines = 0
        self.level = 1
        self.game_over = False
        self._draw_next()
        self.spawn()

    # -- bag / spawning -------------------------------------------------
    def _draw_next(self):
        if not self.bag:
            self.bag = PIECES[:]
            self.rng.shuffle(self.bag)
        self.next_kind = self.bag.pop()

    def spawn(self, kind=None):
        self.current = Piece(kind or self.next_kind)
        self._draw_next()
        self.can_hold = True
        if self.collides(self.current):
            self.game_over = True

    def hold(self):
        if not self.can_hold or self.game_over:
            return
        self.can_hold = False
        if self.hold_kind is None:
            self.hold_kind = self.current.kind
            self.spawn()
        else:
            self.hold_kind, kind = self.current.kind, self.hold_kind
            self.spawn(kind)
        self.can_hold = False  # spawn() re-enables it; hold must stay locked

    # -- movement -------------------------------------------------------
    def collides(self, piece, shape=None, x=None, y=None):
        for cx, cy in piece.cells(shape, x, y):
            if not (0 <= cx < WIDTH and cy < HEIGHT):
                return True
            if cy >= 0 and self.grid[cy][cx]:
                return True
        return False

    def move(self, dx, dy):
        if self.game_over or not self.current:
            return False
        if self.collides(self.current, x=self.current.x + dx, y=self.current.y + dy):
            return False
        self.current.x += dx
        self.current.y += dy
        return True

    def rotate(self, direction=1):
        if self.game_over or not self.current:
            return False
        shape = rotate_cw(self.current.shape) if direction == 1 else rotate_ccw(self.current.shape)
        # Simple wall kicks.
        for dx, dy in ((0, 0), (-1, 0), (1, 0), (-2, 0), (2, 0), (0, -1)):
            if not self.collides(self.current, shape=shape,
                                 x=self.current.x + dx, y=self.current.y + dy):
                self.current.shape, self.current.x, self.current.y = shape, self.current.x + dx, self.current.y + dy
                return True
        return False

    def ghost_y(self):
        if not self.current:
            return 0
        y = self.current.y
        while not self.collides(self.current, y=y + 1):
            y += 1
        return y

    # -- locking / scoring ----------------------------------------------
    def lock(self):
        piece = self.current
        for cx, cy in piece.cells():
            if 0 <= cy < HEIGHT:
                self.grid[cy][cx] = PIECES.index(piece.kind) + 1
        self._clear_lines()
        self.spawn()

    def _clear_lines(self):
        """Remove full rows, drop blocks per column, re-scan for cascades.

        Each chain step scores LINE_SCORES[n] * level * chain (chain starts
        at 1). Returns total rows cleared across all chains.
        """
        total = 0
        chain = 1
        while True:
            full = [y for y, row in enumerate(self.grid) if all(row)]
            if not full:
                return total
            for y in full:
                self.grid[y] = [0] * WIDTH
            self._apply_gravity()
            total += len(full)
            self.lines += len(full)
            self.score += LINE_SCORES[len(full)] * self.level * chain
            self.level = self.lines // 10 + 1
            chain += 1

    def _apply_gravity(self):
        """Per-column gravity: blocks fall until they hit the floor or a block."""
        for x in range(WIDTH):
            write = HEIGHT - 1
            for y in range(HEIGHT - 1, -1, -1):
                if self.grid[y][x]:
                    if write != y:
                        self.grid[write][x] = self.grid[y][x]
                        self.grid[y][x] = 0
                    write -= 1

    def hard_drop(self):
        dist = 0
        while self.move(0, 1):
            dist += 1
        self.score += 2 * dist
        self.lock()
        return dist


# ----------------------------------------------------------------------
# Curses UI
# ----------------------------------------------------------------------

def init_colors():
    curses.start_color()
    try:
        curses.use_default_colors()
    except curses.error:
        pass
    for pair, color in enumerate(COLORS.values(), start=1):
        curses.init_pair(pair, color, -1)
    try:  # orange for L
        curses.init_color(8, 1000, 500, 0)
        curses.init_pair(7, 8, -1)
    except curses.error:
        curses.init_pair(7, curses.COLOR_YELLOW, -1)


def load_high_score():
    try:
        return int(HIGH_SCORE_FILE.read_text().strip())
    except (OSError, ValueError):
        return 0


def save_high_score(score):
    if score > load_high_score():
        try:
            HIGH_SCORE_FILE.write_text(str(score))
        except OSError:
            pass


def draw_piece(win, shape, ox, oy, kind, ghost=False):
    attr = curses.color_pair(PIECES.index(kind) + 1)
    if ghost:
        attr |= curses.A_DIM
    for dy, row in enumerate(shape):
        for dx, filled in enumerate(row):
            if filled:
                try:
                    win.addstr(oy + dy, ox + dx * 2, "##", attr)
                except curses.error:
                    pass


def draw_preview(win, y, x, title, kind):
    win.addstr(y, x, title)
    if kind:
        shape = SHAPES[kind]
        # Trim empty rows/cols for a compact preview.
        rows = [r for r in shape if any(r)]
        cols = [i for i, c in enumerate(zip(*shape)) if any(c)]
        trimmed = [[rows[r][c] for c in cols] for r in range(len(rows))]
        draw_piece(win, trimmed, x + 2, y + 1, kind)


def draw(stdscr, game, high_score, paused, show_ghost=False):
    stdscr.erase()
    bx, by = 2, 1  # board top-left (inside border)
    # Border
    for y in range(HEIGHT):
        stdscr.addstr(by + y, bx - 1, "|")
        stdscr.addstr(by + y, bx + WIDTH * 2, "|")
    stdscr.addstr(by - 1, bx - 1, "+" + "-" * (WIDTH * 2) + "+")
    stdscr.addstr(by + HEIGHT, bx - 1, "+" + "-" * (WIDTH * 2) + "+")

    # Locked cells
    for y, row in enumerate(game.grid):
        for x, value in enumerate(row):
            if value:
                stdscr.addstr(by + y, bx + x * 2, "##",
                              curses.color_pair(value))

    # Ghost + active piece
    if game.current and not game.game_over:
        if show_ghost:
            gy = game.ghost_y()
            if gy != game.current.y:
                draw_piece(stdscr, game.current.shape, bx + game.current.x * 2,
                           by + gy, game.current.kind, ghost=True)
        draw_piece(stdscr, game.current.shape, bx + game.current.x * 2,
                   by + game.current.y, game.current.kind)

    # Side panel
    px = bx + WIDTH * 2 + 3
    stdscr.addstr(by, px, "SCORE  %6d" % game.score)
    stdscr.addstr(by + 1, px, "HIGH   %6d" % max(high_score, game.score))
    stdscr.addstr(by + 2, px, "LEVEL  %d" % game.level)
    stdscr.addstr(by + 3, px, "LINES  %d" % game.lines)
    stdscr.addstr(by + 4, px, "GHOST  %s" % ("ON" if show_ghost else "OFF"))
    draw_preview(stdscr, by + 5, px, "HOLD", game.hold_kind)
    draw_preview(stdscr, by + 9, px, "NEXT", game.next_kind)
    stdscr.addstr(by + 14, px, "Controls:")
    for i, line in enumerate(("← →  move", "↓     soft drop", "SPACE hard drop",
                              "↑/X   rotate CW", "Z     rotate CCW",
                              "C     hold", "G     ghost on/off", "P     pause", "Q     quit")):
        stdscr.addstr(by + 15 + i, px, line)

    if paused:
        stdscr.addstr(by + HEIGHT // 2, bx + 4, "PAUSED", curses.A_REVERSE)
    stdscr.refresh()


def game_over_screen(stdscr, game, high_score):
    stdscr.erase()
    msg = "GAME OVER"
    stdscr.addstr(HEIGHT // 2 - 2, (WIDTH * 2) // 2 - 4, msg, curses.A_REVERSE)
    stdscr.addstr(HEIGHT // 2, 4, "Score: %d   High: %d" % (game.score, max(high_score, game.score)))
    stdscr.addstr(HEIGHT // 2 + 1, 4, "Lines: %d   Level: %d" % (game.lines, game.level))
    stdscr.addstr(HEIGHT // 2 + 3, 4, "Press R to restart, Q to quit")
    stdscr.refresh()
    while True:
        key = stdscr.getch()
        if key in (ord("r"), ord("R")):
            return True
        if key in (ord("q"), ord("Q")):
            return False


def main(stdscr):
    curses.curs_set(0)
    init_colors()
    high_score = load_high_score()
    game = TetrisGame()
    show_ghost = "--ghost" in sys.argv

    while True:
        paused = False
        next_drop = time.monotonic() + drop_interval(game.level)
        lock_deadline = None
        lock_resets = 0
        soft_drop = False

        while not game.game_over:
            now = time.monotonic()
            timeout_ms = 50
            if lock_deadline is not None:
                timeout_ms = max(0, int((lock_deadline - now) * 1000))
            else:
                timeout_ms = max(0, int((next_drop - now) * 1000))
            stdscr.timeout(timeout_ms)
            key = stdscr.getch()

            if key == -1:  # timer fired
                now = time.monotonic()
                if lock_deadline is not None and now >= lock_deadline:
                    game.lock()
                    lock_deadline, lock_resets, soft_drop = None, 0, False
                    next_drop = now + drop_interval(game.level)
                elif now >= next_drop:
                    if game.move(0, 1):
                        if soft_drop:
                            game.score += 1
                            next_drop = now + SOFT_DROP_INTERVAL
                        else:
                            next_drop = now + drop_interval(game.level)
                        lock_deadline = None
                    else:
                        if lock_deadline is None:
                            lock_deadline = now + LOCK_DELAY
                        else:
                            game.lock()
                            lock_deadline, lock_resets, soft_drop = None, 0, False
                            next_drop = now + drop_interval(game.level)
                draw(stdscr, game, high_score, paused, show_ghost)
                continue

            # Any real key cancels soft-drop mode.
            if key not in (curses.KEY_DOWN,):
                soft_drop = False

            def reset_lock():
                nonlocal lock_deadline, lock_resets
                if lock_deadline is not None and lock_resets < MAX_LOCK_RESETS:
                    lock_deadline = time.monotonic() + LOCK_DELAY
                    lock_resets += 1

            if key in (curses.KEY_LEFT, ord("a")):
                if game.move(-1, 0):
                    reset_lock()
            elif key in (curses.KEY_RIGHT, ord("d")):
                if game.move(1, 0):
                    reset_lock()
            elif key in (curses.KEY_DOWN, ord("s")):
                soft_drop = True
                if game.move(0, 1):
                    game.score += 1
                    next_drop = time.monotonic() + SOFT_DROP_INTERVAL
                    lock_deadline = None
                else:
                    if lock_deadline is None:
                        lock_deadline = time.monotonic() + LOCK_DELAY
            elif key in (curses.KEY_UP, ord("x"), ord("X")):
                if game.rotate(1):
                    reset_lock()
            elif key in (ord("z"), ord("Z")):
                if game.rotate(-1):
                    reset_lock()
            elif key == ord(" "):
                game.hard_drop()
                lock_deadline, lock_resets, soft_drop = None, 0, False
                next_drop = time.monotonic() + drop_interval(game.level)
            elif key in (ord("c"), ord("C")):
                game.hold()
                lock_deadline, lock_resets, soft_drop = None, 0, False
                next_drop = time.monotonic() + drop_interval(game.level)
            elif key in (ord("g"), ord("G")):
                show_ghost = not show_ghost
            elif key in (ord("p"), ord("P")):
                paused = True
                draw(stdscr, game, high_score, paused, show_ghost)
                while True:
                    k = stdscr.getch()
                    if k in (ord("p"), ord("P")):
                        paused = False
                        break
                    if k in (ord("q"), ord("Q")):
                        return
                next_drop = time.monotonic() + drop_interval(game.level)
                lock_deadline = None
            elif key in (ord("q"), ord("Q")):
                return
            draw(stdscr, game, high_score, paused, show_ghost)

        save_high_score(game.score)
        if not game_over_screen(stdscr, game, high_score):
            return
        game = TetrisGame()
        high_score = load_high_score()


if __name__ == "__main__":
    curses.wrapper(main)
