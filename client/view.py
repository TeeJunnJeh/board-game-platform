"""控制台界面。

界面由几个组件组成。先由导演者决定要哪些组件、按什么顺序，再由建造者把组件逐个建出来，
最后得到的屏幕对象可以反复绘制（建造者模式）。组件只从只读视图里取数据，不修改棋局。
容器也是组件，可以装别的组件，绘制时和普通组件一样调用 render（合成模式），
棋盘和右边的信息栏就是靠一个左右并排的容器摆在一起的。
"""

import itertools
import re
import unicodedata
from abc import ABC, abstractmethod

from gameplatform.coords import LETTERS
from gameplatform.stone import BLACK, WHITE

from .screen import ScreenBuilder
from .session import ALWAYS

WIDTH = 60          # 标题和分隔线的宽度
SIDE_WIDTH = 32     # 棋盘右边信息栏的宽度，19 路棋盘占 45 列，加上间隔和信息栏正好 80 列
LINE_WIDTH = 78     # 消息超过这个宽度就折行，80 列的窗口也不会被自动断开
GAP = "   "
USAGE = {
    "start": ("start 游戏 [大小]", "新开一局"),
    "load": ("load 文件名", "读取存档"),
    "move": ("D4 或 move D4", "落子"),
    "pass": ("pass", "虚着"),
    "undo": ("undo", "悔棋一步"),
    "resign": ("resign", "投子认负"),
    "restart": ("restart", "重新开始"),
    "save": ("save 文件名", "保存局面"),
    "ai": ("ai 白 2", "换成 AI"),
    "guest": ("guest 白", "换回游客"),
    "login": ("login 黑 名字", "登录账号"),
    "register": ("register 名字", "注册账号"),
    "records": ("records", "我的录像"),
    "seats": ("ai、login 等", "换人和账号"),
    "replay": ("replay 文件名", "回放存档"),
    "next": ("next 或回车", "下一步"),
    "back": ("back", "上一步"),
    "jump": ("jump 步数", "跳到某一步"),
    "stop": ("stop", "结束回放"),
    "online": ("host、join", "联机对战"),
    "host": ("host 黑 [端口]", "建房联机"),
    "join": ("join 地址", "加入联机"),
    "disconnect": ("disconnect", "断开联机"),
    "continue": ("continue", "继续对弈"),
    "hint": ("hint", "隐藏提示"),
    "help": ("help", "全部指令"),
    "quit": ("quit", "退出平台"),
}
SYNTAX_WIDTH = 19
LEGAL = "+"         # 黑白棋里能下的空位
SEAT_COMMANDS = ("ai", "guest", "login", "register", "records")     # 提示里合成一行，详细的看 help
GROUPS = {name: "seats" for name in SEAT_COMMANDS}
GROUPS.update(host="online", join="online")


def display_width(text):
    """控制台里汉字和全角符号占两列"""
    return sum(2 if unicodedata.east_asian_width(ch) in "WF" else 1 for ch in text)


def pad(text, width):
    return text + " " * (width - display_width(text))


def usage_line(name):
    syntax, meaning = USAGE[name]
    return pad(syntax, SYNTAX_WIDTH) + meaning


def wrap(text, width):
    """按显示宽度折行，尽量在逗号、句号后面断开"""
    lines, line = [], ""
    for piece in re.findall(r"[^，。]+[，。]?|[，。]", text):
        if line and display_width(line + piece) > width:
            lines.append(line)
            line = ""
        for ch in piece:
            if display_width(line + ch) > width:      # 一句本身就比一行长，只好从中间断开
                lines.append(line)
                line = ""
            line += ch
    if line:
        lines.append(line)
    return lines


class Component(ABC):
    @abstractmethod
    def render(self):
        """返回要显示的若干行文字"""


class Column(Component):
    """容器，把装进来的组件从上到下排列"""

    def __init__(self):
        self.children = []

    def add(self, component):
        self.children.append(component)

    def render(self):
        lines = []
        for child in self.children:
            lines.extend(child.render())
        return lines


class SideBySide(Component):
    """容器，左右两个组件并排，右边从左边最宽的一行之后开始"""

    def __init__(self, left, right):
        self.left = left
        self.right = right

    def render(self):
        left, right = self.left.render(), self.right.render()
        width = max(map(display_width, left), default=0)
        return [(pad(a, width) + GAP + b).rstrip() for a, b in itertools.zip_longest(left, right, fillvalue="")]


class TitleBar(Component):
    def render(self):
        return [" 棋类对战平台 ".center(WIDTH - 8, "=")]


class WelcomePanel(Component):
    def __init__(self, view):
        self._view = view

    def render(self):
        return ["还没有开始对局。可以下五子棋（gomoku）、围棋（go）或黑白棋（othello），",
                "棋盘大小 8 到 19（黑白棋只能是双数），例如输入 start go 9 开始一局 9 路围棋。",
                "现在的对弈双方 " + "，".join(seat_text(self._view, s) for s in (BLACK, WHITE))]


def seat_text(view, stone):
    """某一方是谁，有战绩的带上战绩"""
    player = view.player(stone)
    record = player.record_text()
    return "{} {}{}".format(stone.name, player.name, "（{}）".format(record) if record else "")


