"""一局棋的抽象模板。"""

import copy
from abc import ABC, abstractmethod

from .. import coords
from ..board import MAX_SIZE, MIN_SIZE, Board
from ..errors import CommandNotAllowedError, IllegalMoveError, SettingError
from ..record import PLACE, RESIGN, Move, MoveMemento
from ..stone import BLACK


class Game(ABC):
    """play() 是模板方法，固定"检查位置、落子、判断终局、换手"的顺序，
    各棋类只实现其中会变的步骤，不能改动这个顺序"""

    title = ""
    key = ""
    can_pass = False
    sizes = range(MIN_SIZE, MAX_SIZE + 1)
    on_cells = False            # 棋子放在格子里（黑白棋），而不是线的交叉点上
    shows_counts = False        # 界面上要不要显示双方棋子数
    marks_legal_moves = False   # 不是空位都能下的棋，界面把能下的位置标出来

    def __init_subclass__(cls, **kwargs):
        super().__init_subclass__(**kwargs)
        # Python 没有 final，在这里检查，子类只能实现步骤，不能改写整体流程
        for name in ("play", "pass_turn", "resign", "restore"):
            if name in cls.__dict__:
                raise TypeError("{} 不能改写模板方法 {}()".format(cls.__name__, name))

    def __init__(self, size):
        if type(size) is int and MIN_SIZE <= size <= MAX_SIZE and size not in self.sizes:
            raise SettingError("{}只能用 {} 路的棋盘".format(self.title, "、".join(map(str, self.sizes))))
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

    def effect_text(self, memento):
        """这一步除了落子以外还带来了什么变化，比如提子，用于反馈消息"""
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

    def clone(self):
        """复制一份独立的棋局给 AI 推演，推演时怎么下都不影响正在进行的这一局"""
        return copy.deepcopy(self)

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

    def resign(self, loser=None):
        """loser 认输，不给就是轮到的一方。和 AI 下的时候，轮到 AI 时真人也可以认输"""
        self._ensure_running()
        loser = loser or self.current
        self._end(loser.opponent, "{}认输".format(loser.name))
        return MoveMemento(Move(RESIGN, loser))

    def restore(self, memento):
        """按备忘录撤回一步，回到走这一步之前的样子"""
        move = memento.move
        if move.kind == RESIGN:
            # 认输不算一手，也不换手，撤回时只把结果去掉。回放往回退时会遇到
            self.over, self.winner, self.result = False, None, ""
            return
        if move.kind == PLACE:
            self.board.remove(move.point)
            # 提掉的子和翻过来的子原来都是对方的
            for p in memento.captured + memento.flipped:
                self.board.put(p, move.stone.opponent)
        self.current = move.stone
        self.move_count -= 1
        self.over, self.winner, self.result = False, None, ""
        self._restore_rules(memento)

    def is_legal(self, point, stone):
        """stone 一方下在 point 是否合法。只试探，不改变棋盘"""
        return self.board.is_empty_at(point)

    def has_legal_move(self, stone):
        return any(self.is_legal(p, stone) for p in self.board.points())

    def legal_moves(self):
        """当前一方所有能下的位置，棋局结束后为空"""
        if self.over:
            return []
        return [p for p in self.board.points() if self.is_legal(p, self.current)]

    def _ensure_running(self):
        if self.over:
            raise CommandNotAllowedError("这局棋已经结束了")

    def _next_turn(self, memento):
        self.move_count += 1
        # 对方无处可下被迫弃权时，还是这一方接着走
        if not self.over and memento.skipped is None:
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
