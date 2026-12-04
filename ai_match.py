"""让两级 AI 对下若干局，统计胜负，用来检查高一级的 AI 是不是稳定赢低一级的。

用法 python ai_match.py 棋类 [大小] [局数] [高级别] [低级别] [--jobs 进程数]
例如 python ai_match.py othello 8 100 2 1，或者 python ai_match.py othello 8 66 3 2 --jobs 8。
两边轮流执黑，第 i 局用随机种子 i，结果可以复现。三级 AI 每步要想一两秒，局数多时用 --jobs 同时下几盘。
"""

import random
import sys
import time
from multiprocessing import Pool

from gameplatform.ai import level_name, make_strategy
from gameplatform.games.factory import GameFactory
from gameplatform.record import PASS
from gameplatform.stone import BLACK, WHITE

DEFAULT_SIZE = {"gomoku": 15, "go": 9, "othello": 8}


def play_one(args):
    key, size, strong, weak, seed = args
    rng = random.Random(seed)
    stone = BLACK if seed % 2 == 0 else WHITE
    game = GameFactory.standard().create(key, size)
    players = {stone: make_strategy(key, strong, rng), stone.opponent: make_strategy(key, weak, rng)}
    while not game.over:
        choice = players[game.current].choose(game)
        if choice == PASS:
            game.pass_turn()
        else:
            game.play(choice)
    outcome = "赢" if game.winner is stone else ("平" if game.winner is None else "输")
    return seed, stone, outcome, game.result


def main(args):
    jobs = 1
    if "--jobs" in args:
        at = args.index("--jobs")
        jobs = int(args[at + 1])
        args = args[:at] + args[at + 2:]
    if not args or args[0] not in DEFAULT_SIZE:
        print("请写上棋类，可选 " + "、".join(DEFAULT_SIZE))
        return 1
    key = args[0]
    size = int(args[1]) if len(args) > 1 else DEFAULT_SIZE[key]
    games = int(args[2]) if len(args) > 2 else 20
    strong = int(args[3]) if len(args) > 3 else 2
    weak = int(args[4]) if len(args) > 4 else 1
    tasks = [(key, size, strong, weak, seed) for seed in range(games)]
    start = time.perf_counter()
    if jobs > 1:
        with Pool(jobs) as pool:
            results = pool.map(play_one, tasks)
    else:
        results = [play_one(task) for task in tasks]
    counts = {"赢": 0, "输": 0, "平": 0}
    for seed, stone, outcome, result in results:
        counts[outcome] += 1
        if outcome != "赢":
            print("第 {} 局{}执{}，{}了，{}".format(seed + 1, level_name(strong), stone.name, outcome, result))
    print("{} {} 路，{} AI 对 {} AI，共 {} 局，赢 {} 局，输 {} 局，平 {} 局，用时 {:.1f} 秒".format(
        GameFactory.standard().kinds()[key], size, level_name(strong), level_name(weak), games,
        counts["赢"], counts["输"], counts["平"], time.perf_counter() - start))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
