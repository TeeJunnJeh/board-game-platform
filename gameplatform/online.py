"""一场联机对局怎么同步。

本地这一方走了棋，平台会通知它的观察者，OnlineMatch 就是其中一个，收到通知后把这一步发给对方（观察者模式）。
对方发来的消息由界面定时取来，交给 poll() 按普通的指令在本地平台上执行，两边的平台都按同样的规则走同样的棋，
局面自然一致。开局由建房的一方决定，加入的一方跟着开。
"""

from .errors import GameError, NetworkError
from .network import CLOSED
from .players import RemotePlayer
from .record import PASS, RESIGN
from .stone import Stone

VERSION = 1
HANDSHAKE_SECONDS = 5


class OnlineMatch:
    def __init__(self, platform, connection, local_stone, is_host, peer_name):
        self.platform = platform
        self.connection = connection
        self.local_stone = local_stone
        self.is_host = is_host
        self.peer_name = peer_name
        self._echo = False          # 正在执行对方发来的指令，这时平台的通知不用再发回去
        self.finished = False
        platform.seat_remote(local_stone.opponent, RemotePlayer(peer_name))
        platform.add_listener(self)

    @classmethod
    def as_host(cls, platform, connection, local_stone):
        """建房的一方：先报上自己的名字和执哪一方，再等对方报名字"""
        connection.send({"type": "hello", "version": VERSION, "name": platform.seats[local_stone].name,
                         "stone": local_stone.code})
        reply = cls._expect_hello(connection)
        return cls(platform, connection, local_stone, True, reply["name"])

    @classmethod
    def as_guest(cls, platform, connection):
        greeting = cls._expect_hello(connection)
        local_stone = Stone.from_code(greeting["stone"]).opponent
        connection.send({"type": "hello", "version": VERSION, "name": platform.seats[local_stone].name})
        return cls(platform, connection, local_stone, False, greeting["name"])

    @staticmethod
    def _expect_hello(connection):
        message = connection.receive(HANDSHAKE_SECONDS)
        if message is None or message is CLOSED or message.get("type") != "hello":
            connection.close()
            raise NetworkError("对方没有按本平台的方式打招呼，可能连到了别的程序上，已经断开")
        if message.get("version") != VERSION:
            connection.close()
            raise NetworkError("对方的平台版本和这边不一样，没法一起下")
        if not isinstance(message.get("name"), str) or message.get("stone", "B") not in ("B", "W"):
            connection.close()
            raise NetworkError("对方发来的信息不完整，已经断开")
        return message

    # 平台的通知，只把本地这边做的事发给对方

    def game_started(self, kind, size, options):
        if not self._echo:
            self.connection.send({"type": "start", "game": kind, "size": size, "options": options})

    def game_restarted(self):
        if not self._echo:
            self.connection.send({"type": "restart"})

    def move_made(self, move, label):
        if not self._echo and move.stone is self.local_stone:
            text = label if move.kind not in (PASS, RESIGN) else move.kind
            self.connection.send({"type": "move", "move": text})

    # 处理对方发来的消息

    def poll(self):
        """把已经收到的消息都执行掉，返回要告诉用户的话。对方断开时返回的最后一句说明情况"""
        replies = []
        while not self.finished:
            message = self.connection.receive(0)
            if message is None:
                return replies
            if message is CLOSED or message.get("type") == "bye":
                replies.append(self.end("对方离开了，联机已经断开"))
                return replies
            replies.append(self._handle(message))
        return replies

    def _handle(self, message):
        kind = message.get("type")
        self._echo = True
        try:
            if kind == "start":
                text = self.platform.start(message["game"], message["size"], **message.get("options", {}))
            elif kind == "restart":
                text = self.platform.restart()
            elif kind == "move":
                text = self.platform.remote_move(message["move"])
            else:
                return "对方发来一条看不懂的消息，已经忽略"
        except (KeyError, TypeError):
            text = "对方发来的消息不完整，已经忽略"
        except GameError as e:
            # 两边按同样的规则走，正常不会走到这里；万一走到，说明两边的局面对不上了
            text = "对方那边的操作在这边做不了（{}），两边的局面可能不一样了，建议断开以后重新联机".format(e)
        finally:
            self._echo = False
        return text

    def end(self, reason="已经断开联机"):
        """断开连接，对方那一方换回游客，以后由这台电脑上的人来下。断开以后再收到的消息都不管了"""
        if self.finished:
            return reason
        self.finished = True
        if not self.connection.closed:
            self.connection.send({"type": "bye"})
        self.connection.close()
        self.platform.remove_listener(self)
        self.platform.drop_remote(self.local_stone.opponent)
        return reason
