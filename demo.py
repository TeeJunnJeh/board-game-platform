"""按预先写好的指令逐条交给控制台客户端执行，把输入和反馈打印出来，用来生成测试截图。

用法 python demo.py 场景名，场景见下面的 SCENES。
客户端是真实运行的，只是输入来自这里的列表，不是键盘。存档和账号文件写在临时文件夹里，运行结束后删除。
AI 用固定的随机种子，每次运行结果一样。
"""

import os
import random
import shutil
import sys
import tempfile

from client.commands import Command
from client.console import PROMPT, ConsoleClient
from gameplatform.accounts import AccountStore
from gameplatform.platform import GamePlatform

SCREEN = "#屏幕"
AUTO = "#自动"          # 双方都是 AI 时让它们一直下完，控制台里平时由 run() 做这件事

SCENES = {
    "errors": ["hello", "D4", "start chess", "start go 7", "start go nine", "start go 9*13", "start gomoku 15 area",
               "start go 9", "start gomoku 15", "save", "Z1", "K5", SCREEN],
    "gomoku": ["start 五子棋 9", "E5", "D4", "E6", "D5", "E4", "D6", "E3", "D7", "E5", "pass", "E7", SCREEN],
    "go": ["start go 9", "D6", "E6", "C5", "F5", "D4", "E4", "J1", "D5", "E5", "D5", "J9", "J2", "D5", SCREEN],
    # 黑方围住左下角 4 个点，白方围住右上角 4 个点，中间的空点两边都挨着，不算谁的地
    "score": ["开始 围棋 9 数目", "C1", "G9", "C2", "G8", "C3", "G7", "B3", "H7", "A3", "J7", "pass", "pass", SCREEN],
    # 黑方用完 3 次悔棋后再悔会被拒绝；存档不能写到别的文件上；读档失败时当前局面不变
    "undo_save": ["start go 9", "undo", "E5", "undo", "E5", "undo", "E5", "undo", "E5", "undo", "D5", "E4",
                  "save 对局.sav", "save 笔记.txt", "restart", "load 对局.sav", "load 不存在.sav", "load 坏存档.sav",
                  SCREEN],
    "hints": ["start gomoku 9", "E5", "hint", SCREEN, "hint on", "resign", "undo", SCREEN, "quit", "quit"],
    # 夹不住子的位置不能下，提示里列出能下的位置；棋盘上的 + 是能下的位置
    "othello": ["start othello 9", "start 黑白棋", "A1", "E3", "F5", "pass", "F6", "undo", "F6", SCREEN],
    # 白方由二级 AI 来下，真人走完 AI 马上接着走；悔棋把 AI 那一手一起撤回
    "ai": ["ai 白 2", "start gomoku 9", "E5", "E6", "F5", "undo", "D4", "C3", SCREEN],
    # 二级 AI 执黑对一级 AI，一直下到终局
    "ai_vs_ai": ["ai 黑 2", "ai 白 1", "start othello 8", AUTO, SCREEN, "undo"],
    # 注册、登录（密码不显示），一局下完更新战绩，保存的对局记到双方的录像列表里
    "account": [("register alice", "1234", "1234"), ("register bob", "abcd", "abcd"), ("login 黑 alice", "1234"),
                ("login 白 bob", "1111"), ("login 白 bob", "abcd"), "start gomoku 9",
                "A1", "A2", "B1", "B2", "C1", "C2", "D1", "D2", "E1", "save 对局.sav", "records", SCREEN],
    # 保存以后回放，回车看下一步，可以后退、跳步
    "replay": ["start go 9", "E5", "D5", "D4", "C4", "save 回放.sav", "replay 回放.sav", "", "", "back",
               "jump end", "jump 9", SCREEN, "stop"],
}


def run(scene, folder):
    secrets = []
    platform = GamePlatform(rng=random.Random(1), accounts=AccountStore(os.path.join(folder, "accounts.json")))
    client = ConsoleClient(platform=platform, read=None, write=None, delay=0,
                           read_secret=lambda prompt: (print(prompt), secrets.pop(0))[1])
    for item in SCENES[scene]:
        if item == SCREEN:
            print(client.screen_text())
            continue
        if item == AUTO:
            while client.autoplay:
                client.execute(Command("ai_move"))
            print("（双方都是 AI，自动下完，共 {} 手）".format(client.platform.view.move_count))
            continue
        line, *passwords = item if isinstance(item, tuple) else (item,)
        secrets[:] = passwords
        print(PROMPT + line)
        reply = client.handle(line)
        print(("[出错] " if client.last_failed else "> ") + reply.replace("\n", "\n  "))


def main():
    scene = sys.argv[1] if len(sys.argv) > 1 else ""
    if scene not in SCENES:
        print("请指定场景，可选 " + "、".join(SCENES))
        return 1
    here = os.getcwd()
    folder = tempfile.mkdtemp()
    os.chdir(folder)
    try:
        with open("坏存档.sav", "w", encoding="utf-8") as f:
            f.write('{"format": "board-game-platform", "version": 1, "game": "go", "size": 9,'
                    ' "moves": [["B", "E5"], ["W", "E5"]]}')
        with open("笔记.txt", "w", encoding="utf-8") as f:
            f.write("这是一份普通的文本文件，不是存档\n")
        run(scene, folder)
    finally:
        os.chdir(here)
        shutil.rmtree(folder, ignore_errors=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
