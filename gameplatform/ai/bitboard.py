"""黑白棋的快速推演。

蒙特卡洛树搜索要在一步之内随机下完几千盘，用棋盘对象一格一格地翻太慢。这里把一方的棋子压成一个整数，
第 row * n + col 位是 1 表示那里有子，找能下的位置和翻子都用移位和按位运算，一次处理一整排。
只给 AI 推演用，规则和 OthelloGame 一致（测试里拿两边的结果逐步对过）。
"""

from functools import lru_cache


@lru_cache(maxsize=None)
def geometry(n):
    """n 路棋盘的全盘掩码和八个方向。每个方向是 (移位量, 移位后要清掉的列)，免得从一行的末尾绕到下一行"""
    full = (1 << (n * n)) - 1
    first_col = sum(1 << (r * n) for r in range(n))
    last_col = first_col << (n - 1)
    not_first, not_last = full & ~first_col, full & ~last_col
    # 往右（列加一）移的时候，从最后一列移出去的会落到下一行的第一列，要清掉；往左同理
    directions = ((1, not_first), (-1, not_last), (n, full), (-n, full),
                  (n + 1, not_first), (n - 1, not_last), (-n + 1, not_first), (-n - 1, not_last))
    return full, directions


def shift(bits, amount, mask):
    return ((bits << amount) if amount > 0 else (bits >> -amount)) & mask


def legal_moves(me, opp, n):
    """me 一方能下的位置，返回一个整数，每个 1 是一个位置"""
    full, directions = geometry(n)
    empty = full & ~(me | opp)
    legal = 0
    for amount, mask in directions:
        run = shift(me, amount, mask) & opp
        for _ in range(n - 3):
            run |= shift(run, amount, mask) & opp
        legal |= shift(run, amount, mask) & empty
    return legal


def flips(me, opp, move, n):
    """me 下在 move（只有一位是 1 的整数）时被翻过来的子"""
    _, directions = geometry(n)
    result = 0
    for amount, mask in directions:
        line = 0
        probe = shift(move, amount, mask)
        while probe & opp:
            line |= probe
            probe = shift(probe, amount, mask)
        if probe & me:
            result |= line
    return result


def play(me, opp, move, n):
    """下一步，返回下完以后的 (me, opp)"""
    turned = flips(me, opp, move, n)
    return me | move | turned, opp & ~turned


def bits_of(value):
    """把整数拆成一个个只有一位是 1 的整数"""
    result = []
    while value:
        low = value & -value
        result.append(low)
        value ^= low
    return result


def from_game(game, side=None):
    """把棋局对象换成 (side 一方, 对方) 两个整数，side 不给就是轮到的一方"""
    side = side or game.current
    me = opp = 0
    n = game.size
    for p in game.board.points():
        stone = game.board.get(p)
        if stone is side:
            me |= 1 << (p.row * n + p.col)
        elif stone is not None:
            opp |= 1 << (p.row * n + p.col)
    return me, opp


def to_point(game, move):
    index = move.bit_length() - 1
    return game.board.point(index // game.size, index % game.size)
