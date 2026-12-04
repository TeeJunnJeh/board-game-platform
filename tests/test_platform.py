import unittest

from gameplatform import coords
from gameplatform.errors import CommandNotAllowedError, IllegalMoveError, SettingError, UndoError
from gameplatform.platform import GamePlatform
from gameplatform.stone import BLACK, WHITE


def place(platform, text):
    return platform.place(*coords.parse(text, platform.view.size))


class IdleTest(unittest.TestCase):
    def test_only_start_and_load_before_a_game(self):
        p = GamePlatform()
        self.assertEqual(p.state_name, "未开始")
        self.assertEqual(p.commands(), ("start", "load", "replay", "ai", "guest", "login", "register", "records"))
        for action in (lambda: p.place(0, 0), p.pass_turn, p.undo, p.resign, p.restart, lambda: p.save("x.sav")):
            with self.assertRaises(CommandNotAllowedError):
                action()
        self.assertFalse(p.view.started)

    def test_bad_settings_keep_the_platform_idle(self):
        p = GamePlatform()
        for kind, size, options in [("gomoku", 7, {}), ("go", 20, {}), ("chess", 9, {}),
                                     ("gomoku", 9, {"scoring": "area"}), ("go", 9, {"scoring": "x"})]:
            with self.subTest(kind=kind, size=size, options=options):
                with self.assertRaises(SettingError):
                    p.start(kind, size, **options)
                self.assertEqual(p.state_name, "未开始")


class PlayingTest(unittest.TestCase):
    def setUp(self):
        self.p = GamePlatform()
        self.p.start("gomoku", 15)

    def test_messages_and_view(self):
        self.assertEqual(place(self.p, "H8"), "黑方落子 H8，轮到白方")
        view = self.p.view
        self.assertIs(view.stone_at(7, 7), BLACK)
        self.assertIs(view.current, WHITE)
        self.assertEqual(view.move_count, 1)
        self.assertEqual(view.last_move, "黑方 H8")
        self.assertEqual(view.title, "五子棋")

    def test_cannot_start_again_while_playing(self):
        with self.assertRaises(CommandNotAllowedError):
            self.p.start("go", 9)

    def test_gomoku_has_no_pass(self):
        self.assertNotIn("pass", self.p.commands())
        with self.assertRaises(IllegalMoveError):
            self.p.pass_turn()

    def test_illegal_place_changes_nothing(self):
        place(self.p, "H8")
        with self.assertRaises(IllegalMoveError):
            place(self.p, "H8")
        with self.assertRaises(IllegalMoveError):
            self.p.place(15, 0)
        self.assertIs(self.p.view.current, WHITE)
        self.assertEqual(self.p.view.move_count, 1)

    def test_restart_reuses_the_game(self):
        game = self.p.game
        place(self.p, "H8")
        self.assertIn("重新开始", self.p.restart())
        self.assertIs(self.p.game, game)
        self.assertEqual(self.p.view.move_count, 0)
        self.assertEqual(self.p.view.last_move, "")

    def test_undo_messages_and_limits(self):
        with self.assertRaises(UndoError):
            self.p.undo()
        place(self.p, "H8")
        self.assertEqual(self.p.undo(), "撤回黑方落在 H8 的子，黑方本局还可以悔棋 2 次")
        for _ in range(2):
            place(self.p, "H8")
            self.p.undo()
        place(self.p, "H8")
        with self.assertRaises(UndoError) as ctx:
            self.p.undo()
        self.assertIn("用完", str(ctx.exception))
        self.assertIs(self.p.view.stone_at(7, 7), BLACK)

    def test_resign_ends_the_game(self):
        place(self.p, "H8")
        self.assertIn("白方认输，黑方获胜", self.p.resign())
        self.assertEqual(self.p.state_name, "已结束")
        for action in (lambda: place(self.p, "A1"), self.p.undo, self.p.resign):
            with self.assertRaises(CommandNotAllowedError):
                action()
        self.assertEqual(self.p.commands(), ("start", "restart", "save", "load", "replay", "ai", "guest", "login", "register", "records"))

    def test_five_in_a_row_through_the_platform(self):
        for b, w in zip(["A1", "B1", "C1", "D1"], ["A2", "B2", "C2", "D2"]):
            place(self.p, b)
            place(self.p, w)
        text = place(self.p, "E1")
        self.assertIn("棋局结束，黑方连成五子，黑方获胜", text)
        self.assertEqual(self.p.state_name, "已结束")

    def test_new_game_after_the_end(self):
        self.p.resign()
        self.assertIn("开始围棋，9 路棋盘，数目法", self.p.start("go", 9, scoring="territory"))
        self.assertEqual(self.p.state_name, "对局中")
        self.assertEqual(self.p.view.rule_name, "数目法")


class GoPlatformTest(unittest.TestCase):
    def test_capture_message_and_two_passes(self):
        p = GamePlatform()
        p.start("go", 9)
        for text in ["D5", "E5", "F5", "J9", "E6", "J8"]:
            place(p, text)
        self.assertEqual(place(p, "E4"), "黑方落子 E4，提掉白方 1 子，轮到白方")
        self.assertEqual(p.view.captures[BLACK], 1)
        self.assertIn("pass", p.commands())
        self.assertEqual(p.pass_turn(), "白方虚着，轮到黑方。黑方如果也虚着，棋局就结束并计分")
        text = p.pass_turn()
        self.assertIn("双方连续虚着", text)
        self.assertIn("数子法计分", text)
        self.assertEqual(p.state_name, "已结束")

    def test_pass_reminder_after_undo(self):
        p = GamePlatform()
        p.start("go", 9)
        self.assertIn("白方如果也虚着", p.pass_turn())
        self.assertNotIn("如果也虚着", place(p, "E5"))       # 落子后连续虚着清零
        # 白方撤回 E5 后又回到黑方刚虚着的局面，再提醒一次
        self.assertIn("白方如果也虚着", p.undo())


if __name__ == "__main__":
    unittest.main()