class BoardPanel(Component):
    def __init__(self, view):
        self._view = view

    def render(self):
        view = self._view
        size = view.size
        last = view.last_point          # 最后一手用括号标出来，大棋盘上也能马上找到
        legal = view.legal_points()
        letters = "    " + " ".join(LETTERS[:size])
        lines = [letters]
        for row in range(size):
            cells = []
            for col in range(size):
                stone = view.stone_at(row, col)
                if stone is not None:
                    cells.append(stone.symbol)
                else:
                    cells.append(LEGAL if (row, col) in legal else ".")
            marked = last.col if last is not None and last.row == row else None
            number = size - row
            lines.append("{:>3}{} {}".format(number, self._join(cells, marked), number))
        lines.append(letters)
        return lines

    @staticmethod
    def _join(cells, marked):
        """每格前面放一个空格，marked 那一格两边的空格换成括号"""
        text = ""
        for col, cell in enumerate(cells):
            if col == marked:
                text += "("
            elif marked is not None and col == marked + 1:
                text += ")"
            else:
                text += " "
            text += cell
        return text + (")" if marked == len(cells) - 1 else " ")


class StatusPanel(Component):
    def __init__(self, view):
        self._view = view

    def render(self):
        v = self._view
        lines = ["{} {} 路{}".format(v.title, v.size, "  " + v.rule_name if v.rule_name else ""),
                 "{}  共 {} 手".format(v.state_name, v.move_count)]
        if not v.over:
            lines.append("轮到 {}({})".format(v.current.name, v.current.symbol))
        for stone in (BLACK, WHITE):
            first, *rest = wrap(stone.symbol + " " + seat_text(v, stone), SIDE_WIDTH)
            lines += [first] + ["  " + text for text in rest]
        if v.counts is not None:
            lines.append("棋子数 {} {}  {} {}".format(BLACK.name, v.counts[BLACK], WHITE.name, v.counts[WHITE]))
            if not v.over:
                lines.append("{} 是现在可以下的位置".format(LEGAL))
        if v.last_move:
            lines.append("上一手 {}".format(v.last_move))
        if v.captures is not None:
            lines.append("提子 {} {}  {} {}".format(BLACK.name, v.captures[BLACK], WHITE.name, v.captures[WHITE]))
            lines.append("连续虚着 {}".format(v.passes))
        if v.over:
            first, *rest = wrap(v.result, SIDE_WIDTH - 5)
            lines.append("结果 " + first)
            lines += ["     " + text for text in rest]
        if v.replay_progress is not None:
            lines.append("回放 {} / {} 步".format(*v.replay_progress))
        elif "undo" in v.commands:          # 结束以后、联机时、双方都是 AI 时不能悔棋，也就不显示次数
            lines.append("可悔棋 {} {} 次  {} {} 次".format(BLACK.name, v.undo_left(BLACK), WHITE.name, v.undo_left(WHITE)))
        return lines


class MessagePanel(Component):
    def __init__(self, client):
        self._client = client

    def render(self):
        mark = "[出错] " if self._client.last_failed else "> "
        indent = " " * display_width(mark)
        lines = ["-" * WIDTH]
        for text in self._client.message.split("\n"):
            lines += [indent + part for part in wrap(text, LINE_WIDTH - len(indent)) or [""]]
        lines[1] = mark + lines[1][len(indent):]
        return lines


class HintPanel(Component):
    def __init__(self, view, client):
        self._view = view
        self._client = client

    def render(self):
        lines = ["", "现在可以用的指令（{}）".format(self._view.state_name)]
        shown = []
        for name in self._client.available_commands() + self._client.extra_commands() + ALWAYS:
            name = GROUPS.get(name, name)
            if name not in shown:
                shown.append(name)
        lines += ["  " + usage_line(name) for name in shown]
        return lines


class HintReminder(Component):
    def render(self):
        return ["", "提示已隐藏，输入 hint 重新显示"]


class Screen(Column):
    """建造的产品，最外层的容器"""

    def text(self):
        return "\n".join(self.render())


class ConsoleScreenBuilder(ScreenBuilder):
    """建造控制台用的文字组件，并决定组件摆在哪里。
    有棋盘时，状态和提示放进棋盘右边的信息栏，消息占整行放在最下面。
    图形界面另有自己的建造者（gui_view.py），导演者是同一个"""

    def __init__(self, view, client):
        self._view = view
        self._client = client
        self.reset()

    def reset(self):
        self._screen = Screen()
        self._side = None

    def build_title(self):
        self._screen.add(TitleBar())

    def build_welcome(self):
        self._screen.add(WelcomePanel(self._view))

    def build_board(self):
        self._side = Column()
        self._screen.add(SideBySide(BoardPanel(self._view), self._side))

    def build_status(self):
        self._place(StatusPanel(self._view))

    def build_hints(self):
        self._place(HintPanel(self._view, self._client))

    def build_hint_reminder(self):
        self._place(HintReminder())

    def build_message(self):
        self._screen.add(MessagePanel(self._client))

    def _place(self, component):
        (self._screen if self._side is None else self._side).add(component)

    def result(self):
        return self._screen
