"""五子棋。"""

from ..record import PLACE, Move, MoveMemento
from .base import Game

# 横、竖、两条斜线，每个方向往两头数
DIRECTIONS = ((0, 1), (1, 0), (1, 1), (1, -1))


class GomokuGame(Game):
    """连成五子或更多就获胜，不设禁手；棋盘下满还没人连成五子算平局"""

    title = "五子棋"
    key = "gomoku"

    def _place(self, point):
        self.board.put(point, self.current)
        return MoveMemento(Move(PLACE, self.current, point))

    def _judge(self, memento):
        if self.longest_line(memento.move.point) >= 5:
            self._end(self.current, "{}连成五子".format(self.current.name))
        elif self.board.is_full():
            self._end(None, "棋盘已经下满")

    def longest_line(self, point):
        board = self.board
        stone = board.get(point)
        best = 1
        for dr, dc in DIRECTIONS:
            count = 1
            for sign in (1, -1):
                r, c = point.row + sign * dr, point.col + sign * dc
                while board.inside(r, c) and board.get(board.point(r, c)) is stone:
                    count += 1
                    r, c = r + sign * dr, c + sign * dc
            best = max(best, count)
        return best
