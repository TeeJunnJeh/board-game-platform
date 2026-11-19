"""围棋终局的计分规则。规则是可以互相替换的算法，用策略模式实现，开局时选定。"""

from abc import ABC, abstractmethod

from ..errors import SettingError
from ..stone import BLACK, WHITE


class ScoringRule(ABC):
    key = ""
    name = ""
    komi = 0.0      # 黑方先走占便宜，终局时给白方加上的分

    @abstractmethod
    def score(self, game):
        """返回 (黑方得分, 白方得分)，白方得分已经加上贴目"""

    @staticmethod
    def territory(board):
        """数出每方围住的空点。一片相连的空点只挨着一种颜色的棋子，才算这一方的地"""
        owned = {BLACK: 0, WHITE: 0}
        seen = set()
        for start in board.points():
            if start in seen or not board.is_empty_at(start):
                continue
            region, borders, stack = [start], set(), [start]
            seen.add(start)
            while stack:
                p = stack.pop()
                for n in board.neighbors(p):
                    stone = board.get(n)
                    if stone is not None:
                        borders.add(stone)
                    elif n not in seen:
                        seen.add(n)
                        region.append(n)
                        stack.append(n)
            if len(borders) == 1:
                owned[borders.pop()] += len(region)
        return owned


class AreaScoring(ScoringRule):
    """数子法（中国规则），活棋的子数加上围住的空点数。贴 7.5，相当于黑贴 3¾ 子"""
    key = "area"
    name = "数子法"
    komi = 7.5

    def score(self, game):
        land = self.territory(game.board)
        black = game.board.count(BLACK) + land[BLACK]
        white = game.board.count(WHITE) + land[WHITE] + self.komi
        return black, white


class TerritoryScoring(ScoringRule):
    """数目法（日本规则），围住的空点数加上提掉对方的子数，贴 6.5 目"""
    key = "territory"
    name = "数目法"
    komi = 6.5

    def score(self, game):
        land = self.territory(game.board)
        black = land[BLACK] + game.captures[BLACK]
        white = land[WHITE] + game.captures[WHITE] + self.komi
        return black, white


SCORING_RULES = {rule.key: rule for rule in (AreaScoring, TerritoryScoring)}


def make_scoring(key):
    if key not in SCORING_RULES:
        raise SettingError("没有计分规则 {}，可选 {}".format(key, "、".join(
            "{}（{}）".format(k, r.name) for k, r in SCORING_RULES.items())))
    return SCORING_RULES[key]()
