"""控制台和图形界面共用的会话。"""

from gameplatform import coords
from gameplatform.board import MAX_SIZE
from gameplatform.errors import CommandNotAllowedError, GameError, NetworkError
from gameplatform.network import Connection, Host, local_addresses
from gameplatform.online import OnlineMatch
from gameplatform.platform import GamePlatform
from gameplatform.stone import BLACK, WHITE

CHANGES = ("start", "restart", "move", "pass", "undo", "resign", "ai_move")      # 会改变棋局的指令
FRESH = ("start", "restart", "load", "replay")      # 换了一局棋，原来的暂停不再算数
ALWAYS = ("hint", "help", "quit")       # 任何时候都能用的指令
ONLINE_BLOCKED = ("load", "replay", "ai", "guest", "login", "register")      # 联机时做了两边就对不上了
HOSTING_ALLOWED = ("disconnect", "records", "hint", "help", "quit")       # 等人加入时只能做这些


class Session:
    """把指令交给平台后端执行，记下反馈和有没有没保存的改动。
    两种界面只是取得指令、显示结果的方式不同，指令都交给这里执行，对各种棋一视同仁"""

    SHOW_HINTS_AGAIN = "输入 hint 可以重新显示"

    def __init__(self, platform=None):
        self.platform = platform or GamePlatform()
        self.show_hints = True
        self.message = "欢迎使用棋类对战平台"
        self.last_failed = False
        self.unsaved = False        # 棋局在上次保存或读档之后有没有改动
        self.changes = 0            # 成功改变棋局的次数，界面据此判断提醒过之后有没有新的改动
        self.paused = False         # 双方都是 AI 时，用户可以让它们先停下
        self.online = None          # 正在进行的联机
        self.hosting = None         # 建了房还没人来时是 (Host, 自己执哪一方)

    def execute(self, command):
        """执行一条指令，返回给用户的反馈。指令做不了时不抛出，而是把原因作为反馈"""
        try:
            self._check_online(command.name)
            self.message = getattr(self, "_do_" + command.name)(*command.args)
        except GameError as e:
            self.message = str(e)
            self.last_failed = True
            return self.message
        self.last_failed = False
        if command.name in CHANGES:
            self.changes += 1
            self.unsaved = self.platform.view.move_count > 0
        elif command.name in ("save", "load", "replay", "stop"):
            self.unsaved = False
        if command.name in FRESH:
            self.paused = False
        return self.message

    @property
    def both_ai(self):
        view = self.platform.view
        return all(view.seat(stone).is_ai for stone in (BLACK, WHITE))

    def available_commands(self):
        """现在真正能用的平台指令：平台按阶段给出，联机时再去掉做了会让两边对不上的。提示和按钮都按这个显示"""
        names = self.platform.view.commands
        if self.hosting:
            return tuple(n for n in names if n in HOSTING_ALLOWED)
        if self.online:
            blocked = ONLINE_BLOCKED if self.online.is_host else ONLINE_BLOCKED + ("start", "restart")
            return tuple(n for n in names if n not in blocked)
        return names

    def extra_commands(self):
        """不归平台管、由会话自己处理的指令，提示里和平台的指令一起列出来"""
        if self.online or self.hosting:
            return ("disconnect",)
        names = ("continue",) if self.paused and self.platform.view.ai_to_move else ()
        if "ai" in self.platform.view.commands:
            names += ("host", "join")
        return names

    @property
    def waiting_network(self):
        """在等对方：建了房等人加入，联机时轮到对方走，或者加入的一方等对方开局"""
        if self.hosting:
            return True
        if not self.online:
            return False
        view = self.platform.view
        if "move" in view.commands:
            return view.seat(view.current).is_remote
        return not self.online.is_host

    def check_network(self):
        """界面定时调用：看有没有人加入，把对方发来的消息执行掉。返回要告诉用户的话，没有就是空列表"""
        replies = []
        if self.hosting:
            host, stone = self.hosting
            try:
                connection = host.accept()
                if connection is not None:
                    self.hosting = None
                    self.online = OnlineMatch.as_host(self.platform, connection, stone)
                    replies.append("{} 加入了，你执{}，由你来开局".format(self.online.peer_name, stone.name))
            except GameError as e:
                self.hosting = None
                replies.append(str(e))
        if self.online:
            replies += self.online.poll()
            if self.online.connection.closed:
                self.online = None
        if replies:
            self.message = "\n".join(replies)
            self.last_failed = False
            self.changes += 1
            self.unsaved = self.platform.view.started and self.platform.view.move_count > 0
        return replies

    def leave_network(self):
        """退出平台前跟对方说一声，免得对方一直等"""
        if self.hosting or self.online:
            self._do_disconnect()

    def _check_online(self, name):
        if self.hosting and name not in HOSTING_ALLOWED:
            raise NetworkError("正在等对方加入，现在不能做这个。要做别的先取消建房")
        if not self.online:
            return
        if name in ONLINE_BLOCKED:
            raise NetworkError("联机时不能读档、回放、换人或者登录，这些会让两边的局面对不上，要先断开联机")
        if name in ("start", "restart") and not self.online.is_host:
            raise NetworkError("联机时由建房的一方开局，等对方开就行")

    @property
    def autoplay(self):
        """双方都是 AI、没有暂停，而且轮到 AI 走，界面应该自己接着走下去"""
        return self.both_ai and not self.paused and self.platform.view.ai_to_move

    def _do_start(self, kind, size, rule):
        options = {"scoring": rule} if rule else {}
        return self.platform.start(kind, size, **options)

    def _do_restart(self):
        return self.platform.restart()

    def _do_move(self, text):
        view = self.platform.view
        # 还没开局时棋盘大小未知，按最大棋盘解析，能不能落子交给平台判断
        size = view.size if view.started else MAX_SIZE
        return self.platform.place(*coords.parse(text, size))

    def _do_pass(self):
        return self.platform.pass_turn()

    def _do_undo(self):
        return self.platform.undo()

    def _do_resign(self):
        return self.platform.resign()

    def _do_save(self, path):
        return self.platform.save(path)

    def _do_load(self, path):
        return self.platform.load(path)

    def _do_ai(self, stone, level):
        return self.platform.set_ai(stone, level)

    def _do_guest(self, stone):
        return self.platform.set_guest(stone)

    def _do_login(self, stone, name, password):
        return self.platform.login(stone, name, password)

    def _do_register(self, name, password):
        return self.platform.register(name, password)

    def _do_records(self):
        return self.platform.records()

    def _do_replay(self, path):
        return self.platform.replay(path)

    def _do_next(self):
        return self.platform.step_forward()

    def _do_back(self):
        return self.platform.step_back()

    def _do_jump(self, number):
        if number is None:
            number = self.platform.view.replay_progress[1] if self.platform.view.replay_progress else 0
        return self.platform.jump(number)

    def _do_stop(self):
        return self.platform.stop_replay()

    def _do_host(self, stone, port):
        self._check_can_connect()
        host = Host(port)
        self.hosting = (host, stone)
        return "已在端口 {} 建房，你执{}。对方在这台电脑上就连 127.0.0.1，在同一个局域网里就连 {}，等对方加入".format(
            host.port, stone.name, "、".join(local_addresses()))

    def _do_join(self, address, port):
        self._check_can_connect()
        self.online = OnlineMatch.as_guest(self.platform, Connection.join(address, port))
        return "已加入 {} 的房间，你执{}，等对方开局".format(self.online.peer_name, self.online.local_stone.name)

    def _do_disconnect(self):
        if self.hosting:
            self.hosting[0].close()
            self.hosting = None
            return "已取消建房"
        if self.online:
            text = self.online.end()
            self.online = None
            return text
        raise NetworkError("现在没有联机")

    def _check_can_connect(self):
        if self.online or self.hosting:
            raise NetworkError("已经在联机了，要换对手先断开")
        if "ai" not in self.platform.view.commands:
            raise NetworkError("现在不能联机，请等这一局结束、认输或者结束回放以后再联机")

    def _do_ai_move(self, choice=None):
        return self.platform.ai_move(choice)

    def _do_continue(self):
        if not (self.paused and self.platform.view.ai_to_move):
            raise CommandNotAllowedError("现在没有暂停的 AI 对局，不需要继续")
        self.paused = False
        return "AI 接着往下走"

    def _do_hint(self, show):
        self.show_hints = (not self.show_hints) if show is None else show
        return "已显示操作提示" if self.show_hints else "已隐藏操作提示，" + self.SHOW_HINTS_AGAIN
