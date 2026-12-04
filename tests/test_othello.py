import os
import shutil
import tempfile
import unittest

from gameplatform import coords
from gameplatform.errors import IllegalMoveError, SettingError
from gameplatform.games.othello import OthelloGame
from gameplatform.platform import GamePlatform
from gameplatform.stone import BLACK, WHITE


def at(game, text):
    return game.board.point(*coords.parse(text, game.size))


def play(game, *labels):
    return [game.play(at(game, text)) for text in labels]


def setup(game, black=(), white=()):
    """清空棋盘后按给定位置摆子，用来构造开局里很难走出来的局面"""
    game.board.clear()
    for text in black:
        game.board.put(at(game, text), BLACK)
    for text in white:
        game.board.put(at(game, text), WHITE)


def labels(game, points):
    return sorted(game.label(p) for p in points)


# 第 8 行和第 1 行都是左边五个黑子、右边两个白子。黑下 H8 吃掉上面两个白子后，
# 下面的白子夹不住任何黑子，白方无处可下，黑方还能下 H1
SKIP_BLACK = ("A8", "B8", "C8", "D8", "E8", "A1", "B1", "C1", "D1", "E1")
SKIP_WHITE = ("F8", "G8", "F1", "G1")


class OthelloRuleTest(unittest.TestCase):
    def test_opening_position(self):
        game = OthelloGame(8)
        self.assertEqual(labels(game, [p for p in game.board.points() if game.board.get(p) is BLACK]), ["D4", "E5"])
        self.assertEqual(labels(game, [p for p in game.board.points() if game.board.get(p) is WHITE]), ["D5", "E4"])
        self.assertIs(game.current, BLACK)
        self.assertEqual(game.move_count, 0)
        self.assertEqual(labels(game, game.legal_moves()), ["C5", "D6", "E3", "F4"])

    def test_bigger_board_starts_in_the_middle(self):
        game = OthelloGame(10)
        self.assertEqual(game.board.count(BLACK), 2)
        self.assertIs(game.board.get(at(game, "E6")), WHITE)
        self.assertIs(game.board.get(at(game, "F6")), BLACK)

    def test_only_even_sizes(self):
        for size in (9, 11, 19):
            with self.subTest(size=size):
                with self.assertRaises(SettingError):
                    OthelloGame(size)
        with self.assertRaises(SettingError):
            OthelloGame(20)

    def test_move_flips_the_sandwiched_stone(self):
        game = OthelloGame(8)
        memento, = play(game, "E3")
        self.assertEqual(labels(game, memento.flipped), ["E4"])
        self.assertIs(game.board.get(at(game, "E4")), BLACK)
        self.assertEqual((game.board.count(BLACK), game.board.count(WHITE)), (4, 1))
        self.assertIs(game.current, WHITE)

    def test_flips_in_several_directions(self):
        game = OthelloGame(8)
        # D4 四周八个方向，有的能夹住，有的中间断了，有的走到边上也没有黑子
        setup(game, black=("B2", "D6", "F6", "B4", "G4"), white=("C3", "D5", "E5", "C4", "E4", "F4", "D3", "E3", "F2"))
        memento, = play(game, "D4")
        self.assertEqual(labels(game, memento.flipped), ["C3", "C4", "D5", "E4", "E5", "F4"])
        for text in ("D3", "E3", "F2"):
            self.assertIs(game.board.get(at(game, text)), WHITE)

    def test_must_flip_something(self):
        game = OthelloGame(8)
        with self.assertRaises(IllegalMoveError) as caught:
            play(game, "A1")
        self.assertIn("可以下的位置有 C5、D6、E3、F4", str(caught.exception))
        with self.assertRaises(IllegalMoveError):
            play(game, "D4")
        self.assertIs(game.current, BLACK)
        self.assertEqual(game.board.count(BLACK), 2)

    def test_cannot_pass_by_choice(self):
        with self.assertRaises(IllegalMoveError):
            OthelloGame(8).pass_turn()

    def test_opponent_without_moves_is_skipped(self):
        game = OthelloGame(8)
        setup(game, SKIP_BLACK, SKIP_WHITE)
        memento, = play(game, "H8")
        self.assertIs(memento.skipped, WHITE)
        self.assertFalse(game.over)
        self.assertIs(game.current, BLACK)
        self.assertEqual(game.legal_moves(), [at(game, "H1")])
        play(game, "H1")
        self.assertTrue(game.over)
        self.assertIs(game.winner, BLACK)
        self.assertEqual(game.result, "双方都无处可下，黑方 16 子，白方 0 子，黑方获胜")

    def test_undo_after_a_skip_gives_the_turn_back(self):
        game = OthelloGame(8)
        setup(game, SKIP_BLACK, SKIP_WHITE)
        memento, = play(game, "H8")
        game.restore(memento)
        self.assertIs(game.current, BLACK)
        self.assertEqual((game.board.count(BLACK), game.board.count(WHITE)), (10, 4))
        self.assertTrue(game.board.is_empty_at(at(game, "H8")))

    def test_full_board_with_equal_counts_is_a_draw(self):
        game = OthelloGame(8)
        # H8 空着，黑下 H8 只翻 G8 一个子，下完正好 32 比 32
        fixed_black, fixed_white = ("F8", "H7", "G7"), ("G8",)
        rest = [game.label(p) for p in game.board.points()
                if game.label(p) not in fixed_black + fixed_white + ("H8",)]
        setup(game, fixed_black + tuple(rest[:27]), fixed_white + tuple(rest[27:]))
        memento, = play(game, "H8")
        self.assertEqual(labels(game, memento.flipped), ["G8"])
        self.assertTrue(game.over)
        self.assertIsNone(game.winner)
        self.assertEqual(game.result, "棋盘已经下满，黑方 32 子，白方 32 子，平局")

    def test_restore_turns_stones_back(self):
        game = OthelloGame(8)
        first, second = play(game, "E3", "F3")
        game.restore(second)
        game.restore(first)
        fresh = OthelloGame(8)
        for p in game.board.points():
            self.assertIs(game.board.get(p), fresh.board.get(p))
        self.assertIs(game.current, BLACK)
        self.assertEqual(game.move_count, 0)

    def test_clone_is_independent(self):
        game = OthelloGame(8)
        copy = game.clone()
        play(copy, "E3")
        self.assertIs(copy.board.get(at(copy, "E4")), BLACK)
        self.assertIs(game.board.get(at(game, "E4")), WHITE)
        self.assertIs(game.current, BLACK)


