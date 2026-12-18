import random
import unittest

from gameplatform import coords
from gameplatform.ai import bitboard, levels, make_strategy
from gameplatform.ai.go_ai import is_own_eye
from gameplatform.errors import CommandNotAllowedError, SettingError, UndoError
from gameplatform.games.factory import GameFactory
from gameplatform.games.go import GoGame
from gameplatform.games.gomoku import GomokuGame
from gameplatform.games.othello import OthelloGame
from gameplatform.platform import GamePlatform
from gameplatform.record import PASS
from gameplatform.stone import BLACK, WHITE


def at(game, text):
    return game.board.point(*coords.parse(text, game.size))


def put(game, black=(), white=()):
    for text in black:
        game.board.put(at(game, text), BLACK)
    for text in white:
        game.board.put(at(game, text), WHITE)


def snapshot(game):
    return [game.board.get(p) for p in game.board.points()], game.current, game.move_count


def match(key, size, strong, seed):
    """二级执 strong 一方，和一级下完一局，返回胜方"""
    rng = random.Random(seed)
    game = GameFactory.standard().create(key, size)
    players = {strong: make_strategy(key, 2, rng), strong.opponent: make_strategy(key, 1, rng)}
    while not game.over:
        choice = players[game.current].choose(game)
        if choice == PASS:
            game.pass_turn()
        else:
            game.play(choice)
    return game.winner


class StrategyTest(unittest.TestCase):
    def test_levels(self):
        self.assertEqual(levels("gomoku"), (1, 2))
        self.assertEqual(levels("go"), (1, 2))
        self.assertEqual(levels("othello"), (1, 2, 3))         # 三级只有黑白棋
        with self.assertRaises(SettingError):
            make_strategy("go", 5, random.Random())

    def test_choices_are_legal_and_leave_the_game_alone(self):
        rng = random.Random(7)
        for game in (GomokuGame(9), GoGame(9), OthelloGame(8)):
            for level in levels(game.key):
                with self.subTest(game=game.title, level=level):
                    strategy = make_strategy(game.key, level, rng)
                    strategy.iterations = 300               # 三级在测试里少想一点，只看下得合不合法
                    for _ in range(6):
                        before = snapshot(game)
                        choice = strategy.choose(game)
                        self.assertEqual(snapshot(game), before)        # 推演不能动正在下的这一局
                        self.assertTrue(game.is_legal(choice, game.current))
                        game.play(choice)
                    game.reset()

    def test_gomoku_wins_when_it_can_and_blocks_when_it_must(self):
        strategy = make_strategy("gomoku", 2, random.Random(1))
        game = GomokuGame(15)
        put(game, black=("D4", "E4", "F4", "G4"), white=("D8", "E8", "F8", "G8"))
        self.assertIn(game.label(strategy.choose(game)), ("C4", "H4"))     # 自己能连五，先赢
        game = GomokuGame(15)
        put(game, black=("A1", "C3"), white=("D8", "E8", "F8", "G8"))
        self.assertIn(game.label(strategy.choose(game)), ("C8", "H8"))     # 对方要连五，必须堵

    def test_othello_takes_a_free_corner(self):
        game = OthelloGame(8)
        game.board.clear()
        put(game, black=("C3", "D4"), white=("B2", "E5", "F6"))
        strategy = make_strategy("othello", 2, random.Random(1))
        self.assertEqual(game.label(strategy.choose(game)), "A1")

    def test_go_captures_and_does_not_fill_its_own_eye(self):
        game = GoGame(9)
        # 白子 E5 只剩 E4 一口气；黑方 A9 的角上是自己的眼
        put(game, black=("D5", "F5", "E6", "B9", "A8", "B8"), white=("E5",))
        strategy = make_strategy("go", 2, random.Random(1))
        self.assertEqual(game.label(strategy.choose(game)), "E4")
        self.assertTrue(is_own_eye(game.board, at(game, "A9"), BLACK))
        self.assertFalse(is_own_eye(game.board, at(game, "A9"), WHITE))

    def test_go_passes_when_only_eyes_are_left(self):
        game = GoGame(8)
        # 除了 B2、G7 两个眼，棋盘全是黑子
        eyes = {at(game, "B2"), at(game, "G7")}
        for p in game.board.points():
            if p not in eyes:
                game.board.put(p, BLACK)
        for level in (1, 2):
            self.assertEqual(make_strategy("go", level, random.Random(1)).choose(game), PASS)

    def test_level_two_beats_level_one(self):
        # 双方各执黑白，每种棋下几局，二级一局都不能输。更多局数见 ai_match.py
        for key, size, games in (("gomoku", 15, 6), ("go", 9, 4), ("othello", 8, 2)):
            for seed in range(games):
                strong = BLACK if seed % 2 == 0 else WHITE
                with self.subTest(game=key, seed=seed):
                    self.assertIs(match(key, size, strong, seed), strong)


