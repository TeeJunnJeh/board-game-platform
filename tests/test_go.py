import unittest

from gameplatform import coords
from gameplatform.errors import IllegalMoveError, SettingError
from gameplatform.games.go import GoGame
from gameplatform.games.scoring import AreaScoring, TerritoryScoring
from gameplatform.stone import BLACK, WHITE


def at(game, text):
    return game.board.point(*coords.parse(text, game.size))


def setup(game, black=(), white=(), to_move=BLACK):
    """直接摆出局面，用来测试规则，不经过轮流落子"""
    for text in black:
        game.board.put(at(game, text), BLACK)
    for text in white:
        game.board.put(at(game, text), WHITE)
    game.current = to_move


class CaptureTest(unittest.TestCase):
    def test_capture_one_stone(self):
        game = GoGame(9)
        setup(game, black=["D5", "F5", "E6"], white=["E5"])
        memento = game.play(at(game, "E4"))
        self.assertTrue(game.board.is_empty_at(at(game, "E5")))
        self.assertEqual(memento.captured, (at(game, "E5"),))
        self.assertEqual(game.captures[BLACK], 1)

    def test_capture_a_group_in_the_corner(self):
        game = GoGame(9)
        setup(game, black=["C1", "C2"], white=["A1", "B1", "A2", "B2"], to_move=BLACK)
        game.play(at(game, "A3"))
        self.assertEqual(game.captures[BLACK], 0)
        game.current = BLACK
        game.play(at(game, "B3"))
        self.assertEqual(game.captures[BLACK], 4)
        self.assertEqual(game.board.count(WHITE), 0)

    def test_suicide_is_illegal(self):
        game = GoGame(9)
        setup(game, white=["D5", "F5", "E6", "E4"], to_move=BLACK)
        with self.assertRaises(IllegalMoveError) as ctx:
            game.play(at(game, "E5"))
        self.assertIn("禁着点", str(ctx.exception))
        self.assertTrue(game.board.is_empty_at(at(game, "E5")))
        self.assertIs(game.current, BLACK)
        self.assertEqual(game.move_count, 0)

    def test_filling_last_liberty_is_fine_if_it_captures(self):
        # 黑下 B1 时自己也没气，但先提掉了 A1 的白子，所以合法
        game = GoGame(9)
        setup(game, black=["A2", "C1", "B2"], white=["A1"], to_move=BLACK)
        game.play(at(game, "B1"))
        self.assertTrue(game.board.is_empty_at(at(game, "A1")))
        self.assertIs(game.board.get(at(game, "B1")), BLACK)


class KoTest(unittest.TestCase):
    def ko_position(self):
        game = GoGame(9)
        setup(game, black=["D6", "C5", "D4"], white=["E6", "E4", "F5", "D5"], to_move=BLACK)
        return game

    def test_immediate_recapture_is_forbidden(self):
        game = self.ko_position()
        memento = game.play(at(game, "E5"))             # 黑提掉 D5 的白子
        self.assertEqual(memento.captured, (at(game, "D5"),))
        self.assertEqual(game.ko_point, at(game, "D5"))
        with self.assertRaises(IllegalMoveError) as ctx:
            game.play(at(game, "D5"))
        self.assertIn("打劫", str(ctx.exception))

    def test_recapture_after_a_move_elsewhere(self):
        game = self.ko_position()
        game.play(at(game, "E5"))
        game.play(at(game, "J9"))                        # 白在别处找劫
        game.play(at(game, "J1"))                        # 黑应一手
        game.play(at(game, "D5"))                        # 白现在可以提回
        self.assertTrue(game.board.is_empty_at(at(game, "E5")))

    def test_capturing_two_stones_is_not_ko(self):
        game = GoGame(9)
        setup(game, black=["A3", "B2", "C1"], white=["A2", "B1"], to_move=BLACK)
        game.play(at(game, "A1"))
        self.assertIsNone(game.ko_point)