class OthelloPlatformTest(unittest.TestCase):
    def setUp(self):
        self.p = GamePlatform()
        self.p.start("othello", 8)

    def place(self, text):
        return self.p.place(*coords.parse(text, 8))

    def test_messages(self):
        self.assertEqual(self.place("E3"), "黑方落子 E3，翻转白方 1 子，轮到白方")
        self.assertEqual(self.p.view.counts, {BLACK: 4, WHITE: 1})
        self.assertNotIn("pass", self.p.commands())

    def test_skip_is_reported(self):
        setup(self.p.game, SKIP_BLACK, SKIP_WHITE)
        self.assertEqual(self.place("H8"), "黑方落子 H8，翻转白方 2 子，白方无处可下，这一轮弃权，轮到黑方")
        self.assertEqual(self.place("H1"), "黑方落子 H1，翻转白方 2 子。棋局结束，双方都无处可下，黑方 16 子，白方 0 子，黑方获胜")
        self.assertEqual(self.p.state_name, "已结束")

    def test_legal_points_follow_the_turn(self):
        self.assertEqual(self.p.view.legal_points(), {(2, 3), (3, 2), (4, 5), (5, 4)})
        self.place("E3")
        self.assertEqual(len(self.p.view.legal_points()), 3)

    def test_save_and_load(self):
        folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, folder, ignore_errors=True)
        path = os.path.join(folder, "othello.sav")
        for text in ("E3", "F3", "G3"):
            self.place(text)
        self.p.save(path)
        other = GamePlatform()
        self.assertIn("黑白棋 8 路，共 3 手，轮到白方", other.load(path))
        for p in self.p.game.board.points():
            self.assertIs(other.game.board.get(p), self.p.game.board.get(p))

    def test_sizes(self):
        self.assertEqual(self.p.sizes("othello"), (8, 10, 12, 14, 16, 18))
        self.assertEqual(len(self.p.sizes("go")), 12)


if __name__ == "__main__":
    unittest.main()
