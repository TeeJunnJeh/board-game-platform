"""一局棋的抽象模板。"""

from abc import ABC, abstractmethod

from .. import coords
from ..board import Board
from ..errors import CommandNotAllowedError, IllegalMoveError
from ..record import PLACE, RESIGN, Move, MoveMemento
from ..stone import BLACK


class Game(ABC):
    """play() 是模板方法，固定"检查位置、落子、判断终局、换手"的顺序，
    各棋类只实现其中会变的步骤，不能改动这个顺序"""

    title = ""
    key = ""
    can_pass = False

    def __init_subclass__(cls, **kwargs):
        super().__init_subclass__(**kwargs)
        # Python 没有 final，在这里检查，子类只能实现步骤，不能改写整体流程
        for name in ("play", "pass_turn", "resign", "restore"):
            if name in cls.__dict__:
                raise TypeError("{} 不能改写模板方法 {}()".format(cls.__name__, name))

    def __init__(self, size):
        self.board = Board(size)
        self.reset()

    @property
    def size(self):
        return self.board.size

    def options(self):
        """开局时的额外设置。存档时记下来，读档时原样交给工厂"""
        return {}

    def label(self, point):
        return coords.label(point, self.board.size)

    def notice(self):
        """当前局面需要特别提醒玩家的事，没有就返回空字符串"""
        return ""

    def reset(self):
        """回到开局。重新开始时复用这个对象，不必再建棋盘"""
        self.board.clear()
        self.current = BLACK
        self.move_count = 0
        self.over = False
        self.winner = None
        self.result = ""
        self._reset_rules()

    def play(self, point):
        self._ensure_running()
        if not self.board.is_empty_at(point):
            raise IllegalMoveError("{} 已经有棋子了".format(self.label(point)))
        self._check_point(point)
        memento = self._place(point)
        self._judge(memento)
        return self._next_turn(memento)

    def pass_turn(self):
        self._ensure_running()
        if not self.can_pass:
            raise IllegalMoveError("{}不能虚着，必须落子".format(self.title))
        memento = self._pass()
        return self._next_turn(memento)

    def resign(self):
        self._ensure_running()
        loser = self.current
        self._end(loser.opponent, "{}认输".format(loser.name))
        return MoveMemento(Move(RESIGN, loser))

    def restore(self, memento):
        """按备忘录撤回一步，回到走这一步之前的样子"""
        move = memento.move
        if move.kind == PLACE:
            self.board.remove(move.point)
            for p in memento.captured:
                self.board.put(p, move.stone.opponent)
        self.current = move.stone
        self.move_count -= 1
        self.over, self.winner, self.result = False, None, ""
        self._restore_rules(memento)

    def _ensure_running(self):
        if self.over:
            raise CommandNotAllowedError("这局棋已经结束了")

    def _next_turn(self, memento):
        self.move_count += 1
        if not self.over:
            self.current = self.current.opponent
        return memento

    def _end(self, winner, reason):
        self.over = True
        self.winner = winner
        self.result = "{}，{}".format(reason, "{}获胜".format(winner.name) if winner else "平局")

    @abstractmethod
    def _place(self, point):
        """把当前一方的棋子放到 point 上，处理连带的变化，返回这一步的备忘录"""

    @abstractmethod
    def _judge(self, memento):
        """落子之后判断棋局是否结束，结束就调用 _end()"""

    def _check_point(self, point):
        """落子前的额外检查，默认没有"""

    def _pass(self):
        raise IllegalMoveError("{}不能虚着".format(self.title))

    def _reset_rules(self):
        """各棋类自己的状态在开局时清零，默认没有"""

    def _restore_rules(self, memento):
        """撤回时恢复各棋类自己的状态，默认没有"""
