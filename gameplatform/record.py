"""一步棋，以及悔棋用的备忘录。"""

from dataclasses import dataclass

from .board import Point
from .stone import Stone

PLACE = "place"
PASS = "pass"
RESIGN = "resign"


@dataclass(frozen=True)
class Move:
    kind: str
    stone: Stone
    point: Point = None


@dataclass(frozen=True)
class MoveMemento:
    """备忘录。只记撤回这一步需要的信息，不复制整个棋盘：
    这一步本身、被它提掉或翻转的子、走完后被迫弃权的一方，以及走这一步之前的劫和连续虚着次数"""
    move: Move
    captured: tuple = ()
    ko_before: Point = None
    passes_before: int = 0
    flipped: tuple = ()
    skipped: Stone = None
