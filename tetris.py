#!/usr/bin/env python3
"""Terminal Tetris game using Python's standard curses library."""

from collections import deque
import curses
import heapq
import json
import os
import random
import re
import select
import sys
import time

BOARD_WIDTH = 10
BOARD_HEIGHT = 20
MAX_SENSITIVITY = 10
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
            config["lateral_sens"] = _clamp_int(
                data.get("lateral_sens"), 1, MAX_SENSITIVITY, DEFAULT_CONFIG["lateral_sens"]
            )
            config["down_sens"] = _clamp_int(
                data.get("down_sens"), 1, MAX_SENSITIVITY, DEFAULT_CONFIG["down_sens"]
            )
    except (OSError, ValueError, TypeError):
        pass
    return config


def save_config(config, path=CONFIG_FILE):
    """Persist player settings to JSON."""
    sanitized = {
        "start_level": _clamp_int(config.get("start_level"), 1, 10, DEFAULT_CONFIG["start_level"]),
        "lateral_sens": _clamp_int(
            config.get("lateral_sens"), 1, MAX_SENSITIVITY, DEFAULT_CONFIG["lateral_sens"]
        ),
        "down_sens": _clamp_int(
            config.get("down_sens"), 1, MAX_SENSITIVITY, DEFAULT_CONFIG["down_sens"]
        ),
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
TSPIN_MINI_SCORES = {0: 100, 1: 200, 2: 400}
PERFECT_CLEAR_SCORES = {1: 800, 2: 1200, 3: 1800, 4: 2000}

# Official Guideline SRS wall kick offsets in screen coordinates (+x right, +y down)
SRS_JLSTZ_KICKS = {
    (0, 1): ((0, 0), (-1, 0), (-1, -1), (0, 2), (-1, 2)),
    (1, 0): ((0, 0), (1, 0), (1, 1), (0, -2), (1, -2)),
    (1, 2): ((0, 0), (1, 0), (1, 1), (0, -2), (1, -2)),
    (2, 1): ((0, 0), (-1, 0), (-1, -1), (0, 2), (-1, 2)),
    (2, 3): ((0, 0), (1, 0), (1, -1), (0, 2), (1, 2)),
    (3, 2): ((0, 0), (-1, 0), (-1, 1), (0, -2), (-1, -2)),
    (3, 0): ((0, 0), (-1, 0), (-1, 1), (0, -2), (-1, -2)),
    (0, 3): ((0, 0), (1, 0), (1, -1), (0, 2), (1, 2)),
}

SRS_I_KICKS = {
    (0, 1): ((0, 0), (-2, 0), (1, 0), (-2, 1), (1, -2)),
    (1, 0): ((0, 0), (2, 0), (-1, 0), (2, -1), (-1, 2)),
    (1, 2): ((0, 0), (-1, 0), (2, 0), (-1, -2), (2, 1)),
    (2, 1): ((0, 0), (1, 0), (-2, 0), (1, 2), (-2, -1)),
    (2, 3): ((0, 0), (2, 0), (-1, 0), (2, -1), (-1, 2)),
    (3, 2): ((0, 0), (-2, 0), (1, 0), (-2, 1), (1, -2)),
    (3, 0): ((0, 0), (1, 0), (-2, 0), (1, 2), (-2, -1)),
    (0, 3): ((0, 0), (-1, 0), (2, 0), (-1, -2), (2, 1)),
}

T_ALL_CORNERS = ((0, 0), (2, 0), (0, 2), (2, 2))
T_FRONT_CORNERS = {
    0: ((0, 0), (2, 0)),
    1: ((2, 0), (2, 2)),
    2: ((0, 2), (2, 2)),
    3: ((0, 0), (0, 2)),
}

TSPIN_DRILLS = [
    {
        "name": "1. Treino Livre",
        "tip": "Tabuleiro limpo: siga ◈",
        "queue": [],
        "rows": {},
        "target": [],
    },
    {
        "name": "2. TSS Esquerda",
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
        "name": "3. TSS Direita",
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
        "name": "4. TSD Esquerda",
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
        "name": "5. TSD Direita",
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
        "name": "6. TSD no Centro",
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
        "name": "7. Monte Teto (O)",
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
        "name": "8. Monte Teto (J)",
        "tip": "Feche o teto com J, depois TSD",
        "queue": ["J", "T"],
        "rows": {
            17: "###.......",
            18: "###...####",
            19: "####.#####",
        },
        "target": [(3, 18), (4, 18), (5, 18), (4, 19)],
    },
    {
        "name": "9. Monte Teto (L)",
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
        "name": "10. Guarde T (Hold)",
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
        "name": "11. TST (Triple)",
        "tip": "Desca, encoste esq e gire (X)",
        "queue": ["T"],
        "rows": {
            15: "######....",
            16: "#####.....",
            17: "#####.####",
            18: "#####..###",
            19: "#####.####",
        },
        "target": [(5, 17), (5, 18), (6, 18), (5, 19)],
    },
]

# Legacy fallback profiles: (cooldown_s, repeat_window_s, repeat_steps, label)
SENSITIVITY_PROFILES = {
    1: (0.11, 0.0, 1, "Suave"),
    2: (0.06, 0.0, 1, "Moderada"),
    3: (0.03, 0.0, 1, "Normal"),
    4: (0.015, 0.0, 1, "Rapida"),
    5: (0.0, 0.0, 1, "Turbo"),
    6: (0.0, 0.10, 2, "Ultra"),
    7: (0.0, 0.13, 2, "Pro"),
    8: (0.0, 0.15, 3, "Hyper"),
    9: (0.0, 0.17, 4, "Flash"),
    10: (0.0, 0.20, 10, "Instant"),
}

# True key-hold DAS/ARR profiles (das_s, arr_s) when key-release events are supported
DAS_ARR_PROFILES = {
    1: (0.210, 0.090),
    2: (0.180, 0.065),
    3: (0.150, 0.045),
    4: (0.125, 0.030),
    5: (0.105, 0.020),
    6: (0.090, 0.014),
    7: (0.075, 0.009),
    8: (0.062, 0.005),
    9: (0.050, 0.002),
    10: (0.042, 0.000),
}


class MoveController:
    """Computes how many cells to move based on configured sensitivity (fallback mode)."""

    OPPOSITE_ACTION = {"left": "right", "right": "left"}

    def __init__(self):
        self.last_times = {}

    def reset_cooldowns(self):
        """Clear movement cooldown timestamps so immediate post-rotate moves are never dropped."""
        self.last_times.clear()

    def steps_for(self, action, sensitivity, now):
        """Return 0 (throttled), 1 (single step), or N (accelerated repeat)."""
        sens = max(1, min(MAX_SENSITIVITY, sensitivity))
        cooldown, repeat_window, repeat_steps, _ = SENSITIVITY_PROFILES[sens]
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


class HeldKeyController:
    """True DAS/ARR key-hold tracker using press/release events (non-interrupting on rotate)."""

    def __init__(self):
        self.held_horiz = []  # ordered list of (source_key, direction) pairs; last entry wins
        self.horiz_press_time = 0.0
        self.horiz_arr_time = None
        self.held_down_keys = set()
        self.down_press_time = 0.0
        self.down_arr_time = None

    def clear(self):
        """Clear all held key states (used on pause, menu, reset, game over)."""
        self.held_horiz.clear()
        self.horiz_arr_time = None
        self.held_down_keys.clear()
        self.down_arr_time = None

    def active_horizontal(self):
        """Return currently active horizontal direction ('left' or 'right') or None."""
        return self.held_horiz[-1][1] if self.held_horiz else None

    def press_horizontal(self, source_key, direction, now):
        """Register a horizontal key press; returns 1 for the immediate initial step."""
        self.held_horiz = [(sk, d) for sk, d in self.held_horiz if sk != source_key]
        self.held_horiz.append((source_key, direction))
        self.horiz_press_time = now
        self.horiz_arr_time = None
        return 1

    def release_horizontal(self, source_key, now, lateral_sens):
        """Register a horizontal key release; preserves DAS if the opposite key is still held."""
        prev_active = self.active_horizontal()
        self.held_horiz = [(sk, d) for sk, d in self.held_horiz if sk != source_key]
        new_active = self.active_horizontal()
        if new_active is not None and new_active != prev_active:
            # Opposite key was still held: keep DAS charged so movement resumes immediately
            das_s, _ = DAS_ARR_PROFILES[max(1, min(MAX_SENSITIVITY, lateral_sens))]
            self.horiz_press_time = now - das_s
            self.horiz_arr_time = None
        elif new_active is None:
            self.horiz_arr_time = None

    def press_down(self, source_key, now):
        """Register a soft-drop key press; returns 1 for the immediate initial row."""
        already_held = bool(self.held_down_keys)
        self.held_down_keys.add(source_key)
        if not already_held:
            self.down_press_time = now
            self.down_arr_time = None
            return 1
        return 0

    def release_down(self, source_key):
        """Register a soft-drop key release."""
        self.held_down_keys.discard(source_key)
        if not self.held_down_keys:
            self.down_arr_time = None

    def tick(self, now, lateral_sens, down_sens):
        """Return (horiz_dx, horiz_steps, down_steps) to apply for currently held keys."""
        horiz_dx = 0
        horiz_steps = 0
        active_dir = self.active_horizontal()
        if active_dir is not None:
            das_s, arr_s = DAS_ARR_PROFILES[max(1, min(MAX_SENSITIVITY, lateral_sens))]
            if now - self.horiz_press_time >= das_s:
                horiz_dx = -1 if active_dir == "left" else 1
                if arr_s <= 0.0:
                    horiz_steps = BOARD_WIDTH
                    self.horiz_arr_time = now
                elif self.horiz_arr_time is None:
                    horiz_steps = 1
                    self.horiz_arr_time = now
                else:
                    elapsed = now - self.horiz_arr_time
                    if elapsed >= arr_s:
                        horiz_steps = min(BOARD_WIDTH, int(elapsed / arr_s))
                        self.horiz_arr_time += horiz_steps * arr_s

        down_steps = 0
        if self.held_down_keys:
            das_s, arr_s = DAS_ARR_PROFILES[max(1, min(MAX_SENSITIVITY, down_sens))]
            # Soft drop feels snappier with slightly shorter initial DAS
            down_das = das_s * 0.70
            if now - self.down_press_time >= down_das:
                if arr_s <= 0.0:
                    down_steps = BOARD_HEIGHT
                    self.down_arr_time = now
                elif self.down_arr_time is None:
                    down_steps = 1
                    self.down_arr_time = now
                else:
                    elapsed = now - self.down_arr_time
                    if elapsed >= arr_s:
                        down_steps = min(BOARD_HEIGHT, int(elapsed / arr_s))
                        self.down_arr_time += down_steps * arr_s

        return horiz_dx, horiz_steps, down_steps


_CSI_ARROW_RE = re.compile(rb"^\x1b\[(?:1)?(?:;(\d+)(?::(\d+))?)?([ABCD])")
_CSI_U_RE = re.compile(rb"^\x1b\[(\d+)(?::\d+)*(?:;(\d+)(?::(\d+))?)?u")
_CSI_GENERIC_RE = re.compile(rb"^\x1b\[[0-9;:?]*[A-Za-z~]")
_SS3_ARROW_RE = re.compile(rb"^\x1bO([ABCD])")

_ARROW_MAP = {b"A": "up", b"B": "down", b"C": "right", b"D": "left"}
_KITTY_EVENT_MAP = {1: "press", 2: "repeat", 3: "release"}
_KITTY_SPECIAL_CODEPOINTS = {
    13: "enter",
    27: "esc",
    32: "space",
    57350: "left",
    57351: "right",
    57352: "up",
    57353: "down",
    57414: "enter",
    57417: "left",
    57418: "right",
    57419: "up",
    57420: "down",
}


def parse_kitty_events(buf):
    """Parse raw terminal bytes into (events, remaining_buffer).

    Each event is a tuple (key_name, event_type) where event_type is
    'press', 'repeat', or 'release'.
    """
    events = []
    i = 0
    n = len(buf)
    while i < n:
        b = buf[i]
        if b == 0x1B:  # ESC
            if i + 1 >= n:
                # Could be start of an escape sequence split across reads
                return events, buf[i:]
            nxt = buf[i + 1]
            if nxt == ord("["):
                rem = buf[i:]
                m = _CSI_ARROW_RE.match(rem)
                if m:
                    ev_code = int(m.group(2)) if m.group(2) else 1
                    ev_type = _KITTY_EVENT_MAP.get(ev_code, "press")
                    events.append((_ARROW_MAP[m.group(3)], ev_type))
                    i += m.end()
                    continue
                m = _CSI_U_RE.match(rem)
                if m:
                    cp = int(m.group(1))
                    mods = int(m.group(2)) if m.group(2) else 1
                    ev_code = int(m.group(3)) if m.group(3) else 1
                    ev_type = _KITTY_EVENT_MAP.get(ev_code, "press")
                    ctrl_pressed = bool((mods - 1) & 4)
                    if ctrl_pressed and cp in (ord("c"), ord("C")):
                        events.append(("ctrl_c", ev_type))
                    elif cp in _KITTY_SPECIAL_CODEPOINTS:
                        events.append((_KITTY_SPECIAL_CODEPOINTS[cp], ev_type))
                    elif 33 <= cp <= 126:
                        events.append((chr(cp).lower(), ev_type))
                    i += m.end()
                    continue
                m = _CSI_GENERIC_RE.match(rem)
                if m:
                    i += m.end()
                    continue
                # Incomplete CSI sequence: wait for more bytes unless buffer is excessively long
                if len(rem) < 32:
                    return events, rem
                i += 1
                continue
            if nxt == ord("O"):
                if i + 2 >= n:
                    return events, buf[i:]
                m = _SS3_ARROW_RE.match(buf[i:])
                if m:
                    events.append((_ARROW_MAP[m.group(1)], "press"))
                    i += m.end()
                    continue
                i += 2
                continue
            events.append(("esc", "press"))
            i += 1
            continue

        if b == 0x03:  # Ctrl+C
            events.append(("ctrl_c", "press"))
        elif b in (0x0A, 0x0D):
            events.append(("enter", "press"))
        elif b == 0x20:
            events.append(("space", "press"))
        elif 33 <= b <= 126:
            events.append((chr(b).lower(), "press"))
        i += 1
    return events, b""


_CURSES_KEY_MAP = {
    curses.KEY_LEFT: "left",
    curses.KEY_RIGHT: "right",
    curses.KEY_UP: "up",
    curses.KEY_DOWN: "down",
    curses.KEY_ENTER: "enter",
    10: "enter",
    13: "enter",
    ord(" "): "space",
    27: "esc",
    3: "ctrl_c",
}


class TerminalInput:
    """Unified input reader supporting Kitty press/release protocol with curses fallback."""

    def __init__(self, stdscr):
        self.stdscr = stdscr
        self.kitty_enabled = False
        self._buf = b""
        self._fd = None

    def enable(self):
        """Probe terminal for Kitty Keyboard Protocol and enable press/release reporting."""
        try:
            if not (sys.stdin.isatty() and sys.stdout.isatty()):
                return False
            fd = sys.stdin.fileno()
            out_fd = sys.stdout.fileno()
            # Query Kitty keyboard flags + Primary Device Attributes (DA1)
            os.write(out_fd, b"\x1b[?u\x1b[c")
            reply = b""
            deadline = time.monotonic() + 0.08
            while time.monotonic() < deadline:
                rem = max(0.0, deadline - time.monotonic())
                ready, _, _ = select.select([fd], [], [], rem)
                if not ready:
                    break
                chunk = os.read(fd, 256)
                if not chunk:
                    break
                reply += chunk
                if b"c" in reply:
                    break
            if re.search(rb"\x1b\[\?\d+u", reply):
                # Push flags: 1 (disambiguate) | 2 (report event types) | 8 (report all keys as escape codes)
                os.write(out_fd, b"\x1b[>11u")
                self.kitty_enabled = True
                self._fd = fd
                return True
        except OSError:
            pass
        return False

    def disable(self):
        """Restore terminal keyboard mode if Kitty protocol was enabled."""
        if self.kitty_enabled:
            try:
                os.write(sys.stdout.fileno(), b"\x1b[<u")
            except OSError:
                pass
            self.kitty_enabled = False

    def poll(self, timeout_s=0.004):
        """Return a list of (key_name, event_type) events available within timeout_s."""
        if self.kitty_enabled and self._fd is not None:
            ready, _, _ = select.select([self._fd], [], [], timeout_s)
            if ready:
                try:
                    chunk = os.read(self._fd, 1024)
                    if chunk:
                        self._buf += chunk
                except OSError:
                    pass
            if not self._buf:
                return []
            events, self._buf = parse_kitty_events(self._buf)
            # If a bare ESC is left sitting with no follow-up bytes, flush it as 'esc'
            if self._buf == b"\x1b":
                ready2, _, _ = select.select([self._fd], [], [], 0.002)
                if not ready2:
                    events.append(("esc", "press"))
                    self._buf = b""
            return events

        # Legacy curses fallback: wait once, then drain all buffered keys in this frame
        self.stdscr.timeout(max(1, int(timeout_s * 1000)))
        first = self.stdscr.getch()
        if first == -1:
            return []
        raw_keys = [first]
        self.stdscr.timeout(0)
        while len(raw_keys) < 16:
            nxt = self.stdscr.getch()
            if nxt == -1:
                break
            raw_keys.append(nxt)

        events = []
        for k in raw_keys:
            if k in _CURSES_KEY_MAP:
                events.append((_CURSES_KEY_MAP[k], "press"))
            elif 33 <= k <= 126:
                events.append((chr(k).lower(), "press"))
        return events


def rotate_matrix(matrix, clockwise=True):
    """Return a rotated copy of a 2D square matrix."""
    n = len(matrix)
    if clockwise:
        return [[matrix[n - 1 - j][i] for j in range(n)] for i in range(n)]
    return [[matrix[j][n - 1 - i] for j in range(n)] for i in range(n)]


def _build_piece_tables():
    rotations = {}
    cells = {}
    for kind, base in SHAPES.items():
        mats = [[row[:] for row in base]]
        for _ in range(3):
            mats.append(rotate_matrix(mats[-1], clockwise=True))
        rotations[kind] = mats
        cells[kind] = [
            tuple((c, r) for r, row in enumerate(mat) for c, val in enumerate(row) if val)
            for mat in mats
        ]
    return rotations, cells


PIECE_ROTATIONS, PIECE_CELLS = _build_piece_tables()


def get_srs_kicks(kind, from_rot, to_rot):
    """Return official Guideline SRS kick offsets (dx, dy) in screen coordinates."""
    if kind == "O":
        return ((0, 0),)
    if kind == "I":
        return SRS_I_KICKS.get((from_rot, to_rot), ((0, 0),))
    return SRS_JLSTZ_KICKS.get((from_rot, to_rot), ((0, 0),))


def is_valid_on_board(board, kind, rot, offset_x, offset_y):
    """Fast collision check for a piece kind/rotation at (offset_x, offset_y)."""
    for c, r in PIECE_CELLS[kind][rot]:
        bx = offset_x + c
        by = offset_y + r
        if bx < 0 or bx >= BOARD_WIDTH or by >= BOARD_HEIGHT:
            return False
        if by >= 0 and board[by][bx] != 0:
            return False
    return True


def classify_t_spin_on_board(board, x, y, rot, kick_index=0):
    """Return 'full', 'mini', or None for a T piece rotated into (x, y, rot)."""
    total = 0
    for dx, dy in T_ALL_CORNERS:
        cx, cy = x + dx, y + dy
        if cx < 0 or cx >= BOARD_WIDTH or cy >= BOARD_HEIGHT or (cy >= 0 and board[cy][cx] != 0):
            total += 1
    if total < 3:
        return None
    if kick_index == 4:
        return "full"
    front = 0
    for dx, dy in T_FRONT_CORNERS[rot]:
        cx, cy = x + dx, y + dy
        if cx < 0 or cx >= BOARD_WIDTH or cy >= BOARD_HEIGHT or (cy >= 0 and board[cy][cx] != 0):
            front += 1
    return "full" if front == 2 else "mini"


def simulate_lock(board, kind, rot, x, y, color=1):
    """Return (new_board, cleared_lines, cells) after locking piece on board."""
    cells = [(x + c, y + r) for c, r in PIECE_CELLS[kind][rot]]
    new_board = [row[:] for row in board]
    for bx, by in cells:
        if 0 <= by < BOARD_HEIGHT and 0 <= bx < BOARD_WIDTH:
            new_board[by][bx] = color
    remaining = [row for row in new_board if any(cell == 0 for cell in row)]
    cleared = BOARD_HEIGHT - len(remaining)
    if cleared > 0:
        new_board = [[0] * BOARD_WIDTH for _ in range(cleared)] + remaining
    return new_board, cleared, cells


def _has_any_t_corner_candidate(board, min_filled_row=0):
    """Quick pre-filter: True if board has any grounded 3-corner T position."""
    start_y = max(1, min_filled_row - 2)
    for rot in range(4):
        rot_cells = PIECE_CELLS["T"][rot]
        for bx in range(-1, BOARD_WIDTH - 1):
            for by in range(start_y, BOARD_HEIGHT - 1):
                if not is_valid_on_board(board, "T", rot, bx, by):
                    continue
                if is_valid_on_board(board, "T", rot, bx, by + 1):
                    continue
                occupied = 0
                for dx, dy in T_ALL_CORNERS:
                    cx, cy = bx + dx, by + dy
                    if cx < 0 or cx >= BOARD_WIDTH or cy >= BOARD_HEIGHT or (cy >= 0 and board[cy][cx] != 0):
                        occupied += 1
                if occupied >= 3 and any(0 <= by + r < BOARD_HEIGHT for _, r in rot_cells):
                    return True
    return False


def find_reachable_placements(board, kind):
    """BFS with exact SRS kicks returning all reachable grounded placements for `kind`."""
    spawn_x = (BOARD_WIDTH - len(SHAPES[kind][0])) // 2
    spawn_y = 0
    if not is_valid_on_board(board, kind, 0, spawn_x, spawn_y):
        return []

    # Skip empty upper sky rows safely: above `min_filled_row - 4`, every (x, rot) is reachable
    min_filled_row = BOARD_HEIGHT
    for r in range(BOARD_HEIGHT):
        if any(board[r]):
            min_filled_row = r
            break

    visited = set()
    rot_kick = {}  # state -> best kick_index reached via rotation
    queue = deque()

    sky_y = min_filled_row - 5
    if sky_y >= 1:
        rots = (0,) if kind == "O" else (0, 1, 2, 3)
        for rot in rots:
            for x in range(-2, BOARD_WIDTH):
                if is_valid_on_board(board, kind, rot, x, sky_y):
                    s = (x, sky_y, rot)
                    visited.add(s)
                    queue.append(s)
    else:
        start = (spawn_x, spawn_y, 0)
        visited.add(start)
        queue.append(start)

    while queue:
        x, y, rot = queue.popleft()
        for nx, ny in ((x - 1, y), (x + 1, y), (x, y + 1)):
            ns = (nx, ny, rot)
            if ns not in visited and is_valid_on_board(board, kind, rot, nx, ny):
                visited.add(ns)
                queue.append(ns)

        if kind != "O":
            for delta in (1, -1):
                nrot = (rot + delta) % 4
                for k_idx, (kx, ky) in enumerate(get_srs_kicks(kind, rot, nrot)):
                    nx, ny = x + kx, y + ky
                    if is_valid_on_board(board, kind, nrot, nx, ny):
                        ns = (nx, ny, nrot)
                        if kind == "T":
                            prev_k = rot_kick.get(ns, -1)
                            if k_idx > prev_k:
                                rot_kick[ns] = k_idx
                        if ns not in visited:
                            visited.add(ns)
                            queue.append(ns)
                        break

    placements = []
    seen_cell_sets = set()
    for x, y, rot in visited:
        if is_valid_on_board(board, kind, rot, x, y + 1):
            continue
        cells = [(x + c, y + r) for c, r in PIECE_CELLS[kind][rot]]
        if any(by < 0 for _, by in cells):
            continue
        if kind != "T":
            key = frozenset(cells)
            if key in seen_cell_sets:
                continue
            seen_cell_sets.add(key)
        t_spin_type = None
        kick_index = -1
        if kind == "T" and (x, y, rot) in rot_kick:
            kick_index = rot_kick[(x, y, rot)]
            t_spin_type = classify_t_spin_on_board(board, x, y, rot, kick_index)
        cell_set = set(cells)
        cleared = sum(
            1
            for row_y in {by for _, by in cells}
            if all(board[row_y][cx] != 0 or (cx, row_y) in cell_set for cx in range(BOARD_WIDTH))
        )
        placements.append(
            {
                "x": x,
                "y": y,
                "rot": rot,
                "cells": cells,
                "t_spin_type": t_spin_type,
                "kick_index": kick_index,
                "cleared": cleared,
            }
        )
    return placements


def find_reachable_t_spins(board, min_filled_row=None):
    """Return reachable T-Spin placements sorted best-first."""
    if min_filled_row is None:
        min_filled_row = BOARD_HEIGHT
        for r in range(BOARD_HEIGHT):
            if any(board[r]):
                min_filled_row = r
                break
    if not _has_any_t_corner_candidate(board, min_filled_row=min_filled_row):
        return []
    placements = find_reachable_placements(board, "T")
    t_spins = [p for p in placements if p["t_spin_type"] is not None]
    t_spins.sort(
        key=lambda p: (
            1 if p["t_spin_type"] == "full" else 0,
            p["cleared"],
            1 if p["rot"] == 2 else 0,
            p["y"],
        ),
        reverse=True,
    )
    return t_spins


def format_path_hint(actions, hard_droppable=False):
    """Compress raw BFS/Dijkstra actions into a concise Portuguese instruction."""
    if not actions:
        return "Solte aqui (Esp)" if hard_droppable else "Ja alinhado!"

    # Strip trailing DOWNs when hard-droppable
    trimmed = list(actions)
    if hard_droppable:
        while trimmed and trimmed[-1] == "DOWN":
            trimmed.pop()
        if not trimmed:
            return "Solte aqui (Esp)"

    # Group consecutive identical actions
    groups = []
    for act in trimmed:
        if groups and groups[-1][0] == act:
            groups[-1][1] += 1
        else:
            groups.append([act, 1])

    parts = []
    for act, count in groups:
        if act == "LEFT":
            parts.append("Esq" if count == 1 else f"Esq x{count}")
        elif act == "RIGHT":
            parts.append("Dir" if count == 1 else f"Dir x{count}")
        elif act == "CW":
            if count == 1:
                parts.append("Gire X")
            elif count == 2:
                parts.append("Gire 2x")
            else:
                parts.append("Gire Z")
        elif act == "CCW":
            if count == 1:
                parts.append("Gire Z")
            elif count == 2:
                parts.append("Gire 2x")
            else:
                parts.append("Gire X")
        elif act == "DOWN":
            if not parts or parts[-1] != "desca":
                parts.append("desca")

    if hard_droppable:
        parts.append("Esp")
    text = ", ".join(parts)
    if len(text) > 24:
        text = text.replace("Gire ", "").replace("desca", "desce")
    return text[:24]


def find_best_path_hint(board, kind, target_x, target_y, target_rot, require_rotate=False, require_kick4=False):
    """Compute the most natural human key sequence from spawn to target placement."""
    spawn_x = (BOARD_WIDTH - len(SHAPES[kind][0])) // 2
    spawn_y = 0
    if not is_valid_on_board(board, kind, 0, spawn_x, spawn_y):
        return ""

    # State: (x, y, rot, phase, last_was_rot, last_kick4)
    # phase 0: positioning near top before dropping; phase 1: after at least one DOWN
    start = (spawn_x, spawn_y, 0, 0, False, False)
    best_cost = {start: 0.0}
    parent = {start: None}
    pq = [(0.0, 0, start)]
    counter = 1
    goal_state = None

    while pq:
        cost, _, state = heapq.heappop(pq)
        if cost > best_cost.get(state, float("inf")):
            continue
        x, y, rot, phase, last_rot, last_k4 = state

        if x == target_x and y == target_y and rot == target_rot:
            if (not require_rotate or last_rot) and (not require_kick4 or last_k4):
                goal_state = state
                break

        # Lateral moves
        for act, dx in (("LEFT", -1), ("RIGHT", 1)):
            nx = x + dx
            if is_valid_on_board(board, kind, rot, nx, y):
                step_cost = 1.0 if phase == 0 else 4.0
                ns = (nx, y, rot, phase, False, False)
                ncost = cost + step_cost
                if ncost < best_cost.get(ns, float("inf")):
                    best_cost[ns] = ncost
                    parent[ns] = (state, act)
                    heapq.heappush(pq, (ncost, counter, ns))
                    counter += 1

        # Down move
        if is_valid_on_board(board, kind, rot, x, y + 1):
            ns = (x, y + 1, rot, 1, False, False)
            ncost = cost + 0.02
            if ncost < best_cost.get(ns, float("inf")):
                best_cost[ns] = ncost
                parent[ns] = (state, "DOWN")
                heapq.heappush(pq, (ncost, counter, ns))
                counter += 1

        # Rotations with SRS kicks
        if kind != "O":
            for act, delta in (("CW", 1), ("CCW", -1)):
                nrot = (rot + delta) % 4
                for k_idx, (kx, ky) in enumerate(get_srs_kicks(kind, rot, nrot)):
                    nx, ny = x + kx, y + ky
                    if is_valid_on_board(board, kind, nrot, nx, ny):
                        step_cost = 1.1 if phase == 0 else 3.8
                        ns = (nx, ny, nrot, phase, True, k_idx == 4)
                        ncost = cost + step_cost
                        if ncost < best_cost.get(ns, float("inf")):
                            best_cost[ns] = ncost
                            parent[ns] = (state, act)
                            heapq.heappush(pq, (ncost, counter, ns))
                            counter += 1
                        break

    if goal_state is None:
        return ""

    actions = []
    cur = goal_state
    while parent[cur] is not None:
        prev, act = parent[cur]
        actions.append(act)
        cur = prev
    actions.reverse()

    # Check if final segment is a straight drop without post-drop lateral/rot moves
    hard_droppable = not require_rotate and (not actions or actions[-1] == "DOWN")
    if hard_droppable:
        # Ensure after stripping trailing DOWNs, dropping straight lands on target_y
        non_down_end = len(actions)
        while non_down_end > 0 and actions[non_down_end - 1] == "DOWN":
            non_down_end -= 1
        # If there were any DOWNs BEFORE non_down_end, it needed a tuck -> not pure hard drop
        if "DOWN" in actions[:non_down_end]:
            hard_droppable = False
    return format_path_hint(actions, hard_droppable=hard_droppable)


def _column_heights(board):
    """Return list of column heights (0..BOARD_HEIGHT) for columns 0..BOARD_WIDTH-1."""
    heights = [0] * BOARD_WIDTH
    for c in range(BOARD_WIDTH):
        for r in range(BOARD_HEIGHT):
            if board[r][c] != 0:
                heights[c] = BOARD_HEIGHT - r
                break
    return heights


def evaluate_board_for_t_spin(board, lines_cleared=0):
    """Score a board state for T-Spin inducement, returning (score, meta_dict)."""
    heights = _column_heights(board)
    max_h = max(heights)
    min_filled_row = BOARD_HEIGHT - max_h

    # 1. Check for truly reachable T-Spin slots on this board
    ready_t_spins = find_reachable_t_spins(board, min_filled_row=min_filled_row)
    best_ready = None
    best_ready_score = 0.0
    if ready_t_spins:
        for slot in ready_t_spins:
            cleared = slot["cleared"]
            if slot["t_spin_type"] == "full":
                if cleared >= 3:
                    sc = 9200.0
                elif cleared == 2:
                    sc = 6800.0
                elif cleared == 1:
                    sc = 3600.0
                else:
                    # 0-line full T-Spin: scale strongly with side fill so we don't stall on empty overhangs
                    rows_used = {by for _, by in slot["cells"] if 0 <= by < BOARD_HEIGHT}
                    cell_set = set(slot["cells"])
                    fill_cnt = sum(
                        1
                        for ry in rows_used
                        for cx in range(BOARD_WIDTH)
                        if (cx, ry) not in cell_set and board[ry][cx] != 0
                    )
                    orient_bonus = 220.0 if slot["rot"] == 2 else 0.0
                    sc = 500.0 + fill_cnt * 165.0 + orient_bonus
            else:
                sc = (950.0 + cleared * 400.0) if cleared >= 1 else 100.0
            if sc > best_ready_score:
                best_ready_score = sc
                best_ready = slot

    # 2. Scan developing TSD cavities (T-wells) to induce T-Spins from scratch
    best_partial_score = 0.0
    best_partial_cells = []
    best_partial_cols = set()
    best_partial_has_oh = False

    scan_start_y = max(2, min_filled_row - 2)
    for bx in range(BOARD_WIDTH - 2):
        for by in range(scan_start_y, BOARD_HEIGHT - 2):
            r_top = by
            r_mid = by + 1
            r_bot = by + 2
            # T-down cells must be empty
            if (
                board[r_mid][bx] != 0
                or board[r_mid][bx + 1] != 0
                or board[r_mid][bx + 2] != 0
                or board[r_bot][bx + 1] != 0
            ):
                continue
            # Stem floor must be solid
            if r_bot + 1 < BOARD_HEIGHT and board[r_bot + 1][bx + 1] == 0:
                continue
            # Center entrance must be open to sky
            if heights[bx + 1] > BOARD_HEIGHT - (r_bot + 1):
                continue
            # At least one side above r_mid must be open to sky
            left_open = heights[bx] <= BOARD_HEIGHT - (r_mid + 1)
            right_open = heights[bx + 2] <= BOARD_HEIGHT - (r_mid + 1)
            if not (left_open or right_open):
                continue
            left_oh = board[r_top][bx] != 0
            right_oh = board[r_top][bx + 2] != 0
            if left_oh and right_oh:
                continue

            left_sh = board[r_bot][bx] != 0
            right_sh = board[r_bot][bx + 2] != 0
            both_sh = left_sh and right_sh

            p_score = 0.0
            if both_sh:
                p_score += 980.0
            elif left_sh or right_sh:
                if left_oh or right_oh:
                    continue  # Overhang without both shoulders creates a stalled non-T-Spin notch
                p_score += 290.0
            else:
                continue  # Need at least one shoulder to form a T-well

            if both_sh and (left_oh or right_oh):
                p_score += 520.0

            # Support wall next to pocket so an overhang can be placed cleanly
            if both_sh:
                if bx > 0 and board[r_mid][bx - 1] != 0 and not left_oh:
                    p_score += 220.0
                if bx + 3 < BOARD_WIDTH and board[r_mid][bx + 3] != 0 and not right_oh:
                    p_score += 220.0

            fill_bot = sum(
                1 for cx in range(BOARD_WIDTH) if cx not in (bx, bx + 1, bx + 2) and board[r_bot][cx] != 0
            )
            fill_mid = sum(
                1 for cx in range(BOARD_WIDTH) if cx not in (bx, bx + 1, bx + 2) and board[r_mid][cx] != 0
            )
            if both_sh:
                p_score += fill_bot * 85.0 + fill_mid * 75.0
                if fill_bot == BOARD_WIDTH - 3:
                    p_score += 320.0
                if fill_mid == BOARD_WIDTH - 3:
                    p_score += 320.0
            else:
                p_score += fill_bot * 35.0 + fill_mid * 25.0

            p_score += (by - 10) * 35.0
            if 1 <= bx <= 6:
                p_score += 80.0

            if p_score > best_partial_score:
                best_partial_score = p_score
                best_partial_cells = [(bx, r_mid), (bx + 1, r_mid), (bx + 2, r_mid), (bx + 1, r_bot)]
                best_partial_cols = {bx, bx + 1, bx + 2}
                best_partial_has_oh = left_oh or right_oh

    # Choose primary T-Spin objective and exempt intentional overhang pocket cells from hole penalty
    exempt_cells = set()
    well_cols = set()
    if best_ready is not None and best_ready_score >= best_partial_score:
        setup_score = best_ready_score
        slot_cells = list(best_ready["cells"])
        exempt_cells.update(slot_cells)
        well_cols = {cx for cx, _ in slot_cells}
        stage = "ready"
    else:
        setup_score = best_partial_score
        slot_cells = list(best_partial_cells)
        if best_partial_has_oh:
            exempt_cells.update(slot_cells)
        well_cols = best_partial_cols
        stage = "partial" if best_partial_score > 0 else "foundation"

    # When stack gets dangerously high, prioritize survival/downstacking over chasing setups
    if max_h >= 12 and (best_ready is None or best_ready["cleared"] == 0):
        setup_score *= 0.35

    # 3. Board health: penalize accidental holes, height, and bumpiness
    holes = 0
    covered = 0
    for c in range(BOARD_WIDTH):
        seen_block = False
        blocks_above = 0
        for r in range(BOARD_HEIGHT):
            if board[r][c] != 0:
                seen_block = True
                blocks_above += 1
            elif seen_block and (c, r) not in exempt_cells:
                holes += 1
                covered += blocks_above

    bumpiness = 0
    for c in range(BOARD_WIDTH - 1):
        if c in well_cols or (c + 1) in well_cols:
            continue
        bumpiness += abs(heights[c] - heights[c + 1])

    extra_wells = 0
    for c in range(BOARD_WIDTH):
        if c in well_cols:
            continue
        left_h = heights[c - 1] if c > 0 else BOARD_HEIGHT
        right_h = heights[c + 1] if c < BOARD_WIDTH - 1 else BOARD_HEIGHT
        depth = min(left_h, right_h) - heights[c]
        if depth >= 3:
            extra_wells += depth - 2

    agg_height = sum(heights)
    health_score = -520.0 * holes - 45.0 * covered - 20.0 * agg_height - 22.0 * bumpiness - 95.0 * extra_wells
    if max_h > 9:
        health_score -= 90.0 * ((max_h - 9) ** 2)

    if lines_cleared > 0:
        if max_h >= 10:
            health_score += 650.0 * lines_cleared
        else:
            health_score -= 60.0 * lines_cleared

    total = setup_score + health_score
    meta = {
        "stage": stage,
        "ready_slot": best_ready,
        "slot_cells": slot_cells,
        "holes": holes,
        "max_h": max_h,
    }
    return total, meta


def _best_setup_move_for_piece(board, kind):
    """Find the reachable placement of `kind` that best induces/preserves a T-Spin."""
    placements = find_reachable_placements(board, kind)
    if not placements:
        return None

    best_entry = None
    for p in placements:
        new_board, cleared, _ = simulate_lock(board, kind, p["rot"], p["x"], p["y"], color=PIECE_COLORS[kind])
        score, meta = evaluate_board_for_t_spin(new_board, lines_cleared=cleared)
        if best_entry is None or score > best_entry[0]:
            best_entry = (score, p, meta)
    return best_entry


def suggest_t_spin_move(board, current_kind, hold_kind=None, next_queue=None, can_hold=True):
    """Return a rich T-Spin coaching suggestion dict for the current game state.

    Keys returned:
      - action: 'TSPIN' | 'HOLD' | 'SETUP'
      - target_cells: list[(x, y)] where current piece should go (or T-slot if HOLD)
      - t_slot_cells: list[(x, y)] preview of T-Spin slot being built/preserved
      - label: short goal title (<= 24 chars)
      - steps: short keypress hint (<= 24 chars)
      - placement: optional placement dict for automated execution / testing
    """
    next_queue = list(next_queue or [])
    current_ready = find_reachable_t_spins(board)
    best_current_ready = current_ready[0] if current_ready else None
    has_good_ready = (
        best_current_ready is not None
        and best_current_ready["t_spin_type"] == "full"
        and best_current_ready["cleared"] >= 1
    )

    # CASE 1: Current piece is T and a line-clearing Full T-Spin (or Mini clear) is reachable now!
    if current_kind == "T" and best_current_ready is not None and best_current_ready["cleared"] >= 1:
        p = best_current_ready
        cleared = p["cleared"]
        if p["t_spin_type"] == "full":
            kind_name = {1: "TSS", 2: "TSD", 3: "TST"}.get(cleared, "T-Spin")
        else:
            kind_name = "Mini"
        steps = find_best_path_hint(
            board,
            "T",
            p["x"],
            p["y"],
            p["rot"],
            require_rotate=True,
            require_kick4=(p["t_spin_type"] == "full" and p["kick_index"] == 4),
        )
        return {
            "action": "TSPIN",
            "target_cells": list(p["cells"]),
            "t_slot_cells": list(p["cells"]),
            "label": f"Alvo: {kind_name} col {p['x'] + 2}",
            "steps": steps,
            "placement": p,
        }

    # CASE 2: A Full line-clearing T-Spin is already ready, current != T, and Hold gives T!
    swap_kind = hold_kind if hold_kind is not None else (next_queue[0] if next_queue else None)
    if has_good_ready and current_kind != "T" and can_hold and swap_kind == "T":
        p = best_current_ready
        kind_name = {1: "TSS", 2: "TSD", 3: "TST"}.get(p["cleared"], "T-Spin")
        return {
            "action": "HOLD",
            "target_cells": list(p["cells"]),
            "t_slot_cells": list(p["cells"]),
            "label": f"Use HOLD (C) -> {kind_name}!",
            "steps": "Aperte C p/ pegar T",
            "placement": None,
        }

    # Evaluate best setup placement for the current piece
    best_current = _best_setup_move_for_piece(board, current_kind)

    # CASE 3: Current piece is T, no line-clearing T-Spin yet, and Hold can save T while swap piece builds!
    if current_kind == "T" and can_hold and swap_kind and swap_kind != "T":
        best_swap = _best_setup_move_for_piece(board, swap_kind)
        if best_swap is not None:
            swap_score, _, swap_meta = best_swap
            cur_score = best_current[0] if best_current is not None else -1e9
            swap_creates_ready = (
                swap_meta["ready_slot"] is not None
                and swap_meta["ready_slot"]["t_spin_type"] == "full"
                and swap_meta["ready_slot"]["cleared"] >= 1
            )
            if swap_creates_ready or swap_score > cur_score + 120.0:
                return {
                    "action": "HOLD",
                    "target_cells": list(best_swap[1]["cells"]),
                    "t_slot_cells": list(swap_meta["slot_cells"]),
                    "label": "Guarde T (C) p/ montar",
                    "steps": f"Aperte C e use {swap_kind}",
                    "placement": None,
                }

    # If current is T and there's a reachable 0-line Full T-Spin and we couldn't/shouldn't Hold
    if (
        current_kind == "T"
        and best_current_ready is not None
        and best_current_ready["t_spin_type"] == "full"
        and (best_current is None or best_current[2]["stage"] != "ready")
    ):
        # Only suggest 0-line T-Spin if the board doesn't benefit more from building
        if best_current is None or best_current[0] < 1200.0:
            p = best_current_ready
            steps = find_best_path_hint(board, "T", p["x"], p["y"], p["rot"], require_rotate=True)
            return {
                "action": "TSPIN",
                "target_cells": list(p["cells"]),
                "t_slot_cells": list(p["cells"]),
                "label": f"Alvo: T-Spin col {p['x'] + 2}",
                "steps": steps,
                "placement": p,
            }

    if best_current is None:
        return {
            "action": "SETUP",
            "target_cells": [],
            "t_slot_cells": [],
            "label": "Sem jogada valida",
            "steps": "Aperte R p/ reiniciar",
            "placement": None,
        }

    _, p, meta = best_current
    steps = find_best_path_hint(board, current_kind, p["x"], p["y"], p["rot"], require_rotate=False)
    ready_after = meta["ready_slot"]

    if ready_after is not None and ready_after["t_spin_type"] == "full":
        cleared_after = ready_after["cleared"]
        kind_name = {0: "T-Spin", 1: "TSS", 2: "TSD", 3: "TST"}.get(cleared_after, "T-Spin")
        if has_good_ready:
            prev_cleared = best_current_ready["cleared"]
            if cleared_after > prev_cleared:
                label = f"Melhore p/ {kind_name} ({current_kind})"
            else:
                label = f"Preserve {kind_name} ({current_kind})"
        elif cleared_after >= 1:
            label = f"Monte teto -> {kind_name}!"
        else:
            label = f"Feche teto ({current_kind})"
    elif meta["stage"] == "partial":
        label = f"Monte poco T ({current_kind})"
    else:
        label = f"Base limpa ({current_kind})"

    return {
        "action": "SETUP",
        "target_cells": list(p["cells"]),
        "t_slot_cells": list(meta["slot_cells"]),
        "label": label[:24],
        "steps": steps,
        "placement": p,
    }


class Piece:
    """Represents an active falling tetromino."""

    def __init__(self, kind):
        self.kind = kind
        self.rotation = 0
        self.matrix = [row[:] for row in PIECE_ROTATIONS[kind][0]]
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
        self.suggestion_steps = ""
        self.suggestion_action = ""
        self.target_cells = []
        self.t_slot_cells = []
        self.last_suggestion = None
        self.reset()

    def _reset_lock_state(self):
        """Reset lock delay timer and decay counters for a newly spawned piece."""
        self.lock_start = None
        self.lock_delay = self.LOCK_DELAY
        self.lock_resets = 0
        self.lowest_y = self.current.y if self.current is not None else 0

    def reset(self, start_level=None, training_mode=None):
        """Reset the game state for a new match or training drill."""
        if start_level is not None:
            self.start_level = max(1, min(10, start_level))
        if training_mode is not None:
            self.training_mode = training_mode
            if training_mode:
                self.drill_index = 0
                self.t_spins_done = 0
        self.board = [[0 for _ in range(BOARD_WIDTH)] for _ in range(BOARD_HEIGHT)]
        self.bag = []
        self.hold_kind = None
        self.can_hold = True
        self.score = 0
        self.lines = 0
        self.level = self.start_level
        self.combo = -1
        self.b2b = False
        self.b2b_count = 0
        self.game_over = False
        self.paused = False
        self.current = None
        self.last_action_was_rotate = False
        self.last_kick_index = 0
        self.last_t_spin = None
        self._reset_lock_state()
        if self.training_mode:
            self.load_drill(self.drill_index)
        else:
            self.target_cells = []
            self.t_slot_cells = []
            self.feedback_msg = ""
            self.suggestion_text = ""
            self.suggestion_steps = ""
            self.suggestion_action = ""
            self.last_suggestion = None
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
        self.bag = []
        self.hold_kind = None
        self.can_hold = True
        self.combo = -1
        self.b2b = False
        self.b2b_count = 0
        self.game_over = False
        self.paused = False
        self.feedback_msg = ""
        self.target_cells = list(drill["target"])
        self.t_slot_cells = list(drill["target"])
        self.next_queue = list(drill["queue"])
        self._spawn_piece()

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
        self.last_kick_index = 0
        self._reset_lock_state()
        if self.training_mode and not self.game_over:
            self.update_t_spin_suggestion()

    def find_t_spin_suggestion(self):
        """Scan the board for the best reachable T-Spin slot and return (cells, label)."""
        slots = find_reachable_t_spins(self.board)
        if not slots:
            return [], "Dica: crie um teto de 1 bloco!"
        best = slots[0]
        cleared = best["cleared"]
        if best["t_spin_type"] == "full":
            kind_name = {0: "T-Spin", 1: "TSS", 2: "TSD", 3: "TST"}.get(cleared, "T-Spin")
        else:
            kind_name = "Mini"
        return list(best["cells"]), f"Alvo: {kind_name} col {best['x'] + 2}"

    def update_t_spin_suggestion(self):
        """Refresh coaching targets and step-by-step hints to induce T-Spins."""
        if self.current is None or self.game_over:
            return
        suggestion = suggest_t_spin_move(
            self.board,
            self.current.kind,
            hold_kind=self.hold_kind,
            next_queue=self.next_queue,
            can_hold=self.can_hold,
        )
        self.last_suggestion = suggestion
        self.suggestion_action = suggestion["action"]
        self.suggestion_text = suggestion["label"]
        self.suggestion_steps = suggestion["steps"]
        self.target_cells = list(suggestion["target_cells"])
        self.t_slot_cells = list(suggestion["t_slot_cells"])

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
            self.lowest_y = max(self.lowest_y, self.current.y)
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
            self.lowest_y = max(self.lowest_y, self.current.y)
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
            self.last_kick_index = 0
            if dy > 0 and self.current.y > self.lowest_y:
                self.lowest_y = self.current.y
                self.lock_resets = 0
                self.lock_delay = self.LOCK_DELAY
                self.lock_start = None
            if dx != 0:
                self._on_piece_adjusted(now)
            elif dy > 0 and now is not None and not self.is_grounded():
                self.lock_start = None
            return True
        return False

    def rotate(self, clockwise=True, now=None):
        """Rotate the current piece with official Guideline SRS wall and floor kicks."""
        if self.game_over or self.paused or self.current.kind == "O":
            return False
        from_rot = self.current.rotation
        to_rot = (from_rot + (1 if clockwise else -1)) % 4
        rotated = [row[:] for row in PIECE_ROTATIONS[self.current.kind][to_rot]]
        kicks = get_srs_kicks(self.current.kind, from_rot, to_rot)
        for kick_idx, (kx, ky) in enumerate(kicks):
            if self.is_valid_position(rotated, self.current.x + kx, self.current.y + ky):
                self.current.matrix = rotated
                self.current.rotation = to_rot
                self.current.x += kx
                self.current.y += ky
                self.last_action_was_rotate = True
                self.last_kick_index = kick_idx
                if ky > 0 and self.current.y > self.lowest_y:
                    self.lowest_y = self.current.y
                    self.lock_resets = 0
                    self.lock_delay = self.LOCK_DELAY
                    self.lock_start = None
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
        if drop_distance > 0:
            self.current.y += drop_distance
            self.last_action_was_rotate = False
            self.last_kick_index = 0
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

    def t_spin_kind(self):
        """Return 'full', 'mini', or None for the current piece."""
        if self.current.kind != "T" or not self.last_action_was_rotate:
            return None
        return classify_t_spin_on_board(
            self.board,
            self.current.x,
            self.current.y,
            self.current.rotation,
            self.last_kick_index,
        )

    def is_t_spin(self):
        """Return True if the locked T piece satisfies the 3-corner T-Spin rule."""
        return self.t_spin_kind() is not None

    def lock_piece(self):
        """Lock current piece into the board, clear lines, score bonuses, and spawn next."""
        t_spin_type = self.t_spin_kind()
        locked_kind = self.current.kind
        locked_visible = False
        for r, row in enumerate(self.current.matrix):
            for c, val in enumerate(row):
                if not val:
                    continue
                by = self.current.y + r
                bx = self.current.x + c
                if 0 <= by < BOARD_HEIGHT and 0 <= bx < BOARD_WIDTH:
                    self.board[by][bx] = self.current.color
                    locked_visible = True

        if not locked_visible:
            self.game_over = True
            return

        cleared = self._clear_lines()
        perfect_clear = cleared > 0 and all(cell == 0 for row in self.board for cell in row)
        tags = []

        if cleared > 0:
            self.combo += 1
        else:
            self.combo = -1

        total_pts = 0
        if t_spin_type is not None:
            self.lines += cleared
            if t_spin_type == "full":
                base_pts = TSPIN_SCORES.get(cleared, 1600) * self.level
                names = {0: "T-SPIN", 1: "T-SPIN SINGLE", 2: "T-SPIN DOUBLE", 3: "T-SPIN TRIPLE"}
                self.last_t_spin = names.get(cleared, "T-SPIN")
            else:
                base_pts = TSPIN_MINI_SCORES.get(cleared, 400) * self.level
                names = {0: "T-SPIN MINI", 1: "T-SPIN MINI SINGLE", 2: "T-SPIN MINI DOUBLE"}
                self.last_t_spin = names.get(cleared, "T-SPIN MINI")

            if cleared > 0:
                if self.b2b:
                    base_pts = int(base_pts * 1.5)
                    self.b2b_count += 1
                    tags.append("B2B")
                else:
                    self.b2b = True
                    self.b2b_count = 0
            total_pts += base_pts
            self.t_spins_done += 1
            tags.insert(0, self.last_t_spin)
        else:
            self.last_t_spin = None
            if cleared > 0:
                self.lines += cleared
                base_pts = LINE_SCORES.get(cleared, 0) * self.level
                if cleared == 4:
                    if self.b2b:
                        base_pts = int(base_pts * 1.5)
                        self.b2b_count += 1
                        tags.append("B2B")
                    else:
                        self.b2b = True
                        self.b2b_count = 0
                    tags.insert(0, "TETRIS")
                else:
                    self.b2b = False
                    self.b2b_count = 0
                    if cleared == 3:
                        tags.append("TRIPLE")
                    elif cleared == 2:
                        tags.append("DOUBLE")
                total_pts += base_pts
            elif self.training_mode and locked_kind == "T":
                self.feedback_msg = "Sem T-Spin (siga ◈)"

        if cleared > 0 and self.combo > 0:
            total_pts += 50 * self.combo * self.level
            tags.append(f"C{self.combo}")

        if perfect_clear:
            total_pts += PERFECT_CLEAR_SCORES.get(cleared, 2000) * self.level
            tags.append("PC!")

        if total_pts > 0:
            self._add_score(total_pts)
            if tags:
                self.feedback_msg = f"{' '.join(tags)} +{total_pts}"
        elif not self.training_mode and cleared == 0:
            # Clear stale non-event banner in classic mode after a quiet drop
            self.feedback_msg = ""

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
TARGET_GLYPH = "◈ "
SLOT_GLYPH = "◇ "


def _safe_addstr(stdscr, y, x, text, attr=0):
    """Write text to curses screen without crashing on terminal edge writes."""
    try:
        if attr:
            stdscr.addstr(y, x, text, attr)
        else:
            stdscr.addstr(y, x, text)
    except curses.error:
        pass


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
    _safe_addstr(stdscr, top, left, "┌" + "─" * (width - 2) + "┐")
    for row in range(1, height - 1):
        _safe_addstr(stdscr, top + row, left, "│")
        _safe_addstr(stdscr, top + row, left + width - 1, "│")
    _safe_addstr(stdscr, top + height - 1, left, "└" + "─" * (width - 2) + "┘")
    if title:
        _safe_addstr(stdscr, top, left + 2, f" {title} ", curses.A_BOLD)


def draw_block(stdscr, y, x, color, ghost=False, aligned=False):
    """Draw a single 2-column tetromino cell or hollow landing marker."""
    if ghost:
        attr = curses.color_pair(4 if aligned else color) | (curses.A_BOLD if aligned else curses.A_DIM)
        _safe_addstr(stdscr, y, x, GHOST_GLYPH, attr)
    else:
        _safe_addstr(stdscr, y, x, BLOCK_GLYPH, curses.color_pair(color) | curses.A_BOLD)


def draw_mini_piece(stdscr, top, left, kind, dim=False):
    """Draw a small preview of a tetromino inside a side panel."""
    if not kind:
        return
    matrix = SHAPES[kind]
    color = 8 if dim else PIECE_COLORS[kind]
    min_r = min(r for r, row in enumerate(matrix) for c, val in enumerate(row) if val)
    min_c = min(c for r, row in enumerate(matrix) for c, val in enumerate(row) if val)
    for r, row in enumerate(matrix):
        for c, val in enumerate(row):
            if val:
                draw_block(stdscr, top + (r - min_r), left + (c - min_c) * 2, color)


def render(stdscr, game):
    """Render the entire Tetris UI to the terminal."""
    stdscr.erase()
    max_y, max_x = stdscr.getmaxyx()

    board_pixel_w = BOARD_WIDTH * 2
    panel_w = 24
    total_w = board_pixel_w + 2 + 2 + panel_w
    total_h = BOARD_HEIGHT + 2

    if max_y < total_h or max_x < total_w:
        msg = f"Terminal muito pequeno ({max_x}x{max_y}). Minimo: {total_w}x{total_h}."
        _safe_addstr(stdscr, 0, 0, msg[: max(0, max_x - 1)])
        stdscr.refresh()
        return

    origin_y = max(0, (max_y - total_h) // 2)
    origin_x = max(0, (max_x - total_w) // 2)

    # Main board border
    board_title = "TREINO T-SPIN" if game.training_mode else "TETRIS"
    draw_box(stdscr, origin_y, origin_x, BOARD_HEIGHT + 2, board_pixel_w + 2, board_title)

    # Locked cells and training targets
    target_set = set(game.target_cells) if game.training_mode else set()
    slot_set = set(game.t_slot_cells) if game.training_mode else set()
    target_color = (
        3
        if game.suggestion_action in ("TSPIN", "HOLD") or game.current is None
        else game.current.color
    )

    for r in range(BOARD_HEIGHT):
        for c in range(BOARD_WIDTH):
            cell = game.board[r][c]
            py = origin_y + 1 + r
            px = origin_x + 1 + c * 2
            if cell:
                draw_block(stdscr, py, px, cell)
            elif (c, r) in target_set:
                _safe_addstr(stdscr, py, px, TARGET_GLYPH, curses.color_pair(target_color) | curses.A_BOLD)
            elif (c, r) in slot_set:
                _safe_addstr(stdscr, py, px, SLOT_GLYPH, curses.color_pair(3) | curses.A_DIM)
            else:
                _safe_addstr(stdscr, py, px, "· ", curses.A_DIM)

    # Ghost landing marker and active piece
    if not game.game_over and game.current is not None:
        gy = game.ghost_y()
        ghost_cells = {
            (game.current.x + c, gy + r)
            for r, row in enumerate(game.current.matrix)
            for c, val in enumerate(row)
            if val
        }
        ghost_aligned = (
            game.training_mode
            and game.suggestion_action == "SETUP"
            and bool(target_set)
            and ghost_cells == target_set
        )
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
                            aligned=ghost_aligned,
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
    draw_box(stdscr, origin_y, panel_x, 5, panel_w, "PROXIMAS")
    if game.next_queue:
        draw_mini_piece(stdscr, origin_y + 2, panel_x + 2, game.next_queue[0])
    if len(game.next_queue) >= 2:
        _safe_addstr(stdscr, origin_y + 1, panel_x + 12, "│", curses.A_DIM)
        _safe_addstr(stdscr, origin_y + 2, panel_x + 12, "│", curses.A_DIM)
        _safe_addstr(stdscr, origin_y + 3, panel_x + 12, "│", curses.A_DIM)
        draw_mini_piece(stdscr, origin_y + 2, panel_x + 14, game.next_queue[1])

    hold_title = "HOLD (C)" if game.can_hold else "HOLD [X]"
    draw_box(stdscr, origin_y + 5, panel_x, 5, panel_w, hold_title)
    draw_mini_piece(stdscr, origin_y + 7, panel_x + 8, game.hold_kind, dim=not game.can_hold)

    if game.training_mode:
        drill = TSPIN_DRILLS[game.drill_index]
        draw_box(stdscr, origin_y + 10, panel_x, 6, panel_w, "TREINO")
        _safe_addstr(stdscr, origin_y + 11, panel_x + 2, f"Fase  : {game.drill_index + 1}/{len(TSPIN_DRILLS):<10}")
        _safe_addstr(stdscr, origin_y + 12, panel_x + 2, f"TSpins: {game.t_spins_done:<12}")
        _safe_addstr(stdscr, origin_y + 13, panel_x + 2, f"Pontos: {game.score:<12}")
        _safe_addstr(stdscr, origin_y + 14, panel_x + 2, "N:Prox B:Ant R:Res")

        info_y = origin_y + 16
        _safe_addstr(stdscr, info_y, panel_x, drill["name"][:panel_w], curses.color_pair(3) | curses.A_BOLD)
        if game.suggestion_text:
            goal_color = 3 if game.suggestion_action == "TSPIN" else (2 if game.suggestion_action == "HOLD" else 1)
            _safe_addstr(
                stdscr,
                info_y + 1,
                panel_x,
                game.suggestion_text[:panel_w],
                curses.color_pair(goal_color) | curses.A_BOLD,
            )
        if game.suggestion_steps:
            _safe_addstr(
                stdscr,
                info_y + 2,
                panel_x,
                f"> {game.suggestion_steps}"[:panel_w],
                curses.color_pair(2) | curses.A_BOLD,
            )
        else:
            _safe_addstr(stdscr, info_y + 2, panel_x, drill["tip"][:panel_w])
        if game.feedback_msg:
            fb_color = curses.color_pair(4 if "+" in game.feedback_msg else 5) | curses.A_BOLD
            _safe_addstr(stdscr, info_y + 3, panel_x, game.feedback_msg[:panel_w], fb_color)
        else:
            _safe_addstr(stdscr, info_y + 3, panel_x, drill["tip"][:panel_w], curses.A_DIM)
        _safe_addstr(stdscr, info_y + 4, panel_x, "◈:Alvo ◇:Slot M:Menu"[:panel_w], curses.A_DIM)
    else:
        draw_box(stdscr, origin_y + 10, panel_x, 6, panel_w, "PLACAR")
        _safe_addstr(stdscr, origin_y + 11, panel_x + 2, f"Pontos: {game.score:<12}")
        _safe_addstr(stdscr, origin_y + 12, panel_x + 2, f"Record: {game.high_score:<12}")
        _safe_addstr(stdscr, origin_y + 13, panel_x + 2, f"Linhas: {game.lines:<12}")
        b2b_tag = " B2B" if game.b2b else ""
        combo_tag = f" C{game.combo}" if game.combo > 0 else ""
        _safe_addstr(stdscr, origin_y + 14, panel_x + 2, f"Nivel : {game.level:<3}{b2b_tag}{combo_tag}"[:20])

        help_y = origin_y + 16
        if game.feedback_msg:
            _safe_addstr(
                stdscr,
                help_y,
                panel_x,
                game.feedback_msg[:panel_w],
                curses.color_pair(4) | curses.A_BOLD,
            )
            help_y += 1

        controls = [
            "←/→:Mover  ↓:Descer",
            "↑/X:Giro   Z:Anti-H",
            "Esp:Queda  C:Hold",
            "P:Pausa    R:Reset",
            "Q:Sair",
        ]
        for idx, line in enumerate(controls):
            if help_y + idx < origin_y + total_h:
                _safe_addstr(stdscr, help_y + idx, panel_x + 1, line[: panel_w - 1], curses.A_DIM)

    # Overlays
    if game.paused and not game.game_over:
        cy = origin_y + BOARD_HEIGHT // 2 - 1
        cx = origin_x + 4
        _safe_addstr(stdscr, cy, cx, "   PAUSADO   ", curses.A_REVERSE | curses.A_BOLD)
        _safe_addstr(stdscr, cy + 1, cx, " P: Continuar", curses.A_REVERSE)
        _safe_addstr(stdscr, cy + 2, cx, " M: Menu     ", curses.A_REVERSE)
    elif game.game_over:
        cy = origin_y + BOARD_HEIGHT // 2 - 2
        cx = origin_x + 3
        _safe_addstr(stdscr, cy, cx, "  GAME OVER!  ", curses.A_REVERSE | curses.A_BOLD)
        _safe_addstr(stdscr, cy + 1, cx, " R: Reiniciar ", curses.A_REVERSE)
        _safe_addstr(stdscr, cy + 2, cx, " M: Menu      ", curses.A_REVERSE)
        _safe_addstr(stdscr, cy + 3, cx, " Q: Sair      ", curses.A_REVERSE)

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
        f"Sens. Lateral: [ {lateral_sens:2d} {lat_label:<8} ]",
        f"Sens. Baixo  : [ {down_sens:2d} {down_label:<8} ]",
        "Sair",
    ]
    for idx, label in enumerate(options):
        text = f"  {label}  "
        oy = origin_y + 7 + idx * 2
        ox = origin_x + (menu_w - len(text)) // 2
        if idx == selected_idx:
            _safe_addstr(stdscr, oy, ox, f"> {label} <", curses.A_REVERSE | curses.A_BOLD)
        else:
            _safe_addstr(stdscr, oy, ox, text)

    hints = [
        "↑/↓: Navegar   ←/→: Ajustar",
        "Enter/Espaco: Confirmar   Q: Sair",
    ]
    for idx, hint in enumerate(hints):
        _safe_addstr(
            stdscr,
            origin_y + 19 + idx,
            origin_x + (menu_w - len(hint)) // 2,
            hint,
            curses.A_DIM,
        )

    stdscr.refresh()


def show_menu(stdscr, high_score, start_level=1, lateral_sens=3, down_sens=3, term_input=None):
    """Run the start menu loop. Returns (mode, start_level, lateral_sens, down_sens) or None."""
    selected_idx = 0
    num_options = 6
    reader = term_input or TerminalInput(stdscr)

    while True:
        render_menu(stdscr, selected_idx, start_level, lateral_sens, down_sens, high_score)
        events = reader.poll(timeout_s=0.03)
        if not events:
            continue

        for key_name, ev_type in events:
            if ev_type == "release":
                continue
            if key_name in ("q", "ctrl_c"):
                return None
            if key_name in ("up", "w"):
                selected_idx = (selected_idx - 1) % num_options
            elif key_name in ("down", "s"):
                selected_idx = (selected_idx + 1) % num_options
            elif key_name in ("left", "a"):
                if selected_idx == 2:
                    start_level = max(1, start_level - 1)
                elif selected_idx == 3:
                    lateral_sens = max(1, lateral_sens - 1)
                elif selected_idx == 4:
                    down_sens = max(1, down_sens - 1)
                save_config({"start_level": start_level, "lateral_sens": lateral_sens, "down_sens": down_sens})
            elif key_name in ("right", "d"):
                if selected_idx == 2:
                    start_level = min(10, start_level + 1)
                elif selected_idx == 3:
                    lateral_sens = min(MAX_SENSITIVITY, lateral_sens + 1)
                elif selected_idx == 4:
                    down_sens = min(MAX_SENSITIVITY, down_sens + 1)
                save_config({"start_level": start_level, "lateral_sens": lateral_sens, "down_sens": down_sens})
            elif key_name in ("enter", "space"):
                if ev_type == "repeat":
                    continue
                if selected_idx == 0:
                    save_config({"start_level": start_level, "lateral_sens": lateral_sens, "down_sens": down_sens})
                    return "classic", start_level, lateral_sens, down_sens
                if selected_idx == 1:
                    save_config({"start_level": start_level, "lateral_sens": lateral_sens, "down_sens": down_sens})
                    return "tspin", start_level, lateral_sens, down_sens
                if selected_idx == 2:
                    start_level = 1 if start_level >= 10 else start_level + 1
                elif selected_idx == 3:
                    lateral_sens = 1 if lateral_sens >= MAX_SENSITIVITY else lateral_sens + 1
                elif selected_idx == 4:
                    down_sens = 1 if down_sens >= MAX_SENSITIVITY else down_sens + 1
                elif selected_idx == 5:
                    return None
                save_config({"start_level": start_level, "lateral_sens": lateral_sens, "down_sens": down_sens})


def run_game(stdscr):
    """Main curses event loop."""
    curses.curs_set(0)
    stdscr.timeout(4)
    stdscr.keypad(True)
    init_colors()

    term_input = TerminalInput(stdscr)
    term_input.enable()
    try:
        game = TetrisGame()
        config = load_config()
        menu_choice = show_menu(
            stdscr,
            game.high_score,
            start_level=config["start_level"],
            lateral_sens=config["lateral_sens"],
            down_sens=config["down_sens"],
            term_input=term_input,
        )
        if menu_choice is None:
            return
        mode, start_level, lateral_sens, down_sens = menu_choice
        game.reset(start_level=start_level, training_mode=(mode == "tspin"))
        move_ctrl = MoveController()
        held_ctrl = HeldKeyController()
        last_drop = time.monotonic()
        needs_render = True

        while True:
            now = time.monotonic()
            if not game.paused and not game.game_over:
                if term_input.kitty_enabled:
                    horiz_dx, horiz_steps, down_steps = held_ctrl.tick(now, lateral_sens, down_sens)
                    if horiz_steps and game.move_lateral(horiz_dx, horiz_steps, now=now):
                        needs_render = True
                    if down_steps and game.soft_drop(down_steps, now=now):
                        last_drop = now
                        needs_render = True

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

            events = term_input.poll(timeout_s=0.004)
            if not events:
                continue

            now = time.monotonic()
            quit_game = False
            for key_name, ev_type in events:
                # Always process releases for movement keys so keys never get stuck
                if ev_type == "release":
                    if term_input.kitty_enabled:
                        if key_name in ("left", "a", "right", "d"):
                            held_ctrl.release_horizontal(key_name, now, lateral_sens)
                        elif key_name in ("down", "s"):
                            held_ctrl.release_down(key_name)
                    continue

                if term_input.kitty_enabled and ev_type == "repeat":
                    # DAS/ARR engine drives smooth repeats; ignore OS key-repeat jitter
                    continue

                needs_render = True

                if key_name in ("q", "ctrl_c"):
                    quit_game = True
                    break
                if key_name == "m" and (game.game_over or game.training_mode or game.paused):
                    held_ctrl.clear()
                    menu_choice = show_menu(
                        stdscr,
                        game.high_score,
                        start_level=game.start_level,
                        lateral_sens=lateral_sens,
                        down_sens=down_sens,
                        term_input=term_input,
                    )
                    if menu_choice is None:
                        quit_game = True
                        break
                    mode, start_level, lateral_sens, down_sens = menu_choice
                    game.reset(start_level=start_level, training_mode=(mode == "tspin"))
                    move_ctrl = MoveController()
                    held_ctrl.clear()
                    last_drop = time.monotonic()
                    break
                if key_name == "r":
                    game.reset()
                    move_ctrl = MoveController()
                    held_ctrl.clear()
                    last_drop = time.monotonic()
                    break
                if key_name == "n" and game.training_mode:
                    game.load_drill(game.drill_index + 1)
                    move_ctrl = MoveController()
                    held_ctrl.clear()
                    last_drop = time.monotonic()
                    break
                if key_name == "b" and game.training_mode:
                    game.load_drill(game.drill_index - 1)
                    move_ctrl = MoveController()
                    held_ctrl.clear()
                    last_drop = time.monotonic()
                    break
                if key_name == "p":
                    if not game.game_over:
                        game.paused = not game.paused
                        held_ctrl.clear()
                        last_drop = time.monotonic()
                        if not game.paused and game.lock_start is not None:
                            game.lock_start = last_drop
                    continue

                if game.paused or game.game_over:
                    continue

                if key_name in ("left", "a"):
                    if term_input.kitty_enabled:
                        steps = held_ctrl.press_horizontal(key_name, "left", now)
                    else:
                        steps = move_ctrl.steps_for("left", lateral_sens, now)
                    if steps:
                        game.move_lateral(-1, steps, now=now)
                elif key_name in ("right", "d"):
                    if term_input.kitty_enabled:
                        steps = held_ctrl.press_horizontal(key_name, "right", now)
                    else:
                        steps = move_ctrl.steps_for("right", lateral_sens, now)
                    if steps:
                        game.move_lateral(1, steps, now=now)
                elif key_name in ("down", "s"):
                    if term_input.kitty_enabled:
                        steps = held_ctrl.press_down(key_name, now)
                    else:
                        steps = move_ctrl.steps_for("down", down_sens, now)
                    if steps and game.soft_drop(steps, now=now):
                        last_drop = time.monotonic()
                elif key_name in ("up", "w", "x"):
                    game.rotate(clockwise=True, now=now)
                    if not term_input.kitty_enabled:
                        move_ctrl.reset_cooldowns()
                elif key_name == "z":
                    game.rotate(clockwise=False, now=now)
                    if not term_input.kitty_enabled:
                        move_ctrl.reset_cooldowns()
                elif key_name == "space":
                    game.hard_drop()
                    last_drop = time.monotonic()
                elif key_name in ("c", "h"):
                    game.hold()
                    if not term_input.kitty_enabled:
                        move_ctrl.reset_cooldowns()

            if quit_game:
                break
    finally:
        term_input.disable()


def main():
    """Entry point for terminal Tetris."""
    curses.wrapper(run_game)


if __name__ == "__main__":
    main()
