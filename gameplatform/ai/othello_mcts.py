"""黑白棋的三级 AI，蒙特卡洛树搜索。"""

import math

from .base import MoveStrategy
from .bitboard import bits_of, from_game, geometry, legal_moves, play, shift, to_point
from .othello_ai import position_weights


class Node:
    """搜索树上的一个局面。me 是轮到走的一方，wins 记的是走到这个局面的那一方（也就是对方）的得分之和"""

    __slots__ = ("me", "opp", "move", "parent", "children", "untried", "visits", "wins")

    def __init__(self, me, opp, move, parent, n):
        self.me, self.opp, self.move, self.parent = me, opp, move, parent
        self.children = []
        self.visits = 0
        self.wins = 0.0
        legal = legal_moves(me, opp, n)
        if legal:
            self.untried = bits_of(legal)
        elif legal_moves(opp, me, n):
            self.untried = [0]          # 无处可下，只能弃权，弃权也当成一步
        else:
            self.untried = []           # 双方都无处可下，终局

    def child_after(self, move, n):
        me, opp = play(self.me, self.opp, move, n) if move else (self.me, self.opp)
        child = Node(opp, me, move, self, n)
        self.children.append(child)
        return child


class Evaluator:
    """一种大小的棋盘上算分要用的东西，每种大小只算一次"""

    def __init__(self, n):
        weights = position_weights(n)
        self.n = n
        self.weight = {1 << (r * n + c): weights[r][c] for r in range(n) for c in range(n)}
        groups = {}
        for bit, w in self.weight.items():
            groups[w] = groups.get(w, 0) | bit
        self.groups = list(groups.items())          # 同样分值的格子合成一个掩码，一次数完
        last = n - 1
        self.corners = []
        for r, c in ((0, 0), (0, last), (last, 0), (last, last)):
            dr, dc = (1 if r == 0 else -1), (1 if c == 0 else -1)
            around = sum(1 << ((r + a) * n + (c + b)) for a, b in ((0, dc), (dr, 0), (dr, dc)))
            self.corners.append((1 << (r * n + c), around))

    def evaluate(self, me, opp):
        """和二级 AI 同样的思路：位置分值加上双方能下的位置数之差。角有子以后，旁边的格子不再扣分"""
        score = 0
        for w, mask in self.groups:
            score += w * (bin(me & mask).count("1") - bin(opp & mask).count("1"))
        taken = me | opp
        for corner, around in self.corners:
            if corner & taken:
                for bit in bits_of(around & taken):
                    delta = 5 - self.weight[bit]
                    score += delta if me & bit else -delta
        n = self.n
        mobility = bin(legal_moves(me, opp, n)).count("1") - bin(legal_moves(opp, me, n)).count("1")
        # 挨着空格的子容易给对方送下子的地方，一味多吃子到后面会被反过来，这一项二级没有
        full, directions = geometry(n)
        empty = full & ~taken
        near = 0
        for amount, mask in directions:
            near |= shift(empty, amount, mask)
        frontier = bin(me & near).count("1") - bin(opp & near).count("1")
        return score + 5 * mobility - 3 * frontier


