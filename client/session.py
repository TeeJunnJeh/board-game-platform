"""控制台和图形界面共用的会话。"""

from gameplatform import coords
from gameplatform.board import MAX_SIZE
from gameplatform.errors import CommandNotAllowedError, GameError
from gameplatform.platform import GamePlatform
from gameplatform.stone import BLACK, WHITE

CHANGES = ("start", "restart", "move", "pass", "undo", "resign", "ai_move")      # 会改变棋局的指令
FRESH = ("start", "restart", "load", "replay")      # 换了一局棋，原来的暂停不再算数
ALWAYS = ("hint", "help", "quit")       # 任何时候都能用的指令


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
        elif command.name in ("save", "load", "replay", "stop"):
            self.unsaved = False
        if command.name in FRESH:
            self.paused = False
        return self.message

    @property
    def both_ai(self):
        view = self.platform.view
        return all(view.seat(stone).is_ai for stone in (BLACK, WHITE))

    def extra_commands(self):
        """不归平台管、由会话自己处理的指令，提示里和平台的指令一起列出来"""
        return ("continue",) if self.paused and self.platform.view.ai_to_move else ()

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
