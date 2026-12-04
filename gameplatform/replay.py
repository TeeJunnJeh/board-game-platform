"""回放存档里的一局棋。"""

from .errors import CommandNotAllowedError
from .history import MoveHistory


class Replay:
    """按存档一步一步重放。往前走时按规则重新下这一步，往回退时用备忘录撤回，和悔棋用的是同一套东西。
    开始回放前整局已经检查过一遍，这里不会再遇到不合法的步"""

    def __init__(self, game, steps, players, apply_step):
        self.game = game
        self.steps = steps              # [(棋子, "D4" / "pass" / "resign")]
        self.players = players          # 存档里记下的双方，只用来显示
        self.history = MoveHistory()
        self._apply = apply_step

    @property
    def position(self):
        """已经走到第几步，0 是开局"""
        return len(self.history)

    @property
    def total(self):
        return len(self.steps)

    def forward(self):
        if self.position >= self.total:
            raise CommandNotAllowedError("已经是最后一步了，共 {} 步".format(self.total))
        stone, text = self.steps[self.position]
        memento = self._apply(self.game, self.position + 1, stone, text)
        self.history.push(memento)
        return memento

    def backward(self):
        if self.position == 0:
            raise CommandNotAllowedError("已经退回到开局了")
        memento = self.history.pop()
        self.game.restore(memento)
        return memento

    def jump(self, target):
        target = max(0, min(target, self.total))
        while self.position < target:
            self.forward()
        while self.position > target:
            self.backward()
