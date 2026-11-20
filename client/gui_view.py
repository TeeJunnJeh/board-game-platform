"""图形界面的组件和建造者。

和控制台一样，先由导演者决定要哪些组件，再由这里的建造者把窗口组件建出来。
组件只从只读视图里取数据，用户点了哪里交给客户端处理，组件自己不碰棋局，显示和业务逻辑是分开的。
容器也是组件，刷新时把刷新交给装在里面的组件（合成模式）。
"""

import math
import tkinter as tk
from abc import ABC, abstractmethod

from gameplatform.coords import LETTERS
from gameplatform.stone import BLACK, WHITE

from .screen import ScreenBuilder
from .session import ALWAYS

FONT = ("Microsoft YaHei UI", 10)
SMALL_FONT = ("Microsoft YaHei UI", 9)
TITLE_FONT = ("Microsoft YaHei UI", 15, "bold")
BG = "#f3eee4"
WOOD = "#dcb35c"
LINE = "#4a3519"
TEXT = "#202020"
ERROR = "#b3261e"
MARK = "#d7261e"
USAGE = {
    "start": "在上方选好棋类和大小，点“开始”",
    "load": "点“读取”打开存档",
    "move": "点棋盘上的交叉点落子",
    "pass": "点“虚着”，这一手不落子",
    "undo": "点“悔棋”撤回最后一手",
    "resign": "点“认输”投子认负",
    "restart": "点“重新开始”按原来的设置重下",
    "save": "点“保存”把局面存到文件",
    "hint": "点“隐藏提示”收起这些提示",
    "help": "点“帮助”查看用法和规则",
    "quit": "点“退出”或关闭窗口",
}


class GuiComponent(ABC):
    widget = None       # 组件对应的窗口部件，由容器负责摆放

    @abstractmethod
    def refresh(self):
        """按当前局面更新显示"""


class Box(GuiComponent):
    """容器，装进来的组件从上到下（side="top"）或从左到右（side="left"）排列。
    给了宽和高时大小固定，里面的内容变了窗口也不会跟着伸缩"""

    def __init__(self, parent, side="top", width=None, height=None):
        self.widget = tk.Frame(parent, bg=BG)
        if width is not None:
            self.widget.configure(width=width, height=height)
            self.widget.pack_propagate(False)
        self._side = side
        self.children = []

    def add(self, component, **options):
        self.children.append(component)
        component.widget.pack(side=self._side, anchor="nw", **options)

    def refresh(self):
        for child in self.children:
            child.refresh()


class GuiScreen(Box):
    """建造的产品，最外层的容器。版面变了就整个换掉"""

    def destroy(self):
        self.widget.destroy()


class TitleBar(GuiComponent):
    def __init__(self, parent):
        self.widget = tk.Label(parent, text="棋类对战平台", font=TITLE_FONT, bg=BG, fg=TEXT)

    def refresh(self):
        pass


class WelcomePanel(GuiComponent):
    """还没开局时占住棋盘的位置，开局后窗口大小不变"""

    def __init__(self, parent, side):
        self.widget = tk.Canvas(parent, width=side, height=side, bg=WOOD, highlightthickness=0)
        self.widget.create_text(side / 2, side / 2, font=FONT, fill=LINE, justify="center",
                                text="还没有开始对局\n\n在上方选好棋类和棋盘大小，点“开始”\n也可以点“读取”打开以前的存档")

    def refresh(self):
        pass


