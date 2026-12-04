"""控制台客户端。"""

from .commands import COMMAND_NAMES, CommandParser, InputError
from .screen import ScreenDirector
from .session import Session
from .view import ConsoleScreenBuilder, pad, usage_line

PROMPT = "请输入指令> "


class ConsoleClient(Session):
    """读入一行指令，交给会话执行，再把结果和局面显示出来"""

    def __init__(self, platform=None, read=input, write=print):
        super().__init__(platform)
        self._read = read
        self._write = write
        self._parser = CommandParser()
        self._director = ScreenDirector()
        self._builder = ConsoleScreenBuilder(self.platform.view, self)
        self._screen = None
        self._layout = None
        self.running = True
        self._warned_at = None          # 提醒没保存时的改动次数，之后没有新改动，再输入 quit 就退出

    def run(self):
        while self.running:
            self._write(self.screen_text())
            try:
                line = self._read(PROMPT)
            except (EOFError, KeyboardInterrupt):
                self._write("\n输入结束，已退出平台")
                return
            self.handle(line)
        self._write(self.message)

    def handle(self, line):
        """解析并执行一行指令，返回给用户的反馈。写法不对时不抛出，而是把原因作为反馈"""
        try:
            command = self._parser.parse(line)
        except InputError as e:
            self.message = str(e)
            self.last_failed = True
            return self.message
        return self.execute(command)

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
                  "每方每局可以悔棋 {} 次，棋局结束后不能悔棋".format(self.platform.view.undo_limit)]
        return "\n".join(lines)

    def _do_quit(self):
        if self.unsaved and self._warned_at != self.changes:
            self._warned_at = self.changes
            return "这局棋还没有保存。再输入一次 quit 就直接退出，想留下这局可以先用 save 保存"
        self.running = False
        return "已退出平台，再见"
