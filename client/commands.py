"""把用户输入的一行文字解析成指令。这里只检查写法，规则上能不能做由平台后端判断。"""

import re
from dataclasses import dataclass


class InputError(Exception):
    """指令写法不对，在客户端就能发现，不必交给后端"""


@dataclass(frozen=True)
class Command:
    name: str
    args: tuple = ()


COMMAND_NAMES = {
    "start": ("start", "开始"),
    "restart": ("restart", "重新开始", "重开"),
    "move": ("move", "落子", "下"),
    "pass": ("pass", "虚着", "不落子"),
    "undo": ("undo", "悔棋"),
    "resign": ("resign", "认输", "投子认负"),
    "save": ("save", "保存"),
    "load": ("load", "读取", "读档"),
    "hint": ("hint", "提示"),
    "help": ("help", "帮助"),
    "quit": ("quit", "exit", "退出"),
}
GAME_NAMES = {"gomoku": ("gomoku", "五子棋"), "go": ("go", "围棋")}
RULE_NAMES = {"area": ("area", "数子", "数子法"), "territory": ("territory", "数目", "数目法")}
DEFAULT_SIZE = {"gomoku": 15, "go": 19}
ON_WORDS, OFF_WORDS = ("on", "show", "显示"), ("off", "hide", "隐藏")
COORD = re.compile(r"[A-Za-z]\d{1,2}")


def _lookup(table):
    return {alias.lower(): key for key, aliases in table.items() for alias in aliases}


class CommandParser:
    def __init__(self):
        self._commands = _lookup(COMMAND_NAMES)
        self._games = _lookup(GAME_NAMES)
        self._rules = _lookup(RULE_NAMES)

    def parse(self, line):
        text = line.strip()
        if not text:
            raise InputError("没有输入指令，输入 help 可以查看全部指令")
        head, _, rest = text.partition(" ")
        name = self._commands.get(head.lower())
        if name is None:
            if COORD.fullmatch(text):
                return Command("move", (text,))     # 直接输入坐标也算落子
            raise InputError("无法识别的指令 {}，输入 help 可以查看全部指令".format(head))
        return getattr(self, "_parse_" + name, self._no_args)(name, rest.strip())

    def _no_args(self, name, rest):
        if rest:
            raise InputError("{} 后面不需要参数".format(name))
        return Command(name)

    def _parse_start(self, name, rest):
        words = rest.split()
        if not words:
            raise InputError("请写上游戏类型，比如 start gomoku 15 或 start 围棋 19")
        kind = self._games.get(words[0].lower())
        if kind is None:
            raise InputError("没有这种游戏 {}，可以选 gomoku（五子棋）或 go（围棋）".format(words[0]))
        size = DEFAULT_SIZE[kind]
        if len(words) >= 2:
            if not words[1].isdigit():
                raise InputError("棋盘大小要写成整数，比如 start {} {}".format(words[0], DEFAULT_SIZE[kind]))
            size = int(words[1])
        rule = None
        if len(words) >= 3:
            rule = self._rules.get(words[2].lower())
            if rule is None or kind != "go":
                raise InputError("只有围棋可以选计分方法，可选 area（数子法）或 territory（数目法）")
        if len(words) > 3:
            raise InputError("start 后面最多三项，游戏类型、棋盘大小、计分方法")
        return Command(name, (kind, size, rule))

    def _parse_move(self, name, rest):
        if not rest or " " in rest:
            raise InputError("请写一个坐标，比如 move D4，也可以直接输入 D4")
        return Command(name, (rest,))

    def _parse_save(self, name, rest):
        if not rest:
            raise InputError("请写上文件名，比如 {} game1.sav".format(name))
        return Command(name, (rest,))

    _parse_load = _parse_save

    def _parse_hint(self, name, rest):
        word = rest.lower()
        if word in ON_WORDS:
            return Command(name, (True,))
        if word in OFF_WORDS:
            return Command(name, (False,))
        if word:
            raise InputError("hint 后面可以写 on 或 off，不写就是切换")
        return Command(name, (None,))
