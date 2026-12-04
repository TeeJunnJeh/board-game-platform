"""五子棋的二级 AI。"""

from ..games.gomoku import DIRECTIONS
from .base import MoveStrategy

WIN = 100000
# 连子数对应的分数，前一个是一头被堵，后一个是两头都空着
LINE_SCORES = {4: (1000, 10000), 3: (100, 1000), 2: (10, 100), 1: (1, 10)}


def line_value(count, open_ends):
    if count >= 5:
        return WIN
    if open_ends == 0:
        return 0
    return LINE_SCORES[count][open_ends - 1]


class GomokuScorer(MoveStrategy):
    """给每个空位打分：假设自己下在这里能连成什么样（进攻），加上对方下在这里能连成什么样（防守）。
    防守分打九折，同样的形势下先顾自己，能赢就直接赢"""

    def choose(self, game):
        board = game.board
        me = game.current
        candidates = self._near_stones(board)
        if not candidates:
            middle = board.size // 2
            return board.point(middle, middle)
        scored = [(self._score(board, p, me) + 0.9 * self._score(board, p, me.opponent), p) for p in candidates]
        return self.pick_best(scored)

    @staticmethod
    def _near_stones(board):
        """离已有棋子两格以内的空位，太远的地方下了也没用，不必算"""
        result = []
        for p in board.points():
            if not board.is_empty_at(p):
                continue
            for r in range(p.row - 2, p.row + 3):
                if any(board.inside(r, c) and not board.is_empty_at(board.point(r, c))
                       for c in range(p.col - 2, p.col + 3)):
                    result.append(p)
                    break
        return result

    @staticmethod
    def _score(board, point, stone):
        total = 0
        for dr, dc in DIRECTIONS:
            count, open_ends = 1, 0
            for sign in (1, -1):
                r, c = point.row + sign * dr, point.col + sign * dc
                while board.inside(r, c) and board.get(board.point(r, c)) is stone:
                    count += 1
                    r, c = r + sign * dr, c + sign * dc
                if board.inside(r, c) and board.is_empty_at(board.point(r, c)):
                    open_ends += 1
            total += line_value(count, open_ends)
        return total
