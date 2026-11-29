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
    MoveController,
    Piece,
    TetrisGame,
    load_config,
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

    def test_t_spin_training_drill_detection_and_advance(self):
        self.game.reset(start_level=1, training_mode=True)
        self.game.load_drill(2)  # 3. TSD Esquerda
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
        self.assertEqual(self.game.drill_index, 2)  # Continues playing freely on current board

    def test_t_spin_suggestion_detects_slot(self):
        self.game.reset(start_level=1, training_mode=True)
        self.game.load_drill(2)  # 3. TSD Esquerda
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


if __name__ == "__main__":
    unittest.main()
