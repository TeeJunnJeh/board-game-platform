"""控制台界面。

界面由几个组件组成。先由导演者决定要哪些组件、按什么顺序，再由建造者把组件逐个建出来，
最后得到的屏幕对象可以反复绘制（建造者模式）。组件只从只读视图里取数据，不修改棋局。
"""

from abc import ABC, abstractmethod

from gameplatform.coords import LETTERS
from gameplatform.stone import BLACK, WHITE

WIDTH = 60
USAGE = {
    "start": "start 游戏 [大小] [计分]   开始新游戏，如 start go 19、start 五子棋 15",
    "load": "load 文件名                读取存档，覆盖当前局面",
    "move": "D4 或 move D4              在指定位置落子",
    "pass": "pass                       虚着，这一手不落子",
    "undo": "undo                       悔棋一步",
    "resign": "resign                     投子认负",
    "restart": "restart                    按当前设置重新开始",
    "save": "save 文件名                把当前局面保存到文件",
}
ALWAYS = ("hint                       隐藏提示（再输入一次重新显示）",
          "help                       查看全部指令      quit  退出")


class Component(ABC):
    @abstractmethod
    def render(self):
        """返回要显示的若干行文字"""


class TitleBar(Component):
    def render(self):
        return [" 棋类对战平台 ".center(WIDTH - 8, "=")]


class WelcomePanel(Component):
    def __init__(self, view):
        self._view = view

    def render(self):
        return ["还没有开始对局。可以下五子棋（gomoku）或围棋（go），",
                "棋盘大小 8 到 19，例如输入 start go 9 开始一局 9 路围棋。"]


class BoardPanel(Component):
    def __init__(self, view):
        self._view = view

    def render(self):
        view = self._view
        size = view.size
        letters = "    " + " ".join(LETTERS[:size])
        lines = [letters]
        for row in range(size):
            cells = []
            for col in range(size):
                stone = view.stone_at(row, col)
                cells.append(stone.symbol if stone else ".")
            number = size - row
            lines.append("{:>3} {}  {}".format(number, " ".join(cells), number))
        lines.append(letters)
        return lines


class StatusPanel(Component):
    def __init__(self, view):
        self._view = view

    def render(self):
        v = self._view
        head = "{} {} 路{}   {}   第 {} 手".format(
            v.title, v.size, "（{}）".format(v.rule_name) if v.rule_name else "", v.state_name, v.move_count)
        if not v.over:
            head += "   轮到 {}({})".format(v.current.name, v.current.symbol)
        lines = [head, "{}用 {}，{}用 {}".format(BLACK.name, BLACK.symbol, WHITE.name, WHITE.symbol)]
        extra = []
        if v.last_move:
            extra.append("上一手 {}".format(v.last_move))
        if v.captures is not None:
            extra.append("提子 黑方 {} 白方 {}".format(v.captures[BLACK], v.captures[WHITE]))
            extra.append("连续虚着 {}".format(v.passes))
        if extra:
            lines.append("   ".join(extra))
        lines.append("悔棋剩余 黑方 {} 次 白方 {} 次（每局 {} 次）".format(
            v.undo_left(BLACK), v.undo_left(WHITE), v.undo_limit))
        if v.over:
            lines.append("结果 {}".format(v.result))
        return lines


class MessagePanel(Component):
    def __init__(self, client):
        self._client = client

    def render(self):
        mark = "[出错] " if self._client.last_failed else "> "
        return ["-" * WIDTH, mark + self._client.message]


class HintPanel(Component):
    def __init__(self, view):
        self._view = view

    def render(self):
        lines = ["-" * WIDTH, "现在可以用的指令（{}）".format(self._view.state_name)]
        lines += ["  " + USAGE[name] for name in self._view.commands]
        lines += ["  " + text for text in ALWAYS]
        return lines


class HintReminder(Component):
    def render(self):
        return ["（操作提示已隐藏，输入 hint 重新显示）"]


class Screen:
    """建造的产品，一组按顺序排好的组件"""

    def __init__(self):
        self.components = []

    def add(self, component):
        self.components.append(component)

    def render(self):
        lines = []
        for component in self.components:
            lines.extend(component.render())
        return "\n".join(lines)


class ScreenBuilder(ABC):
    """抽象建造者，每种组件一个建造方法"""

    @abstractmethod
    def reset(self): ...

    @abstractmethod
    def build_title(self): ...

    @abstractmethod
    def build_welcome(self): ...

    @abstractmethod
    def build_board(self): ...

    @abstractmethod
    def build_status(self): ...

    @abstractmethod
    def build_message(self): ...

    @abstractmethod
    def build_hints(self): ...

    @abstractmethod
    def build_hint_reminder(self): ...

    @abstractmethod
    def result(self): ...


class ConsoleScreenBuilder(ScreenBuilder):
    """建造控制台用的文字组件。以后做图形界面时，另写一个建造者建图形组件，导演者不用改"""

    def __init__(self, view, client):
        self._view = view
        self._client = client
        self._screen = Screen()

    def reset(self):
        self._screen = Screen()

    def build_title(self):
        self._screen.add(TitleBar())

    def build_welcome(self):
        self._screen.add(WelcomePanel(self._view))

    def build_board(self):
        self._screen.add(BoardPanel(self._view))

    def build_status(self):
        self._screen.add(StatusPanel(self._view))

    def build_message(self):
        self._screen.add(MessagePanel(self._client))

    def build_hints(self):
        self._screen.add(HintPanel(self._view))

    def build_hint_reminder(self):
        self._screen.add(HintReminder())

    def result(self):
        return self._screen


class ScreenDirector:
    """导演者，决定界面由哪些组件组成、先后顺序如何，不关心组件具体怎么画"""

    def construct(self, builder, started, show_hints):
        builder.reset()
        builder.build_title()
        if started:
            builder.build_board()
            builder.build_status()
        else:
            builder.build_welcome()
        builder.build_message()
        if show_hints:
            builder.build_hints()
        else:
            builder.build_hint_reminder()
        return builder.result()
