#!/usr/bin/env python3
"""Terminal Tetris game using Python's standard curses library."""

import curses
import json
import os
import random
import time

BOARD_WIDTH = 10
BOARD_HEIGHT = 20
_BASE_DIR = os.path.dirname(os.path.abspath(__file__))
HIGHSCORE_FILE = os.path.join(_BASE_DIR, ".tetris_highscore")
CONFIG_FILE = os.path.join(_BASE_DIR, ".tetris_config.json")
DEFAULT_CONFIG = {"start_level": 1, "lateral_sens": 3, "down_sens": 3}


def _clamp_int(value, minimum, maximum, fallback):
    """Parse an integer and clamp it to [minimum, maximum], or return fallback."""
    try:
        return max(minimum, min(maximum, int(value)))
    except (TypeError, ValueError):
        return fallback


def load_config(path=CONFIG_FILE):
    """Load persisted player settings from JSON, falling back to defaults."""
    config = dict(DEFAULT_CONFIG)
    try:
        with open(path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
        if isinstance(data, dict):
            config["start_level"] = _clamp_int(data.get("start_level"), 1, 10, DEFAULT_CONFIG["start_level"])
            config["lateral_sens"] = _clamp_int(data.get("lateral_sens"), 1, 5, DEFAULT_CONFIG["lateral_sens"])
            config["down_sens"] = _clamp_int(data.get("down_sens"), 1, 5, DEFAULT_CONFIG["down_sens"])
    except (OSError, ValueError, TypeError):
        pass
    return config


def save_config(config, path=CONFIG_FILE):
    """Persist player settings to JSON."""
    sanitized = {
        "start_level": _clamp_int(config.get("start_level"), 1, 10, DEFAULT_CONFIG["start_level"]),
        "lateral_sens": _clamp_int(config.get("lateral_sens"), 1, 5, DEFAULT_CONFIG["lateral_sens"]),
        "down_sens": _clamp_int(config.get("down_sens"), 1, 5, DEFAULT_CONFIG["down_sens"]),
    }
    try:
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(sanitized, fh, indent=2)
    except OSError:
        pass

# Tetromino shapes in 4x4 or 3x3 bounding boxes (base rotation state 0)
SHAPES = {
    "I": [
        [0, 0, 0, 0],
        [1, 1, 1, 1],
        [0, 0, 0, 0],
        [0, 0, 0, 0],
    ],
    "O": [
        [1, 1],
        [1, 1],
    ],
    "T": [
        [0, 1, 0],
        [1, 1, 1],
        [0, 0, 0],
    ],
    "S": [
        [0, 1, 1],
        [1, 1, 0],
        [0, 0, 0],
    ],
    "Z": [
        [1, 1, 0],
        [0, 1, 1],
        [0, 0, 0],
    ],
    "J": [
        [1, 0, 0],
        [1, 1, 1],
        [0, 0, 0],
    ],
    "L": [
        [0, 0, 1],
        [1, 1, 1],
        [0, 0, 0],
    ],
}

PIECE_COLORS = {
    "I": 1,  # Cyan
    "O": 2,  # Yellow
    "T": 3,  # Magenta
    "S": 4,  # Green
    "Z": 5,  # Red
    "J": 6,  # Blue
    "L": 7,  # White/Orange fallback
}

LINE_SCORES = {1: 100, 2: 300, 3: 500, 4: 800}
TSPIN_SCORES = {0: 200, 1: 800, 2: 1200, 3: 1600}

TSPIN_DRILLS = [
    {
        "name": "1. TSS Esquerda",
        "tip": "Gire T (X), desca e gire (X)",
        "queue": ["T"],
        "rows": {
            17: "####......",
            18: "###.......",
            19: "####.#####",
        },
        "target": [(3, 18), (4, 18), (5, 18), (4, 19)],
    },
    {
        "name": "2. TSS Direita",
        "tip": "Gire (Z), desca e gire (Z)",
        "queue": ["T"],
        "rows": {
            17: "......####",
            18: ".......###",
            19: "#####.####",
        },
        "target": [(4, 18), (5, 18), (6, 18), (5, 19)],
    },
    {
        "name": "3. TSD Esquerda",
        "tip": "Encaixe sob o teto e gire (X)",
        "queue": ["T"],
        "rows": {
            17: "####......",
            18: "###...####",
            19: "####.#####",
        },
        "target": [(3, 18), (4, 18), (5, 18), (4, 19)],
    },
    {
        "name": "4. TSD Direita",
        "tip": "Use giro anti-horario (Z)",
        "queue": ["T"],
        "rows": {
            17: "......####",
            18: "####...###",
            19: "#####.####",
        },
        "target": [(4, 18), (5, 18), (6, 18), (5, 19)],
    },
    {
        "name": "5. TSD no Centro",
        "tip": "Poco central: desca e gire (X)",
        "queue": ["T"],
        "rows": {
            17: "#####.....",
            18: "####...###",
            19: "#####.####",
        },
        "target": [(4, 18), (5, 18), (6, 18), (5, 19)],
    },
    {
        "name": "6. Monte Teto (O)",
        "tip": "Feche o teto com O, depois TSD",
        "queue": ["O", "T"],
        "rows": {
            17: "##........",
            18: "###...####",
            19: "####.#####",
        },
        "target": [(3, 18), (4, 18), (5, 18), (4, 19)],
    },
    {
        "name": "7. Monte Teto (J)",
        "tip": "Gire J 2x p/ teto, depois TSD",
        "queue": ["J", "T"],
        "rows": {
            17: "###.......",
            18: "###...####",
            19: "####.#####",
        },
        "target": [(3, 18), (4, 18), (5, 18), (4, 19)],
    },
    {
        "name": "8. Monte Teto (L)",
        "tip": "Gire L 2x na dir., depois TSD",
        "queue": ["L", "T"],
        "rows": {
            17: ".......###",
            18: "####...###",
            19: "#####.####",
        },
        "target": [(4, 18), (5, 18), (6, 18), (5, 19)],
    },
    {
        "name": "9. Guarde T (Hold)",
        "tip": "Use C p/ guardar I e use o T",
        "queue": ["I", "T"],
        "rows": {
            17: "####......",
            18: "###...####",
            19: "####.#####",
        },
        "target": [(3, 18), (4, 18), (5, 18), (4, 19)],
    },
    {
        "name": "10. Treino Livre",
        "tip": "Jogue livre e siga os alvos ◈",
        "queue": ["L", "O", "T"],
        "rows": {
            18: "##........",
            19: "###...####",
        },
        "target": [],
    },
]

# (cooldown_s, repeat_window_s, repeat_steps, label)
SENSITIVITY_PROFILES = {
    1: (0.11, 0.0, 1, "Suave"),
    2: (0.06, 0.0, 1, "Moderada"),
    3: (0.03, 0.0, 1, "Normal"),
    4: (0.015, 0.0, 1, "Rapida"),
    5: (0.0, 0.0, 1, "Turbo"),
}


class MoveController:
    """Computes how many cells to move based on configured sensitivity."""

    OPPOSITE_ACTION = {"left": "right", "right": "left"}

    def __init__(self):
        self.last_times = {}

    def steps_for(self, action, sensitivity, now):
        """Return 0 (throttled), 1 (single step), or N (accelerated repeat)."""
        cooldown, repeat_window, repeat_steps, _ = SENSITIVITY_PROFILES[sensitivity]
        last_time = self.last_times.get(action)
        elapsed = now - last_time if last_time is not None else float("inf")

        if cooldown > 0.0 and elapsed < cooldown:
            return 0

        steps = repeat_steps if (repeat_steps > 1 and elapsed <= repeat_window) else 1
        self.last_times[action] = now
        opposite = self.OPPOSITE_ACTION.get(action)
        if opposite:
            self.last_times.pop(opposite, None)
        return steps


def rotate_matrix(matrix, clockwise=True):
    """Return a rotated copy of a 2D square matrix."""
    n = len(matrix)
    if clockwise:
        return [[matrix[n - 1 - j][i] for j in range(n)] for i in range(n)]
    return [[matrix[j][n - 1 - i] for j in range(n)] for i in range(n)]


class Piece:
    """Represents an active falling tetromino."""

    def __init__(self, kind):
        self.kind = kind
        self.matrix = [row[:] for row in SHAPES[kind]]
        self.color = PIECE_COLORS[kind]
        self.x = (BOARD_WIDTH - len(self.matrix[0])) // 2
        self.y = 0


class TetrisGame:
    """Core Tetris game state and mechanics."""

    LOCK_DELAY = 0.50
    MIN_LOCK_DELAY = 0.08
    LOCK_DECAY = 0.75
    MAX_LOCK_RESETS = 10
    POINTS_PER_LEVEL = 2000

    def __init__(self, rng=None, start_level=1, training_mode=False):
        self.rng = rng or random.Random()
        self.high_score = self._load_high_score()
        self.start_level = max(1, min(10, start_level))
        self.training_mode = training_mode
        self.drill_index = 0
        self.t_spins_done = 0
        self.feedback_msg = ""
        self.suggestion_text = ""
        self.target_cells = []
        self.reset()

    def _reset_lock_state(self):
        """Reset lock delay timer and decay counters for a newly spawned piece."""
        self.lock_start = None
        self.lock_delay = self.LOCK_DELAY
        self.lock_resets = 0

    def reset(self, start_level=None, training_mode=None):
        """Reset the game state for a new match or training drill."""
        if start_level is not None:
            self.start_level = max(1, min(10, start_level))
        if training_mode is not None:
            self.training_mode = training_mode
        self.board = [[0 for _ in range(BOARD_WIDTH)] for _ in range(BOARD_HEIGHT)]
        self.bag = []
        self.hold_kind = None
        self.can_hold = True
        self.score = 0
        self.lines = 0
        self.level = self.start_level
        self.game_over = False
        self.paused = False
        self.current = None
        self.last_action_was_rotate = False
        self.last_t_spin = None
        self._reset_lock_state()
        if self.training_mode:
            self.load_drill(self.drill_index)
        else:
            self.target_cells = []
            self.feedback_msg = ""
            self.suggestion_text = ""
            self.next_queue = [self._draw_from_bag() for _ in range(3)]
            self._spawn_piece()

    def load_drill(self, index):
        """Load a specific T-Spin training drill onto the board."""
        self.drill_index = index % len(TSPIN_DRILLS)
        drill = TSPIN_DRILLS[self.drill_index]
        self.board = [[0 for _ in range(BOARD_WIDTH)] for _ in range(BOARD_HEIGHT)]
        for row_idx, pattern in drill["rows"].items():
            for col_idx, ch in enumerate(pattern):
                if ch == "#":
                    self.board[row_idx][col_idx] = 8
        self.hold_kind = None
        self.can_hold = True
        self.game_over = False
        self.paused = False
        self.feedback_msg = ""
        self.target_cells = list(drill["target"])
        self.next_queue = list(drill["queue"])
        self._spawn_piece()
        self.update_t_spin_suggestion()

    def _draw_from_bag(self):
        """Draw next piece kind using a 7-bag randomizer."""
        if not self.bag:
            self.bag = list(SHAPES.keys())
            self.rng.shuffle(self.bag)
        return self.bag.pop()

    def _spawn_piece(self, kind=None):
        """Spawn a new piece at the top of the board."""
        if kind is None:
            while len(self.next_queue) < 3:
                self.next_queue.append(self._draw_from_bag())
            kind = self.next_queue.pop(0)
            self.next_queue.append(self._draw_from_bag())
        piece = Piece(kind)
        if not self.is_valid_position(piece.matrix, piece.x, piece.y):
            self.game_over = True
        self.current = piece
        self.last_action_was_rotate = False
        self._reset_lock_state()
        if self.training_mode:
            self.update_t_spin_suggestion()

    def find_t_spin_suggestion(self):
        """Scan the board for the best reachable T-Spin slot and return (cells, label)."""
        t_rotations = [SHAPES["T"]]
        for _ in range(3):
            t_rotations.append(rotate_matrix(t_rotations[-1], clockwise=True))

        best = None
        for rot in t_rotations:
            for bx in range(-1, BOARD_WIDTH - 1):
                for by in range(1, BOARD_HEIGHT - 1):
                    if not self.is_valid_position(rot, bx, by):
                        continue
                    if self.is_valid_position(rot, bx, by + 1):
                        continue
                    if not any(
                        self.is_valid_position(alt, bx + dx, by + dy)
                        for alt in t_rotations
                        for dx, dy in ((0, -1), (-1, 0), (1, 0))
                    ):
                        continue
                    corners = [(bx, by), (bx + 2, by), (bx, by + 2), (bx + 2, by + 2)]
                    occupied = sum(
                        1
                        for cx, cy in corners
                        if cx < 0 or cx >= BOARD_WIDTH or cy >= BOARD_HEIGHT or (cy >= 0 and self.board[cy][cx] != 0)
                    )
                    if occupied < 3:
                        continue
                    cells = [
                        (bx + c, by + r)
                        for r, row in enumerate(rot)
                        for c, val in enumerate(row)
                        if val
                    ]
                    cleared = sum(
                        1
                        for row_y in {cy for _, cy in cells}
                        if 0 <= row_y < BOARD_HEIGHT
                        and all(self.board[row_y][cx] != 0 or (cx, row_y) in cells for cx in range(BOARD_WIDTH))
                    )
                    score_key = (cleared, occupied, by)
                    if best is None or score_key > best[0]:
                        kind_name = {0: "Mini", 1: "TSS", 2: "TSD", 3: "TST"}.get(cleared, "T-Spin")
                        best = (score_key, cells, f"Alvo: {kind_name} col {bx + 2}")
        if best is None:
            return [], "Dica: crie um teto de 1 bloco!"
        return best[1], best[2]

    def update_t_spin_suggestion(self):
        """Refresh target_cells and suggestion_text based on the current board."""
        cells, text = self.find_t_spin_suggestion()
        if cells:
            self.target_cells = cells
        else:
            drill = TSPIN_DRILLS[self.drill_index]
            self.target_cells = list(drill["target"])
        self.suggestion_text = text

    def is_grounded(self):
        """Return True if the current piece cannot move down any further."""
        return not self.is_valid_position(self.current.matrix, self.current.x, self.current.y + 1)

    def _on_piece_adjusted(self, now):
        """Update lock delay when the player moves or rotates a piece."""
        if now is None:
            return
        if not self.is_grounded():
            self.lock_start = None
            return
        if self.lock_start is None:
            self.lock_start = now
            return
        self.lock_resets += 1
        if self.lock_resets >= self.MAX_LOCK_RESETS:
            self.lock_delay = 0.0
        else:
            self.lock_delay = max(self.MIN_LOCK_DELAY, self.lock_delay * self.LOCK_DECAY)
            self.lock_start = now

    def update_lock(self, now):
        """Advance lock delay timer and lock the piece when expired. Returns True if locked."""
        if self.game_over or self.paused:
            return False
        if not self.is_grounded():
            self.lock_start = None
            return False
        if self.lock_start is None:
            self.lock_start = now
            return False
        if now - self.lock_start >= self.lock_delay:
            self.lock_piece()
            return True
        return False

    def is_valid_position(self, matrix, offset_x, offset_y):
        """Check whether the given piece matrix fits without collision."""
        for r, row in enumerate(matrix):
            for c, val in enumerate(row):
                if not val:
                    continue
                bx = offset_x + c
                by = offset_y + r
                if bx < 0 or bx >= BOARD_WIDTH or by >= BOARD_HEIGHT:
                    return False
                if by >= 0 and self.board[by][bx] != 0:
                    return False
        return True

    def move(self, dx, dy, now=None):
        """Move the current piece by (dx, dy) if valid. Returns True if moved."""
        if self.game_over or self.paused:
            return False
        if self.is_valid_position(self.current.matrix, self.current.x + dx, self.current.y + dy):
            self.current.x += dx
            self.current.y += dy
            self.last_action_was_rotate = False
            if dx != 0:
                self._on_piece_adjusted(now)
            elif dy > 0 and now is not None and not self.is_grounded():
                self.lock_start = None
            return True
        return False

    def rotate(self, clockwise=True, now=None):
        """Rotate the current piece with SRS-style wall and floor kicks."""
        if self.game_over or self.paused or self.current.kind == "O":
            return False
        rotated = rotate_matrix(self.current.matrix, clockwise=clockwise)
        kicks = [
            (0, 0),
            (-1, 0),
            (1, 0),
            (0, 1),
            (-1, 1),
            (1, 1),
            (-1, -1),
            (1, -1),
            (0, -1),
            (-2, 0),
            (2, 0),
        ]
        for kx, ky in kicks:
            if self.is_valid_position(rotated, self.current.x + kx, self.current.y + ky):
                self.current.matrix = rotated
                self.current.x += kx
                self.current.y += ky
                self.last_action_was_rotate = True
                self._on_piece_adjusted(now)
                return True
        return False

    def ghost_y(self):
        """Compute the lowest valid y coordinate for the current piece."""
        y = self.current.y
        while self.is_valid_position(self.current.matrix, self.current.x, y + 1):
            y += 1
        return y

    def soft_drop(self, steps=1, now=None):
        """Move piece down up to `steps` rows, awarding 1 point per row."""
        if self.game_over or self.paused:
            return False
        moved = False
        for _ in range(steps):
            if self.move(0, 1, now=now):
                self._add_score(1)
                moved = True
            else:
                if not moved and now is None:
                    self.lock_piece()
                break
        return moved

    def move_lateral(self, dx, steps=1, now=None):
        """Move piece horizontally up to `steps` cells, stopping at obstacles."""
        moved = False
        for _ in range(steps):
            if self.move(dx, 0, now=now):
                moved = True
            else:
                break
        return moved

    def hard_drop(self):
        """Drop piece instantly to the bottom and lock it."""
        if self.game_over or self.paused:
            return 0
        drop_distance = self.ghost_y() - self.current.y
        self.current.y += drop_distance
        self._add_score(drop_distance * 2)
        self.lock_piece()
        return drop_distance

    def hold(self):
        """Swap current piece with the held piece (once per drop)."""
        if self.game_over or self.paused or not self.can_hold:
            return False
        self.can_hold = False
        current_kind = self.current.kind
        if self.hold_kind is None:
            self.hold_kind = current_kind
            self._spawn_piece()
        else:
            swap_kind = self.hold_kind
            self.hold_kind = current_kind
            self._spawn_piece(swap_kind)
        return True

    def is_t_spin(self):
        """Return True if the locked T piece satisfies the 3-corner T-Spin rule."""
        if self.current.kind != "T" or not self.last_action_was_rotate:
            return False
        corners = [
            (self.current.x, self.current.y),
            (self.current.x + 2, self.current.y),
            (self.current.x, self.current.y + 2),
            (self.current.x + 2, self.current.y + 2),
        ]
        occupied = 0
        for cx, cy in corners:
            if cx < 0 or cx >= BOARD_WIDTH or cy >= BOARD_HEIGHT:
                occupied += 1
            elif cy >= 0 and self.board[cy][cx] != 0:
                occupied += 1
        return occupied >= 3

    def lock_piece(self):
        """Lock current piece into the board, clear lines, and spawn next piece."""
        t_spin = self.is_t_spin()
        locked_kind = self.current.kind
        for r, row in enumerate(self.current.matrix):
            for c, val in enumerate(row):
                if not val:
                    continue
                by = self.current.y + r
                bx = self.current.x + c
                if 0 <= by < BOARD_HEIGHT and 0 <= bx < BOARD_WIDTH:
                    self.board[by][bx] = self.current.color
        cleared = self._clear_lines()
        if t_spin:
            self.lines += cleared
            pts = TSPIN_SCORES.get(cleared, 1600) * self.level
            self._add_score(pts)
            names = {0: "T-SPIN MINI", 1: "T-SPIN SINGLE", 2: "T-SPIN DOUBLE", 3: "T-SPIN TRIPLE"}
            self.last_t_spin = names.get(cleared, "T-SPIN")
            self.t_spins_done += 1
            self.feedback_msg = f"{self.last_t_spin}! +{pts}"
        else:
            self.last_t_spin = None
            if cleared:
                self.lines += cleared
                self._add_score(LINE_SCORES.get(cleared, 0) * self.level)
            if self.training_mode and locked_kind == "T":
                self.feedback_msg = "Sem T-Spin (continue ou R)"

        self.can_hold = True
        self._spawn_piece()

    def _clear_lines(self):
        """Remove full rows and return the number of cleared lines."""
        remaining = [row for row in self.board if any(cell == 0 for cell in row)]
        cleared = BOARD_HEIGHT - len(remaining)
        if cleared > 0:
            empty_rows = [[0 for _ in range(BOARD_WIDTH)] for _ in range(cleared)]
            self.board = empty_rows + remaining
        return cleared

    def drop_interval(self):
        """Return seconds between automatic gravity drops based on level."""
        return max(0.08, 0.85 * (0.90 ** (self.level - 1)))

    def _add_score(self, points):
        self.score += points
        self.level = self.start_level + self.score // self.POINTS_PER_LEVEL
        if self.score > self.high_score:
            self.high_score = self.score
            self._save_high_score()

    @staticmethod
    def _load_high_score():
        try:
            with open(HIGHSCORE_FILE, "r", encoding="utf-8") as fh:
                return int(fh.read().strip() or 0)
        except (OSError, ValueError):
            return 0

    def _save_high_score(self):
        try:
            with open(HIGHSCORE_FILE, "w", encoding="utf-8") as fh:
                fh.write(str(self.high_score))
        except OSError:
            pass


BLOCK_GLYPH = "█▓"
GHOST_GLYPH = "[]"


def init_colors():
    """Initialize curses color pairs for tetrominoes and UI."""
    curses.start_color()
    curses.use_default_colors()
    curses.init_pair(1, curses.COLOR_CYAN, -1)
    curses.init_pair(2, curses.COLOR_YELLOW, -1)
    curses.init_pair(3, curses.COLOR_MAGENTA, -1)
    curses.init_pair(4, curses.COLOR_GREEN, -1)
    curses.init_pair(5, curses.COLOR_RED, -1)
    curses.init_pair(6, curses.COLOR_BLUE, -1)
    orange = 208 if curses.COLORS >= 256 else curses.COLOR_WHITE
    curses.init_pair(7, orange, -1)
    curses.init_pair(8, curses.COLOR_WHITE, -1)  # Ghost / muted UI


def draw_box(stdscr, top, left, height, width, title=""):
    """Draw a Unicode box border at the given coordinates."""
    stdscr.addstr(top, left, "┌" + "─" * (width - 2) + "┐")
    for row in range(1, height - 1):
        stdscr.addstr(top + row, left, "│")
        stdscr.addstr(top + row, left + width - 1, "│")
    stdscr.addstr(top + height - 1, left, "└" + "─" * (width - 2) + "┘")
    if title:
        stdscr.addstr(top, left + 2, f" {title} ", curses.A_BOLD)


def draw_block(stdscr, y, x, color, ghost=False):
    """Draw a single 2-column tetromino cell or hollow landing marker."""
    if ghost:
        stdscr.addstr(y, x, GHOST_GLYPH, curses.color_pair(color) | curses.A_DIM)
    else:
        stdscr.addstr(y, x, BLOCK_GLYPH, curses.color_pair(color) | curses.A_BOLD)


def draw_mini_piece(stdscr, top, left, kind):
    """Draw a small preview of a tetromino inside a side panel."""
    if not kind:
        return
    matrix = SHAPES[kind]
    color = PIECE_COLORS[kind]
    offset_x = 1 if len(matrix[0]) <= 3 else 0
    for r, row in enumerate(matrix):
        for c, val in enumerate(row):
            if val:
                draw_block(stdscr, top + r, left + (c + offset_x) * 2, color)


def render(stdscr, game):
    """Render the entire Tetris UI to the terminal."""
    stdscr.erase()
    max_y, max_x = stdscr.getmaxyx()

    board_pixel_w = BOARD_WIDTH * 2
    total_w = board_pixel_w + 2 + 24
    total_h = BOARD_HEIGHT + 2

    if max_y < total_h or max_x < total_w:
        msg = f"Terminal muito pequeno ({max_x}x{max_y}). Minimo: {total_w}x{total_h}."
        stdscr.addstr(0, 0, msg[: max_x - 1])
        stdscr.refresh()
        return

    origin_y = max(0, (max_y - total_h) // 2)
    origin_x = max(0, (max_x - total_w) // 2)

    # Main board border
    board_title = "TREINO T-SPIN" if game.training_mode else "TETRIS"
    draw_box(stdscr, origin_y, origin_x, BOARD_HEIGHT + 2, board_pixel_w + 2, board_title)

    # Locked cells
    target_set = set(game.target_cells) if game.training_mode else set()
    for r in range(BOARD_HEIGHT):
        for c in range(BOARD_WIDTH):
            cell = game.board[r][c]
            py = origin_y + 1 + r
            px = origin_x + 1 + c * 2
            if cell:
                draw_block(stdscr, py, px, cell)
            elif (c, r) in target_set:
                stdscr.addstr(py, px, "◈ ", curses.color_pair(3) | curses.A_DIM)
            else:
                stdscr.addstr(py, px, "· ", curses.A_DIM)

    # Ghost landing marker and active piece
    if not game.game_over:
        gy = game.ghost_y()
        if gy > game.current.y:
            for r, row in enumerate(game.current.matrix):
                for c, val in enumerate(row):
                    if not val:
                        continue
                    by = gy + r
                    bx = game.current.x + c
                    if 0 <= by < BOARD_HEIGHT and 0 <= bx < BOARD_WIDTH:
                        draw_block(
                            stdscr,
                            origin_y + 1 + by,
                            origin_x + 1 + bx * 2,
                            game.current.color,
                            ghost=True,
                        )

        for r, row in enumerate(game.current.matrix):
            for c, val in enumerate(row):
                if not val:
                    continue
                by = game.current.y + r
                bx = game.current.x + c
                if 0 <= by < BOARD_HEIGHT and 0 <= bx < BOARD_WIDTH:
                    draw_block(
                        stdscr,
                        origin_y + 1 + by,
                        origin_x + 1 + bx * 2,
                        game.current.color,
                    )

    # Side panel
    panel_x = origin_x + board_pixel_w + 4
    draw_box(stdscr, origin_y, panel_x, 5, 20, "PROXIMA")
    if game.next_queue:
        draw_mini_piece(stdscr, origin_y + 1, panel_x + 5, game.next_queue[0])

    draw_box(stdscr, origin_y + 5, panel_x, 5, 20, "HOLD (C)")
    draw_mini_piece(stdscr, origin_y + 6, panel_x + 5, game.hold_kind)

    if game.training_mode:
        drill = TSPIN_DRILLS[game.drill_index]
        draw_box(stdscr, origin_y + 10, panel_x, 6, 20, "TREINO")
        stdscr.addstr(origin_y + 11, panel_x + 2, f"Fase  : {game.drill_index + 1}/{len(TSPIN_DRILLS):<7}")
        stdscr.addstr(origin_y + 12, panel_x + 2, f"TSpins: {game.t_spins_done:<9}")
        stdscr.addstr(origin_y + 13, panel_x + 2, f"Pontos: {game.score:<9}")
        stdscr.addstr(origin_y + 14, panel_x + 2, "N:Prox M:Menu R:Res")

        info_y = origin_y + 16
        stdscr.addstr(info_y, panel_x, drill["name"][:22], curses.color_pair(3) | curses.A_BOLD)
        tip = drill["tip"]
        stdscr.addstr(info_y + 1, panel_x, tip[:22])
        if game.suggestion_text:
            stdscr.addstr(info_y + 2, panel_x, game.suggestion_text[:22], curses.color_pair(1) | curses.A_BOLD)
        if game.feedback_msg:
            fb_color = curses.color_pair(4 if "+" in game.feedback_msg else 5) | curses.A_BOLD
            stdscr.addstr(info_y + 3, panel_x, game.feedback_msg[:22], fb_color)
    else:
        draw_box(stdscr, origin_y + 10, panel_x, 6, 20, "PLACAR")
        stdscr.addstr(origin_y + 11, panel_x + 2, f"Pontos: {game.score:<9}")
        stdscr.addstr(origin_y + 12, panel_x + 2, f"Record: {game.high_score:<9}")
        stdscr.addstr(origin_y + 13, panel_x + 2, f"Linhas: {game.lines:<9}")
        stdscr.addstr(origin_y + 14, panel_x + 2, f"Nivel : {game.level:<9}")

        # Controls help
        help_y = origin_y + 16
        controls = [
            "←/→ : Mover",
            "↑/X : Girar",
            "↓   : Descer",
            "Esp : Queda",
            "P   : Pausar",
            "Q   : Sair",
        ]
        for idx, line in enumerate(controls):
            if help_y + idx < origin_y + total_h:
                stdscr.addstr(help_y + idx, panel_x + 1, line, curses.A_DIM)

    # Overlays
    if game.paused and not game.game_over:
        cy = origin_y + BOARD_HEIGHT // 2
        cx = origin_x + 4
        stdscr.addstr(cy, cx, "   PAUSADO   ", curses.A_REVERSE | curses.A_BOLD)
    elif game.game_over:
        cy = origin_y + BOARD_HEIGHT // 2 - 2
        cx = origin_x + 3
        stdscr.addstr(cy, cx, "  GAME OVER!  ", curses.A_REVERSE | curses.A_BOLD)
        stdscr.addstr(cy + 1, cx, " R: Reiniciar ", curses.A_REVERSE)
        stdscr.addstr(cy + 2, cx, " M: Menu      ", curses.A_REVERSE)
        stdscr.addstr(cy + 3, cx, " Q: Sair      ", curses.A_REVERSE)

    stdscr.refresh()


def render_menu(stdscr, selected_idx, start_level, lateral_sens, down_sens, high_score):
    """Render the initial start menu."""
    stdscr.erase()
    max_y, max_x = stdscr.getmaxyx()

    menu_w = 46
    menu_h = 23

    if max_y < menu_h or max_x < menu_w:
        msg = f"Terminal muito pequeno ({max_x}x{max_y}). Minimo: {menu_w}x{menu_h}."
        stdscr.addstr(0, 0, msg[: max_x - 1])
        stdscr.refresh()
        return

    origin_y = max(0, (max_y - menu_h) // 2)
    origin_x = max(0, (max_x - menu_w) // 2)

    draw_box(stdscr, origin_y, origin_x, menu_h, menu_w)

    banner = [
        ("▀█▀ █▀▀ ▀█▀ █▀█ █ █▀▀", 1),
        (" █  █▀▀  █  █▀▄ █ ▀▀█", 2),
        (" ▀  ▀▀▀  ▀  ▀ ▀ ▀ ▀▀▀", 3),
    ]
    for i, (line, color_idx) in enumerate(banner):
        bx = origin_x + (menu_w - len(line)) // 2
        stdscr.addstr(origin_y + 1 + i, bx, line, curses.color_pair(color_idx) | curses.A_BOLD)

    rec_text = f"Recorde Atual: {high_score}"
    stdscr.addstr(
        origin_y + 5,
        origin_x + (menu_w - len(rec_text)) // 2,
        rec_text,
        curses.color_pair(2) | curses.A_BOLD,
    )

    lat_label = SENSITIVITY_PROFILES[lateral_sens][3]
    down_label = SENSITIVITY_PROFILES[down_sens][3]
    options = [
        "Iniciar Jogo",
        "Treino T-Spin",
        f"Nivel Inicial: [ {start_level:2d} ]",
        f"Sens. Lateral: [ {lateral_sens} {lat_label:<8} ]",
        f"Sens. Baixo  : [ {down_sens} {down_label:<8} ]",
        "Sair",
    ]
    for idx, label in enumerate(options):
        text = f"  {label}  "
        oy = origin_y + 7 + idx * 2
        ox = origin_x + (menu_w - len(text)) // 2
        if idx == selected_idx:
            stdscr.addstr(oy, ox, f"> {label} <", curses.A_REVERSE | curses.A_BOLD)
        else:
            stdscr.addstr(oy, ox, text)

    hints = [
        "↑/↓: Navegar   ←/→: Ajustar",
        "Enter/Espaco: Confirmar   Q: Sair",
    ]
    for idx, hint in enumerate(hints):
        stdscr.addstr(
            origin_y + 19 + idx,
            origin_x + (menu_w - len(hint)) // 2,
            hint,
            curses.A_DIM,
        )

    stdscr.refresh()


def show_menu(stdscr, high_score, start_level=1, lateral_sens=3, down_sens=3):
    """Run the start menu loop. Returns (mode, start_level, lateral_sens, down_sens) or None."""
    selected_idx = 0
    num_options = 6

    while True:
        render_menu(stdscr, selected_idx, start_level, lateral_sens, down_sens, high_score)
        key = stdscr.getch()
        if key == -1:
            continue

        if key in (ord("q"), ord("Q")):
            return None
        if key in (curses.KEY_UP, ord("w"), ord("W")):
            selected_idx = (selected_idx - 1) % num_options
        elif key in (curses.KEY_DOWN, ord("s"), ord("S")):
            selected_idx = (selected_idx + 1) % num_options
        elif key in (curses.KEY_LEFT, ord("a"), ord("A")):
            if selected_idx == 2:
                start_level = max(1, start_level - 1)
            elif selected_idx == 3:
                lateral_sens = max(1, lateral_sens - 1)
            elif selected_idx == 4:
                down_sens = max(1, down_sens - 1)
            save_config({"start_level": start_level, "lateral_sens": lateral_sens, "down_sens": down_sens})
        elif key in (curses.KEY_RIGHT, ord("d"), ord("D")):
            if selected_idx == 2:
                start_level = min(10, start_level + 1)
            elif selected_idx == 3:
                lateral_sens = min(5, lateral_sens + 1)
            elif selected_idx == 4:
                down_sens = min(5, down_sens + 1)
            save_config({"start_level": start_level, "lateral_sens": lateral_sens, "down_sens": down_sens})
        elif key in (curses.KEY_ENTER, 10, 13, ord(" ")):
            if selected_idx == 0:
                save_config({"start_level": start_level, "lateral_sens": lateral_sens, "down_sens": down_sens})
                return "classic", start_level, lateral_sens, down_sens
            if selected_idx == 1:
                save_config({"start_level": start_level, "lateral_sens": lateral_sens, "down_sens": down_sens})
                return "tspin", start_level, lateral_sens, down_sens
            if selected_idx == 2:
                start_level = 1 if start_level >= 10 else start_level + 1
            elif selected_idx == 3:
                lateral_sens = 1 if lateral_sens >= 5 else lateral_sens + 1
            elif selected_idx == 4:
                down_sens = 1 if down_sens >= 5 else down_sens + 1
            elif selected_idx == 5:
                return None
            save_config({"start_level": start_level, "lateral_sens": lateral_sens, "down_sens": down_sens})


def run_game(stdscr):
    """Main curses event loop."""
    curses.curs_set(0)
    stdscr.timeout(8)
    stdscr.keypad(True)
    init_colors()

    game = TetrisGame()
    config = load_config()
    menu_choice = show_menu(
        stdscr,
        game.high_score,
        start_level=config["start_level"],
        lateral_sens=config["lateral_sens"],
        down_sens=config["down_sens"],
    )
    if menu_choice is None:
        return
    mode, start_level, lateral_sens, down_sens = menu_choice
    game.reset(start_level=start_level, training_mode=(mode == "tspin"))
    move_ctrl = MoveController()
    last_drop = time.monotonic()
    needs_render = True

    while True:
        now = time.monotonic()
        if not game.paused and not game.game_over:
            if now - last_drop >= game.drop_interval():
                game.move(0, 1, now=now)
                last_drop = now
                needs_render = True
            if game.update_lock(now):
                last_drop = now
                needs_render = True

        if needs_render:
            render(stdscr, game)
            needs_render = False

        key = stdscr.getch()
        if key == -1:
            continue

        needs_render = True

        if key in (ord("q"), ord("Q")):
            break
        if key in (ord("m"), ord("M")) and (game.game_over or game.training_mode):
            menu_choice = show_menu(
                stdscr,
                game.high_score,
                start_level=game.start_level,
                lateral_sens=lateral_sens,
                down_sens=down_sens,
            )
            if menu_choice is None:
                break
            mode, start_level, lateral_sens, down_sens = menu_choice
            game.reset(start_level=start_level, training_mode=(mode == "tspin"))
            move_ctrl = MoveController()
            last_drop = time.monotonic()
            continue
        if key in (ord("r"), ord("R")):
            game.reset()
            move_ctrl = MoveController()
            last_drop = time.monotonic()
            continue
        if key in (ord("n"), ord("N")) and game.training_mode:
            game.load_drill(game.drill_index + 1)
            move_ctrl = MoveController()
            last_drop = time.monotonic()
            continue
        if key in (ord("p"), ord("P")):
            if not game.game_over:
                game.paused = not game.paused
                last_drop = time.monotonic()
                if not game.paused and game.lock_start is not None:
                    game.lock_start = last_drop
            continue

        if game.paused or game.game_over:
            continue

        if key in (curses.KEY_LEFT, ord("a"), ord("A")):
            steps = move_ctrl.steps_for("left", lateral_sens, now)
            if steps:
                game.move_lateral(-1, steps, now=now)
        elif key in (curses.KEY_RIGHT, ord("d"), ord("D")):
            steps = move_ctrl.steps_for("right", lateral_sens, now)
            if steps:
                game.move_lateral(1, steps, now=now)
        elif key in (curses.KEY_DOWN, ord("s"), ord("S")):
            steps = move_ctrl.steps_for("down", down_sens, now)
            if steps and game.soft_drop(steps, now=now):
                last_drop = time.monotonic()
        elif key in (curses.KEY_UP, ord("w"), ord("W"), ord("x"), ord("X")):
            game.rotate(clockwise=True, now=now)
        elif key in (ord("z"), ord("Z")):
            game.rotate(clockwise=False, now=now)
        elif key == ord(" "):
            game.hard_drop()
            last_drop = time.monotonic()
        elif key in (ord("c"), ord("C"), ord("h"), ord("H")):
            game.hold()


def main():
    """Entry point for terminal Tetris."""
    curses.wrapper(run_game)


if __name__ == "__main__":
    main()
