"""对弈的一方。

平台对双方一视同仁，只调用这里的接口：显示名字、战绩，以及轮到这一方时问它下哪里。
游客和登录的用户要等界面上的操作，AI 自己算出位置，平台不用知道对面是谁。
"""

import random
from abc import ABC, abstractmethod

from .ai import level_name, make_strategy


class Player(ABC):
    is_ai = False

    @property
    @abstractmethod
    def name(self):
        """界面上显示的名字"""

    def record_text(self):
        """战绩，没有就是空字符串"""
        return ""

    def decide(self, game):
        """轮到这一方时调用。返回要下的位置，要虚着时返回 PASS；真人要等界面上的操作，返回 None"""
        return None

    @abstractmethod
    def to_dict(self):
        """存档时记下这一方是谁"""


class Guest(Player):
    @property
    def name(self):
        return "游客"

    def to_dict(self):
        return {"type": "guest"}


class AIPlayer(Player):
    is_ai = True

    def __init__(self, level, rng=None):
        self.level = level
        self._rng = rng or random.Random()
        self._strategies = {}       # 每种棋的算法只建一次

    @property
    def name(self):
        return "AI（{}）".format(level_name(self.level))

    def decide(self, game):
        if game.key not in self._strategies:
            self._strategies[game.key] = make_strategy(game.key, self.level, self._rng)
        return self._strategies[game.key].choose(game)

    def to_dict(self):
        return {"type": "ai", "level": self.level}
