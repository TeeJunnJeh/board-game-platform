import os
import random
import shutil
import tempfile
import unittest

from client.commands import Command, CommandParser, InputError
from client.console import ConsoleClient
from client.session import Session
from client.view import SIDE_WIDTH, StatusPanel, display_width, wrap
from gameplatform.platform import GamePlatform
from gameplatform.stone import BLACK, WHITE


class ParserTest(unittest.TestCase):
    def setUp(self):
        self.parser = CommandParser()

    def test_english_and_chinese_names(self):
        self.assertEqual(self.parser.parse("start go 9"), Command("start", ("go", 9, None)))
        self.assertEqual(self.parser.parse("开始 围棋 13 数目"), Command("start", ("go", 13, "territory")))
        self.assertEqual(self.parser.parse("START Gomoku"), Command("start", ("gomoku", 15, None)))
        self.assertEqual(self.parser.parse("悔棋"), Command("undo"))
        self.assertEqual(self.parser.parse("认输"), Command("resign"))
        self.assertEqual(self.parser.parse("虚着"), Command("pass"))

    def test_bare_coordinate_is_a_move(self):
        self.assertEqual(self.parser.parse("d4"), Command("move", ("d4",)))
        self.assertEqual(self.parser.parse("move Q16"), Command("move", ("Q16",)))

    def test_file_names_may_have_spaces(self):
        self.assertEqual(self.parser.parse("save my game.sav"), Command("save", ("my game.sav",)))

    def test_full_width_input_and_tabs(self):
        self.assertEqual(self.parser.parse("开始　围棋　９"), Command("start", ("go", 9, None)))
        self.assertEqual(self.parser.parse("ｄ４"), Command("move", ("d4",)))
        self.assertEqual(self.parser.parse("ｍｏｖｅ　Ｑ１６"), Command("move", ("Q16",)))
        self.assertEqual(self.parser.parse("start\tgo\t9"), Command("start", ("go", 9, None)))
        self.assertEqual(self.parser.parse("提示　ｏｆｆ"), Command("hint", (False,)))

    def test_board_size_forms(self):
        for text in ("9", "9路", "9 路", "9*9", "9x9", "9X9", "9×9", "９＊９"):
            with self.subTest(text=text):
                self.assertEqual(self.parser.parse("start go " + text), Command("start", ("go", 9, None)))
        self.assertEqual(self.parser.parse("开始 围棋 13路 数目"), Command("start", ("go", 13, "territory")))
        # 写法对、范围不对的，交给后端判断
        self.assertEqual(self.parser.parse("start go 25*25"), Command("start", ("go", 25, None)))

    def test_file_names_keep_their_own_characters(self):
        self.assertEqual(self.parser.parse('save "my game.sav"'), Command("save", ("my game.sav",)))
        self.assertEqual(self.parser.parse("load 'a.sav'"), Command("load", ("a.sav",)))
        self.assertEqual(self.parser.parse("保存　存档１.sav"), Command("save", ("存档１.sav",)))
        self.assertEqual(self.parser.parse("save it's.sav"), Command("save", ("it's.sav",)))

    def test_hint_switch(self):
        self.assertEqual(self.parser.parse("hint"), Command("hint", (None,)))
        self.assertEqual(self.parser.parse("hint off"), Command("hint", (False,)))
        self.assertEqual(self.parser.parse("提示 显示"), Command("hint", (True,)))

    def test_bad_input(self):
        for line in ["", "   ", "hello", "start", "start chess 9", "start go nine", "start gomoku 15 area",
                     "start go 9 random", "start go 9 area extra", "undo now", "move", "move D4 E5",
                     "save", "hint maybe", "ZZ999", "start go 9*13", "start go 9*", "start go x9",
                     "save \"\"", "D4 E5"]:
            with self.subTest(line=line):
                with self.assertRaises(InputError):
                    self.parser.parse(line)


