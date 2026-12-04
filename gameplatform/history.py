"""对局记录，也就是备忘录的负责人。"""

from .errors import StorageError, UndoError
from .stone import BLACK, WHITE

DEFAULT_UNDO_LIMIT = 3


class MoveHistory:
    """按顺序保管每一步的备忘录。悔棋时交回最后一个，并记下每方用了几次悔棋。
    它只负责保管，不看备忘录里棋盘的细节，撤回由棋局自己完成"""

    def __init__(self, undo_limit=DEFAULT_UNDO_LIMIT):
        self.undo_limit = undo_limit
        self._mementos = []
        self._undo_used = {BLACK: 0, WHITE: 0}

    def __len__(self):
        return len(self._mementos)

    def push(self, memento):
        self._mementos.append(memento)

    def last(self):
        return self._mementos[-1] if self._mementos else None

    def moves(self):
        return tuple(m.move for m in self._mementos)

    def undo_used(self, stone):
        return self._undo_used[stone]

    def undo_left(self, stone):
        return self.undo_limit - self._undo_used[stone]

    def take_for_undo(self):
        # 悔棋撤回的是最后一手，次数记在下这一手的一方
        if not self._mementos:
            raise UndoError("还没有可以悔的棋")
        return self.take_several(1, self._mementos[-1].move.stone)[0]

    def take_several(self, count, owner):
        """一次悔掉最后 count 手，只算 owner 悔了一次。和 AI 下时用，AI 跟着下的那几手和真人那一手一起撤回。
        返回的备忘录最后一手在前，按顺序交给棋局撤回就行"""
        if self._undo_used[owner] >= self.undo_limit:
            raise UndoError("{}的悔棋次数已经用完，每局最多 {} 次".format(owner.name, self.undo_limit))
        self._undo_used[owner] += 1
        taken = self._mementos[-count:]
        del self._mementos[-count:]
        return taken[::-1]

    def pop(self):
        """交回最后一个备忘录，不算悔棋。回放时往回退用"""
        return self._mementos.pop()

    def restore_undo_used(self, stone, used):
        if type(used) is not int or not 0 <= used <= self.undo_limit:
            raise StorageError("存档里{}的悔棋次数 {!r} 不合法，应在 0 到 {} 之间".format(stone.name, used, self.undo_limit))
        self._undo_used[stone] = used

    def clear(self):
        self._mementos.clear()
        self._undo_used = {BLACK: 0, WHITE: 0}
