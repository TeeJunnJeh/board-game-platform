"""图形界面客户端，运行 python main.py --gui 打开。"""

import sys
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from gameplatform.board import MAX_SIZE, MIN_SIZE
from gameplatform.coords import LETTERS
from gameplatform.stone import BLACK, WHITE, Stone

from .commands import DEFAULT_PORT, DEFAULT_SIZE, Command
from .gui_view import BG, ERROR, FONT, GuiScreenBuilder
from .images import StoneImages
from .screen import ScreenDirector
from .session import Session

RULES = {"数子法": "area", "数目法": "territory"}
SAVE_TYPES = [("棋局存档", "*.sav"), ("所有文件", "*.*")]
SEAT_CHOICES = {"游客": None, "AI 一级": 1, "AI 二级": 2, "AI 三级": 3}
AI_DELAY = 500      # AI 落子前停顿的毫秒数，让人先看清上一手
REPLAY_DELAY = 800  # 自动播放时每一步之间的毫秒数
POLL_DELAY = 50     # AI 在后台想的时候，隔这么久看一次想好了没有
NETWORK_POLL = 100  # 联机时隔这么久看一次对方有没有发来消息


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

        # 第三行平时是对弈双方，回放时换成翻看用的按钮，回放时本来也不能换人
        third = tk.Frame(self.widget, bg=BG)
        third.pack(side="top", anchor="w", fill="x", pady=(6, 0))
        seats = self.seats_row = tk.Frame(third, bg=BG)
        self.replay_row = tk.Frame(third, bg=BG)
        self.replay_buttons = {}
        for name, text, action in (("first", "开头", lambda: client.send(Command("jump", (0,)))),
                                   ("back", "上一步", lambda: client.send(Command("back"))),
                                   ("next", "下一步", lambda: client.send(Command("next"))),
                                   ("last", "结尾", lambda: client.send(Command("jump", (None,)))),
                                   ("auto", "自动播放", client.toggle_auto_replay),
                                   ("stop", "结束回放", lambda: client.send(Command("stop")))):
            self.replay_buttons[name] = ttk.Button(self.replay_row, text=text, command=action)
            self.replay_buttons[name].pack(side="left", padx=(0, 6))
        self.seat_boxes = {}
        self.login_buttons = {}
        for stone in (BLACK, WHITE):
            tk.Label(seats, text=stone.name, bg=BG, font=FONT).pack(side="left", padx=(0, 4))
            box = ttk.Combobox(seats, values=list(SEAT_CHOICES), state="readonly", width=10, font=FONT)
            box.bind("<<ComboboxSelected>>", lambda event, s=stone: self._seat_changed(s))
            box.pack(side="left", padx=(0, 4))
            self.seat_boxes[stone] = box
            self.login_buttons[stone] = ttk.Button(seats, text="登录…", command=lambda s=stone: client.open_login(s))
            self.login_buttons[stone].pack(side="left", padx=(0, 14))
        self.pause_button = ttk.Button(seats, command=client.toggle_pause)
        self.pause_button.pack(side="left", padx=(0, 6))
        self.records_button = ttk.Button(seats, text="录像…", command=client.open_records)
        self.records_button.pack(side="left", padx=(0, 6))
        self.online_button = ttk.Button(seats, text="联机…", command=client.open_online)
        self.online_button.pack(side="left")

        self.buttons = {}
        for name, text, action in (("restart", "重新开始", lambda: client.send(Command("restart"))),
                                   ("pass", "虚着", lambda: client.send(Command("pass"))),
                                   ("undo", "悔棋", lambda: client.send(Command("undo"))),
                                   ("resign", "认输", lambda: client.send(Command("resign"))),
                                   ("save", "保存…", client.save),
                                   ("load", "读取…", client.load),
                                   ("replay", "回放…", client.open_replay)):
            self.buttons[name] = ttk.Button(actions, text=text, command=action, width=8)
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

    def _seat_changed(self, stone):
        level = SEAT_CHOICES[self.seat_boxes[stone].get()]
        self._client.send(Command("guest", (stone,)) if level is None else Command("ai", (stone, level)))

    def refresh(self):
        client = self._client
        view = client.platform.view
        commands = client.available_commands()
        for name, button in self.buttons.items():
            _enable(button, name in commands)
        can_start = "start" in commands
        for widget in (self.kind, self.size, self.start_button):
            _enable(widget, can_start)
        _enable(self.rule, can_start and self._kind_key() == "go")
        # 下拉框总是显示平台上实际坐着的是谁，换人失败时也会变回去
        for stone, box in self.seat_boxes.items():
            player = view.seat(stone)
            box.set(seat_choice(player))
            # 联机或者等人加入时，两边坐的是谁已经定了
            connected = bool(client.online or client.hosting)
            _enable(box, "ai" in commands and not connected)
            _enable(self.login_buttons[stone], "login" in commands and not connected)
        self.pause_button.configure(text="继续" if client.paused else "暂停")
        _enable(self.pause_button, client.both_ai and view.ai_to_move)
        _enable(self.records_button, "records" in commands and any(view.seat(s).has_account for s in (BLACK, WHITE)))
        self.hint_button.configure(text="隐藏提示" if client.show_hints else "显示提示")
        progress = view.replay_progress
        shown, hidden = (self.replay_row, self.seats_row) if progress else (self.seats_row, self.replay_row)
        hidden.pack_forget()
        shown.pack(side="left")
        if progress:
            position, total = progress
            for name, on in (("first", position > 0), ("back", position > 0), ("next", position < total),
                             ("last", position < total), ("auto", position < total)):
                _enable(self.replay_buttons[name], on)
            self.replay_buttons["auto"].configure(text="停止播放" if client.auto_replay else "自动播放")