class BoardPanel(GuiComponent):
    """画棋盘和棋子，把鼠标点击换成棋盘上的位置交给客户端。
    每个交叉点放一个图片项，落子、提子时只改它显示哪张图片，换了棋盘大小才重新画"""

    def __init__(self, parent, view, images, on_click, on_miss, side):
        self._view = view
        self._images = images
        self._on_click = on_click
        self._on_miss = on_miss
        self._side = side
        self.widget = tk.Canvas(parent, width=side, height=side, bg=WOOD, highlightthickness=0, cursor="hand2")
        self.widget.bind("<Button-1>", self.press)
        self.size = None
        self._items = []
        self._shown = []
        self._marker = None

    def refresh(self):
        view = self._view
        if view.size != self.size:
            self._draw_board(view.size)
        canvas = self.widget
        for row in range(self.size):
            for col in range(self.size):
                stone = view.stone_at(row, col)
                if stone is self._shown[row][col]:
                    continue
                item = self._items[row][col]
                if stone is None:
                    canvas.itemconfigure(item, state="hidden")
                else:
                    canvas.itemconfigure(item, image=self._images.get(stone, self.diameter), state="normal")
                self._shown[row][col] = stone
        last = view.last_point          # 最后一手用红点标出来
        if last is None:
            canvas.itemconfigure(self._marker, state="hidden")
        else:
            x, y = self.center(last.row, last.col)
            r = max(3, round(self.diameter * 0.13))
            canvas.coords(self._marker, x - r, y - r, x + r, y + r)
            canvas.itemconfigure(self._marker, state="normal")
            canvas.tag_raise(self._marker)

    def center(self, row, col):
        # 取整到像素，线和棋子用同一个整数坐标，棋子不会偏离交叉点一个像素
        return round(self._margin + col * self._cell), round(self._margin + row * self._cell)

    def point_at(self, x, y):
        """把点击位置换成最近的交叉点 (行, 列)。点在棋盘外，或者离交叉点太远分不清时返回 None"""
        if self.size is None:
            return None
        row = round((y - self._margin) / self._cell)
        col = round((x - self._margin) / self._cell)
        if not (0 <= row < self.size and 0 <= col < self.size):
            return None
        cx, cy = self.center(row, col)
        if math.hypot(x - cx, y - cy) > self._cell * 0.48:
            return None
        return row, col

    def press(self, event):
        point = self.point_at(event.x, event.y)
        if point is None:
            self._on_miss()
        else:
            self._on_click(*point)

    def _draw_board(self, size):
        canvas = self.widget
        canvas.delete("all")
        self.size = size
        self._margin = self._side * 0.07
        self._cell = (self._side - 2 * self._margin) / (size - 1)
        self.diameter = max(8, int(self._cell * 0.94))
        low, high = self.center(0, 0)[0], self.center(0, size - 1)[0]
        for i in range(size):
            pos = self.center(0, i)[0]
            width = 2 if i in (0, size - 1) else 1
            canvas.create_line(pos, low, pos, high, fill=LINE, width=width)
            canvas.create_line(low, pos, high, pos, fill=LINE, width=width)
            # 坐标写法和控制台一样，列字母跳过 I，最下面一行是 1
            for x, y, text in ((pos, low / 2, LETTERS[i]), (pos, self._side - low / 2, LETTERS[i]),
                               (low / 2, pos, str(size - i)), (self._side - low / 2, pos, str(size - i))):
                canvas.create_text(x, y, text=text, font=SMALL_FONT, fill=LINE)
        for row, col in self._star_points(size):
            x, y = self.center(row, col)
            r = max(2.5, self._cell * 0.1)
            canvas.create_oval(x - r, y - r, x + r, y + r, fill=LINE, outline=LINE)
        self._items = [[canvas.create_image(*self.center(row, col), state="hidden") for col in range(size)]
                       for row in range(size)]
        self._shown = [[None] * size for _ in range(size)]
        # 用不描边的实心点，Tk 在 Windows 上挪走 2 像素宽的圆圈时，旧位置边上会残留一个像素
        self._marker = canvas.create_oval(0, 0, 0, 0, fill=MARK, outline="", state="hidden")

    @staticmethod
    def _star_points(size):
        """星位，离边第 4 条线（小棋盘第 3 条）的四个角，单数路再加中间，大棋盘再加四边的中点"""
        edge = 3 if size >= 13 else 2
        far = size - 1 - edge
        points = [(edge, edge), (edge, far), (far, edge), (far, far)]
        if size % 2:
            mid = size // 2
            points.append((mid, mid))
            if size >= 17:
                points += [(edge, mid), (far, mid), (mid, edge), (mid, far)]
        return points


