import unittest

from gameplatform import coords
from gameplatform.errors import CommandNotAllowedError, IllegalMoveError, UndoError
from gameplatform.games.base import Game
from gameplatform.games.gomoku import GomokuGame
from gameplatform.history import MoveHistory
from gameplatform.stone import BLACK, WHITE


def play(game, *labels):
    mementos = []
    for text in labels:
        row, col = coords.parse(text, game.size)
        mementos.append(game.play(game.board.point(row, col)))
    return mementos


class GomokuTest(unittest.TestCase):
    def test_players_alternate(self):
        game = GomokuGame(15)
        self.assertIs(game.current, BLACK)
        play(game, "H8")
        self.assertIs(game.current, WHITE)
        self.assertEqual(game.move_count, 1)

    def test_five_in_each_direction(self):
        lines = {"横": ["A1", "B1", "C1", "D1", "E1"],
                 "竖": ["A1", "A2", "A3", "A4", "A5"],
                 "斜": ["A1", "B2", "C3", "D4", "E5"],
                 "反斜": ["E1", "D2", "C3", "B4", "A5"]}
        for name, black in lines.items():
            with self.subTest(name):
                game = GomokuGame(15)
                white = ["H8", "H9", "H10", "H11"]
                for i in range(4):
                    play(game, black[i], white[i])
                self.assertFalse(game.over)
                play(game, black[4])
                self.assertTrue(game.over)
                self.assertIs(game.winner, BLACK)
                self.assertIn("连成五子", game.result)

    def test_four_is_not_enough(self):
        game = GomokuGame(15)
        play(game, "A1", "H8", "B1", "H9", "C1", "H10", "D1", "J12")
        self.assertFalse(game.over)

    def test_six_in_a_row_also_wins(self):
        game = GomokuGame(15)
        play(game, "A1", "H8", "B1", "H9", "C1", "H10", "E1", "H12", "F1", "J12")
        self.assertFalse(game.over)
        play(game, "D1")
        self.assertIs(game.winner, BLACK)
        self.assertEqual(game.longest_line(game.board.point(14, 3)), 6)

    def test_full_board_is_a_draw(self):
        # 按 (行 + 列//2) 的奇偶给 8 路棋盘的每个点上色，任何方向都连不到五个
        game = GomokuGame(8)
        board = game.board
        black = [p for p in board.points() if (p.row + p.col // 2) % 2 == 0]
        white = [p for p in board.points() if (p.row + p.col // 2) % 2 == 1]
        self.assertEqual(len(black), len(white))
        for b, w in zip(black, white):
            game.play(b)
            game.play(w)
        self.assertTrue(game.over)
        self.assertIsNone(game.winner)
        self.assertIn("平局", game.result)

    def test_occupied_point(self):
        game = GomokuGame(9)
        play(game, "E5")
        with self.assertRaises(IllegalMoveError):
            play(game, "E5")
        self.assertIs(game.current, WHITE)

    def test_cannot_pass(self):
        with self.assertRaises(IllegalMoveError):
            GomokuGame(9).pass_turn()

    def test_no_move_after_game_over(self):
        game = GomokuGame(9)
        game.resign()
        self.assertIs(game.winner, WHITE)
        with self.assertRaises(CommandNotAllowedError):
            play(game, "A1")

    def test_restore_undoes_one_move(self):
        game = GomokuGame(9)
        first, second = play(game, "E5", "D4")
        game.restore(second)
        self.assertTrue(game.board.is_empty_at(second.move.point))
        self.assertIs(game.current, WHITE)
        self.assertEqual(game.move_count, 1)
        self.assertIs(game.board.get(first.move.point), BLACK)

    def test_reset_reuses_board(self):
        game = GomokuGame(9)
        board = game.board
        play(game, "E5")
        game.reset()
        self.assertIs(game.board, board)
        self.assertEqual(board.count(BLACK), 0)
        self.assertIs(game.current, BLACK)

    def test_template_method_is_fixed(self):
        with self.assertRaises(TypeError):
            class Cheat(GomokuGame):
                def play(self, point):
                    return None

    def test_game_is_abstract(self):
        with self.assertRaises(TypeError):
            Game(9)


class HistoryTest(unittest.TestCase):
    def test_undo_limit_counts_the_mover(self):
        game = GomokuGame(9)
        history = MoveHistory(undo_limit=1)
        for m in play(game, "E5", "D4"):
            history.push(m)
        game.restore(history.take_for_undo())      # 撤回白方的 D4
        self.assertEqual(history.undo_left(WHITE), 0)
        self.assertEqual(history.undo_left(BLACK), 1)
        history.push(play(game, "C3")[0])
        with self.assertRaises(UndoError):
            history.take_for_undo()                # 白方已经用过一次
        self.assertEqual(len(history), 2)

    def test_nothing_to_undo(self):
        with self.assertRaises(UndoError):
            MoveHistory().take_for_undo()


if __name__ == "__main__":
    unittest.main()
