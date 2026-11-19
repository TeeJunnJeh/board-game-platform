import os
import shutil
import tempfile
import unittest

from client.commands import Command, CommandParser, InputError
from client.console import ConsoleClient
from gameplatform.stone import BLACK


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
        self.assertIn("  5 . . . . X . . . .  5", text)
        self.assertIn("五子棋 9 路", text)
        self.assertIn("上一手 黑方 E5", text)
        self.assertIn("现在可以用的指令（对局中）", text)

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


if __name__ == "__main__":
    unittest.main()