class WrapTest(unittest.TestCase):
    def test_breaks_after_punctuation_and_keeps_every_character(self):
        text = "双方连续虚着，白方获胜。数子法计分，黑方 1，白方 8.5（含贴目 7.5），白方胜 7.5"
        lines = wrap(text, 29)
        self.assertEqual("".join(lines), text)
        self.assertTrue(all(display_width(line) <= 29 for line in lines))
        self.assertTrue(lines[0].endswith("。"))

    def test_long_piece_is_cut(self):
        lines = wrap("一" * 40, 10)
        self.assertEqual(lines, ["一" * 5] * 8)


class SessionTest(unittest.TestCase):
    """会话不依赖控制台，图形界面用的也是它"""

    def test_commands_run_without_a_console(self):
        session = Session()
        session.execute(Command("move", ("D4",)))
        self.assertTrue(session.last_failed)
        self.assertIn("还没有开始游戏", session.message)
        self.assertIn("开始围棋", session.execute(Command("start", ("go", 9, "territory"))))
        self.assertFalse(session.last_failed)
        self.assertEqual(session.platform.view.rule_name, "数目法")
        self.assertEqual(session.execute(Command("move", ("E5",))), "黑方落子 E5，轮到白方")

    def test_unsaved_changes_are_tracked(self):
        session = Session()
        session.execute(Command("start", ("gomoku", 9, None)))
        self.assertFalse(session.unsaved)               # 一手没下，没有可丢的
        session.execute(Command("move", ("E5",)))
        self.assertTrue(session.unsaved)
        changes = session.changes
        session.execute(Command("move", ("E5",)))       # 落子失败不算改动
        self.assertEqual(session.changes, changes)
        folder = tempfile.mkdtemp()
        try:
            session.execute(Command("save", (os.path.join(folder, "a.sav"),)))
            self.assertFalse(session.unsaved)
        finally:
            shutil.rmtree(folder, ignore_errors=True)

    def test_hint_switch(self):
        session = Session()
        self.assertIn("输入 hint 可以重新显示", session.execute(Command("hint", (None,))))
        self.assertFalse(session.show_hints)
        session.execute(Command("hint", (None,)))
        self.assertTrue(session.show_hints)


