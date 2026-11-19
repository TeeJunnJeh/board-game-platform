"""按名字创建棋局。"""

from ..errors import SettingError
from .go import GoGame
from .gomoku import GomokuGame

# 每种棋开局时允许的额外设置
OPTION_NAMES = {GomokuGame: (), GoGame: ("scoring",)}


class GameFactory:
    """新的棋类只要在这里登记，平台和客户端都不用改"""

    def __init__(self):
        self._kinds = {}

    def register(self, game_class, option_names=()):
        self._kinds[game_class.key] = (game_class, tuple(option_names))

    def kinds(self):
        return {key: cls.title for key, (cls, _) in self._kinds.items()}

    def create(self, key, size, **options):
        if key not in self._kinds:
            raise SettingError("没有这种游戏 {}，可选 {}".format(key, "、".join(
                "{}（{}）".format(k, t) for k, t in self.kinds().items())))
        game_class, allowed = self._kinds[key]
        unknown = [name for name in options if name not in allowed]
        if unknown:
            raise SettingError("{}没有 {} 这项设置".format(game_class.title, "、".join(unknown)))
        return game_class(size, **options)

    @classmethod
    def standard(cls):
        factory = cls()
        for game_class, names in OPTION_NAMES.items():
            factory.register(game_class, names)
        return factory