class OthelloLevelThreeTest(unittest.TestCase):
    def test_bitboard_follows_the_rules(self):
        # 三级 AI 推演用的快速棋盘，每一步能下的位置和下完的棋盘都要和 OthelloGame 一样
        for size, seed in ((8, 1), (8, 2), (10, 3), (12, 4)):
            rng = random.Random(seed)
            game = OthelloGame(size)
            while not game.over:
                me, opp = bitboard.from_game(game)
                fast = {bitboard.to_point(game, m) for m in bitboard.bits_of(bitboard.legal_moves(me, opp, size))}
                self.assertEqual(fast, set(game.legal_moves()))
                point = rng.choice(sorted(fast, key=lambda p: (p.row, p.col)))
                mine, theirs = bitboard.play(me, opp, 1 << (point.row * size + point.col), size)
                mover = game.current
                game.play(point)
                self.assertEqual((mine, theirs), bitboard.from_game(game, mover))

    def test_endgame_move_is_the_best(self):
        # 快下完时三级直接算到终局，选的那一步要和逐个穷举得到的最好结果一样
        def final_diff(game, stone):
            if game.over:
                return game.board.count(stone) - game.board.count(stone.opponent)
            results = []
            for p in game.legal_moves():
                memento = game.play(p)
                results.append(final_diff(game, stone))
                game.restore(memento)
            return max(results) if game.current is stone else min(results)

        strategy = make_strategy("othello", 3, random.Random(1))
        for seed in range(3):
            rng = random.Random(seed)
            game = OthelloGame(8)
            while game.board.count(BLACK) + game.board.count(WHITE) < 58 and not game.over:
                game.play(rng.choice(game.legal_moves()))
            if game.over:
                continue
            me = game.current
            best = max(self._after(game, p, final_diff, me) for p in game.legal_moves())
            self.assertEqual(self._after(game, strategy.choose(game), final_diff, me), best)

    @staticmethod
    def _after(game, point, final_diff, me):
        memento = game.play(point)
        value = final_diff(game, me)
        game.restore(memento)
        return value

    def test_level_three_only_for_othello(self):
        p = GamePlatform()
        p.set_ai(WHITE, 3)
        with self.assertRaises(SettingError):
            p.start("gomoku", 9)
        p.start("othello", 8)
        self.assertEqual(p.view.player(WHITE).name, "AI（三级）")


class PlatformWithAiTest(unittest.TestCase):
    def setUp(self):
        self.p = GamePlatform(rng=random.Random(5))

    def place(self, text):
        return self.p.place(*coords.parse(text, self.p.view.size))

    def test_seats_and_names(self):
        self.assertEqual(self.p.set_ai(WHITE, 2), "白方现在是 AI（二级）")
        self.assertEqual(self.p.view.player(WHITE).name, "AI（二级）")
        self.assertEqual(self.p.view.player(BLACK).name, "游客")
        self.assertEqual(self.p.set_guest(WHITE), "白方现在是游客")
        with self.assertRaises(SettingError):
            self.p.set_ai(WHITE, 9)

    def test_seats_cannot_change_during_a_game(self):
        self.p.start("gomoku", 9)
        with self.assertRaises(CommandNotAllowedError):
            self.p.set_ai(WHITE, 1)
        self.p.resign()
        self.p.set_ai(WHITE, 1)
        self.assertTrue(self.p.view.player(WHITE).is_ai)

    def test_ai_moves_only_on_its_turn(self):
        self.p.set_ai(WHITE, 2)
        self.p.start("othello", 8)
        self.assertFalse(self.p.view.ai_to_move)
        with self.assertRaises(CommandNotAllowedError):
            self.p.ai_move()                            # 轮到真人
        self.place("E3")
        self.assertTrue(self.p.view.ai_to_move)
        with self.assertRaises(CommandNotAllowedError) as caught:
            self.place("F3")                            # 轮到 AI 时真人不能替它下
        self.assertIn("请稍等", str(caught.exception))
        self.assertRegex(self.p.ai_move(), r"^白方落子 [A-H]\d，翻转黑方 1 子，轮到黑方$")
        self.assertFalse(self.p.view.ai_to_move)

    def test_undo_takes_back_the_ai_reply_too(self):
        self.p.set_ai(WHITE, 1)
        self.p.start("gomoku", 9)
        self.place("E5")
        self.p.ai_move()
        reply = self.p.view.last_move.split()[1]
        text = self.p.undo()
        self.assertEqual(text, "撤回黑方落在 E5 的子、白方落在 {} 的子，黑方本局还可以悔棋 2 次".format(reply))
        self.assertEqual(self.p.view.move_count, 0)
        self.assertEqual(self.p.history.undo_left(WHITE), 3)        # AI 那一手不算白方悔棋

    def test_undo_when_the_ai_moved_first(self):
        self.p.set_ai(BLACK, 1)
        self.p.start("gomoku", 9)
        self.p.ai_move()
        with self.assertRaises(UndoError):
            self.p.undo()                               # 白方还没下过
        self.assertEqual(self.p.view.move_count, 1)

    def test_no_undo_between_two_ais(self):
        self.p.set_ai(WHITE, 1)
        self.p.start("gomoku", 9)
        self.assertIn("undo", self.p.commands())                 # 和 AI 下可以悔棋
        self.p.resign()
        self.p.set_ai(BLACK, 1)
        self.p.start("gomoku", 9)
        self.p.ai_move()
        self.assertNotIn("undo", self.p.commands())              # 提示和按钮里也就不列出悔棋
        with self.assertRaises(UndoError):
            self.p.undo()

    def test_human_resigns_even_on_the_ai_turn(self):
        self.p.set_ai(WHITE, 2)
        self.p.start("gomoku", 9)
        self.place("E5")
        self.assertEqual(self.p.resign(), "棋局结束，黑方认输，白方获胜")

    def test_two_ais_finish_a_game(self):
        self.p.set_ai(BLACK, 2)
        self.p.set_ai(WHITE, 1)
        self.p.start("go", 9)
        while self.p.view.ai_to_move:
            self.p.ai_move()
        self.assertTrue(self.p.view.over)
        self.assertEqual(self.p.state_name, "已结束")


if __name__ == "__main__":
    unittest.main()
