"""对弈的一方。

平台对双方一视同仁，只调用这里的接口：显示名字、战绩，以及轮到这一方时问它下哪里。
游客和登录的用户要等界面上的操作，AI 自己算出位置，平台不用知道对面是谁。
"""

import random
from abc import ABC, abstractmethod

from .ai import level_name, make_strategy
from .errors import GameError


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

    def game_finished(self, won):
        """一局下完时调用，要记战绩的在这里记。返回要告诉用户的话，没有就是空字符串"""
        return ""

    def replay_saved(self, path):
        """这一方参加的对局存到了 path，要和账号关联的在这里记。返回要告诉用户的话"""
        return ""

    @abstractmethod
    def to_dict(self):
        """存档时记下这一方是谁"""


class Guest(Player):
    @property
    def name(self):
        return "游客"

    def to_dict(self):
        return {"type": "guest"}


class Member(Player):
    """登录了的用户。战绩登录时从账号文件读一次，之后由自己更新，显示时不用再读文件"""

    def __init__(self, store, name):
        self._store = store
        self._name = name
        self.games, self.wins = store.stats(name)

    @property
    def name(self):
        return self._name

    def record_text(self):
        return "{} 战 {} 胜".format(self.games, self.wins)

    def game_finished(self, won):
        try:
            self.games, self.wins = self._store.record_result(self._name, won)
        except GameError as e:
            return "{} 的战绩没能保存，{}".format(self._name, e)
        return "{} 的战绩更新为 {}".format(self._name, self.record_text())

    def replay_saved(self, path):
        try:
            self._store.add_replay(self._name, path)
        except GameError as e:
            return "没能记到 {} 的录像列表里，{}".format(self._name, e)
        return "已记到 {} 的录像列表里".format(self._name)

    def to_dict(self):
        return {"type": "user", "name": self._name}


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
