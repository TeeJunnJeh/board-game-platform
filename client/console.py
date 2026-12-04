"""控制台客户端。"""

import getpass
import signal
import time

from .commands import COMMAND_NAMES, Command, CommandParser, InputError
from .screen import ScreenDirector
from .session import Session
from .view import ConsoleScreenBuilder, pad, usage_line

PROMPT = "请输入指令> "


class ConsoleClient(Session):
    """读入一行指令，交给会话执行，再把结果和局面显示出来"""

    def __init__(self, platform=None, read=input, write=print, delay=0.6, sleep=time.sleep, read_secret=getpass.getpass):
        super().__init__(platform)
        self._read = read
        self._write = write
        self._read_secret = read_secret     # 输入密码时屏幕上不显示
        self._delay = delay             # 双方都是 AI 时每一步之间停多久，太快了看不清
        self._sleep = sleep
        self._parser = CommandParser()
        self._director = ScreenDirector()
        self._builder = ConsoleScreenBuilder(self.platform.view, self)
        self._screen = None
        self._layout = None
        self.running = True
        self._warned_at = None          # 提醒没保存时的改动次数，之后没有新改动，再输入 quit 就退出
        self._network_paused = False    # 等对方时按了 Ctrl+C，先让用户输一条指令

    def run(self):
        show = True
        while self.running:
            if show:
                self._write(self.screen_text())
            show = True
            if self.autoplay:
                self._autoplay_step()
                continue
            if self.waiting_network and not self._network_paused:
                show = self._network_step()         # 等对方时没有新消息就不重画，免得刷屏
                continue
            try:
                line = self._read(PROMPT)
            except (EOFError, KeyboardInterrupt):
                self.leave_network()
                self._write("\n输入结束，已退出平台")
                return
            self.handle(line)
            self._network_paused = False
        self._write(self.message)

    def _network_step(self):
        """等对方最多半秒，有消息就处理。等的时候按 Ctrl+C 可以先输一条指令，输完接着等。返回有没有新情况"""
        stop = []
        previous = signal.signal(signal.SIGINT, lambda *args: stop.append(True))
        try:
            replies = []
            for _ in range(5):
                replies = self.check_network()
                if replies or stop:
                    break
                self._sleep(0.1)
        finally:
            signal.signal(signal.SIGINT, previous)
        if stop:
            self._network_paused = True
            self.message = "先不等了，可以输入一条指令，比如 save 保存、disconnect 断开联机，输完接着等对方"
            self.last_failed = False
            return True
        if replies and not self.both_ai:
            self._let_ai_reply()            # 这边是 AI 在和网络对手下时，对方走完 AI 接着走
        return bool(replies)

    def handle(self, line):
        """解析并执行一行指令，返回给用户的反馈。写法不对时不抛出，而是把原因作为反馈"""
        if not line.strip() and self.platform.view.replay_progress is not None:
            line = "next"                   # 回放时直接按回车就是看下一步
        try:
            command = self._parser.parse(line)
            if command.name in ("login", "register"):
                command = Command(command.name, command.args + (self._ask_password(command),))
        except InputError as e:
            self.message = str(e)
            self.last_failed = True
            return self.message
        self.execute(command)
        if not self.both_ai:
            self._let_ai_reply()
        return self.message

    def _ask_password(self, command):
        try:
            password = self._read_secret("请输入密码（输入时不显示）> ")
            if command.name == "register" and password:
                if self._read_secret("请再输入一遍密码> ") != password:
                    raise InputError("两次输入的密码不一样，没有注册")
        except (EOFError, KeyboardInterrupt):
            password = ""
        if not password:
            raise InputError("没有输入密码，已取消")
        return password

    def _let_ai_reply(self):
        # 真人走完，AI 马上接着走，两边的反馈一起显示，不用再按一次回车
        replies = []
        while self.platform.view.ai_to_move:
            before = self.message
            self.execute(Command("ai_move"))
            replies.append(self.message)
            if self.last_failed:
                break
            self.message = before
        if replies:
            self.message = "\n".join([self.message] + replies)

    def _autoplay_step(self):
        # 自动对弈时按 Ctrl+C 只是暂停，不退出；等这一步走完再停，不会停在半步上
        stop = []
        previous = signal.signal(signal.SIGINT, lambda *args: stop.append(True))
        try:
            self._sleep(self._delay)
            if not stop:
                self.execute(Command("ai_move"))
        finally:
            signal.signal(signal.SIGINT, previous)
        if stop:
            self.paused = True
            self.message = "已暂停自动对弈。输入 continue 接着下，也可以保存、认输或者重新开始"
            self.last_failed = False

    def screen_text(self):
        layout = (self.platform.view.started, self.show_hints)
        # 版面变了才重新建造，平时只是用原来的组件重新绘制
        if layout != self._layout:
            self._screen = self._director.construct(self._builder, *layout)
            self._layout = layout
        return self._screen.text()

    def _do_help(self):
        lines = ["全部指令，最后一列是其他写法"]
        for name, aliases in COMMAND_NAMES.items():
            lines.append("  " + pad(usage_line(name), 31) + "、".join(a for a in aliases if a != name))
        lines += ["例如 start go 19、start 五子棋 15、start 围棋 9*9 数目、start othello 8",
                  "围棋最后可以加 area（数子法，默认）或 territory（数目法）",
                  "不写大小时五子棋 15 路、围棋 19 路、黑白棋 8 路，黑白棋只能用双数的大小",
                  "黑白棋要夹住对方的子才能落子，棋盘上的 + 是现在可以下的位置，无处可下时自动弃权",
                  "坐标写成列字母加行号，列字母跳过 I，最下面一行是 1，例如 D4",
                  "开局前可以用 ai 白 2 让白方由二级 AI 来下，ai 黑 1 让黑方由一级 AI 来下，guest 白 换回游客",
                  "黑白棋还有三级 AI（ai 白 3），用蒙特卡洛树搜索，每步要想一两秒",
                  "register alice 注册账号，login 黑 alice 让黑方登录，密码接下来单独输入，屏幕上不显示；",
                  "登录的玩家显示用户名和战绩，一局结束后更新战绩，guest 黑 退出登录",
                  "双方都是 AI 时会自己下完，按 Ctrl+C 暂停",
                  "replay 文件名 从开局开始回放存档，直接按回车或 next 看下一步，back 退一步，jump 10 跳到第 10 步，",
                  "jump end 跳到最后，stop 结束回放；records 列出登录玩家保存过的录像",
                  "联机对战，一方 host 白 建房（执白，不写就执黑，后面可以加端口，默认 5678），",
                  "另一方 join 对方地址（同一台电脑上是 join 127.0.0.1）。由建房的一方开局，联机时不能悔棋，",
                  "等对方时按 Ctrl+C 可以先输一条指令，disconnect 断开联机或者取消建房",
                  "每方每局可以悔棋 {} 次，棋局结束后不能悔棋；".format(self.platform.view.undo_limit)
                  + "和 AI 下时悔棋会把 AI 跟着下的那一手一起撤回"]
        return "\n".join(lines)

    def _do_quit(self):
        if self.unsaved and self._warned_at != self.changes:
            self._warned_at = self.changes
            return "这局棋还没有保存。再输入一次 quit 就直接退出，想留下这局可以先用 save 保存"
        self.leave_network()
        self.running = False
        return "已退出平台，再见"
