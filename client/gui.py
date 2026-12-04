"""图形界面客户端，运行 python main.py --gui 打开。"""

import sys
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from gameplatform.board import MAX_SIZE, MIN_SIZE
from gameplatform.coords import LETTERS

from .commands import DEFAULT_SIZE, Command
from .gui_view import BG, FONT, GuiScreenBuilder
from .images import StoneImages
from .screen import ScreenDirector
from .session import Session

RULES = {"数子法": "area", "数目法": "territory"}
SAVE_TYPES = [("棋局存档", "*.sav"), ("所有文件", "*.*")]


class ControlBar:
    """窗口上方的按钮和开局设置，相当于控制台的指令输入行，不属于建造出来的屏幕。
    只创建一次，之后按平台当前阶段能用的操作启用或停用"""

    def __init__(self, master, client):
        self._client = client
        self.widget = tk.Frame(master, bg=BG)
        settings = tk.Frame(self.widget, bg=BG)
        actions = tk.Frame(self.widget, bg=BG)
        settings.pack(side="top", anchor="w")
        actions.pack(side="top", anchor="w", pady=(6, 0))

        self._kinds = {title: key for key, title in client.platform.kinds().items()}
        self.kind = ttk.Combobox(settings, values=list(self._kinds), state="readonly", width=7, font=FONT)
        self.size = ttk.Combobox(settings, state="readonly", width=4, font=FONT)
        self.rule = ttk.Combobox(settings, values=list(RULES), state="readonly", width=7, font=FONT)
        self.kind.current(0)
        self.rule.current(0)
        self.kind.bind("<<ComboboxSelected>>", self._kind_changed)
        self.start_button = ttk.Button(settings, text="开始", command=self._start)
        for text, widget in (("棋类", self.kind), ("大小", self.size), ("计分", self.rule), (None, self.start_button)):
            if text:
                tk.Label(settings, text=text, bg=BG, font=FONT).pack(side="left", padx=(0, 4))
            widget.pack(side="left", padx=(0, 14))

        self.buttons = {}
        for name, text, action in (("restart", "重新开始", lambda: client.send(Command("restart"))),
                                   ("pass", "虚着", lambda: client.send(Command("pass"))),
                                   ("undo", "悔棋", lambda: client.send(Command("undo"))),
                                   ("resign", "认输", lambda: client.send(Command("resign"))),
                                   ("save", "保存…", client.save),
                                   ("load", "读取…", client.load)):
            self.buttons[name] = ttk.Button(actions, text=text, command=action)
            self.buttons[name].pack(side="left", padx=(0, 6))
        self.hint_button = ttk.Button(actions, command=client.toggle_hints)
        self.hint_button.pack(side="left", padx=(18, 6))
        ttk.Button(actions, text="帮助", command=client.show_help).pack(side="left", padx=(0, 6))
        ttk.Button(actions, text="退出", command=client.quit).pack(side="left")
        self._kind_changed()

    def _kind_key(self):
        return self._kinds[self.kind.get()]

    def _kind_changed(self, event=None):
        key = self._kind_key()
        # 黑白棋只有双数的大小，下拉框里只列能用的
        self.size.configure(values=list(self._client.platform.sizes(key)))
        self.size.set(DEFAULT_SIZE[key])
        self.refresh()

    def _start(self):
        key = self._kind_key()
        rule = RULES[self.rule.get()] if key == "go" else None      # 只有围棋有计分方法可选
        self._client.send(Command("start", (key, int(self.size.get()), rule)))

    def refresh(self):
        commands = self._client.platform.view.commands
        for name, button in self.buttons.items():
            _enable(button, name in commands)
        can_start = "start" in commands
        for widget in (self.kind, self.size, self.start_button):
            _enable(widget, can_start)
        _enable(self.rule, can_start and self._kind_key() == "go")
        self.hint_button.configure(text="隐藏提示" if self._client.show_hints else "显示提示")


def _enable(widget, on):
    widget.state(["!disabled"] if on else ["disabled"])


