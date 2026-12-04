import json
import os
import shutil
import socket
import tempfile
import threading
import time
import unittest

from client.commands import Command, CommandParser, InputError
from client.console import ConsoleClient
from gameplatform import coords
from gameplatform.errors import NetworkError, UndoError, CommandNotAllowedError
from gameplatform.network import Connection, Host
from gameplatform.online import OnlineMatch
from gameplatform.platform import GamePlatform
from gameplatform.stone import BLACK, WHITE


def wait_for(condition, seconds=5):
    deadline = time.monotonic() + seconds
    while True:
        result = condition()
        if result or time.monotonic() > deadline:
            return result
        time.sleep(0.01)


def free_port():
    probe = socket.socket()
    probe.bind(("127.0.0.1", 0))
    port = probe.getsockname()[1]
    probe.close()
    return port


def connect(host_platform, guest_platform, host_stone=BLACK):
    """在本机随便一个空闲端口上把两个平台连起来，返回 (建房一方的联机, 加入一方的联机)"""
    host = Host(0)
    guest_connection = Connection.join("127.0.0.1", host.port)
    host_connection = host.accept(2)
    result = {}
    worker = threading.Thread(target=lambda: result.update(match=OnlineMatch.as_host(host_platform, host_connection,
                                                                                    host_stone)))
    worker.start()
    guest = OnlineMatch.as_guest(guest_platform, guest_connection)
    worker.join()
    return result["match"], guest


def deliver(match, count=1):
    """等对方的消息到了再处理，返回处理时的反馈"""
    replies = []
    wait_for(lambda: replies.extend(match.poll()) or len(replies) >= count)
    return replies


class ParserTest(unittest.TestCase):
    def test_host_join_disconnect(self):
        parser = CommandParser()
        self.assertEqual(parser.parse("host"), Command("host", (BLACK, 5678)))
        self.assertEqual(parser.parse("建房 白 6000"), Command("host", (WHITE, 6000)))
        self.assertEqual(parser.parse("host 7000"), Command("host", (BLACK, 7000)))
        self.assertEqual(parser.parse("join 192.168.1.5"), Command("join", ("192.168.1.5", 5678)))
        self.assertEqual(parser.parse("加入 127.0.0.1:6000"), Command("join", ("127.0.0.1", 6000)))
        self.assertEqual(parser.parse("join localhost 6001"), Command("join", ("localhost", 6001)))
        self.assertEqual(parser.parse("断开"), Command("disconnect"))
        for line in ("join", "join a b c", "host 白 99999", "host 红", "join 1.2.3.4:x"):
            with self.subTest(line=line):
                with self.assertRaises(InputError):
                    parser.parse(line)


class OnlineMatchTest(unittest.TestCase):
    def setUp(self):
        self.a, self.b = GamePlatform(), GamePlatform()
        self.ma, self.mb = connect(self.a, self.b, host_stone=WHITE)
        self.addCleanup(lambda: (self.ma.end(), self.mb.end()))

    def place(self, platform, text):
        return platform.place(*coords.parse(text, platform.view.size))

    def test_seats_on_both_sides(self):
        self.assertEqual(self.ma.local_stone, WHITE)
        self.assertEqual(self.mb.local_stone, BLACK)
        self.assertTrue(self.a.seats[BLACK].is_remote)
        self.assertTrue(self.b.seats[WHITE].is_remote)
        self.assertEqual(self.a.view.player(BLACK).name, "对手 游客")

    def test_moves_are_kept_in_step(self):
        self.a.start("othello", 8)
        self.assertEqual(deliver(self.mb), ["开始黑白棋，8 路棋盘，黑方先走"])
        with self.assertRaises(CommandNotAllowedError):
            self.place(self.a, "E3")                        # 轮到对方，本地不能替它下
        self.place(self.b, "E3")
        self.assertEqual(deliver(self.ma), ["黑方落子 E3，翻转白方 1 子，轮到白方"])
        self.place(self.a, "F5")
        deliver(self.mb)
        with self.assertRaises(UndoError):
            self.b.undo()
        for p in self.a.game.board.points():
            self.assertIs(self.a.game.board.get(p), self.b.game.board.get(p))
        self.assertEqual(self.b.resign(), "棋局结束，黑方认输，白方获胜")      # 没轮到自己也能认输
        self.assertEqual(deliver(self.ma), ["棋局结束，黑方认输，白方获胜"])
        self.a.restart()
        self.assertEqual(deliver(self.mb), ["重新开始黑白棋，8 路棋盘，黑方先走"])

    def test_leaving_hands_the_seat_back(self):
        self.a.start("gomoku", 9)
        deliver(self.mb)
        self.assertEqual(self.mb.end(), "已经断开联机")
        self.assertEqual(deliver(self.ma), ["对方离开了，联机已经断开"])
        self.assertFalse(self.a.seats[BLACK].is_remote)
        self.assertEqual(self.a.view.player(BLACK).name, "游客")
        self.place(self.a, "E5")                            # 剩下的这局本地的人可以接着下

    def test_save_records_the_remote_player(self):
        folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, folder, ignore_errors=True)
        path = os.path.join(folder, "online.sav")
        self.a.start("gomoku", 9)
        deliver(self.mb)
        self.place(self.b, "E5")
        deliver(self.ma)
        self.a.save(path)
        with open(path, encoding="utf-8") as f:
            self.assertEqual(json.load(f)["players"]["B"], {"type": "remote", "name": "游客"})
        other = GamePlatform()
        other.replay(path)
        self.assertEqual(other.view.player(BLACK).name, "对手 游客")


