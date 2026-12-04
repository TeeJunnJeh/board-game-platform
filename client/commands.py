"""把用户输入的一行文字解析成指令。这里只检查写法，规则上能不能做由平台后端判断。"""

import re
import unicodedata
from dataclasses import dataclass

from gameplatform.stone import BLACK, WHITE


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
    "ai": ("ai", "电脑"),
    "guest": ("guest", "游客", "真人", "logout", "退出登录"),
    "login": ("login", "登录"),
    "register": ("register", "注册"),
    "records": ("records", "录像", "我的录像"),
    "replay": ("replay", "回放"),
    "next": ("next", "n", "下一步"),
    "back": ("back", "b", "上一步"),
    "jump": ("jump", "跳到"),
    "stop": ("stop", "结束回放"),
    "host": ("host", "建房"),
    "join": ("join", "加入"),
    "disconnect": ("disconnect", "断开"),
    "continue": ("continue", "继续"),
    "hint": ("hint", "提示"),
    "help": ("help", "帮助"),
    "quit": ("quit", "exit", "退出"),
}
GAME_NAMES = {"gomoku": ("gomoku", "五子棋"), "go": ("go", "围棋"), "othello": ("othello", "reversi", "黑白棋", "翻转棋")}
RULE_NAMES = {"area": ("area", "数子", "数子法"), "territory": ("territory", "数目", "数目法")}
DEFAULT_SIZE = {"gomoku": 15, "go": 19, "othello": 8}
SEAT_NAMES = {BLACK: ("black", "b", "x", "黑", "黑方", "黑棋"), WHITE: ("white", "w", "o", "白", "白方", "白棋")}
LEVEL_NAMES = {1: ("1", "一", "一级"), 2: ("2", "二", "二级"), 3: ("3", "三", "三级")}
ON_WORDS, OFF_WORDS = ("on", "show", "显示"), ("off", "hide", "隐藏")
COORD = re.compile(r"[A-Za-z]\d{1,2}")
SIZE = re.compile(r"(\d+)(?:路|[x*×](\d+))?", re.IGNORECASE)     # 9、9路、9x9、9*9 都可以
PATH_COMMANDS = ("save", "load", "replay")
END_WORDS = ("end", "最后", "末尾")
DEFAULT_PORT = 5678


def _lookup(table):
    return {alias.lower(): key for key, aliases in table.items() for alias in aliases}


def _half_width(text):
    """中文输入法打出的全角字母、数字、空格换成半角，汉字不受影响"""
    return unicodedata.normalize("NFKC", text)


def _unquote(text):
    # 把文件拖进控制台时路径两边会带引号
    if len(text) >= 2 and text[0] == text[-1] and text[0] in "\"'":
        return text[1:-1].strip()
    return text