class StatusPanel(GuiComponent):
    def __init__(self, parent, view, images, width):
        self._view = view
        self._images = images
        self.widget = tk.Frame(parent, bg=BG)
        options = dict(bg=BG, fg=TEXT, font=FONT, justify="left", anchor="w", wraplength=width)
        self._head = tk.Label(self.widget, **options)
        self._turn = tk.Label(self.widget, compound="left", padx=0, **options)
        self._body = tk.Label(self.widget, **options)
        for label in (self._head, self._turn, self._body):
            label.pack(side="top", anchor="w", fill="x")

    def refresh(self):
        v = self._view
        self._head.configure(text="{} {} 路{}\n{}  共 {} 手".format(
            v.title, v.size, "  " + v.rule_name if v.rule_name else "", v.state_name, v.move_count))
        # 结束后这一行换成结果，结果较长，单独占一段自动折行
        if v.over:
            self._turn.configure(text=v.result, image="")
        else:
            self._turn.configure(text=" 轮到{}".format(v.current.name), image=self._images.get(v.current, 18))
        lines = []
        if v.last_move:
            lines.append("上一手 {}".format(v.last_move))
        if v.captures is not None:
            lines.append("提子 {} {}  {} {}".format(BLACK.name, v.captures[BLACK], WHITE.name, v.captures[WHITE]))
            lines.append("连续虚着 {}".format(v.passes))
        if not v.over:
            lines.append("可悔棋 {} {} 次  {} {} 次".format(
                BLACK.name, v.undo_left(BLACK), WHITE.name, v.undo_left(WHITE)))
        self._body.configure(text="\n".join(lines))


class HintPanel(GuiComponent):
    def __init__(self, parent, view, width):
        self._view = view
        self.widget = tk.Label(parent, bg=BG, fg=TEXT, font=FONT, justify="left", anchor="w", wraplength=width)

    def refresh(self):
        lines = ["现在可以做的操作（{}）".format(self._view.state_name)]
        lines += ["· " + USAGE[name] for name in self._view.commands + ALWAYS]
        self.widget.configure(text="\n".join(lines))


class HintReminder(GuiComponent):
    def __init__(self, parent):
        self.widget = tk.Label(parent, text="提示已隐藏，点“显示提示”可以重新显示", bg=BG, fg=TEXT, font=FONT)

    def refresh(self):
        pass


class MessagePanel(GuiComponent):
    def __init__(self, parent, session, width):
        self._session = session
        self.widget = tk.Label(parent, bg=BG, font=FONT, justify="left", anchor="nw", wraplength=width, height=2)

    def refresh(self):
        failed = self._session.last_failed
        self.widget.configure(text=("[出错] " if failed else "") + self._session.message, fg=ERROR if failed else TEXT)


class GuiScreenBuilder(ScreenBuilder):
    """建造图形界面的组件，并决定摆在哪里。棋盘（还没开局时是欢迎画面）在左，状态和提示在右，
    消息在最下面一整行。右边一栏大小固定，内容变化时窗口不会跳动"""

    def __init__(self, master, session, images, on_click, on_miss, board_side, side_width):
        self._master = master
        self._session = session
        self._view = session.platform.view
        self._images = images
        self._on_click = on_click
        self._on_miss = on_miss
        self._board_side = board_side
        self._side_width = side_width
        self.reset()

    def reset(self):
        self._screen = GuiScreen(self._master)
        self._side = None

    def build_title(self):
        self._screen.add(TitleBar(self._screen.widget), pady=(0, 6))

    def build_welcome(self):
        self._body(lambda parent: WelcomePanel(parent, self._board_side))

    def build_board(self):
        self._body(lambda parent: BoardPanel(parent, self._view, self._images, self._on_click, self._on_miss,
                                             self._board_side))

    def _body(self, make_left):
        body = Box(self._screen.widget, side="left")
        body.add(make_left(body.widget))
        self._side = Box(body.widget, width=self._side_width, height=self._board_side)
        body.add(self._side, padx=(16, 0))
        self._screen.add(body)

    def build_status(self):
        self._side.add(StatusPanel(self._side.widget, self._view, self._images, self._side_width), fill="x")

    def build_hints(self):
        self._side.add(HintPanel(self._side.widget, self._view, self._side_width), fill="x", pady=(14, 0))

    def build_hint_reminder(self):
        self._side.add(HintReminder(self._side.widget), pady=(14, 0))

    def build_message(self):
        width = self._board_side + 16 + self._side_width
        self._screen.add(MessagePanel(self._screen.widget, self._session, width), fill="x", pady=(8, 0))

    def result(self):
        return self._screen