class OthelloMCTS(MoveStrategy):
    """蒙特卡洛树搜索。每一轮从根往下，按 UCB 公式在“得分高”和“试得少”之间挑分支，
    走到还没展开的局面就展开一步，给新局面估一个值，再把这个值一层层传回去。做够轮数以后，选被试得最多的一步。
    新局面不随机下到终局，直接用评分函数估值，试过随机下到底的版本，同样的时间搜得太浅，赢不稳二级"""

    iterations = 12000      # 按轮数而不是按时间算，换一台慢电脑强度也一样，只是想得久一点
    exploration = 0.4
    prior = 2.0             # 选分支时位置分值的分量，试得越多影响越小
    scale = 0.03            # 把评分换成 0 到 1 之间的得分
    exact = 12              # 空格不超过这么多时直接算到终局
    win_check = 14          # 空格不超过这么多时先看有没有一定能赢的走法
    budget = 200000         # 算终局最多看这么多个局面，超过了就退回树搜索，免得卡住太久

    def choose(self, game):
        n = game.size
        me, opp = from_game(game)
        moves = bits_of(legal_moves(me, opp, n))
        if len(moves) == 1:
            return to_point(game, moves[0])
        self._scores = Evaluator(n)
        full, _ = geometry(n)
        empty = bin(full & ~(me | opp)).count("1")
        if empty <= self.win_check:
            self._nodes = 0
            try:
                if empty <= self.exact:
                    return to_point(game, self._solve(me, opp, moves, n))
                winning = self._find_win(me, opp, moves, n)
                if winning:
                    return to_point(game, winning)
            except _OverBudget:
                pass
        return to_point(game, self._search(me, opp, n))

    def _search(self, me, opp, n):
        root = Node(me, opp, None, None, n)
        for _ in range(self.iterations):
            node = root
            while not node.untried and node.children:
                node = self._select(node)
            if node.untried:
                move = node.untried.pop(self.rng.randrange(len(node.untried)))
                node = node.child_after(move, n)
            # value 是从“走到 node 的那一方”看的，1 是赢定了，0 是输定了
            value = 1.0 - self._value(node.me, node.opp, n)
            while node is not None:
                node.visits += 1
                node.wins += value
                value = 1.0 - value
                node = node.parent
        return max(root.children, key=lambda c: c.visits).move

    def _select(self, node):
        log_n = math.log(node.visits)
        c, prior, weight = self.exploration, self.prior, self._scores.weight
        return max(node.children, key=lambda ch: ch.wins / ch.visits + c * math.sqrt(log_n / ch.visits)
                   + prior * weight.get(ch.move, 0) / 100.0 / (ch.visits + 1))

    def _value(self, me, opp, n):
        """轮到 me 走的局面对 me 有多好"""
        if not legal_moves(me, opp, n) and not legal_moves(opp, me, n):
            diff = bin(me).count("1") - bin(opp).count("1")
            return 1.0 if diff > 0 else (0.0 if diff < 0 else 0.5)
        return 1.0 / (1.0 + math.exp(-self.scale * self._scores.evaluate(me, opp)))

    def _solve(self, me, opp, moves, n):
        empty = n * n - bin(me | opp).count("1")
        best, best_value = moves[0], -math.inf
        for move, a, b in self._ordered(me, opp, moves, n, empty):
            value = -self._negamax(b, a, n, empty - 1, -math.inf, -best_value, False)
            if value > best_value:
                best, best_value = move, value
        return best

    def _find_win(self, me, opp, moves, n):
        """只问输赢不问赢多少，搜索窗口很窄，比算精确子数快得多。有一定能赢的走法就返回它，没有返回 0"""
        empty = n * n - bin(me | opp).count("1")
        for move, a, b in self._ordered(me, opp, moves, n, empty):
            if -self._negamax(b, a, n, empty - 1, -1, 1, False) > 0:
                return move
        return 0

    def _negamax(self, me, opp, n, empty, alpha, beta, passed):
        """轮到 me 走、还剩 empty 个空格，双方都下到最好时 me 最后比对方多几个子"""
        self._nodes += 1
        if self._nodes > self.budget:
            raise _OverBudget
        legal = legal_moves(me, opp, n) if empty else 0
        if not legal:
            if passed or not empty:
                return bin(me).count("1") - bin(opp).count("1")
            return -self._negamax(opp, me, n, empty, -beta, -alpha, True)
        value = -math.inf
        for _, a, b in self._ordered(me, opp, bits_of(legal), n, empty):
            value = max(value, -self._negamax(b, a, n, empty - 1, -beta, -alpha, False))
            alpha = max(alpha, value)
            if alpha >= beta:
                break
        return value

    def _ordered(self, me, opp, moves, n, empty):
        """先算让对方能下的位置最少的那一步，剪枝剪得多，剩 12 格时要看的局面少了四分之三。
        快下完时局面很小，这样排序本身的开销反而不划算，只按位置分值排"""
        weight = self._scores.weight
        if empty <= 6:
            moves = sorted(moves, key=lambda m: -weight[m])
            return [(move,) + play(me, opp, move, n) for move in moves]
        children = []
        for move in moves:
            a, b = play(me, opp, move, n)
            children.append((bin(legal_moves(b, a, n)).count("1"), -weight[move], move, a, b))
        children.sort(key=lambda item: item[:2])
        return [(move, a, b) for _, _, move, a, b in children]


class _OverBudget(Exception):
    """算终局超过了限定的局面数"""