def _enable(widget, on):
    widget.state(["!disabled"] if on else ["disabled"])


def seat_choice(player):
    """下拉框里显示的文字，登录的用户显示用户名"""
    if not player.is_ai:
        return player.name
    return next(text for text, level in SEAT_CHOICES.items() if level == player.level)


class OnlineDialog:
    """建房或者加入的小窗口。建了房以后窗口可以关掉，主窗口会接着等对方"""

    def __init__(self, client):
        self._client = client
        top = self.window = tk.Toplevel(client.master)
        top.title("联机对战")
        top.configure(bg=BG, padx=16, pady=12)
        top.resizable(False, False)
        top.transient(client.master)
        self.stone = tk.StringVar(value=BLACK.code)
        # 输入框要建在所在的那一行里面，建在外面再塞进去会被这一行挡住
        row = tk.Frame(top, bg=BG)
        row.pack(side="top", anchor="w")
        tk.Label(row, text="建房，我执", bg=BG, font=FONT).pack(side="left")
        for stone in (BLACK, WHITE):
            ttk.Radiobutton(row, text=stone.name, value=stone.code, variable=self.stone).pack(side="left", padx=(4, 0))
        tk.Label(row, text="端口", bg=BG, font=FONT).pack(side="left", padx=(12, 4))
        self.host_port = self._entry(row, str(DEFAULT_PORT), 7)
        self.host_port.pack(side="left")
        self.host_button = ttk.Button(row, text="建房", command=self.host)
        self.host_button.pack(side="left", padx=(12, 0))
        row = tk.Frame(top, bg=BG)
        row.pack(side="top", anchor="w", pady=(8, 0))
        tk.Label(row, text="加入，对方地址", bg=BG, font=FONT).pack(side="left")
        self.address = self._entry(row, "127.0.0.1", 16)
        self.address.pack(side="left", padx=(4, 0))
        tk.Label(row, text="端口", bg=BG, font=FONT).pack(side="left", padx=(12, 4))
        self.join_port = self._entry(row, str(DEFAULT_PORT), 7)
        self.join_port.pack(side="left")
        self.join_button = ttk.Button(row, text="加入", command=self.join)
        self.join_button.pack(side="left", padx=(12, 0))
        tk.Label(top, text="同一台电脑上开两个窗口时，加入的一方填 127.0.0.1。由建房的一方开局，联机时不能悔棋",
                 bg=BG, font=FONT, wraplength=460, justify="left").pack(side="top", anchor="w", pady=(8, 0))
        self.note = tk.Label(top, bg=BG, font=FONT, wraplength=460, justify="left")
        self.note.pack(side="top", anchor="w", pady=(4, 0))
        row = tk.Frame(top, bg=BG)
        row.pack(side="top", pady=(8, 0))
        self.leave_button = ttk.Button(row, text="断开", command=self.leave)
        self.leave_button.pack(side="left", padx=4)
        ttk.Button(row, text="关闭", command=self.close).pack(side="left", padx=4)
        self.refresh()

    @staticmethod
    def _entry(parent, text, width):
        entry = ttk.Entry(parent, font=FONT, width=width)
        entry.insert(0, text)
        return entry

    def host(self):
        port = self._port(self.host_port)
        if port is not None:
            self._send(Command("host", (Stone.from_code(self.stone.get()), port)))

    def join(self):
        port = self._port(self.join_port)
        address = self.address.get().strip()
        if not address:
            self._show("请填写对方的地址", True)
        elif port is not None:
            self._send(Command("join", (address, port)))

    def leave(self):
        self._send(Command("disconnect"))

    def _port(self, entry):
        text = entry.get().strip()
        if not text.isdigit() or not 1 <= int(text) <= 65535:
            self._show("端口要填 1 到 65535 之间的整数", True)
            return None
        return int(text)

    def _send(self, command):
        message = self._client.send(command)
        self._show(message, self._client.last_failed)
        self.refresh()

    def _show(self, text, failed=False):
        self.note.configure(text=text, fg=ERROR if failed else "#202020")

    def refresh(self):
        connected = bool(self._client.online or self._client.hosting)
        for button in (self.host_button, self.join_button):
            _enable(button, not connected)
        _enable(self.leave_button, connected)

    def close(self):
        self.window.destroy()