class ClientTest(unittest.TestCase):
    def setUp(self):
        self.client = ConsoleClient(read=None, write=None)

    def run_lines(self, *lines):
        return [self.client.handle(line) for line in lines]

    def test_every_command_gets_feedback(self):
        replies = self.run_lines("hello", "D4", "start go 9", "E5", "E5", "pass", "undo", "resign", "D4")
        self.assertTrue(all(replies))
        self.assertTrue(self.client.last_failed)            # 最后一句在棋局结束后落子
        self.assertIn("已经结束", replies[-1])
        self.assertIn("已经有棋子", replies[4])

    def test_screen_shows_board_and_status(self):
        self.run_lines("start gomoku 9", "E5")
        text = self.client.screen_text()
        self.assertIn("  5 . . . .(X). . . .  5", text)
        self.assertIn("五子棋 9 路", text)
        self.assertIn("上一手 黑方 E5", text)
        self.assertIn("现在可以用的指令（对局中）", text)

    def board_row(self, number):
        """取出棋盘的一行，去掉右边信息栏的内容"""
        size = self.client.platform.view.size
        for line in self.client.screen_text().split("\n"):
            if line.startswith("{:>3}".format(number)):
                return line[:3 + 2 * size + 2 + len(str(number))]     # 行号、每格两列、末尾空格和行号

    def test_last_move_is_marked(self):
        self.run_lines("start go 9", "E5", "D5")
        self.assertEqual(self.board_row(5), "  5 . . .(O)X . . . .  5")
        self.run_lines("pass")                          # 虚着没有位置，不标
        self.assertEqual(self.board_row(5), "  5 . . . O X . . . .  5")
        self.run_lines("undo")                          # 撤回后标记回到上一手
        self.assertEqual(self.board_row(5), "  5 . . .(O)X . . . .  5")
        self.run_lines("A1")
        self.assertEqual(self.board_row(1), "  1(X). . . . . . . .  1")
        self.run_lines("J1")
        self.assertEqual(self.board_row(1), "  1 X . . . . . . .(O) 1")

    def test_19_board_fits_a_default_console(self):
        # Windows 终端默认 120 列 30 行，这里按更严的 80 列算
        for lines in (["start go 19"], ["start go 19", "hint"], ["start go 19 territory", "pass", "pass"],
                      ["start gomoku 19"], ["load 不存在.sav"]):
            with self.subTest(lines=lines):
                self.client = ConsoleClient(read=None, write=None)
                self.run_lines(*lines)
                screen = self.client.screen_text().split("\n")
                self.assertLessEqual(len(screen) + 1, 30)      # 再加一行输入
                self.assertLessEqual(max(map(display_width, screen)), 80)

    def test_long_result_is_wrapped_in_the_side_panel(self):
        self.run_lines("start go 9", "E5", "pass", "pass")
        view = self.client.platform.view
        lines = StatusPanel(view).render()
        start = next(i for i, line in enumerate(lines) if line.startswith("结果 "))
        shown = [lines[start][len("结果 "):]] + [line.lstrip() for line in lines[start + 1:]]
        self.assertGreater(len(shown), 1)
        self.assertEqual("".join(shown), view.result)
        self.assertTrue(all(display_width(line) <= SIDE_WIDTH for line in lines))
        self.assertIn("结果 双方连续虚着", self.client.screen_text())

    def test_hints_can_be_hidden_and_shown(self):
        self.run_lines("start gomoku 9", "hint")
        self.assertNotIn("现在可以用的指令", self.client.screen_text())
        self.assertIn("输入 hint 重新显示", self.client.screen_text())
        self.run_lines("hint on")
        self.assertIn("现在可以用的指令", self.client.screen_text())

    def test_screen_is_rebuilt_only_when_layout_changes(self):
        self.client.screen_text()
        first = self.client._screen
        self.run_lines("start gomoku 9")
        self.client.screen_text()
        second = self.client._screen
        self.assertIsNot(first, second)
        self.run_lines("E5", "D4")
        self.client.screen_text()
        self.assertIs(self.client._screen, second)

    def test_gomoku_win_through_the_client(self):
        self.run_lines("start 五子棋 9", "A1", "A2", "B1", "B2", "C1", "C2", "D1", "D2")
        reply = self.client.handle("E1")
        self.assertIn("黑方连成五子，黑方获胜", reply)
        self.assertIn("结果 黑方连成五子", self.client.screen_text())

    def test_save_and_load(self):
        folder = tempfile.mkdtemp()
        try:
            path = os.path.join(folder, "a game.sav")
            self.run_lines("start go 9", "E5", "D5", "save " + path, "restart")
            self.assertEqual(self.client.platform.view.move_count, 0)
            reply = self.client.handle("load " + path)
            self.assertIn("共 2 手", reply)
            self.assertIs(self.client.platform.view.stone_at(4, 4), BLACK)
        finally:
            shutil.rmtree(folder, ignore_errors=True)

    def test_help_lists_all_commands(self):
        text = self.client.handle("help")
        for word in ("start", "restart", "move", "pass", "undo", "resign", "save", "load", "hint", "quit"):
            self.assertIn(word, text)

    def test_quit_asks_once_when_the_game_is_not_saved(self):
        self.run_lines("start go 9", "E5")
        self.assertIn("还没有保存", self.client.handle("quit"))
        self.assertTrue(self.client.running)
        self.run_lines("help")                          # 中间看看帮助不算改动
        self.assertEqual(self.client.handle("quit"), "已退出平台，再见")
        self.assertFalse(self.client.running)

    def test_new_moves_after_the_warning_ask_again(self):
        self.run_lines("start go 9", "E5", "quit", "D5")
        self.assertIn("还没有保存", self.client.handle("quit"))
        self.assertTrue(self.client.running)

    def test_no_question_when_nothing_would_be_lost(self):
        folder = tempfile.mkdtemp()
        try:
            for lines in (["start go 9"], ["start go 9", "E5", "undo"], ["start go 9", "E5", "restart"],
                          ["start go 9", "E5", "save " + os.path.join(folder, "a.sav")],
                          ["load " + os.path.join(folder, "a.sav")]):
                with self.subTest(lines=lines):
                    self.client = ConsoleClient(read=None, write=None)
                    self.run_lines(*lines)
                    self.assertEqual(self.client.handle("quit"), "已退出平台，再见")
        finally:
            shutil.rmtree(folder, ignore_errors=True)

    def test_run_stops_on_quit_and_on_end_of_input(self):
        out = []
        lines = iter(["start go 9", "quit"])
        ConsoleClient(read=lambda prompt: next(lines), write=out.append).run()
        self.assertIn("已退出平台，再见", out[-1])
        out.clear()

        def no_more(prompt):
            raise EOFError

        ConsoleClient(read=no_more, write=out.append).run()
        self.assertIn("输入结束", out[-1])


