import json
import os
import shutil
import tempfile
import unittest

from gameplatform import coords
from gameplatform.errors import CommandNotAllowedError, IllegalMoveError, StorageError
from gameplatform.platform import GamePlatform
from gameplatform.stone import BLACK, WHITE


def place(platform, text):
    return platform.place(*coords.parse(text, platform.view.size))


def snapshot(platform):
    """把平台当前看得到的全部信息收集起来，用来比较存档前后是否一样"""
    v = platform.view
    cells = tuple(v.stone_at(r, c) for r in range(v.size) for c in range(v.size))
    return (v.title, v.size, v.rule_name, cells, v.current, v.move_count, v.over, v.result,
            v.last_move, v.undo_left(BLACK), v.undo_left(WHITE), v.state_name,
            None if v.captures is None else dict(v.captures), v.passes)


class StorageTest(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.mkdtemp()
        self.path = os.path.join(self.folder, "game.sav")

    def tearDown(self):
        shutil.rmtree(self.folder, ignore_errors=True)

    def write(self, data):
        with open(self.path, "w", encoding="utf-8") as f:
            f.write(data if isinstance(data, str) else json.dumps(data))

    def go_game(self):
        p = GamePlatform()
        p.start("go", 9, scoring="territory")
        for text in ["D6", "E6", "C5", "F5", "D4", "E4", "J1", "D5", "E5"]:
            place(p, text)                          # 最后一手黑提一子形成劫
        p.pass_turn()
        place(p, "J9")
        p.undo()                                    # 黑悔一次
        return p

    def test_round_trip_go(self):
        p = self.go_game()
        before = snapshot(p)
        ko = p.game.ko_point
        p.save(self.path)
        q = GamePlatform()
        self.assertIn("已读取", q.load(self.path))
        self.assertEqual(snapshot(q), before)
        self.assertEqual(q.game.ko_point, ko)
        self.assertEqual(q.view.undo_left(BLACK), 2)
        q.undo()                                    # 读档后还能接着悔棋
        self.assertEqual(q.view.move_count, before[5] - 1)

    def test_round_trip_keeps_the_ko(self):
        p = GamePlatform()
        p.start("go", 9)
        for text in ["D6", "E6", "C5", "F5", "D4", "E4", "J1", "D5", "E5"]:
            place(p, text)
        self.assertIsNotNone(p.game.ko_point)
        p.save(self.path)
        q = GamePlatform()
        q.load(self.path)
        self.assertEqual(q.game.ko_point, p.game.ko_point)
        with self.assertRaises(IllegalMoveError) as ctx:
            place(q, "D5")                          # 读档后白方仍然不能马上提回
        self.assertIn("打劫", str(ctx.exception))

    def test_round_trip_finished_gomoku(self):
        p = GamePlatform()
        p.start("gomoku", 10)
        place(p, "E5")
        p.resign()
        p.save(self.path)
        q = GamePlatform()
        q.load(self.path)
        self.assertEqual(snapshot(q), snapshot(p))
        self.assertEqual(q.state_name, "已结束")

    def test_load_replaces_a_running_game(self):
        p = self.go_game()
        p.save(self.path)
        q = GamePlatform()
        q.start("gomoku", 15)
        place(q, "H8")
        q.load(self.path)
        self.assertEqual(q.view.title, "围棋")

    def test_cannot_save_before_a_game(self):
        with self.assertRaises(CommandNotAllowedError):
            GamePlatform().save(self.path)

    def test_save_to_missing_folder(self):
        p = self.go_game()
        with self.assertRaises(StorageError) as ctx:
            p.save(os.path.join(self.folder, "没有这个文件夹", "a.sav"))
        self.assertIn("文件夹不存在", str(ctx.exception))

    def test_save_will_not_overwrite_other_files(self):
        p = self.go_game()
        other = os.path.join(self.folder, "main.py")
        for content in (b"print('hello')\n", b'{"format": "something else"}', b"\xff\xfe\x00binary"):
            with self.subTest(content=content):
                with open(other, "wb") as f:
                    f.write(content)
                with self.assertRaises(StorageError) as ctx:
                    p.save(other)
                self.assertIn("不是本平台的存档", str(ctx.exception))
                with open(other, "rb") as f:
                    self.assertEqual(f.read(), content)
        self.assertEqual(sorted(os.listdir(self.folder)), ["main.py"])

    def test_overwriting_an_old_save_is_reported(self):
        p = self.go_game()
        first = p.save(self.path)
        self.assertIn(os.path.abspath(self.path), first)
        self.assertNotIn("覆盖", first)
        place(p, "A1")
        self.assertIn("覆盖了原来的存档", p.save(self.path))
        self.assertEqual(os.listdir(self.folder), ["game.sav"])     # 没有留下临时文件
        q = GamePlatform()
        q.load(self.path)
        self.assertEqual(snapshot(q), snapshot(p))

    def test_folder_is_not_a_save(self):
        p = self.go_game()
        for action in (p.save, p.load):
            with self.subTest(action=action.__name__):
                with self.assertRaises(StorageError) as ctx:
                    action(self.folder)
                self.assertIn("这是一个文件夹", str(ctx.exception))
        self.assertEqual(os.listdir(self.folder), [])

    @unittest.skipUnless(os.name == "nt", "只有 Windows 不允许文件名里有 < 和 ?")
    def test_bad_file_name_gets_a_chinese_reason(self):
        p = self.go_game()
        for name in ("a<b.sav", "what?.sav"):
            with self.subTest(name=name):
                with self.assertRaises(StorageError) as ctx:
                    p.save(os.path.join(self.folder, name))
                self.assertIn("不允许的字符", str(ctx.exception))
        self.assertEqual(os.listdir(self.folder), [])

    def test_bad_files_leave_the_current_game_alone(self):
        good = {"format": "board-game-platform", "version": 1, "game": "gomoku", "size": 9,
                "options": {}, "moves": [["B", "E5"], ["W", "E6"]], "undo_used": {"B": 0, "W": 0}}
        cases = {
            "不是 JSON": "这不是存档",
            "缺少格式标记": dict(good, format="x"),
            "版本不对": dict(good, version=99),
            "游戏类型未知": dict(good, game="chess"),
            "棋盘太大": dict(good, size=25),
            "棋盘大小是小数": dict(good, size=9.5),
            "设置不认识": dict(good, options={"scoring": "area"}),
            "着法格式错": dict(good, moves=[["B", 5]]),
            "坐标越界": dict(good, moves=[["B", "K1"]]),
            "下在已有子的点": dict(good, moves=[["B", "E5"], ["W", "E5"]]),
            "轮次不对": dict(good, moves=[["B", "E5"], ["B", "E6"]]),
            "认输后还有着法": dict(good, moves=[["B", "resign"], ["W", "E5"]]),
            "五子棋虚着": dict(good, moves=[["B", "pass"]]),
            "悔棋次数超限": dict(good, undo_used={"B": 9, "W": 0}),
        }
        p = GamePlatform()
        p.start("go", 9)
        place(p, "C3")
        game, before = p.game, snapshot(p)
        for name, data in cases.items():
            with self.subTest(name):
                self.write(data)
                with self.assertRaises(StorageError):
                    p.load(self.path)
                self.assertIs(p.game, game)
                self.assertEqual(snapshot(p), before)
        with self.assertRaises(StorageError) as ctx:
            p.load(os.path.join(self.folder, "nothing.sav"))
        self.assertIn("找不到", str(ctx.exception))

    def test_error_message_names_the_step(self):
        self.write({"format": "board-game-platform", "version": 1, "game": "gomoku", "size": 9,
                    "options": {}, "moves": [["B", "E5"], ["W", "E5"]], "undo_used": {}})
        with self.assertRaises(StorageError) as ctx:
            GamePlatform().load(self.path)
        self.assertIn("第 2 步 E5", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