class RecordsDialog:
    """列出登录的玩家保存过的录像，选一个点“回放”"""

    def __init__(self, client):
        self._client = client
        view = client.platform.view
        self.paths = []
        top = self.window = tk.Toplevel(client.master)
        top.title("我的录像")
        top.configure(bg=BG, padx=16, pady=12)
        top.transient(client.master)
        self.listbox = tk.Listbox(top, font=FONT, width=60, height=10, activestyle="none")
        self.listbox.pack(side="top", fill="both")
        for stone in (BLACK, WHITE):
            for path in view.seat(stone).saved_replays() or ():
                self.paths.append(path)
                self.listbox.insert("end", "{}  {}".format(view.seat(stone).name, path))
        if not self.paths:
            self.listbox.insert("end", "登录的玩家还没有保存过录像，保存对局时会自动记到这里")
        buttons = tk.Frame(top, bg=BG)
        buttons.pack(side="top", pady=(8, 0))
        ttk.Button(buttons, text="回放", command=self.replay).pack(side="left", padx=4)
        ttk.Button(buttons, text="关闭", command=self.close).pack(side="left", padx=4)
        self.listbox.bind("<Double-Button-1>", lambda event: self.replay())

    def replay(self):
        chosen = self.listbox.curselection()
        if not self.paths or not chosen:
            return None
        message = self._client.send(Command("replay", (self.paths[chosen[0]],)))
        if not self._client.last_failed:
            self.close()
        return message

    def close(self):
        self.window.destroy()