class CommandParser:
    def __init__(self):
        self._commands = _lookup(COMMAND_NAMES)
        self._games = _lookup(GAME_NAMES)
        self._rules = _lookup(RULE_NAMES)
        self._seats = _lookup(SEAT_NAMES)
        self._levels = _lookup(LEVEL_NAMES)

    def parse(self, line):
        words = line.split(None, 1)         # 空格、Tab、全角空格都算分隔
        if not words:
            raise InputError("没有输入指令，输入 help 可以查看全部指令")
        head = _half_width(words[0])
        rest = words[1].strip() if len(words) > 1 else ""
        name = self._commands.get(head.lower())
        if name is None:
            if COORD.fullmatch(head) and not rest:
                return Command("move", (head,))     # 直接输入坐标也算落子
            raise InputError("无法识别的指令 {}，输入 help 可以查看全部指令".format(words[0]))
        # 文件名照原样保留，里面的全角字符可能就是文件名的一部分
        if name not in PATH_COMMANDS:
            rest = _half_width(rest)
        return getattr(self, "_parse_" + name, self._no_args)(name, rest)

    def _no_args(self, name, rest):
        if rest:
            raise InputError("{} 后面不需要参数".format(name))
        return Command(name)

    def _parse_start(self, name, rest):
        words = [w for w in rest.split() if w != "路"]       # 写成 9 路也可以
        if not words:
            raise InputError("请写上游戏类型，比如 start gomoku 15 或 start 围棋 19")
        kind = self._games.get(words[0].lower())
        if kind is None:
            raise InputError("没有这种游戏 {}，可以选 gomoku（五子棋）、go（围棋）或 othello（黑白棋）".format(words[0]))
        size = DEFAULT_SIZE[kind]
        if len(words) >= 2:
            size = self._parse_size(words[0], words[1], DEFAULT_SIZE[kind])
        rule = None
        if len(words) >= 3:
            rule = self._rules.get(words[2].lower())
            if rule is None or kind != "go":
                raise InputError("只有围棋可以选计分方法，可选 area（数子法）或 territory（数目法）")
        if len(words) > 3:
            raise InputError("start 后面最多三项，游戏类型、棋盘大小、计分方法")
        return Command(name, (kind, size, rule))

    @staticmethod
    def _parse_size(game, text, default):
        # 这里只管写法，8 到 19 的范围由后端检查
        match = SIZE.fullmatch(text)
        if match is None:
            raise InputError("棋盘大小要写成整数，比如 start {0} {1}，也可以写成 {1}*{1}".format(game, default))
        side, other = match.groups()
        if other is not None and int(other) != int(side):
            raise InputError("棋盘是正方形，两边要一样大，比如 {0}*{0}".format(int(side)))
        return int(side)

    def _parse_move(self, name, rest):
        if not rest or " " in rest:
            raise InputError("请写一个坐标，比如 move D4，也可以直接输入 D4")
        return Command(name, (rest,))

    def _parse_save(self, name, rest):
        path = _unquote(rest)
        if not path:
            raise InputError("请写上文件名，比如 {} game1.sav".format(name))
        return Command(name, (path,))

    _parse_load = _parse_save
    _parse_replay = _parse_save

    def _parse_jump(self, name, rest):
        # jump end 跳到最后一步，步数交给后端去判断有没有超出
        if rest.lower() in END_WORDS:
            return Command(name, (None,))
        if not rest.isdigit():
            raise InputError("请写上跳到第几步，比如 jump 10，jump 0 回到开局，jump end 跳到最后")
        return Command(name, (int(rest),))

    def _parse_ai(self, name, rest):
        words = rest.split()
        if len(words) != 2:
            raise InputError("请写上哪一方和 AI 的级别，比如 ai 白 2 让白方由二级 AI 来下")
        level = self._levels.get(words[1].lower())
        if level is None:
            raise InputError("AI 的级别写成数字，比如 ai 白 1 或 ai 白 2")
        return Command(name, (self._seat(words[0]), level))

    def _parse_guest(self, name, rest):
        if not rest or " " in rest:
            raise InputError("请写上哪一方，比如 guest 白 让白方换回真人来下")
        return Command(name, (self._seat(rest),))

    def _parse_login(self, name, rest):
        # 密码不写在指令里，免得留在屏幕上，由界面另外问
        words = rest.split()
        if len(words) != 2:
            raise InputError("请写上哪一方和用户名，比如 login 黑 alice，密码接下来再输入")
        return Command(name, (self._seat(words[0]), words[1]))

    def _parse_register(self, name, rest):
        if not rest or " " in rest:
            raise InputError("请写上用户名，比如 register alice，密码接下来再输入")
        return Command(name, (rest,))

    def _parse_host(self, name, rest):
        # host、host 白、host 白 6000、host 6000 都可以，不写执哪一方就执黑
        stone, port = BLACK, DEFAULT_PORT
        for word in rest.split():
            if word.isdigit():
                port = self._port(word)
            else:
                stone = self._seat(word)
        return Command(name, (stone, port))

    def _parse_join(self, name, rest):
        words = rest.split()
        if not words or len(words) > 2:
            raise InputError("请写上对方的地址，比如 join 192.168.1.5，同一台电脑上就是 join 127.0.0.1")
        address, port = words[0], DEFAULT_PORT
        if len(words) == 2:
            port = self._port(words[1])
        elif address.count(":") == 1:          # 也可以写成 地址:端口
            address, text = address.split(":")
            port = self._port(text)
        return Command(name, (address, port))

    @staticmethod
    def _port(text):
        if not text.isdigit() or not 1 <= int(text) <= 65535:
            raise InputError("端口要写 1 到 65535 之间的整数，不写就用 {}".format(DEFAULT_PORT))
        return int(text)

    def _seat(self, word):
        stone = self._seats.get(word.lower())
        if stone is None:
            raise InputError("{} 不是黑方或白方，可以写 黑、白，或者 black、white".format(word))
        return stone

    def _parse_hint(self, name, rest):
        word = rest.lower()
        if word in ON_WORDS:
            return Command(name, (True,))
        if word in OFF_WORDS:
            return Command(name, (False,))
        if word:
            raise InputError("hint 后面可以写 on 或 off，不写就是切换")
        return Command(name, (None,))
