"""让两级 AI 对下若干局，统计胜负，用来检查高一级的 AI 是不是稳定赢低一级的。

用法 python ai_match.py 棋类 [大小] [局数] [高级别] [低级别]，例如 python ai_match.py othello 8 100 2 1。
两边轮流执黑，每局用不同的随机种子，结果可以复现。
"""

import random
import sys
import time

from gameplatform.ai import level_name, make_strategy
from gameplatform.games.factory import GameFactory
from gameplatform.record import PASS
from gameplatform.stone import BLACK, WHITE

DEFAULT_SIZE = {"gomoku": 15, "go": 9, "othello": 8}


def play_one(key, size, strong, weak, strong_stone, seed):
    rng = random.Random(seed)
    game = GameFactory.standard().create(key, size)
    players = {strong_stone: make_strategy(key, strong, rng), strong_stone.opponent: make_strategy(key, weak, rng)}
    while not game.over:
        choice = players[game.current].choose(game)
        if choice == PASS:
            game.pass_turn()
        else:
            game.play(choice)
    return game


def main(args):
    if not args or args[0] not in DEFAULT_SIZE:
        print("请写上棋类，可选 " + "、".join(DEFAULT_SIZE))
        return 1
    key = args[0]
    size = int(args[1]) if len(args) > 1 else DEFAULT_SIZE[key]
    games = int(args[2]) if len(args) > 2 else 20
    strong = int(args[3]) if len(args) > 3 else 2
    weak = int(args[4]) if len(args) > 4 else 1
    wins = losses = draws = 0
    start = time.perf_counter()
    for seed in range(games):
        stone = BLACK if seed % 2 == 0 else WHITE
        game = play_one(key, size, strong, weak, stone, seed)
        if game.winner is stone:
            wins += 1
        elif game.winner is None:
            draws += 1
        else:
            losses += 1
            print("第 {} 局{}执{}，输了，{}".format(seed + 1, level_name(strong), stone.name, game.result))
    print("{} {} 路，{} AI 对 {} AI，共 {} 局，赢 {} 局，输 {} 局，平 {} 局，用时 {:.1f} 秒".format(
        GameFactory.standard().kinds()[key], size, level_name(strong), level_name(weak), games,
        wins, losses, draws, time.perf_counter() - start))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
