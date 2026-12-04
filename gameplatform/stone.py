"""棋子。

黑白两种棋子各只有一个对象，所有棋盘的所有位置都引用这两个对象（享元模式），
对象创建后不能修改（不变模式），所以共用不会出问题。
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class Stone:
    code: str       # 存档里的代号
    name: str       # 给用户看的名字
    symbol: str     # 控制台棋盘上画的字符

    @property
    def opponent(self):
        return WHITE if self is BLACK else BLACK

    # AI 推演时会复制整盘棋，棋子要保持是这两个对象，否则 is BLACK 的判断会失效
    def __copy__(self):
        return self

    def __deepcopy__(self, memo):
        return self

    @staticmethod
    def from_code(code):
        if code == BLACK.code:
            return BLACK
        if code == WHITE.code:
            return WHITE
        raise ValueError("没有代号为 {!r} 的棋子".format(code))


BLACK = Stone("B", "黑方", "X")
WHITE = Stone("W", "白方", "O")
