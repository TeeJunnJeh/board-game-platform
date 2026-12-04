"""棋盘和棋盘上的坐标。"""

from dataclasses import dataclass

from .errors import IllegalMoveError, SettingError

MIN_SIZE = 8
MAX_SIZE = 19


@dataclass(frozen=True)
class Point:
    """棋盘上的一个位置，从左上角开始数，从 0 开始"""
    row: int
    col: int

    # 坐标不可变，复制棋局时直接共用，邻居表的键也还是同一批对象
    def __copy__(self):
        return self

    def __deepcopy__(self, memo):
        return self


class Board:
    """棋盘。坐标对象和每个点的邻居在建棋盘时一次算好，之后反复使用，落子时不再新建对象"""

    def __init__(self, size):
        if type(size) is not int or not MIN_SIZE <= size <= MAX_SIZE:
            raise SettingError("棋盘大小要在 {} 到 {} 之间，收到 {}".format(MIN_SIZE, MAX_SIZE, size))
        self.size = size
        self._points = [[Point(r, c) for c in range(size)] for r in range(size)]
        self._neighbors = {}
        for row in self._points:
            for p in row:
                around = ((p.row - 1, p.col), (p.row + 1, p.col), (p.row, p.col - 1), (p.row, p.col + 1))
                self._neighbors[p] = tuple(self._points[r][c] for r, c in around if self.inside(r, c))
        self._cells = [[None] * size for _ in range(size)]
        self._filled = 0

    def inside(self, row, col):
        return 0 <= row < self.size and 0 <= col < self.size

    def point(self, row, col):
        if not self.inside(row, col):
            raise IllegalMoveError("位置 ({}, {}) 不在 {} 路棋盘上".format(row, col, self.size))
        return self._points[row][col]

    def points(self):
        for row in self._points:
            yield from row

    def neighbors(self, point):
        return self._neighbors[point]

    def get(self, point):
        return self._cells[point.row][point.col]

    def is_empty_at(self, point):
        return self._cells[point.row][point.col] is None

    def put(self, point, stone):
        if self._cells[point.row][point.col] is None:
            self._filled += 1
        self._cells[point.row][point.col] = stone

    def remove(self, point):
        if self._cells[point.row][point.col] is not None:
            self._filled -= 1
        self._cells[point.row][point.col] = None

    def is_full(self):
        return self._filled == self.size * self.size

    def count(self, stone):
        return sum(row.count(stone) for row in self._cells)

    def clear(self):
        for row in self._cells:
            row[:] = [None] * self.size
        self._filled = 0