class AiClientTest(unittest.TestCase):
    def setUp(self):
        self.client = ConsoleClient(platform=GamePlatform(rng=random.Random(2)), read=None, write=None, delay=0)

    def test_parse_seat_commands(self):
        parser = CommandParser()
        self.assertEqual(parser.parse("ai 白 2"), Command("ai", (WHITE, 2)))
        self.assertEqual(parser.parse("电脑 black 一级"), Command("ai", (BLACK, 1)))
        self.assertEqual(parser.parse("guest 黑方"), Command("guest", (BLACK,)))
        self.assertEqual(parser.parse("继续"), Command("continue"))
        for line in ("ai 白", "ai 红 2", "ai 白 x", "guest", "guest 黑 白", "continue now"):
            with self.subTest(line=line):
                with self.assertRaises(InputError):
                    parser.parse(line)

    def test_ai_replies_right_after_the_human(self):
        self.client.handle("ai 白 2")
        self.assertIn("现在的对弈双方 黑方 游客，白方 AI（二级）", self.client.screen_text())
        self.client.handle("start gomoku 9")
        reply = self.client.handle("E5")
        first, second = reply.split("\n")
        self.assertEqual(first, "黑方落子 E5，轮到白方")
        self.assertTrue(second.startswith("白方落子 "))
        self.assertEqual(self.client.platform.view.move_count, 2)
        self.assertIn("O 白方 AI（二级）", self.client.screen_text())

    def test_ai_moves_first_when_it_has_black(self):
        self.client.handle("ai 黑 1")
        reply = self.client.handle("start othello 8")
        self.assertTrue(reply.startswith("开始黑白棋，8 路棋盘，黑方先走\n黑方落子 "))
        self.assertIs(self.client.platform.view.current, WHITE)

    def test_two_ais_play_on_their_own(self):
        out = []
        lines = iter(["ai 黑 2", "ai 白 1", "start gomoku 9", "quit", "quit"])
        client = ConsoleClient(platform=GamePlatform(rng=random.Random(4)), read=lambda prompt: next(lines),
                               write=out.append, delay=0)
        client.run()
        self.assertTrue(client.platform.view.over)
        self.assertGreater(len(out), client.platform.view.move_count)      # 每一步都显示了一次棋盘
        self.assertIn("黑方获胜", out[-3])

    def test_pause_and_continue(self):
        self.client.handle("ai 黑 1")
        self.client.handle("ai 白 1")
        self.client.handle("start gomoku 9")             # 双方都是 AI 时，控制台不在 handle 里替 AI 下
        self.assertTrue(self.client.autoplay)
        self.client.paused = True
        self.assertFalse(self.client.autoplay)
        self.assertIn("continue", self.client.screen_text())
        self.assertEqual(self.client.handle("continue"), "AI 接着往下走")
        self.assertTrue(self.client.autoplay)
        self.client.handle("continue")
        self.assertTrue(self.client.last_failed)        # 没暂停时不需要继续
        self.assertTrue(self.client.handle("undo").startswith("双方都是 AI"))


if __name__ == "__main__":
    unittest.main()
