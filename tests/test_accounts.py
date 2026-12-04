import json
import os
import shutil
import tempfile
import unittest

from client.console import ConsoleClient
from gameplatform import coords
from gameplatform.accounts import AccountStore
from gameplatform.errors import AccountError, CommandNotAllowedError, StorageError
from gameplatform.platform import GamePlatform
from gameplatform.stone import BLACK, WHITE


class TempFolder(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.folder, ignore_errors=True)
        self.path = os.path.join(self.folder, "data", "accounts.json")
        self.store = AccountStore(self.path)

    def platform(self):
        return GamePlatform(accounts=self.store)


class AccountStoreTest(TempFolder):
    def test_register_and_check(self):
        self.store.register("alice", "secret1")
        self.store.check("alice", "secret1")
        for name, password in (("alice", "secret2"), ("bob", "secret1"), ("Alice", "secret1")):
            with self.subTest(name=name, password=password):
                with self.assertRaises(AccountError) as caught:
                    self.store.check(name, password)
                self.assertEqual(str(caught.exception), "用户名或密码不对")

    def test_password_is_not_stored(self):
        self.store.register("alice", "secret1")
        self.store.register("bob", "secret1")
        with open(self.path, encoding="utf-8") as f:
            text = f.read()
        self.assertNotIn("secret1", text)
        accounts = json.loads(text)["accounts"]
        self.assertNotEqual(accounts["alice"]["hash"], accounts["bob"]["hash"])       # 盐不同，哈希也不同

    def test_bad_names_and_passwords(self):
        self.store.register("张三", "1234")
        for name, password in (("a", "1234"), ("x" * 13, "1234"), ("al ice", "1234"), ("al-ice", "1234"),
                               ("bob", "123"), ("游客", "1234"), ("AI", "1234"), ("张三", "5678")):
            with self.subTest(name=name):
                with self.assertRaises(AccountError):
                    self.store.register(name, password)
        self.store.register("Bob_2", "1234")
        with self.assertRaises(AccountError):
            self.store.register("bob_2", "1234")         # 只差大小写也算重名

    def test_results_and_replays(self):
        self.store.register("alice", "1234")
        self.assertEqual(self.store.record_result("alice", True), (1, 1))
        self.assertEqual(self.store.record_result("alice", False), (2, 1))
        self.assertEqual(AccountStore(self.path).stats("alice"), (2, 1))
        self.store.add_replay("alice", "a.sav")
        self.store.add_replay("alice", "b.sav")
        self.store.add_replay("alice", "a.sav")
        self.assertEqual(self.store.replays("alice"), ["b.sav", "a.sav"])

    def test_a_broken_file_is_left_alone(self):
        os.makedirs(os.path.dirname(self.path))
        with open(self.path, "w", encoding="utf-8") as f:
            f.write("not json")
        with self.assertRaises(StorageError):
            self.store.register("alice", "1234")
        with open(self.path, encoding="utf-8") as f:
            self.assertEqual(f.read(), "not json")


class LoginTest(TempFolder):
    def setUp(self):
        super().setUp()
        self.store.register("alice", "1234")
        self.store.register("bob", "5678")
        self.p = self.platform()

    def place(self, text):
        return self.p.place(*coords.parse(text, self.p.view.size))

    def test_login_shows_name_and_record(self):
        self.assertEqual(self.p.login(BLACK, "alice", "1234"), "黑方现在是 alice，0 战 0 胜")
        self.assertEqual(self.p.view.player(BLACK).name, "alice")
        with self.assertRaises(AccountError):
            self.p.login(WHITE, "bob", "wrong")
        self.assertEqual(self.p.view.player(WHITE).name, "游客")
        with self.assertRaises(AccountError):
            self.p.login(WHITE, "alice", "1234")            # 同一个账号不能占两边
        self.assertEqual(self.p.set_guest(BLACK), "黑方现在是游客")

    def test_no_login_during_a_game(self):
        self.p.start("gomoku", 9)
        with self.assertRaises(CommandNotAllowedError):
            self.p.login(BLACK, "alice", "1234")
        with self.assertRaises(CommandNotAllowedError):
            self.p.register("carol", "1234")

    def test_results_are_recorded_for_logged_in_players(self):
        self.p.login(BLACK, "alice", "1234")
        self.p.set_ai(WHITE, 1)
        self.p.start("gomoku", 9)
        text = self.p.resign()
        self.assertEqual(text, "棋局结束，黑方认输，白方获胜。alice 的战绩更新为 1 战 0 胜")
        self.p.login(WHITE, "bob", "5678")
        self.p.start("gomoku", 9)
        for black, white in (("A1", "A2"), ("B1", "B2"), ("C1", "C2"), ("D1", "D2")):
            self.place(black)
            self.place(white)
        self.assertIn("alice 的战绩更新为 2 战 1 胜。bob 的战绩更新为 1 战 0 胜", self.place("E1"))
        self.assertEqual(self.store.stats("alice"), (2, 1))
        self.assertEqual(self.p.view.player(BLACK).record_text(), "2 战 1 胜")

    def test_unfinished_games_do_not_count(self):
        self.p.login(BLACK, "alice", "1234")
        self.p.start("gomoku", 9)
        self.place("E5")
        self.p.restart()
        self.assertEqual(self.store.stats("alice"), (0, 0))

    def test_register_through_the_platform(self):
        self.assertEqual(self.p.register("carol", "abcd"), "已注册账号 carol，现在可以登录了")
        self.p.login(WHITE, "carol", "abcd")


class ConsoleLoginTest(TempFolder):
    def setUp(self):
        super().setUp()
        self.secrets = []
        self.client = ConsoleClient(platform=self.platform(), read=None, write=None,
                                    read_secret=lambda prompt: self.secrets.pop(0))

    def test_register_and_login_with_hidden_passwords(self):
        self.secrets = ["1234", "1234"]
        self.assertEqual(self.client.handle("register alice"), "已注册账号 alice，现在可以登录了")
        self.secrets = ["1234"]
        self.assertEqual(self.client.handle("login 黑 alice"), "黑方现在是 alice，0 战 0 胜")
        self.assertIn("X 黑方 alice（0 战 0 胜）", self.client.handle("start gomoku 9") and self.client.screen_text())

    def test_password_mistakes(self):
        self.secrets = ["1234", "4321"]
        self.assertEqual(self.client.handle("register alice"), "两次输入的密码不一样，没有注册")
        self.secrets = [""]
        self.assertEqual(self.client.handle("register alice"), "没有输入密码，已取消")
        self.secrets = ["1234"]
        self.assertEqual(self.client.handle("login 黑 alice"), "用户名或密码不对")
        self.assertTrue(self.client.last_failed)
        self.assertFalse(os.path.exists(self.path))         # 一个账号都没注册成功，文件也没建


if __name__ == "__main__":
    unittest.main()
