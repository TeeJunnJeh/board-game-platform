"""按预先写好的指令逐条交给控制台客户端执行，把输入和反馈打印出来，用来生成测试截图。

用法 python demo.py 场景名，场景有 errors、gomoku、go、score、undo_save、hints。
客户端是真实运行的，只是输入来自这里的列表，不是键盘。存档写在临时文件夹里，运行结束后删除。
"""

import os
import shutil
import sys
import tempfile

from client.console import PROMPT, ConsoleClient

SCREEN = "#屏幕"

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
}


def run(scene):
    client = ConsoleClient(read=None, write=None)
    for line in SCENES[scene]:
        if line == SCREEN:
            print(client.screen_text())
            continue
        print(PROMPT + line)
        reply = client.handle(line)
        print(("[出错] " if client.last_failed else "> ") + reply)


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
        run(scene)
    finally:
        os.chdir(here)
        shutil.rmtree(folder, ignore_errors=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
