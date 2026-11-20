"""程序入口，运行 python main.py 在控制台里下棋，加 --gui 打开图形界面。"""

import sys

from client.console import ConsoleClient


def main(args):
    if "--gui" in args:
        from client.gui import run      # 只有用图形界面时才加载 tkinter
        run()
    else:
        ConsoleClient().run()


if __name__ == "__main__":
    main(sys.argv[1:])
