"""黑白棋的二级 AI。"""

import math
from functools import lru_cache

from .base import MoveStrategy

WIN = 1000000
ENDGAME = 10        # 剩下的空格不超过这么多时只比子数
EXACT = 8           # 剩下的空格不超过这么多时一直算到终局


@lru_cache(maxsize=None)
def position_weights(size):
    """每个格子的分值。角上的子再也翻不掉，最值钱；紧挨着角的格子容易把角送给对方，扣分；边比中间稳"""
    last = size - 1

    def weight(r, c):
        edge_r, edge_c = r in (0, last), c in (0, last)
        near_r, near_c = r in (1, last - 1), c in (1, last - 1)
        if edge_r and edge_c:
            return 100
        if (edge_r and near_c) or (near_r and edge_c):
            return -20
        if near_r and near_c:
            return -50
        if edge_r or edge_c:
            return 10
        if near_r or near_c:
            return -2
        return 1

    return tuple(tuple(weight(r, c) for c in range(size)) for r in range(size))


def taken_corner_neighbours(game):
    """已经有子的角旁边那三个格子"""
    board = game.board
    last = game.size - 1
    result = set()
    for r, c in ((0, 0), (0, last), (last, 0), (last, last)):
        if board.get(board.point(r, c)) is None:
            continue
        dr, dc = (1 if r == 0 else -1), (1 if c == 0 else -1)
        result.update(board.point(r + a, c + b) for a, b in ((0, dc), (dr, 0), (dr, dc)))
    return result


class OthelloScorer(MoveStrategy):
    """按位置分值和双方能下的位置数给局面打分，往下看三步（自己、对方、自己），
    假设对方每次都挑对我最不利的下法，选最后结果最好的一步。推演在复制出来的棋局上做，
    每试一步就用备忘录撤回"""

    depth = 3

    def choose(self, game):
        sim = game.clone()
        me = sim.current
        # 剩下的空格不多时一直算到终局。每一步正好填掉一个空格，所以深度就是空格数
        empty = sim.size * sim.size - sim.board.count(me) - sim.board.count(me.opponent)
        depth = empty if empty <= EXACT else self.depth
        scored = []
        best = None
        for p in self._ordered(sim):
            memento = sim.play(p)
            # 分数都是整数，下限取当前最好的减一，和最好的一样高的也能算出准确值，留给随机挑
            floor = -math.inf if best is None else best - 1
            value = self._search(sim, me, depth - 1, floor, math.inf)
            sim.restore(memento)
            scored.append((value, p))
            if best is None or value > best:
                best = value
        return self.pick_best(scored)

    def _search(self, sim, me, depth, alpha, beta):
        if depth == 0 or sim.over:
            return self.evaluate(sim, me)
        # 对方被迫弃权时还是自己走，按轮到谁来决定取大还是取小
        mine = sim.current is me
        value = -math.inf if mine else math.inf
        for p in self._ordered(sim):
            memento = sim.play(p)
            result = self._search(sim, me, depth - 1, alpha, beta)
            sim.restore(memento)
            if mine:
                value = max(value, result)
                alpha = max(alpha, value)
            else:
                value = min(value, result)
                beta = min(beta, value)
            if alpha >= beta:
                break
        return value

    @staticmethod
    def _ordered(sim):
        """好位置先算，剪枝剪得多"""
        weights = position_weights(sim.size)
        return sorted(sim.legal_moves(), key=lambda p: -weights[p.row][p.col])

    @staticmethod
    def evaluate(game, me):
        board = game.board
        if game.over:
            if game.winner is None:
                return 0
            diff = abs(board.count(me) - board.count(me.opponent))
            return WIN + diff if game.winner is me else -WIN - diff
        # 快下满时位置已经不重要了，最后比的是子数
        empty = game.size * game.size - board.count(me) - board.count(me.opponent)
        if empty <= ENDGAME:
            return 10 * (board.count(me) - board.count(me.opponent))
        weights = position_weights(game.size)
        taken = taken_corner_neighbours(game)
        score = 0
        for p in board.points():
            stone = board.get(p)
            if stone is None:
                continue
            # 角已经有子了，旁边的格子不会再把角送掉，不再扣分
            weight = 5 if p in taken else weights[p.row][p.col]
            score += weight if stone is me else -weight
        mine = sum(1 for p in board.points() if game.is_legal(p, me))
        theirs = sum(1 for p in board.points() if game.is_legal(p, me.opponent))
        return score + 5 * (mine - theirs)
