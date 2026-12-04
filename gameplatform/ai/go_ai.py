"""围棋的一级和二级 AI。"""

from collections import namedtuple

from .base import MoveStrategy, RandomStrategy

Group = namedtuple("Group", "stones liberties")


def is_own_eye(board, point, stone):
    """point 四周都是自己的子，而且斜角上对方的子不多（在中间最多一个，在边上和角上一个都没有），
    基本可以认定是自己的眼。往自己眼里填子等于自杀，AI 不下这种位置"""
    if not board.is_empty_at(point):
        return False
    if any(board.get(n) is not stone for n in board.neighbors(point)):
        return False
    corners = [(point.row + dr, point.col + dc) for dr in (-1, 1) for dc in (-1, 1)]
    inside = [board.point(r, c) for r, c in corners if board.inside(r, c)]
    enemies = sum(1 for p in inside if board.get(p) is stone.opponent)
    return enemies <= 1 if len(inside) == 4 else enemies == 0


def own_territory(board, stone):
    """只挨着 stone 一方棋子的成片空点"""
    owned, seen = set(), set()
    for start in board.points():
        if start in seen or not board.is_empty_at(start):
            continue
        region, borders, stack = [start], set(), [start]
        seen.add(start)
        while stack:
            p = stack.pop()
            for n in board.neighbors(p):
                s = board.get(n)
                if s is not None:
                    borders.add(s)
                elif n not in seen:
                    seen.add(n)
                    region.append(n)
                    stack.append(n)
        if borders == {stone}:
            owned.update(region)
    return owned


def influence(board, stone):
    """粗略估一下 stone 一方比对方多多少地盘：棋子算自己的，每个空点算离它最近的那一方，一样近就谁也不算"""
    dist = {}
    frontier = []
    for p in board.points():
        s = board.get(p)
        if s is not None:
            dist[p] = (0, s)
            frontier.append(p)
    # 从所有棋子同时往外一圈一圈扩，第一次到达某个空点的颜色就是离它最近的
    while frontier:
        nxt = []
        for p in frontier:
            d, owner = dist[p]
            for n in board.neighbors(p):
                if not board.is_empty_at(n):
                    continue
                if n not in dist:
                    dist[n] = (d + 1, owner)
                    nxt.append(n)
                elif dist[n][0] == d + 1 and dist[n][1] is not owner:
                    dist[n] = (d + 1, None)
        frontier = nxt
    score = 0
    for _, owner in dist.values():
        if owner is stone:
            score += 1
        elif owner is not None:
            score -= 1
    return score


class GoRandom(RandomStrategy):
    """一级 AI，随便下，只是不往自己的眼里填。没有别的地方可下时就虚着"""

    def candidates(self, game):
        return [p for p in game.legal_moves() if not is_own_eye(game.board, p, game.current)]


class GoRules(MoveStrategy):
    """二级 AI，按几条简单的规则给每个位置打分：
    能提子先提，自己的子只剩一口气时先逃，能把对方打成只剩一口气也加分，不下自己只剩一口气的位置（送吃）。
    自己已经围住的空地不去填，那是眼位，填满了棋就死了；对方下进来时才进去吃。
    剩下的位置都不好时就虚着"""

    def choose(self, game):
        sim = game.clone()
        board = sim.board
        me = sim.current
        groups = self._groups(sim)
        territory = own_territory(board, me)
        scored = []
        for p in sim.legal_moves():
            if is_own_eye(board, p, me):
                continue
            score = self._score(board, groups, p, me, p in territory)
            if score <= 0:
                continue
            # 试着下一步，看下完以后双方大致的地盘差
            memento = sim.play(p)
            score += 4 * influence(board, me)
            sim.restore(memento)
            scored.append((score, p))
        return self.pick_best(scored)

    @staticmethod
    def _groups(game):
        """每个有子的位置属于哪一块棋，每块棋只算一次"""
        groups = {}
        for p in game.board.points():
            if game.board.get(p) is not None and p not in groups:
                stones, liberties = game.group_of(p)
                group = Group(frozenset(stones), frozenset(liberties))
                for s in stones:
                    groups[s] = group
        return groups

    def _score(self, board, groups, point, me, inside_own):
        around = board.neighbors(point)
        mine = {groups[n] for n in around if board.get(n) is me}
        theirs = {groups[n] for n in around if board.get(n) is me.opponent}
        captured = [g for g in theirs if g.liberties == {point}]
        in_danger = any(len(g.liberties) == 1 for g in mine)
        if inside_own and not captured and not in_danger:
            return 0
        # 下完以后这块棋有几口气：连上的几块原来的气，加上周围的空点，再加上提子空出来的位置
        joined = {point}.union(*(g.stones for g in mine))
        liberties = set().union(*(g.liberties for g in mine))
        liberties.update(n for n in around if board.is_empty_at(n))
        liberties.discard(point)
        for g in captured:
            liberties.update(s for s in g.stones if any(n in joined for n in board.neighbors(s)))
        score = 2 * min(len(liberties), 4) + self.rng.random()
        score += 100 * sum(len(g.stones) for g in captured)
        if len(liberties) >= 2:
            score += 60 * sum(len(g.stones) for g in mine if len(g.liberties) == 1)
        score += 15 * sum(len(g.stones) for g in theirs if len(g.liberties) == 2 and g not in captured)
        if len(liberties) == 1 and not captured:
            score -= 50 * len(joined)
        return score
