"""自动落子的 AI。

每一级 AI 是一种选点算法（策略模式），按棋类和级别挑出来交给 AI 玩家，AI 玩家本身不关心算法细节。
加新的算法只要写一个 MoveStrategy 的子类，再登记到下面的表里。
"""

from ..errors import SettingError
from ..games.go import GoGame
from ..games.gomoku import GomokuGame
from ..games.othello import OthelloGame
from .base import RandomStrategy
from .go_ai import GoRandom, GoRules
from .gomoku_ai import GomokuScorer
from .othello_ai import OthelloScorer
from .othello_mcts import OthelloMCTS

STRATEGIES = {
    GomokuGame.key: {1: RandomStrategy, 2: GomokuScorer},
    GoGame.key: {1: GoRandom, 2: GoRules},
    OthelloGame.key: {1: RandomStrategy, 2: OthelloScorer, 3: OthelloMCTS},
}
LEVEL_NAMES = {1: "一级", 2: "二级", 3: "三级"}


def level_name(level):
    return LEVEL_NAMES.get(level, "{} 级".format(level))


def levels(game_key):
    return tuple(sorted(STRATEGIES.get(game_key, {})))


def all_levels():
    return tuple(sorted({level for table in STRATEGIES.values() for level in table}))


def make_strategy(game_key, level, rng):
    table = STRATEGIES.get(game_key, {})
    if level not in table:
        raise SettingError("{}没有{} AI".format(game_key, level_name(level)))
    return table[level](rng)
