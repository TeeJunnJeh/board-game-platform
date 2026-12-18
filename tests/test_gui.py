import os
import shutil
import socket
import struct
import tempfile
import threading
import time
import tkinter as tk
import unittest
import zlib
from types import SimpleNamespace
from unittest import mock

from client import gui
from client.commands import Command
from client.session import Session
from client.gui_view import ERROR, BoardPanel, HintPanel, HintReminder, StatusPanel
from client.images import COLORS, stone_png
from gameplatform.accounts import AccountStore
from gameplatform.platform import GamePlatform
from gameplatform.stone import BLACK, WHITE


def png_pixels(data):
    """解出 stone_png 生成的图片，返回宽、高和每个像素的 (R, G, B, A)"""
    width, height = struct.unpack(">II", data[16:24])
    raw = zlib.decompress(data[data.index(b"IDAT") + 4:data.index(b"IEND") - 8])
    rows = [raw[y * (width * 4 + 1) + 1:(y + 1) * (width * 4 + 1)] for y in range(height)]
    return width, height, [[tuple(row[x * 4:x * 4 + 4]) for x in range(width)] for row in rows]


class StoneImageTest(unittest.TestCase):
    def test_stone_is_round_with_a_soft_edge(self):
        data = stone_png(31, *COLORS[BLACK])
        self.assertTrue(data.startswith(b"\x89PNG\r\n\x1a\n"))
        width, height, pixels = png_pixels(data)
        self.assertEqual((width, height), (31, 31))
        self.assertEqual(pixels[0][0][3], 0)            # 角上透明
        self.assertEqual(pixels[15][15][3], 255)        # 中间不透明
        edge = [p[3] for p in pixels[15]]
        self.assertTrue(any(0 < a < 255 for a in edge))
        # 高光在左上方，左上比右下亮
        self.assertGreater(sum(pixels[10][10][:3]), sum(pixels[20][20][:3]))

    def test_white_stone_has_a_darker_rim(self):
        _, _, pixels = png_pixels(stone_png(31, *COLORS[WHITE]))
        self.assertLess(sum(pixels[15][1][:3]), sum(pixels[15][15][:3]))


def find(component, kind):
    """在建造出来的屏幕里找某一类组件"""
    if isinstance(component, kind):
        return component
    for child in getattr(component, "children", ()):
        found = find(child, kind)
        if found is not None:
            return found
    return None


