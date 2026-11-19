"""控制台客户端。"""

from gameplatform import coords
from gameplatform.board import MAX_SIZE
from gameplatform.errors import GameError
from gameplatform.platform import GamePlatform

from .commands import COMMAND_NAMES, CommandParser, InputError
from .view import ConsoleScreenBuilder, ScreenDirector, pad, usage_line

PROMPT = "请输入指令> "
CHANGES = ("start", "restart", "move", "pass", "undo", "resign")      # 会改变棋局的指令


class ConsoleClient:
    """读入一行指令，交给平台后端执行，再把结果和局面显示出来。
    它只通过 GamePlatform 的统一接口操作，对五子棋和围棋一视同仁"""

    def __init__(self, platform=None, read=input, write=print):
        self.platform = platform or GamePlatform()
        self._read = read
        self._write = write
        self._parser = CommandParser()
        self._director = ScreenDirector()
        self._builder = ConsoleScreenBuilder(self.platform.view, self)
        self._screen = None
        self._layout = None
        self.show_hints = True
        self.running = True
        self.message = "欢迎使用棋类对战平台"
        self.last_failed = False
        self._warn_on_quit = False      # 有没保存的棋时，第一次 quit 先提醒
        self._handlers = {name: getattr(self, "_do_" + name) for name in COMMAND_NAMES}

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
        """执行一行指令，返回给用户的反馈。指令出错时不抛出，而是把原因作为反馈"""
        try:
            command = self._parser.parse(line)
            self.message = self._handlers[command.name](*command.args)
            self.last_failed = False
            if command.name in CHANGES:
                self._warn_on_quit = self.platform.view.move_count > 0
            elif command.name in ("save", "load"):
                self._warn_on_quit = False
        except (InputError, GameError) as e:
            self.message = str(e)
            self.last_failed = True
        return self.message

    def screen_text(self):
        layout = (self.platform.view.started, self.show_hints)
        # 版面变了才重新建造，平时只是用原来的组件重新绘制
        if layout != self._layout:
            self._screen = self._director.construct(self._builder, *layout)
            self._layout = layout
        return self._screen.text()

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

    def _do_hint(self, show):
        self.show_hints = (not self.show_hints) if show is None else show
        return "已显示操作提示" if self.show_hints else "已隐藏操作提示，输入 hint 可以重新显示"

    def _do_help(self):
        lines = ["全部指令，最后一列是其他写法"]
        for name, aliases in COMMAND_NAMES.items():
            lines.append("  " + pad(usage_line(name), 31) + "、".join(a for a in aliases if a != name))
        lines += ["例如 start go 19、start 五子棋 15、start 围棋 9*9 数目",
                  "围棋最后可以加 area（数子法，默认）或 territory（数目法）",
                  "不写大小时五子棋 15 路、围棋 19 路",
                  "坐标写成列字母加行号，列字母跳过 I，最下面一行是 1，例如 D4",
                  "每方每局可以悔棋 {} 次，棋局结束后不能悔棋".format(self.platform.view.undo_limit)]
        return "\n".join(lines)

    def _do_quit(self):
        if self._warn_on_quit:
            self._warn_on_quit = False      # 只提醒一次，再输入 quit 就退出
            return "这局棋还没有保存。再输入一次 quit 就直接退出，想留下这局可以先用 save 保存"
        self.running = False
        return "已退出平台，再见"