class EndAndScoreTest(unittest.TestCase):
    def wall_position(self, rule):
        # 黑子占满 E 列，白子占满 F 列：黑地 A 到 D 列 36 点，白地 G 到 J 列 27 点
        game = GoGame(9, scoring=rule)
        setup(game, black=["E{}".format(n) for n in range(1, 10)],
              white=["F{}".format(n) for n in range(1, 10)])
        return game

    def test_two_passes_end_with_area_scoring(self):
        game = self.wall_position("area")
        game.pass_turn()
        self.assertFalse(game.over)
        game.pass_turn()
        self.assertTrue(game.over)
        self.assertEqual(AreaScoring().score(game), (45, 43.5))
        self.assertIs(game.winner, BLACK)
        self.assertIn("黑方胜 1.5", game.result)

    def test_territory_scoring(self):
        game = self.wall_position("territory")
        game.captures[WHITE] = 2
        self.assertEqual(TerritoryScoring().score(game), (36, 35.5))

    def test_neutral_points_belong_to_nobody(self):
        game = GoGame(9)
        setup(game, black=["A1"], white=["C1"])
        land = AreaScoring.territory(game.board)
        self.assertEqual(land[BLACK], 0)                 # 空点同时挨着黑白两色
        self.assertEqual(land[WHITE], 0)

    def test_one_pass_warns_before_the_game_ends(self):
        game = GoGame(9)
        self.assertEqual(game.notice(), "")
        game.pass_turn()
        self.assertEqual(game.notice(), "白方如果也虚着，棋局就结束并计分")
        game.play(at(game, "E5"))                        # 落子后连续虚着清零，不再提醒
        self.assertEqual(game.notice(), "")
        game.pass_turn()
        game.pass_turn()
        self.assertTrue(game.over)
        self.assertEqual(game.notice(), "")

    def test_a_move_resets_the_pass_count(self):
        game = GoGame(9)
        game.pass_turn()
        game.play(at(game, "E5"))
        game.pass_turn()
        self.assertFalse(game.over)
        self.assertEqual(game.passes, 1)

    def test_no_legal_move_ends_the_game(self):
        # 黑子铺满 8 路棋盘，只留 A1、H1 两个眼和 D5；黑下 D5 后白方无处可下
        game = GoGame(8)
        keep = {at(game, "A1"), at(game, "H1"), at(game, "D5")}
        for p in game.board.points():
            if p not in keep:
                game.board.put(p, BLACK)
        game.play(at(game, "D5"))
        self.assertTrue(game.over)
        self.assertIn("白方已经无处可下", game.result)
        self.assertIs(game.winner, BLACK)

    def test_unknown_scoring_rule(self):
        with self.assertRaises(SettingError):
            GoGame(9, scoring="random")


class RestoreTest(unittest.TestCase):
    def test_undo_puts_captured_stones_back(self):
        game = GoGame(9)
        setup(game, black=["D5", "F5", "E6"], white=["E5"])
        memento = game.play(at(game, "E4"))
        game.restore(memento)
        self.assertIs(game.board.get(at(game, "E5")), WHITE)
        self.assertTrue(game.board.is_empty_at(at(game, "E4")))
        self.assertEqual(game.captures[BLACK], 0)
        self.assertIs(game.current, BLACK)

    def test_undo_restores_ko_and_passes(self):
        game = GoGame(9)
        setup(game, black=["D6", "C5", "D4"], white=["E6", "E4", "F5", "D5"])
        game.play(at(game, "E5"))
        memento = game.pass_turn()
        self.assertIsNone(game.ko_point)
        game.restore(memento)
        self.assertEqual(game.ko_point, at(game, "D5"))
        self.assertEqual(game.passes, 0)

    def test_undo_after_two_passes_reopens_the_game(self):
        game = GoGame(9)
        game.pass_turn()
        second = game.pass_turn()
        self.assertTrue(game.over)
        game.restore(second)
        self.assertFalse(game.over)
        self.assertEqual(game.passes, 1)


if __name__ == "__main__":
    unittest.main()