class ConsoleOnlineTest(unittest.TestCase):
    def test_two_consoles(self):
        host = ConsoleClient(read=None, write=None, delay=0)
        guest = ConsoleClient(read=None, write=None, delay=0)
        self.addCleanup(lambda: (host.leave_network(), guest.leave_network()))
        port = free_port()
        self.assertIn("等对方加入", host.handle("host 白 {}".format(port)))
        self.assertTrue(host.waiting_network)
        self.assertTrue(host.handle("start gomoku 9").startswith("正在等对方加入"))
        worker = threading.Thread(target=guest.handle, args=("join 127.0.0.1 {}".format(port),))
        worker.start()
        self.assertTrue(wait_for(lambda: host.check_network()))
        worker.join()
        self.assertEqual(host.message, "游客 加入了，你执白方，由你来开局")
        self.assertEqual(guest.message, "已加入 游客 的房间，你执黑方，等对方开局")
        self.assertTrue(guest.waiting_network)              # 加入的一方等对方开局
        self.assertFalse(host.waiting_network)
        self.assertEqual(guest.handle("start gomoku 9"), "联机时由建房的一方开局，等对方开就行")
        self.assertIn("联机时不能读档", guest.handle("ai 白 2"))
        host.handle("start gomoku 9")
        self.assertTrue(wait_for(lambda: guest.check_network()))
        self.assertFalse(guest.waiting_network)             # 轮到加入的一方（黑方）
        self.assertTrue(host.waiting_network)
        guest.handle("E5")
        self.assertTrue(wait_for(lambda: host.check_network()))
        self.assertEqual(host.message, "黑方落子 E5，轮到白方")
        self.assertIn("X 黑方 对手 游客", host.screen_text())
        self.assertIn("disconnect", host.screen_text())
        self.assertEqual(guest.handle("disconnect"), "已经断开联机")
        self.assertTrue(wait_for(lambda: host.check_network()))
        self.assertIsNone(host.online)


class FailureTest(unittest.TestCase):
    def test_port_in_use(self):
        first = Host(0)
        self.addCleanup(first.close)
        with self.assertRaises(NetworkError):
            Host(first.port)

    def test_nobody_listening(self):
        with self.assertRaises(NetworkError) as caught:
            Connection.join("127.0.0.1", free_port(), timeout=2)
        self.assertIn("连不上", str(caught.exception))

    def test_peer_that_is_not_this_platform(self):
        host = Host(0)
        stranger = socket.create_connection(("127.0.0.1", host.port))
        self.addCleanup(stranger.close)
        connection = host.accept(2)
        stranger.sendall(b"GET / HTTP/1.0\r\n\r\n")
        with self.assertRaises(NetworkError):
            OnlineMatch.as_host(GamePlatform(), connection, BLACK)


if __name__ == "__main__":
    unittest.main()
