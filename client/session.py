"""控制台和图形界面共用的会话。"""

from gameplatform import coords
from gameplatform.board import MAX_SIZE
from gameplatform.errors import GameError
from gameplatform.platform import GamePlatform

CHANGES = ("start", "restart", "move", "pass", "undo", "resign")      # 会改变棋局的指令
ALWAYS = ("hint", "help", "quit")       # 任何时候都能用的指令


class Session:
    """把指令交给平台后端执行，记下反馈和有没有没保存的改动。
    两种界面只是取得指令、显示结果的方式不同，指令都交给这里执行，对五子棋和围棋一视同仁"""

    SHOW_HINTS_AGAIN = "输入 hint 可以重新显示"

    def __init__(self, platform=None):
        self.platform = platform or GamePlatform()
        self.show_hints = True
        self.message = "欢迎使用棋类对战平台"
        self.last_failed = False
        self.unsaved = False        # 棋局在上次保存或读档之后有没有改动
        self.changes = 0            # 成功改变棋局的次数，界面据此判断提醒过之后有没有新的改动

    def execute(self, command):
        """执行一条指令，返回给用户的反馈。指令做不了时不抛出，而是把原因作为反馈"""
        try:
            self.message = getattr(self, "_do_" + command.name)(*command.args)
        except GameError as e:
            self.message = str(e)
            self.last_failed = True
            return self.message
        self.last_failed = False
        if command.name in CHANGES:
            self.changes += 1
            self.unsaved = self.platform.view.move_count > 0
        elif command.name in ("save", "load"):
            self.unsaved = False
        return self.message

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
        return "已显示操作提示" if self.show_hints else "已隐藏操作提示，" + self.SHOW_HINTS_AGAIN