class GuiClient(Session):
    """把鼠标操作变成和控制台一样的指令对象交给会话执行，再刷新窗口"""

    SHOW_HINTS_AGAIN = "点“显示提示”可以重新显示"

    def __init__(self, master, platform=None):
        super().__init__(platform)
        self.master = master
        master.title("棋类对战平台")
        master.configure(bg=BG, padx=16, pady=12)
        master.resizable(False, False)          # 棋盘大小按屏幕算好了，拉大窗口只会多出空白
        ttk.Style(master).configure(".", font=FONT)
        # 屏幕缩放比例不同时按比例放大，棋盘太高放不下时缩小
        scale = master.winfo_fpixels("1i") / 96
        board = min(round(560 * scale), master.winfo_screenheight() - round(260 * scale))
        self._director = ScreenDirector()
        self._builder = GuiScreenBuilder(master, self, StoneImages(master), self.click, self.missed, board,
                                         round(290 * scale))
        self.controls = ControlBar(master, self)
        self.controls.widget.pack(side="top", fill="x", pady=(0, 10))
        self.screen = None
        self._layout = None
        master.protocol("WM_DELETE_WINDOW", self.quit)
        self.refresh()

    def send(self, command):
        self.execute(command)
        self.refresh()
        return self.message

    def click(self, row, col):
        if "move" not in self.platform.view.commands:
            # 有棋盘又不能落子只能是棋局已经结束，后端的提示是按控制台指令写的，这里换成按钮的说法
            return self._tell("这局棋已经结束，不能再落子。可以点“开始”新开一局，或者点“重新开始”", failed=True)
        # 换成和控制台一样的坐标写法，反馈里的位置也就和棋盘上标的一致
        return self.send(Command("move", ("{}{}".format(LETTERS[col], self.platform.view.size - row),)))

    def missed(self):
        if self.platform.view.on_cells:
            return self._tell("请点在棋盘的格子里", failed=True)
        return self._tell("请点在棋盘的交叉点上，点在几条线中间分不清要下在哪里", failed=True)

    def save(self):
        path = filedialog.asksaveasfilename(parent=self.master, title="保存局面", defaultextension=".sav",
                                            filetypes=SAVE_TYPES)
        if not path:
            return self._tell("没有选择文件，局面没有保存")
        return self.send(Command("save", (path,)))

    def load(self):
        path = filedialog.askopenfilename(parent=self.master, title="读取存档", filetypes=SAVE_TYPES)
        if not path:
            return self._tell("没有选择文件，当前局面不变")
        return self.send(Command("load", (path,)))

    def toggle_hints(self):
        return self.send(Command("hint", (None,)))

    def show_help(self):
        messagebox.showinfo("帮助", self.help_text(), parent=self.master)

    def help_text(self):
        return "\n".join([
            "在窗口上方选好棋类、棋盘大小（{} 到 {} 路）和计分方法，点“开始”。".format(MIN_SIZE, MAX_SIZE),
            "五子棋和围棋点交叉点落子，黑白棋点格子落子，红点标出的是最后一手。",
            "虚着只有围棋可以用，双方连续虚着就终局计分。",
            "每方每局可以悔棋 {} 次，棋局结束后不能悔棋。".format(self.platform.view.undo_limit),
            "“保存”和“读取”会打开文件对话框，存档和控制台版通用。",
            "",
            "五子棋不设禁手，连成五子或更多就赢，棋盘下满算平局。",
            "围棋终局时不判断死子，棋盘上的子都算活棋，死子要在终局前提掉。",
            "黑白棋要夹住对方的子才能落子，带小圆点的是现在能下的格子；一方无处可下时自动弃权，",
            "双方都无处可下或者棋盘下满时，棋子多的一方获胜。棋盘只能是双数路。",
        ])

    def quit(self):
        if self.unsaved and not messagebox.askyesno("退出", "这局棋还没有保存，确定要退出吗？", parent=self.master,
                                                    icon="warning"):
            self._tell("已取消退出，可以先点“保存”把这局存下来")
            return False
        self.master.destroy()
        return True

    def _tell(self, text, failed=False):
        # 没有交给后端的操作，比如取消了对话框，也要告诉用户发生了什么
        self.message = text
        self.last_failed = failed
        self.refresh()
        return text

    def refresh(self):
        layout = (self.platform.view.started, self.show_hints)
        # 版面变了才重新建造，平时只是让原来的组件按新局面刷新
        if layout != self._layout:
            if self.screen is not None:
                self.screen.destroy()
            self.screen = self._director.construct(self._builder, *layout)
            self.screen.widget.pack(side="top", fill="both", expand=True)
            self._layout = layout
        self.screen.refresh()
        self.controls.refresh()


def run():
    _dpi_aware()
    root = tk.Tk()
    GuiClient(root)
    root.mainloop()


def _dpi_aware():
    # Windows 缩放不是 100% 时，不声明的话系统会把窗口拉伸，字和线都发虚
    if sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except (AttributeError, OSError):
            pass
