"""平台所处的阶段。同一个指令在不同阶段的处理不同，每个阶段写成一个状态类。

状态对象本身不保存数据，具体的事情交回平台去做，状态只决定"现在能不能做"。
"""

from abc import ABC, abstractmethod

from .errors import CommandNotAllowedError


class PlatformState(ABC):
    name = ""
    commands = ()       # 这个阶段能用的操作，客户端据此显示提示

    def start(self, platform, kind, size, options):
        self._deny("开始新游戏")

    def restart(self, platform):
        self._deny("重新开始")

    def place(self, platform, row, col):
        self._deny("落子")

    def pass_turn(self, platform):
        self._deny("虚着")

    def undo(self, platform):
        self._deny("悔棋")

    def resign(self, platform):
        self._deny("认输")

    def save(self, platform, path):
        self._deny("保存")

    def load(self, platform, path):
        return platform._load(path)         # 任何阶段都可以读档

    def ai_move(self, platform, choice):
        self._deny("让 AI 落子")

    def remote_move(self, platform, text):
        self._deny("照对方的走法落子")

    def change_seat(self, platform, stone, make_player):
        self._deny("换人")

    def register(self, platform, name, password):
        self._deny("注册")

    def replay(self, platform, path):
        return platform._start_replay(path)     # 和读档一样，任何阶段都可以开始回放

    def step(self, platform, forward):
        self._deny("看{}一步".format("下" if forward else "上"))

    def jump(self, platform, number):
        self._deny("跳到某一步")

    def stop_replay(self, platform):
        self._deny("结束回放")

    def _deny(self, action):
        raise CommandNotAllowedError(self._reason(action))

    @abstractmethod
    def _reason(self, action):
        """不能做 action 时给用户的说明"""


class IdleState(PlatformState):
    name = "未开始"
    commands = ("start", "load", "replay", "ai", "guest", "login", "register", "records")

    def start(self, platform, kind, size, options):
        return platform._start_game(kind, size, options)

    def change_seat(self, platform, stone, make_player):
        return platform._change_seat(stone, make_player)

    def register(self, platform, name, password):
        return platform._register(name, password)

    def _reason(self, action):
        return "还没有开始游戏，不能{}。请先用 start 开始一局，或者用 load 读取存档".format(action)


class PlayingState(PlatformState):
    name = "对局中"
    commands = ("move", "pass", "undo", "resign", "restart", "save", "load", "replay")

    def restart(self, platform):
        return platform._restart_game()

    def place(self, platform, row, col):
        platform._check_human_turn()
        return platform._place(row, col)

    def pass_turn(self, platform):
        platform._check_human_turn()
        return platform._pass()

    def undo(self, platform):
        return platform._undo()

    def resign(self, platform):
        return platform._resign()

    def save(self, platform, path):
        return platform._save(path)

    def ai_move(self, platform, choice):
        return platform._ai_move(choice)

    def remote_move(self, platform, text):
        return platform._remote_move(text)

    def _reason(self, action):
        if action in ("换人", "注册"):
            return "对局正在进行，不能{}。请等这局结束，或者先认输".format(action)
        return "对局正在进行，不能{}。想换一局可以用 restart 重新开始，或者先认输".format(action)


class OverState(PlatformState):
    name = "已结束"
    commands = ("start", "restart", "save", "load", "replay", "ai", "guest", "login", "register", "records")

    def start(self, platform, kind, size, options):
        return platform._start_game(kind, size, options)

    def change_seat(self, platform, stone, make_player):
        return platform._change_seat(stone, make_player)

    def register(self, platform, name, password):
        return platform._register(name, password)

    def restart(self, platform):
        return platform._restart_game()

    def save(self, platform, path):
        return platform._save(path)

    def _reason(self, action):
        return "这局棋已经结束，不能{}。可以用 start 开始新的一局，或者用 restart 按原来的设置再下一局".format(action)


class ReplayState(PlatformState):
    """回放存档时只能前后翻看，不能落子、悔棋和保存。可以直接开始新的一局"""
    name = "回放中"
    commands = ("next", "back", "jump", "stop", "start", "replay", "load")

    def start(self, platform, kind, size, options):
        return platform._start_game(kind, size, options)

    def step(self, platform, forward):
        return platform._step(forward)

    def jump(self, platform, number):
        return platform._jump(number)

    def stop_replay(self, platform):
        return platform._stop_replay()

    def _reason(self, action):
        return "正在回放，不能{}。可以先用 stop 结束回放，或者直接 start 开始新的一局".format(action)
