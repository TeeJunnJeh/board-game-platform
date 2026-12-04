"""AI 选点算法的公共部分。"""

from abc import ABC, abstractmethod

from ..record import PASS


class MoveStrategy(ABC):
    """一种选点算法。拿到的是正在进行的棋局，只能读；要往下推演时先 clone() 一份"""

    def __init__(self, rng):
        self.rng = rng

    @abstractmethod
    def choose(self, game):
        """返回要下的位置；没有可下的位置时返回 PASS"""

    def pick_best(self, scored):
        """scored 是 [(分数, 位置)]，取分数最高的，一样高的随机挑一个，免得每局都下得一模一样"""
        if not scored:
            return PASS
        top = max(score for score, _ in scored)
        return self.rng.choice([p for score, p in scored if score == top])


class RandomStrategy(MoveStrategy):
    """一级 AI，在能下的位置里随便挑"""

    def choose(self, game):
        moves = self.candidates(game)
        return self.rng.choice(moves) if moves else PASS

    def candidates(self, game):
        return game.legal_moves()
