import json
import os
import random
import shutil
import tempfile
import unittest

from client.console import ConsoleClient
from gameplatform import coords
from gameplatform.accounts import AccountStore
from gameplatform.errors import CommandNotAllowedError, StorageError
from gameplatform.platform import GamePlatform
from gameplatform.stone import BLACK, WHITE


class ReplayTest(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.folder, ignore_errors=True)
        self.store = AccountStore(os.path.join(self.folder, "accounts.json"))
        self.store.register("alice", "1234")
        self.p = GamePlatform(accounts=self.store, rng=random.Random(1))
        self.path = os.path.join(self.folder, "对局.sav")

    def place(self, text):
        return self.p.place(*coords.parse(text, self.p.view.size))

    def play_and_save(self):
        """alice 执黑和游客下围棋，下了六手，黑方虚着一次，白方认输，然后保存"""
        self.p.login(BLACK, "alice", "1234")
        self.p.start("go", 9)
        for black, white in (("C3", "G7"), ("D4", "G6"), ("E5", "H8")):
            self.place(black)
            self.place(white)
        self.p.pass_turn()
        self.p.resign()
        return self.p.save(self.path)

    def test_save_records_players_and_links_the_replay(self):
        text = self.play_and_save()
        self.assertIn("已记到 alice 的录像列表里", text)
        with open(self.path, encoding="utf-8") as f:
            data = json.load(f)
        self.assertEqual(data["version"], 2)
        self.assertEqual(data["players"], {"B": {"type": "user", "name": "alice"}, "W": {"type": "guest"}})
        self.assertEqual(data["moves"][-2:], [["B", "pass"], ["W", "resign"]])
        self.assertEqual(self.store.replays("alice"), [os.path.abspath(self.path)])
        self.assertIn(os.path.abspath(self.path), self.p.records())

    def test_step_through_a_saved_game(self):
        self.play_and_save()
        other = GamePlatform(accounts=self.store)
        text = other.replay(self.path)
        self.assertIn("围棋 9 路，共 8 步", text)
        view = other.view
        self.assertEqual(view.state_name, "回放中")
        self.assertEqual(view.replay_progress, (0, 8))
        self.assertEqual(view.player(BLACK).name, "alice")             # 显示存档里的人，不是现在坐着的人
        self.assertIsNone(view.stone_at(*coords.parse("C3", 9)))
        self.assertEqual(other.step_forward(), "第 1 步，黑方落子 C3")
        self.assertIs(view.stone_at(*coords.parse("C3", 9)), BLACK)
        self.assertEqual(view.last_move, "黑方 C3")
        self.assertEqual(other.step_back(), "退回到开局")
        self.assertIsNone(view.stone_at(*coords.parse("C3", 9)))
        with self.assertRaises(CommandNotAllowedError):
            other.step_back()
        self.assertEqual(other.jump(8), "跳到第 8 步，白方认输。棋局结束，白方认输，黑方获胜")
        with self.assertRaises(CommandNotAllowedError):
            other.step_forward()
        self.assertEqual(other.jump(6), "跳到第 6 步，白方落子 H8")
        self.assertEqual(view.replay_progress, (6, 8))
        self.assertEqual(view.move_count, 6)            # 退过认输那一步，手数不能多减
        self.assertIs(view.current, BLACK)
        self.assertFalse(view.over)
        for action in (lambda: other.place(0, 0), other.undo, lambda: other.save(self.path)):
            with self.assertRaises(CommandNotAllowedError):
                action()
        self.assertEqual(other.stop_replay(), "已结束回放")
        self.assertFalse(view.started)
        self.assertEqual(other.state_name, "未开始")

    def test_replay_checks_every_step_first(self):
        with open(self.path, "w", encoding="utf-8") as f:
            json.dump({"format": "board-game-platform", "version": 2, "game": "gomoku", "size": 9,
                       "moves": [["B", "E5"], ["W", "E5"]]}, f)
        with self.assertRaises(StorageError):
            self.p.replay(self.path)
        self.assertEqual(self.p.state_name, "未开始")

    def test_phase_one_saves_still_load_and_replay(self):
        with open(self.path, "w", encoding="utf-8") as f:
            json.dump({"format": "board-game-platform", "version": 1, "game": "gomoku", "size": 9,
                       "options": {}, "moves": [["B", "E5"], ["W", "D4"]], "undo_used": {"B": 0, "W": 0}}, f)
        self.assertIn("共 2 手", self.p.load(self.path))
        self.assertIn("共 2 步", self.p.replay(self.path))
        self.assertEqual(self.p.view.player(WHITE).name, "未记录")

    def test_load_puts_the_ai_back(self):
        self.p.set_ai(WHITE, 2)
        self.p.start("othello", 8)
        self.place("E3")
        self.p.ai_move()
        self.p.save(self.path)
        other = GamePlatform(accounts=self.store)
        self.assertIn("白方按存档由 AI（二级）来下", other.load(self.path))
        self.assertTrue(other.view.seat(WHITE).is_ai)
        self.assertFalse(other.view.ai_to_move)                       # 轮到黑方
        third = GamePlatform(accounts=self.store)
        third.set_ai(BLACK, 1)
        self.assertIn("黑方按存档换回真人", third.load(self.path))
        self.assertFalse(third.view.seat(BLACK).is_ai)

    def test_bad_player_records_are_rejected(self):
        for players in ({"B": {"type": "robot"}}, {"B": {"type": "user"}}, {"X": {"type": "guest"}},
                        {"W": {"type": "ai", "level": "2"}}, ["guest"]):
            with self.subTest(players=players):
                with open(self.path, "w", encoding="utf-8") as f:
                    json.dump({"format": "board-game-platform", "version": 2, "game": "gomoku", "size": 9,
                               "players": players, "moves": []}, f)
                with self.assertRaises(StorageError):
                    self.p.load(self.path)

    def test_nobody_logged_in_has_no_records(self):
        with self.assertRaises(CommandNotAllowedError):
            self.p.records()


class ConsoleReplayTest(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.folder, ignore_errors=True)
        self.path = os.path.join(self.folder, "a.sav")
        self.client = ConsoleClient(platform=GamePlatform(accounts=AccountStore(os.path.join(self.folder, "x.json"))),
                                    read=None, write=None)

    def test_enter_steps_forward(self):
        for line in ("start gomoku 9", "E5", "D4", "save " + self.path, "replay " + self.path):
            self.client.handle(line)
        self.assertIn("回放 0 / 2 步", self.client.screen_text())
        self.assertEqual(self.client.handle(""), "第 1 步，黑方落子 E5")
        self.assertEqual(self.client.handle("next"), "第 2 步，白方落子 D4")
        self.assertEqual(self.client.handle("back"), "退回到第 1 步")
        self.assertEqual(self.client.handle("jump 0"), "跳到开局")
        self.assertIn("stop", self.client.screen_text())
        self.assertEqual(self.client.handle("stop"), "已结束回放")


if __name__ == "__main__":
    unittest.main()
