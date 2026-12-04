"""围棋。"""

from ..errors import IllegalMoveError
from ..record import PASS, PLACE, Move, MoveMemento
from ..stone import BLACK, WHITE
from .base import Game
from .scoring import make_scoring


class GoGame(Game):
    """提子、禁着点和打劫按通行规则处理。
    双方连续虚着，或者轮到的一方已经无处可下时，由开局选定的计分规则判断胜负。
    死子不做自动判断，终局时棋盘上的子都算活棋，需要提掉的死子应在终局前提掉"""

    title = "围棋"
    key = "go"
    can_pass = True

    def __init__(self, size, scoring="area"):
        self.scoring = make_scoring(scoring)
        super().__init__(size)

    def options(self):
        return {"scoring": self.scoring.key}

    def notice(self):
        # 再虚着一次就直接终局，结束后也不能悔棋，所以提前说一声
        if not self.over and self.passes == 1:
            return "{}如果也虚着，棋局就结束并计分".format(self.current.name)
        return ""

    def effect_text(self, memento):
        if not memento.captured:
            return ""
        return "提掉{} {} 子".format(memento.move.stone.opponent.name, len(memento.captured))

    def _reset_rules(self):
        self.ko_point = None
        self.passes = 0
        self.captures = {BLACK: 0, WHITE: 0}

    def _check_point(self, point):
        if point == self.ko_point:
            raise IllegalMoveError("{} 正在打劫，不能马上提回，要先在别处下一手".format(self.label(point)))

    def _place(self, point):
        board = self.board
        stone = self.current
        board.put(point, stone)
        captured = []
        for n in board.neighbors(point):
            if board.get(n) is stone.opponent:
                group, liberties = self.group_of(n)
                if not liberties:
                    for p in group:
                        board.remove(p)
                    captured.extend(group)
        group, liberties = self.group_of(point)
        if not liberties:
            board.remove(point)
            raise IllegalMoveError("{} 是禁着点，下在这里自己没有气，也提不掉对方的子".format(self.label(point)))
        captured.sort(key=lambda p: (p.row, p.col))
        memento = MoveMemento(Move(PLACE, stone, point), tuple(captured), self.ko_point, self.passes)
        self.captures[stone] += len(captured)
        # 只提了一子、自己这一子孤立且只剩一口气时，对方马上提回会来回循环，所以下一手禁止提回
        is_ko = len(captured) == 1 and len(group) == 1 and len(liberties) == 1
        self.ko_point = captured[0] if is_ko else None
        self.passes = 0
        return memento

    def _judge(self, memento):
        other = self.current.opponent
        if not self.has_legal_move(other):
            self._finish_by_score("{}已经无处可下".format(other.name))

    def _pass(self):
        memento = MoveMemento(Move(PASS, self.current), (), self.ko_point, self.passes)
        self.passes += 1
        self.ko_point = None
        if self.passes >= 2:
            self._finish_by_score("双方连续虚着")
        return memento

    def _restore_rules(self, memento):
        self.ko_point = memento.ko_before
        self.passes = memento.passes_before
        self.captures[memento.move.stone] -= len(memento.captured)

    def _finish_by_score(self, reason):
        black, white = self.scoring.score(self)
        if black == white:
            winner = None
        else:
            winner = BLACK if black > white else WHITE
        self._end(winner, reason)
        self.result += "。{}计分，黑方 {:g}，白方 {:g}（含贴目 {:g}）".format(self.scoring.name, black, white, self.scoring.komi)
        if winner:
            self.result += "，{}胜 {:g}".format(winner.name, abs(black - white))

    def group_of(self, point):
        """返回和 point 连在一起的同色棋子，以及这块棋的气"""
        board = self.board
        stone = board.get(point)
        group, liberties, stack = {point}, set(), [point]
        while stack:
            p = stack.pop()
            for n in board.neighbors(p):
                s = board.get(n)
                if s is None:
                    liberties.add(n)
                elif s is stone and n not in group:
                    group.add(n)
                    stack.append(n)
        return group, liberties

    def is_legal(self, point, stone):
        """stone 一方下在 point 是否合法，用于判断是否已经无处可下。只试探，不改变棋盘"""
        board = self.board
        if not board.is_empty_at(point) or point == self.ko_point:
            return False
        if any(board.is_empty_at(n) for n in board.neighbors(point)):
            return True
        board.put(point, stone)
        try:
            for n in board.neighbors(point):
                if board.get(n) is stone.opponent and not self.group_of(n)[1]:
                    return True
            return bool(self.group_of(point)[1])
        finally:
            board.remove(point)