class LoginDialog:
    """某一方登录或注册的小窗口，密码框不显示输入的字。出错时窗口不关，把原因写在下面"""

    def __init__(self, client, stone):
        self._client = client
        self._stone = stone
        top = self.window = tk.Toplevel(client.master)
        top.title("{}登录".format(stone.name))
        top.configure(bg=BG, padx=16, pady=12)
        top.resizable(False, False)
        top.transient(client.master)
        self.name = ttk.Entry(top, font=FONT, width=20)
        self.password = ttk.Entry(top, font=FONT, width=20, show="*")
        self.again = ttk.Entry(top, font=FONT, width=20, show="*")
        for row, (text, entry) in enumerate((("用户名", self.name), ("密码", self.password),
                                             ("确认密码（注册时填）", self.again))):
            tk.Label(top, text=text, bg=BG, font=FONT).grid(row=row, column=0, sticky="w", pady=3, padx=(0, 8))
            entry.grid(row=row, column=1, pady=3)
        self.note = tk.Label(top, bg=BG, fg=ERROR, font=FONT, wraplength=360, justify="left")
        self.note.grid(row=3, column=0, columnspan=2, sticky="w")
        buttons = tk.Frame(top, bg=BG)
        buttons.grid(row=4, column=0, columnspan=2, pady=(8, 0))
        for text, action in (("登录", self.login), ("注册并登录", self.register), ("取消", self.close)):
            ttk.Button(buttons, text=text, command=action).pack(side="left", padx=4)
        top.bind("<Return>", lambda event: self.login())
        top.bind("<Escape>", lambda event: self.close())
        self.name.focus_set()

    def login(self):
        name, password = self.name.get().strip(), self.password.get()
        if not name or not password:
            return self._fail("请填写用户名和密码")
        self._client.send(Command("login", (self._stone, name, password)))
        if self._client.last_failed:
            return self._fail(self._client.message)
        self.close()
        return self._client.message

    def register(self):
        name, password = self.name.get().strip(), self.password.get()
        if not name or not password:
            return self._fail("请填写用户名和密码，再在确认密码里输一遍")
        if self.again.get() != password:
            return self._fail("两次输入的密码不一样")
        self._client.send(Command("register", (name, password)))
        if self._client.last_failed:
            return self._fail(self._client.message)
        return self.login()

    def _fail(self, text):
        self.note.configure(text=text)
        return text

    def close(self):
        self.window.destroy()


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
        # 棋盘以外的部分（标题栏、三行按钮、消息、任务栏）大约占 330 点高
        board = min(round(560 * scale), master.winfo_screenheight() - round(330 * scale))
        self._director = ScreenDirector()
        self._builder = GuiScreenBuilder(master, self, StoneImages(master), self.click, self.missed, board,
                                         round(290 * scale))
        self.ai_delay = AI_DELAY
        self.background_ai = True       # 测试里可以关掉，AI 就在当前线程里直接算
        self._ai_job = None
        self._thinking = None           # AI 在后台想的时候，记着开始想时的局面
        self.auto_replay = False
        self._replay_job = None
        self._network_job = None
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

    def open_login(self, stone):
        return LoginDialog(self, stone)

    def open_online(self):
        return OnlineDialog(self)

    def open_records(self):
        return RecordsDialog(self)

    def open_replay(self):
        path = filedialog.askopenfilename(parent=self.master, title="回放存档", filetypes=SAVE_TYPES)
        if not path:
            return self._tell("没有选择文件，当前局面不变")
        return self.send(Command("replay", (path,)))

    def toggle_auto_replay(self):
        self.auto_replay = not self.auto_replay
        if self._replay_job is not None:
            self.master.after_cancel(self._replay_job)
            self._replay_job = None
        if self.auto_replay:
            self._replay_job = self.master.after(REPLAY_DELAY, self.replay_tick)
        self.refresh()
        return self.auto_replay

    def replay_tick(self):
        """自动播放时由定时器调用，每次往下走一步，走到最后就停"""
        self._replay_job = None
        progress = self.platform.view.replay_progress
        if not self.auto_replay or progress is None or progress[0] >= progress[1]:
            self.auto_replay = False
            self.refresh()
            return
        self.send(Command("next"))
        self._replay_job = self.master.after(REPLAY_DELAY, self.replay_tick)

    def toggle_pause(self):
        if self.paused:
            return self.send(Command("continue"))
        self.paused = True
        return self._tell("已暂停，点“继续”让 AI 接着下，也可以保存、认输或者重新开始")

    def ai_step(self):
        """轮到 AI 时由定时器调用。三级 AI 要想一两秒，放在后台线程里算，窗口照样能拖动、能点；
        算完回到界面线程落子，刷新时如果还轮到 AI 就再约下一步"""
        self._ai_job = None
        if not self._ai_may_move():
            return
        plan = self.platform.ai_plan()
        if not self.background_ai:
            self.send(Command("ai_move", (plan(),)))
            return
        result = []
        worker = threading.Thread(target=lambda: result.append(plan()), daemon=True)
        self._thinking = self.platform.view.position_key
        worker.start()
        player = self.platform.view.seat(self.platform.view.current)
        self._tell("{} {}正在想…".format(self.platform.view.current.name, player.name))
        self._ai_job = self.master.after(POLL_DELAY, self._collect, worker, result)

    def _collect(self, worker, result):
        if worker.is_alive():
            self._ai_job = self.master.after(POLL_DELAY, self._collect, worker, result)
            return
        self._ai_job = None
        key, self._thinking = self._thinking, None
        # 想的时候用户可能悔棋、重新开始或者暂停了，局面变了就不用这次的结果，按新局面重新约
        if result and key == self.platform.view.position_key and self._ai_may_move():
            self.send(Command("ai_move", (result[0],)))
        else:
            self.refresh()

    def network_tick(self):
        """联机时由定时器调用，看看对方有没有加入、有没有发来新的一步"""
        self._network_job = None
        if self.check_network():
            self.refresh()
        else:
            self._schedule_network()

    def _schedule_network(self):
        if self._network_job is None and (self.online or self.hosting):
            self._network_job = self.master.after(NETWORK_POLL, self.network_tick)

    def _ai_may_move(self):
        return self.platform.view.ai_to_move and not (self.both_ai and self.paused)

    def _schedule_ai(self):
        # 不在点击的处理过程中直接让 AI 走，先让窗口画出真人这一手，停一下再走
        if self._ai_job is None and self._thinking is None and self._ai_may_move():
            self._ai_job = self.master.after(self.ai_delay, self.ai_step)

    def click(self, row, col):
        if self.platform.view.replay_progress is not None:
            return self._tell("正在回放，不能落子。点“结束回放”回到开始界面，也可以直接点“开始”新开一局", failed=True)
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
            "开局前在“黑方”“白方”下拉框里选游客或 AI，点“登录…”可以登录或注册账号。",
            "AI 三级只有黑白棋，用蒙特卡洛树搜索，每步要想一两秒，想的时候窗口照样能用。",
            "登录的玩家显示用户名和战绩，一局结束后更新战绩；下拉框里选“游客”就退出登录。",
            "和 AI 下时悔棋会把 AI 跟着下的那一手一起撤回；双方都是 AI 时会自己下完，可以点“暂停”。",
            "“保存”和“读取”会打开文件对话框，存档和控制台版通用。存档里记下了每一步和双方是谁。",
            "“回放…”从开局开始一步一步看存档，“录像…”列出登录玩家保存过的对局。",
            "“联机…”可以建房或者加入别人的房间，在同一台电脑上开两个窗口也行（加入时填 127.0.0.1）。",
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
        self.leave_network()
        for job in (self._ai_job, self._replay_job, self._network_job):
            if job is not None:
                self.master.after_cancel(job)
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
        self._schedule_ai()
        self._schedule_network()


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