class GuiTest(unittest.TestCase):
    def setUp(self):
        try:
            self.root = tk.Tk()
        except tk.TclError as e:
            self.skipTest("没有图形环境：{}".format(e))
        self.root.withdraw()
        self.client = gui.GuiClient(self.root)
        self.client.background_ai = False          # 测试里让 AI 直接在当前线程算完，后台线程另有一项测试
        self.controls = self.client.controls

    def tearDown(self):
        # 和 quit() 一样先取消还约着的定时器，不然窗口销毁以后，后面的测试处理事件时会去调用已经不在的 ai_step
        try:
            for job in (self.client._ai_job, self.client._replay_job, self.client._network_job):
                if job is not None:
                    self.root.after_cancel(job)
            self.root.destroy()
        except tk.TclError:
            pass            # 测试里已经关掉了

    def start(self, title, size, rule=None):
        self.controls.kind.set(title)
        self.controls.kind.event_generate("<<ComboboxSelected>>")
        self.controls.size.set(size)
        if rule:
            self.controls.rule.set(rule)
        self.controls.start_button.invoke()

    def board(self):
        return find(self.client.screen, BoardPanel)

    def click(self, label, dx=0, dy=0):
        board = self.board()
        x, y = board.center(board.size - int(label[1:]), "ABCDEFGHJKLMNOPQRST".index(label[0]))
        board.press(SimpleNamespace(x=x + dx, y=y + dy))
        return self.client.message

    def enabled(self, widget):
        return not widget.instate(["disabled"])

    def test_buttons_follow_the_platform_state(self):
        buttons = self.controls.buttons
        self.assertEqual([n for n in buttons if self.enabled(buttons[n])], ["load", "replay"])
        self.assertTrue(self.enabled(self.controls.start_button))
        self.start("五子棋", 9)
        self.assertEqual(self.client.message, "开始五子棋，9 路棋盘，黑方先走")
        self.assertFalse(self.enabled(buttons["pass"]))         # 五子棋不能虚着
        self.assertFalse(self.enabled(self.controls.start_button))
        self.assertTrue(all(self.enabled(buttons[n]) for n in ("restart", "undo", "resign", "save", "load")))
        buttons["resign"].invoke()
        self.assertIn("黑方认输", self.client.message)
        self.assertEqual(find(self.client.screen, StatusPanel)._turn.cget("text"), "黑方认输，白方获胜")
        self.assertFalse(self.enabled(buttons["undo"]))
        self.assertTrue(self.enabled(self.controls.start_button))
        buttons["undo"].invoke()                                # 停用的按钮点了没有反应
        self.assertIn("黑方认输", self.client.message)

    def test_start_settings(self):
        self.start("五子棋", 9)
        self.client.platform.resign()
        self.controls.kind.set("围棋")
        self.controls.kind.event_generate("<<ComboboxSelected>>")
        self.assertEqual(self.controls.size.get(), "19")       # 换棋类时大小换成默认值
        self.assertTrue(self.enabled(self.controls.rule))
        self.controls.kind.set("五子棋")
        self.controls.kind.event_generate("<<ComboboxSelected>>")
        self.assertEqual(self.controls.size.get(), "15")
        self.assertFalse(self.enabled(self.controls.rule))     # 只有围棋能选计分方法
        self.start("围棋", 13, "数目法")
        view = self.client.platform.view
        self.assertEqual((view.title, view.size, view.rule_name), ("围棋", 13, "数目法"))

    def test_click_places_a_stone_and_marks_it(self):
        self.start("围棋", 9)
        self.assertEqual(self.click("E5", dx=5, dy=-4), "黑方落子 E5，轮到白方")
        board = self.board()
        canvas = board.widget
        item = board._items[4][4]
        self.assertEqual(canvas.itemcget(item, "state"), "normal")
        self.assertEqual(canvas.itemcget(item, "image"), str(self.client._builder._images.get(BLACK, board.diameter)))
        x0, y0, x1, y1 = canvas.coords(board._marker)
        self.assertEqual(((x0 + x1) / 2, (y0 + y1) / 2), board.center(4, 4))
        self.assertEqual(canvas.itemcget(board._marker, "state"), "normal")
        self.assertIn("上一手 黑方 E5", find(self.client.screen, StatusPanel)._body.cget("text"))

    def test_click_position(self):
        self.start("围棋", 9)
        board = self.board()
        self.assertEqual(board.point_at(*board.center(0, 0)), (0, 0))
        self.assertEqual(board.point_at(*board.center(8, 8)), (8, 8))
        x, y = board.center(3, 3)
        cell = board.center(3, 4)[0] - x
        self.assertEqual(board.point_at(x + cell * 0.4, y), (3, 3))     # 偏一点也算
        self.assertIsNone(board.point_at(x + cell / 2, y + cell / 2))      # 四个点中间分不清
        self.assertIsNone(board.point_at(2, 2))                            # 棋盘外边
        self.assertIsNone(board.point_at(board.center(8, 8)[0] + cell, y))

    def test_click_between_points_gets_feedback(self):
        self.start("围棋", 9)
        board = self.board()
        x, y = board.center(3, 3)
        cell = board.center(3, 4)[0] - x
        board.press(SimpleNamespace(x=x + cell / 2, y=y + cell / 2))
        self.assertIn("请点在棋盘的交叉点上", self.client.message)
        self.assertTrue(self.client.last_failed)
        self.assertEqual(self.client.platform.view.move_count, 0)

    def test_click_after_the_end_points_to_the_buttons(self):
        self.start("五子棋", 9)
        self.controls.buttons["resign"].invoke()
        self.click("E5")
        self.assertTrue(self.client.last_failed)
        self.assertIn("点“开始”", self.client.message)
        self.assertNotIn("start", self.client.message)
        self.assertEqual(self.client.platform.view.move_count, 0)

    def test_errors_are_shown_in_red(self):
        self.start("围棋", 9)
        self.click("E5")
        self.assertEqual(self.click("E5"), "E5 已经有棋子了")
        message = self.client.screen.children[-1].widget
        self.assertEqual(message.cget("fg"), ERROR)
        self.assertEqual(message.cget("text"), "[出错] E5 已经有棋子了")
        self.click("D5")
        self.assertNotEqual(message.cget("fg"), ERROR)

    def test_capture_removes_the_stone_from_the_canvas(self):
        self.start("围棋", 9)
        for label in ["D5", "C5", "J9", "E5", "J8", "D6", "J7", "D4"]:
            self.click(label)
        board = self.board()
        self.assertEqual(board.widget.itemcget(board._items[4][3], "state"), "hidden")      # D5 被提掉
        self.assertIn("提子 黑方 0  白方 1", find(self.client.screen, StatusPanel)._body.cget("text"))

    def test_one_image_for_all_stones_of_a_colour(self):
        self.start("五子棋", 9)
        for label in ["A1", "A2", "B1", "B2", "C1"]:
            self.click(label)
        board = self.board()
        canvas = board.widget
        blacks = {canvas.itemcget(board._items[8][col], "image") for col in range(3)}
        whites = {canvas.itemcget(board._items[7][col], "image") for col in range(2)}
        self.assertEqual(len(blacks), 1)
        self.assertEqual(len(whites), 1)
        self.assertNotEqual(blacks, whites)

    def test_new_board_size_without_rebuilding_the_screen(self):
        self.start("围棋", 9)
        screen, board = self.client.screen, self.board()
        self.controls.buttons["resign"].invoke()
        self.start("五子棋", 15)
        self.assertIs(self.client.screen, screen)
        self.assertIs(self.board(), board)
        self.assertEqual(board.size, 15)
        self.assertEqual(len(board._items), 15)
        self.assertEqual(board.widget.itemcget(board._marker, "state"), "hidden")

    def test_hints_can_be_hidden_and_shown(self):
        self.start("五子棋", 9)
        screen = self.client.screen
        self.assertIn("点棋盘上的交叉点落子", find(screen, HintPanel).widget.cget("text"))
        self.controls.hint_button.invoke()
        self.assertIsNot(self.client.screen, screen)            # 版面变了，重新建造
        self.assertIsNone(find(self.client.screen, HintPanel))
        self.assertIsNotNone(find(self.client.screen, HintReminder))
        self.assertEqual(self.controls.hint_button.cget("text"), "显示提示")
        self.assertIn("点“显示提示”可以重新显示", self.client.message)
        self.controls.hint_button.invoke()
        self.assertIsNotNone(find(self.client.screen, HintPanel))

    def test_save_and_load_through_dialogs(self):
        folder = tempfile.mkdtemp()
        try:
            path = os.path.join(folder, "对局.sav")
            self.start("围棋", 9)
            self.click("E5")
            self.click("D5")
            with mock.patch.object(gui.filedialog, "asksaveasfilename", return_value=path):
                self.controls.buttons["save"].invoke()
            self.assertIn("已把当前局面保存到", self.client.message)
            self.assertFalse(self.client.unsaved)
            self.controls.buttons["restart"].invoke()
            with mock.patch.object(gui.filedialog, "askopenfilename", return_value=path):
                self.controls.buttons["load"].invoke()
            self.assertIn("共 2 手", self.client.message)
            self.assertEqual(self.board().widget.itemcget(self.board()._items[4][3], "state"), "normal")
            with mock.patch.object(gui.filedialog, "askopenfilename", return_value=""):
                self.controls.buttons["load"].invoke()
            self.assertEqual(self.client.message, "没有选择文件，当前局面不变")
            self.assertFalse(self.client.last_failed)
        finally:
            shutil.rmtree(folder, ignore_errors=True)

    def test_othello_is_played_in_cells(self):
        self.start("黑白棋", 8)
        self.assertEqual(self.controls.size.cget("values"), ("8", "10", "12", "14", "16", "18"))
        board = self.board()
        self.assertTrue(board.on_cells)
        self.assertEqual(len(board.widget.find_withtag("legal")), 4)
        # 格子里任何位置都算点中这一格，点到棋盘外才提示
        x, y = board.center(5, 4)
        cell = board.center(5, 5)[0] - x
        self.assertEqual(board.point_at(x + cell * 0.45, y - cell * 0.45), (5, 4))
        self.assertEqual(self.click("E3", dx=cell * 0.4), "黑方落子 E3，翻转白方 1 子，轮到白方")
        self.assertEqual(board.widget.itemcget(board._items[4][4], "image"),
                         str(self.client._builder._images.get(BLACK, board.diameter)))     # E4 翻成黑子
        self.assertEqual(len(board.widget.find_withtag("legal")), 3)
        self.assertIn("棋子数 黑方 4  白方 1", find(self.client.screen, StatusPanel)._body.cget("text"))
        self.assertIn("点棋盘上的格子落子", find(self.client.screen, HintPanel).widget.cget("text"))
        board.press(SimpleNamespace(x=2, y=2))
        self.assertEqual(self.client.message, "请点在棋盘的格子里")
        self.click("A1")
        self.assertTrue(self.client.last_failed)
        self.assertIn("夹不住黑方的子", self.client.message)

    def test_switching_between_lines_and_cells(self):
        self.start("黑白棋", 8)
        board = self.board()
        self.controls.buttons["resign"].invoke()
        self.start("围棋", 8)
        self.assertIs(self.board(), board)
        self.assertFalse(board.on_cells)
        self.assertEqual(board.widget.find_withtag("legal"), ())
        self.assertEqual(self.click("E5"), "黑方落子 E5，轮到白方")

    def choose_seat(self, stone, text):
        box = self.controls.seat_boxes[stone]
        box.set(text)
        box.event_generate("<<ComboboxSelected>>")

    def test_play_against_the_ai(self):
        self.choose_seat(WHITE, "AI 二级")
        self.assertEqual(self.client.message, "白方现在是 AI（二级）")
        self.start("五子棋", 9)
        self.assertFalse(self.enabled(self.controls.seat_boxes[WHITE]))      # 对局中不能换人
        self.click("E5")
        self.assertIsNotNone(self.client._ai_job)                            # AI 等一下再走
        self.click("D4")
        self.assertIn("请稍等", self.client.message)
        self.ai_step_now()
        self.assertEqual(self.client.platform.view.move_count, 2)
        self.assertIsNone(self.client._ai_job)
        self.assertIn("白方 AI（二级）", find(self.client.screen, StatusPanel)._body.cget("text"))
        self.controls.buttons["undo"].invoke()
        self.assertEqual(self.client.platform.view.move_count, 0)

    def ai_step_now(self):
        """不等定时器到点，马上让 AI 走。约好的那次先取消，不然它过后还会触发一次"""
        if self.client._ai_job is not None:
            self.root.after_cancel(self.client._ai_job)
        self.client.ai_step()

    def replay_tick_now(self):
        if self.client._replay_job is not None:
            self.root.after_cancel(self.client._replay_job)
        self.client.replay_tick()

    def wait_for_ai(self, seconds=60):
        """后台线程想好以后，要靠界面的事件循环把结果取回来"""
        deadline = time.monotonic() + seconds
        while self.client._thinking is not None and time.monotonic() < deadline:
            self.root.update()
            time.sleep(0.02)

    def test_ai_thinks_in_the_background(self):
        self.client.background_ai = True
        self.choose_seat(WHITE, "AI 三级")
        self.start("黑白棋", 8)
        self.click("E3")
        self.ai_step_now()
        self.assertIn("白方 AI（三级）正在想", self.client.message)
        self.assertIsNotNone(self.client._thinking)
        self.wait_for_ai()
        self.assertEqual(self.client.platform.view.move_count, 2)
        self.assertTrue(self.client.message.startswith("白方落子 "))

    def test_result_is_dropped_when_the_position_changed(self):
        self.client.background_ai = True
        self.choose_seat(WHITE, "AI 二级")
        self.start("黑白棋", 8)
        self.click("E3")
        self.ai_step_now()
        self.controls.buttons["undo"].invoke()          # AI 还在想，真人先把自己那一手悔了
        self.wait_for_ai()
        self.assertEqual(self.client.platform.view.move_count, 0)
        self.assertIs(self.client.platform.view.current, BLACK)

    def test_result_is_dropped_when_another_game_is_loaded(self):
        # 想的时候读了另一个存档，还是轮到 AI，旧局面算出来的位置不能用在新局面上
        folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, folder, ignore_errors=True)
        other = os.path.join(folder, "other.sav")
        self.client.background_ai = True
        self.choose_seat(WHITE, "AI 二级")
        self.start("黑白棋", 8)
        self.click("F4")
        self.client.send(Command("save", (other,)))
        self.controls.buttons["restart"].invoke()
        if self.client._ai_job is not None:
            self.root.after_cancel(self.client._ai_job)
            self.client._ai_job = None
        self.click("E3")
        self.ai_step_now()
        self.client.send(Command("load", (other,)))
        self.wait_for_ai()
        self.assertEqual(self.client.platform.view.move_count, 1)          # 旧的结果扔掉了
        self.assertIsNotNone(self.client._ai_job)                          # 按新局面重新约了一次

    def test_online_through_the_dialog(self):
        probe = socket.socket()
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
        probe.close()
        dialog = self.client.open_online()
        dialog.stone.set(WHITE.code)
        dialog.host_port.delete(0, "end")
        dialog.host_port.insert(0, str(port))
        dialog.host()
        self.assertIn("等对方加入", self.client.message)
        self.assertFalse(self.enabled(dialog.host_button))
        self.assertFalse(self.enabled(self.controls.seat_boxes[BLACK]))
        guest = Session()
        joining = threading.Thread(target=guest.execute, args=(Command("join", ("127.0.0.1", port)),))
        joining.start()
        deadline = time.monotonic() + 10
        while self.client.online is None and time.monotonic() < deadline:
            self.root.update()
            time.sleep(0.02)
        joining.join()
        self.assertEqual(self.client.message, "游客 加入了，你执白方，由你来开局")
        self.assertEqual(self.controls.seat_boxes[BLACK].get(), "对手 游客")
        self.start("五子棋", 9)
        deadline = time.monotonic() + 5
        while not guest.check_network() and time.monotonic() < deadline:
            time.sleep(0.02)
        guest.execute(Command("move", ("E5",)))
        deadline = time.monotonic() + 5
        while self.client.platform.view.move_count < 1 and time.monotonic() < deadline:
            self.root.update()
            time.sleep(0.02)
        self.assertEqual(self.client.message, "黑方落子 E5，轮到白方")
        # 联机时悔棋、读取、回放的按钮变灰，建房的一方还能重新开始
        for name, on in (("undo", False), ("load", False), ("replay", False), ("restart", True)):
            self.assertEqual(self.enabled(self.controls.buttons[name]), on, name)
        self.assertNotIn("可悔棋", find(self.client.screen, StatusPanel)._body.cget("text"))
        hints = find(self.client.screen, HintPanel).widget.cget("text")
        self.assertNotIn("读取", hints)
        self.assertIn("重新开始", hints)
        self.assertEqual(self.click("D4"), "白方落子 D4，轮到黑方")
        dialog.leave()
        self.assertEqual(self.client.message, "已经断开联机")
        self.assertTrue(self.enabled(dialog.host_button))
        guest.leave_network()

    def test_two_ais_can_be_paused(self):
        self.choose_seat(BLACK, "AI 一级")
        self.choose_seat(WHITE, "AI 一级")
        self.start("黑白棋", 8)
        self.assertTrue(self.enabled(self.controls.pause_button))
        self.assertFalse(self.enabled(self.controls.buttons["undo"]))     # 双方都是 AI 不能悔棋
        self.ai_step_now()
        self.controls.pause_button.invoke()
        self.assertEqual(self.controls.pause_button.cget("text"), "继续")
        if self.client._ai_job is not None:
            self.ai_step_now()                          # 暂停前约好的那一步不会再走
        self.assertEqual(self.client.platform.view.move_count, 1)
        self.controls.pause_button.invoke()
        self.assertEqual(self.client.message, "AI 接着往下走")
        while self.client._ai_job is not None:
            self.ai_step_now()
        self.assertTrue(self.client.platform.view.over)
        self.assertFalse(self.enabled(self.controls.pause_button))
        self.choose_seat(BLACK, "游客")
        self.assertEqual(self.controls.seat_boxes[BLACK].get(), "游客")

    def test_login_dialog(self):
        folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, folder, ignore_errors=True)
        store = AccountStore(os.path.join(folder, "accounts.json"))
        store.register("alice", "1234")
        client = gui.GuiClient(tk.Toplevel(self.root), platform=GamePlatform(accounts=store))
        dialog = client.open_login(BLACK)
        dialog.name.insert(0, "alice")
        dialog.password.insert(0, "12345")
        self.assertEqual(dialog.login(), "用户名或密码不对")
        self.assertTrue(dialog.window.winfo_exists())               # 输错了窗口不关
        self.assertEqual(dialog.note.cget("text"), "用户名或密码不对")
        dialog.password.delete(0, "end")
        dialog.password.insert(0, "1234")
        self.assertEqual(dialog.login(), "黑方现在是 alice，0 战 0 胜")
        self.assertFalse(dialog.window.winfo_exists())
        self.assertEqual(client.controls.seat_boxes[BLACK].get(), "alice")
        dialog = client.open_login(WHITE)
        dialog.name.insert(0, "bob")
        dialog.password.insert(0, "abcd")
        dialog.again.insert(0, "abce")
        self.assertEqual(dialog.register(), "两次输入的密码不一样")
        dialog.again.delete(0, "end")
        dialog.again.insert(0, "abcd")
        self.assertEqual(dialog.register(), "白方现在是 bob，0 战 0 胜")
        store.check("bob", "abcd")
        client.controls.start_button.invoke()
        self.assertIn("白方 bob（0 战 0 胜）", find(client.screen, StatusPanel)._body.cget("text"))
        self.assertFalse(self.enabled(client.controls.login_buttons[BLACK]))      # 对局中不能换人

    def test_replay_buttons(self):
        folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, folder, ignore_errors=True)
        path = os.path.join(folder, "r.sav")
        self.start("五子棋", 9)
        for label in ["E5", "D4", "E6"]:
            self.click(label)
        with mock.patch.object(gui.filedialog, "asksaveasfilename", return_value=path):
            self.controls.buttons["save"].invoke()
        with mock.patch.object(gui.filedialog, "askopenfilename", return_value=path):
            self.controls.buttons["replay"].invoke()
        self.assertIn("共 3 步，现在是开局", self.client.message)
        self.assertEqual(self.controls.replay_row.winfo_manager(), "pack")     # 第三行换成回放按钮
        self.assertEqual(self.controls.seats_row.winfo_manager(), "")
        buttons = self.controls.replay_buttons
        self.assertFalse(self.enabled(buttons["back"]))
        buttons["next"].invoke()
        self.assertEqual(self.client.message, "第 1 步，黑方落子 E5")
        self.assertIn("回放 1 / 3 步", find(self.client.screen, StatusPanel)._body.cget("text"))
        self.click("A1")
        self.assertTrue(self.client.last_failed)
        self.assertIn("正在回放，不能落子", self.client.message)
        buttons["last"].invoke()
        self.assertFalse(self.enabled(buttons["next"]))
        buttons["first"].invoke()
        self.assertEqual(self.client.platform.view.replay_progress, (0, 3))
        buttons["auto"].invoke()
        self.assertEqual(buttons["auto"].cget("text"), "停止播放")
        for _ in range(4):
            self.replay_tick_now()                      # 定时器每次走一步，走到最后自己停
        self.assertEqual(self.client.platform.view.replay_progress, (3, 3))
        self.assertFalse(self.client.auto_replay)
        buttons["stop"].invoke()
        self.assertEqual(self.client.message, "已结束回放")
        self.assertEqual(self.controls.seats_row.winfo_manager(), "pack")

    def test_records_dialog(self):
        folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, folder, ignore_errors=True)
        store = AccountStore(os.path.join(folder, "accounts.json"))
        store.register("alice", "1234")
        client = gui.GuiClient(tk.Toplevel(self.root), platform=GamePlatform(accounts=store))
        self.assertFalse(self.enabled(client.controls.records_button))     # 没人登录
        client.send(Command("login", (BLACK, "alice", "1234")))
        client.send(Command("start", ("gomoku", 9, None)))
        client.send(Command("move", ("E5",)))
        path = os.path.join(folder, "a.sav")
        self.assertIn("已记到 alice 的录像列表里", client.send(Command("save", (path,))))
        client.send(Command("resign"))
        dialog = client.open_records()
        self.assertEqual(dialog.paths, [os.path.abspath(path)])
        dialog.listbox.selection_set(0)
        self.assertIn("共 1 步", dialog.replay())             # 存档是在认输之前保存的
        self.assertFalse(dialog.window.winfo_exists())
        self.assertEqual(client.platform.view.player(BLACK).name, "alice")

    def test_quit_asks_only_when_something_would_be_lost(self):
        with mock.patch.object(gui.messagebox, "askyesno") as ask:
            self.start("围棋", 9)
            self.client.quit()
            ask.assert_not_called()
        self.setUp()
        self.start("围棋", 9)
        self.click("E5")
        with mock.patch.object(gui.messagebox, "askyesno", return_value=False):
            self.assertFalse(self.client.quit())
        self.assertIn("已取消退出", self.client.message)
        self.assertTrue(self.root.winfo_exists())               # 窗口还在
        with mock.patch.object(gui.messagebox, "askyesno", return_value=True):
            self.assertTrue(self.client.quit())


if __name__ == "__main__":
    unittest.main()
