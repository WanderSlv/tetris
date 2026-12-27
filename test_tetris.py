"""Unit tests for core Tetris game logic."""

import os
import random
import tempfile
import unittest

from unittest.mock import MagicMock, patch

from tetris import (
    BLOCK_GLYPH,
    BOARD_HEIGHT,
    BOARD_WIDTH,
    GHOST_GLYPH,
    MAX_SENSITIVITY,
    PIECE_ROTATIONS,
    SLOT_GLYPH,
    TARGET_GLYPH,
    HeldKeyController,
    MoveController,
    Piece,
    TetrisGame,
    load_config,
    parse_kitty_events,
    render,
    rotate_matrix,
    save_config,
)


class TestTetris(unittest.TestCase):
    def setUp(self):
        self.game = TetrisGame(rng=random.Random(42))
        self.game.high_score = 0

    def test_7_bag_contains_all_pieces(self):
        seen = {self.game.current.kind}
        for _ in range(6):
            self.game._spawn_piece()
            seen.add(self.game.current.kind)
        self.assertEqual(seen, {"I", "O", "T", "S", "Z", "J", "L"})

    def test_rotate_matrix_clockwise_and_counter(self):
        t = [[0, 1, 0], [1, 1, 1], [0, 0, 0]]
        cw = rotate_matrix(t, clockwise=True)
        self.assertEqual(cw, [[0, 1, 0], [0, 1, 1], [0, 1, 0]])
        ccw = rotate_matrix(cw, clockwise=False)
        self.assertEqual(ccw, t)

    def test_wall_kick_against_left_wall(self):
        self.game.current = Piece("I")
        self.game.rotate(clockwise=True)  # vertical I
        self.game.current.x = -1
        # Rotating back to horizontal should kick right to stay inside board
        self.assertTrue(self.game.rotate(clockwise=True))
        self.assertGreaterEqual(self.game.current.x, 0)

    def test_line_clear_and_scoring(self):
        # Fill bottom row completely
        self.game.board[BOARD_HEIGHT - 1] = [1] * BOARD_WIDTH
        self.game.current = Piece("O")
        self.game.current.y = 0
        self.game.lock_piece()
        self.assertEqual(self.game.lines, 1)
        self.assertEqual(self.game.score, 100)
        self.assertEqual(self.game.board[BOARD_HEIGHT - 1], [0] * BOARD_WIDTH)

    def test_hard_drop_and_hold(self):
        first_kind = self.game.current.kind
        self.assertTrue(self.game.hold())
        self.assertEqual(self.game.hold_kind, first_kind)
        # Cannot hold twice in the same drop
        self.assertFalse(self.game.hold())

        dist = self.game.hard_drop()
        self.assertGreater(dist, 0)
        # Can hold again after locking
        self.assertTrue(self.game.can_hold)

    def test_start_level_progression(self):
        self.game.reset(start_level=5)
        self.assertEqual(self.game.level, 5)
        self.game.board[BOARD_HEIGHT - 1] = [1] * BOARD_WIDTH
        self.game.current = Piece("O")
        self.game.current.y = 0
        self.game.lock_piece()
        self.assertEqual(self.game.score, 500)
        self.assertEqual(self.game.level, 5)
        self.game._add_score(TetrisGame.POINTS_PER_LEVEL - self.game.score)
        self.assertEqual(self.game.level, 6)

    def test_level_up_by_score_and_speed(self):
        self.game.reset(start_level=1)
        speed_lv1 = self.game.drop_interval()
        self.game._add_score(TetrisGame.POINTS_PER_LEVEL)
        self.assertEqual(self.game.level, 2)
        speed_lv2 = self.game.drop_interval()
        self.assertLess(speed_lv2, speed_lv1)

        self.game._add_score(TetrisGame.POINTS_PER_LEVEL)
        self.assertEqual(self.game.level, 3)
        self.assertLess(self.game.drop_interval(), speed_lv2)

        # Speed progression stays gradual at mid levels
        self.game.level = 5
        self.assertGreaterEqual(self.game.drop_interval(), 0.50)
        self.game.level = 10
        self.assertGreaterEqual(self.game.drop_interval(), 0.30)

    def test_sensitivity_controller_and_lateral_steps(self):
        ctrl = MoveController()
        # Low sensitivity throttles rapid repeat
        self.assertEqual(ctrl.steps_for("left", 1, 1.00), 1)
        self.assertEqual(ctrl.steps_for("left", 1, 1.03), 0)
        self.assertEqual(ctrl.steps_for("left", 1, 1.15), 1)

        # High sensitivity responds immediately without skipping cells
        self.assertEqual(ctrl.steps_for("right", 5, 2.00), 1)
        self.assertEqual(ctrl.steps_for("right", 5, 2.01), 1)
        self.assertEqual(ctrl.steps_for("right", 4, 2.03), 1)
        # Interleaving a downward move does not reset horizontal repeat state
        self.assertEqual(ctrl.steps_for("down", 3, 2.05), 1)
        self.assertEqual(ctrl.steps_for("right", 5, 2.06), 1)

        start_x = self.game.current.x
        self.game.move_lateral(1, steps=2)
        self.assertEqual(self.game.current.x, start_x + 2)

    def test_lock_delay_and_decay_on_grounded_moves(self):
        self.game.current = Piece("O")
        self.game.current.y = self.game.ghost_y()
        self.assertTrue(self.game.is_grounded())

        # Starts lock timer without locking immediately
        self.assertFalse(self.game.update_lock(1.0))
        self.assertFalse(self.game.update_lock(1.4))

        # Moving while grounded extends timer but decays remaining delay
        initial_delay = self.game.lock_delay
        self.assertTrue(self.game.move(1, 0, now=1.4))
        self.assertLess(self.game.lock_delay, initial_delay)
        self.assertFalse(self.game.update_lock(1.5))

        # Locks once decayed delay elapses
        self.assertTrue(self.game.update_lock(1.4 + self.game.lock_delay))

    def test_config_save_and_load_with_clamping(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            cfg_path = os.path.join(tmpdir, "config.json")
            save_config({"start_level": 7, "lateral_sens": 5, "down_sens": 2}, path=cfg_path)
            loaded = load_config(path=cfg_path)
            self.assertEqual(loaded, {"start_level": 7, "lateral_sens": 5, "down_sens": 2})

            # Out-of-range values are clamped safely
            save_config({"start_level": 99, "lateral_sens": 0, "down_sens": "invalid"}, path=cfg_path)
            clamped = load_config(path=cfg_path)
            self.assertEqual(clamped, {"start_level": 10, "lateral_sens": 1, "down_sens": 3})

    def test_t_spin_training_starts_with_empty_board(self):
        self.game.reset(start_level=1, training_mode=True)
        self.assertEqual(self.game.drill_index, 0)
        self.assertTrue(all(cell == 0 for row in self.game.board for cell in row))
        self.assertEqual(len(self.game.next_queue), 3)
        self.assertIsNotNone(self.game.last_suggestion)
        self.assertTrue(self.game.target_cells)
        self.assertTrue(self.game.suggestion_steps)

        # Switching drills and pressing R keeps current drill,
        # while re-entering training mode from menu returns to empty board
        self.game.load_drill(3)
        self.assertTrue(any(cell != 0 for row in self.game.board for cell in row))
        self.game.reset()
        self.assertEqual(self.game.drill_index, 3)

        self.game.reset(start_level=1, training_mode=True)
        self.assertEqual(self.game.drill_index, 0)
        self.assertTrue(all(cell == 0 for row in self.game.board for cell in row))

    def test_t_spin_training_drill_detection_and_advance(self):
        self.game.reset(start_level=1, training_mode=True)
        self.game.load_drill(3)  # 4. TSD Esquerda
        self.assertEqual(self.game.current.kind, "T")

        # Rotate clockwise, move into slot, drop, rotate clockwise into TSD
        self.assertTrue(self.game.rotate(clockwise=True))
        self.game.current.x = 3
        self.game.current.y = 17
        self.assertTrue(self.game.rotate(clockwise=True))
        self.game.lock_piece()

        self.assertEqual(self.game.last_t_spin, "T-SPIN DOUBLE")
        self.assertEqual(self.game.t_spins_done, 1)
        self.assertEqual(self.game.score, 1200)
        self.assertEqual(self.game.drill_index, 3)  # Continues playing freely on current board

    def test_t_spin_suggestion_detects_slot(self):
        self.game.reset(start_level=1, training_mode=True)
        self.game.load_drill(3)  # 4. TSD Esquerda
        cells, text = self.game.find_t_spin_suggestion()
        self.assertEqual(len(cells), 4)
        self.assertIn("TSD", text)

    def test_render_uses_styled_blocks_and_hollow_ghost_marker(self):
        stdscr = MagicMock()
        stdscr.getmaxyx.return_value = (30, 80)
        self.game.current = Piece("O")
        self.game.current.y = 0

        with patch("tetris.curses.color_pair", return_value=0):
            render(stdscr, self.game)

        drawn_glyphs = [call.args[2] for call in stdscr.addstr.call_args_list if len(call.args) >= 3]
        self.assertIn(BLOCK_GLYPH, drawn_glyphs)
        self.assertIn(GHOST_GLYPH, drawn_glyphs)
        self.assertNotIn("██", drawn_glyphs)
        self.assertNotIn("░░", drawn_glyphs)

    def test_srs_t_spin_triple_kick_and_scoring(self):
        self.game.reset(start_level=1, training_mode=True)
        self.game.load_drill(10)  # 11. TST (Triple)
        self.assertEqual(self.game.current.kind, "T")
        self.assertEqual(self.game.suggestion_action, "TSPIN")
        self.assertIn("TST", self.game.suggestion_text)

        # Drop at x=6, slide left to x=5 under TST overhang, rotate CW (SRS kick #5: -1, +2)
        self.game.current.x = 6
        self.game.current.y = self.game.ghost_y()
        self.assertTrue(self.game.move(-1, 0))
        self.assertTrue(self.game.rotate(clockwise=True))
        self.assertEqual(self.game.last_kick_index, 4)
        self.game.lock_piece()

        self.assertEqual(self.game.last_t_spin, "T-SPIN TRIPLE")
        self.assertEqual(self.game.lines, 3)
        self.assertEqual(self.game.score, 1600)

    def test_hard_drop_clears_rotate_flag_when_falling(self):
        self.game.reset(start_level=1, training_mode=True)
        self.game.load_drill(3)  # TSD Esquerda
        # Rotate T twice in mid-air and hard-drop straight into open space -> must NOT count as T-Spin
        self.game.rotate(clockwise=True)
        self.game.rotate(clockwise=True)
        self.game.current.x = 3
        self.assertGreater(self.game.ghost_y(), self.game.current.y)
        self.game.hard_drop()
        self.assertIsNone(self.game.last_t_spin)

    def test_lock_delay_resets_when_descending_to_lower_row(self):
        # Create a ledge at row 16 on columns 0..4
        for c in range(5):
            self.game.board[16][c] = 8
        self.game.current = Piece("O")
        self.game.current.x = 3
        self.game.current.y = 14  # Resting on ledge
        self.assertTrue(self.game.is_grounded())

        # Exhaust several grounded adjustments on the ledge
        self.game.update_lock(1.0)
        self.game.move(-1, 0, now=1.2)
        self.game.move(1, 0, now=1.3)
        self.assertLess(self.game.lock_delay, TetrisGame.LOCK_DELAY)

        # Slide off ledge and descend to a strictly lower row -> full lock delay restored
        self.assertTrue(self.game.move(1, 0, now=1.4))
        self.assertTrue(self.game.move(1, 0, now=1.5))
        self.assertTrue(self.game.move(0, 1, now=1.6))
        self.assertEqual(self.game.lock_delay, TetrisGame.LOCK_DELAY)
        self.assertEqual(self.game.lock_resets, 0)

    def test_combo_b2b_and_perfect_clear_bonuses(self):
        # 1st difficult clear: Tetris (4 lines) + Perfect Clear
        self.game.reset(start_level=1)
        for r in range(BOARD_HEIGHT - 4, BOARD_HEIGHT):
            self.game.board[r] = [1] * (BOARD_WIDTH - 1) + [0]
        self.game.current = Piece("I")
        self.game.rotate(clockwise=True)  # vertical I in col 2 of 4x4
        self.game.current.x = 7
        self.game.current.y = BOARD_HEIGHT - 4
        self.game.lock_piece()
        # Tetris (800) + Perfect Clear 4 lines (2000) = 2800
        self.assertEqual(self.game.score, 2800)
        self.assertTrue(self.game.b2b)
        self.assertEqual(self.game.combo, 0)

        # 2nd consecutive difficult clear: B2B Tetris (800 * 1.5 = 1200) + Combo 1 (50) at level 2!
        # (level became 2 after crossing 2000 pts)
        self.assertEqual(self.game.level, 2)
        for r in range(BOARD_HEIGHT - 4, BOARD_HEIGHT):
            self.game.board[r] = [1] * (BOARD_WIDTH - 1) + [0]
        self.game.board[BOARD_HEIGHT - 5][0] = 1  # prevent second PC
        self.game.current = Piece("I")
        self.game.rotate(clockwise=True)
        self.game.current.x = 7
        self.game.current.y = BOARD_HEIGHT - 4
        self.game.lock_piece()
        # Level 2: B2B Tetris = 800 * 2 * 1.5 = 2400, Combo 1 = 50 * 1 * 2 = 100 -> +2500
        self.assertEqual(self.game.score, 2800 + 2500)
        self.assertEqual(self.game.b2b_count, 1)
        self.assertEqual(self.game.combo, 1)

    def test_coach_guides_overhang_setup_then_tsd_in_drills_6_7_8(self):
        for drill_idx in (6, 7, 8):  # Drills 7 (O), 8 (J), 9 (L)
            self.game.reset(start_level=1, training_mode=True)
            self.game.load_drill(drill_idx)
            self.assertEqual(self.game.suggestion_action, "SETUP")
            self.assertIn("TSD", self.game.suggestion_text)
            self.assertEqual(len(self.game.target_cells), 4)
            self.assertTrue(self.game.suggestion_steps)

            # Execute the coach's recommended setup placement
            p = self.game.last_suggestion["placement"]
            self.assertIsNotNone(p)
            self.game.current.x = p["x"]
            self.game.current.y = p["y"]
            self.game.current.rotation = p["rot"]
            self.game.current.matrix = [row[:] for row in PIECE_ROTATIONS[self.game.current.kind][p["rot"]]]
            self.game.lock_piece()

            # Next piece is T, and coach should now detect the ready TSD!
            self.assertEqual(self.game.current.kind, "T")
            self.assertEqual(self.game.suggestion_action, "TSPIN")
            self.assertIn("TSD", self.game.suggestion_text)

    def test_coach_recommends_hold_to_grab_t_and_to_save_t(self):
        # Drill 10: slot ready, current is I, next is T -> recommend HOLD to grab T
        self.game.reset(start_level=1, training_mode=True)
        self.game.load_drill(9)
        self.assertEqual(self.game.current.kind, "I")
        self.assertEqual(self.game.suggestion_action, "HOLD")
        self.assertIn("HOLD", self.game.suggestion_text)

        # Holding swaps in T -> immediately switches to TSPIN target
        self.assertTrue(self.game.hold())
        self.assertEqual(self.game.current.kind, "T")
        self.assertEqual(self.game.suggestion_action, "TSPIN")
        self.assertIn("TSD", self.game.suggestion_text)

        # Reverse scenario: overhang missing (Drill 7 board), current is T, next is O -> save T in Hold!
        self.game.load_drill(6)
        self.game.next_queue = ["O", "I", "L"]
        self.game.current = Piece("T")
        self.game.can_hold = True
        self.game.hold_kind = None
        self.game.update_t_spin_suggestion()
        self.assertEqual(self.game.suggestion_action, "HOLD")
        self.assertIn("Guarde T", self.game.suggestion_text)

    def test_coach_ignores_unreachable_sealed_t_spin_cave(self):
        self.game.reset(start_level=1, training_mode=True)
        self.game.board = [[0] * BOARD_WIDTH for _ in range(BOARD_HEIGHT)]
        # Build a sealed T-shaped cave completely covered by a solid roof at row 16
        self.game.board[16] = [8] * BOARD_WIDTH
        self.game.board[17] = [8, 8, 8, 8, 0, 0, 0, 0, 0, 0]
        self.game.board[18] = [8, 8, 8, 0, 0, 0, 8, 8, 8, 8]
        self.game.board[19] = [8, 8, 8, 8, 0, 8, 8, 8, 8, 8]
        cells, _ = self.game.find_t_spin_suggestion()
        self.assertEqual(cells, [])

    def test_coach_induces_t_spins_from_empty_board(self):
        self.game.reset(start_level=1, training_mode=True)
        self.assertTrue(all(cell == 0 for row in self.game.board for cell in row))

        for _ in range(45):
            self.assertFalse(self.game.game_over)
            s = self.game.last_suggestion
            self.assertIsNotNone(s)
            if s["action"] == "HOLD" and self.game.can_hold:
                self.game.hold()
                continue
            p = s["placement"]
            self.assertIsNotNone(p)
            self.game.current.x = p["x"]
            self.game.current.y = p["y"]
            self.game.current.rotation = p["rot"]
            self.game.current.matrix = [row[:] for row in PIECE_ROTATIONS[self.game.current.kind][p["rot"]]]
            if s["action"] == "TSPIN":
                self.game.last_action_was_rotate = True
                self.game.last_kick_index = max(0, p["kick_index"])
            else:
                self.game.last_action_was_rotate = False
                self.game.last_kick_index = 0
            self.game.lock_piece()

        self.assertGreaterEqual(self.game.t_spins_done, 2)

    def test_render_training_mode_draws_target_and_slot_markers(self):
        stdscr = MagicMock()
        stdscr.getmaxyx.return_value = (30, 80)
        self.game.reset(start_level=1, training_mode=True)
        self.game.load_drill(6)  # Drill 7: O overhang setup + TSD slot preview

        with patch("tetris.curses.color_pair", return_value=0):
            render(stdscr, self.game)

        drawn_glyphs = [call.args[2] for call in stdscr.addstr.call_args_list if len(call.args) >= 3]
        self.assertIn(TARGET_GLYPH, drawn_glyphs)
        self.assertIn(SLOT_GLYPH, drawn_glyphs)

    def test_high_sensitivity_levels_and_config_clamping(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            cfg_path = os.path.join(tmpdir, "config.json")
            save_config({"start_level": 3, "lateral_sens": 10, "down_sens": 8}, path=cfg_path)
            self.assertEqual(load_config(path=cfg_path), {"start_level": 3, "lateral_sens": 10, "down_sens": 8})

            save_config({"start_level": 3, "lateral_sens": 99, "down_sens": -5}, path=cfg_path)
            self.assertEqual(
                load_config(path=cfg_path),
                {"start_level": 3, "lateral_sens": MAX_SENSITIVITY, "down_sens": 1},
            )

        ctrl = MoveController()
        # Single tap at high sensitivity moves 1 cell for precision
        self.assertEqual(ctrl.steps_for("left", 10, 1.00), 1)
        # Rapid held repeat accelerates across the board
        self.assertEqual(ctrl.steps_for("left", 10, 1.04), 10)
        self.assertEqual(ctrl.steps_for("right", 8, 2.00), 1)
        self.assertEqual(ctrl.steps_for("right", 8, 2.04), 3)
        # Resetting cooldowns (e.g. after rotate) prevents dropping immediate movement
        self.assertEqual(ctrl.steps_for("left", 1, 3.00), 1)
        ctrl.reset_cooldowns()
        self.assertEqual(ctrl.steps_for("left", 1, 3.02), 1)

    def test_held_key_controller_non_interrupting_and_direction_resume(self):
        held = HeldKeyController()

        # Hold left: immediate 1 step, then keeps repeating continuously even if piece rotates
        self.assertEqual(held.press_horizontal("left", "left", 1.000), 1)
        # Before DAS at sensitivity 5 (105ms), no extra step
        self.assertEqual(held.tick(1.050, 5, 5), (0, 0, 0))
        # Rotate happens here (does NOT touch held_ctrl) -> left keeps gliding after DAS!
        dx, steps, _ = held.tick(1.110, 5, 5)
        self.assertEqual((dx, steps), (-1, 1))
        dx, steps, _ = held.tick(1.135, 5, 5)
        self.assertEqual((dx, steps), (-1, 1))

        # Press right while still holding left -> switches immediately to right
        self.assertEqual(held.press_horizontal("right", "right", 1.150), 1)
        self.assertEqual(held.active_horizontal(), "right")

        # Release right while left is STILL held -> resumes left immediately without re-pressing!
        held.release_horizontal("right", 1.180, 5)
        self.assertEqual(held.active_horizontal(), "left")
        dx, steps, _ = held.tick(1.184, 5, 5)
        self.assertEqual((dx, steps), (-1, 1))

        # Release left -> stops cleanly
        held.release_horizontal("left", 1.200, 5)
        self.assertIsNone(held.active_horizontal())
        self.assertEqual(held.tick(1.300, 5, 5), (0, 0, 0))

        # Level 10 (Instant): slides full width after short DAS (42ms)
        self.assertEqual(held.press_horizontal("right", "right", 2.000), 1)
        dx, steps, _ = held.tick(2.050, 10, 10)
        self.assertEqual((dx, steps), (1, BOARD_WIDTH))

    def test_parse_kitty_events_press_repeat_release_and_chunks(self):
        raw = (
            b"\x1b[1;1:1D"      # left press
            b"\x1b[1;129:2D"    # left repeat with NumLock modifier
            b"\x1b[1;129:3D"    # left release with NumLock modifier
            b"\x1b[120;1:1u"    # 'x' press
            b"\x1b[120;1:3u"    # 'x' release
            b"\x1b[97:65;65:1u" # 'a' press with CapsLock
            b"\x1b[32;1:1u"     # space press
            b"\x1b[99;5:1u"     # Ctrl+C press
            b"\x1bOC"           # legacy SS3 right arrow
        )
        events, rem = parse_kitty_events(raw)
        self.assertEqual(rem, b"")
        self.assertEqual(
            events,
            [
                ("left", "press"),
                ("left", "repeat"),
                ("left", "release"),
                ("x", "press"),
                ("x", "release"),
                ("a", "press"),
                ("space", "press"),
                ("ctrl_c", "press"),
                ("right", "press"),
            ],
        )

        # Split CSI sequence across two reads is buffered cleanly
        ev1, rem1 = parse_kitty_events(b"\x1b[1;1:")
        self.assertEqual(ev1, [])
        self.assertEqual(rem1, b"\x1b[1;1:")
        ev2, rem2 = parse_kitty_events(rem1 + b"3C")
        self.assertEqual(ev2, [("right", "release")])
        self.assertEqual(rem2, b"")


if __name__ == "__main__":
    unittest.main()
