"""坐标和文字之间的转换，例如 D4。

列用字母，按围棋的习惯跳过 I，免得和数字 1 看混；行用数字，最下面一行是 1。
后端的提示消息和客户端解析输入都用这里，保证两边写法一致。
"""

from .errors import IllegalMoveError

LETTERS = "ABCDEFGHJKLMNOPQRST"


def label(point, size):
    return "{}{}".format(LETTERS[point.col], size - point.row)


def parse(text, size):
    """把 D4 这样的文字变成 (行, 列)，行列从 0 开始，从左上角数"""
    t = text.strip().upper()
    if len(t) < 2 or t[0] not in LETTERS or not t[1:].isdigit():
        raise IllegalMoveError("坐标 {} 的格式不对，应该写成列字母加行号，比如 D4".format(text.strip()))
    col = LETTERS.index(t[0])
    number = int(t[1:])
    if col >= size or not 1 <= number <= size:
        raise IllegalMoveError("坐标 {} 超出了 {} 路棋盘，列是 A 到 {}，行是 1 到 {}".format(
            t, size, LETTERS[size - 1], size))
    return size - number, col
