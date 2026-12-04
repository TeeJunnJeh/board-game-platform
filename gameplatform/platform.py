"""平台后端的外观。"""

import os
import random

from . import ai, coords
from .accounts import AccountStore
from .errors import AccountError, CommandNotAllowedError, GameError, SettingError, StorageError, UndoError
from .games.factory import GameFactory
from .history import DEFAULT_UNDO_LIMIT, MoveHistory
from .players import AIPlayer, Guest, Member
from .record import PASS
from .states import IdleState, OverState, PlayingState
from .stone import BLACK, WHITE, Stone
from .storage import GameStorage


class GamePlatform:
    """客户端只和这个类打交道，不直接接触棋盘、规则、对局记录和存档。
    每个操作先交给当前阶段的状态对象，由它决定能不能做；能做的再回到这里执行。
    成功时返回一句给用户看的反馈，失败时抛出 GameError，消息同样可以直接显示"""

    def __init__(self, factory=None, storage=None, undo_limit=DEFAULT_UNDO_LIMIT, rng=None, accounts=None):
        self._factory = factory or GameFactory.standard()
        self._storage = storage or GameStorage()
        self._accounts = accounts or AccountStore()
        self._undo_limit = undo_limit
        self._rng = rng or random.Random()      # AI 用的随机数，测试时可以传固定种子
        self.game = None
        self.history = MoveHistory(undo_limit)
        self.seats = {BLACK: Guest(), WHITE: Guest()}
        # 三个状态对象各建一次，切换阶段时只换引用
        self._idle, self._playing, self._over = IdleState(), PlayingState(), OverState()
        self._state = self._idle
        self.view = GameView(self)

    def start(self, kind, size, **options):
        return self._state.start(self, kind, size, options)

    def restart(self):
        return self._state.restart(self)

    def place(self, row, col):
        return self._state.place(self, row, col)

    def pass_turn(self):
        return self._state.pass_turn(self)

    def undo(self):
        return self._state.undo(self)

    def resign(self):
        return self._state.resign(self)

    def save(self, path):
        return self._state.save(self, path)

    def load(self, path):
        return self._state.load(self, path)

    def ai_move(self):
        """让轮到的一方自己走一步，只有轮到 AI 时才有用"""
        return self._state.ai_move(self)

    def set_ai(self, stone, level):
        return self._state.change_seat(self, stone, lambda: self._new_ai(level))

    def set_guest(self, stone):
        """换回没登录的真人，登录的用户也是这样退出登录"""
        return self._state.change_seat(self, stone, Guest)

    def login(self, stone, name, password):
        return self._state.change_seat(self, stone, lambda: self._member(stone, name, password))

    def register(self, name, password):
        return self._state.register(self, name, password)

    def kinds(self):
        return self._factory.kinds()

    def sizes(self, kind):
        """这种棋可以用的棋盘大小"""
        return self._factory.sizes(kind)

    @property
    def state_name(self):
        return self._state.name

    def commands(self):
        names = self._state.commands
        if self.game is not None and not self.game.can_pass:
            names = tuple(n for n in names if n != "pass")
        return names

    # 以下由状态对象调用，调用时已经确认当前阶段允许这样做

    def _start_game(self, kind, size, options):
        game = self._factory.create(kind, size, **options)     # 设置不对会在这里出错，原来的棋局不受影响
        for stone, player in self.seats.items():
            if player.is_ai and player.level not in ai.levels(game.key):
                raise SettingError("{}没有{} AI，请先给{}换一个级别".format(
                    game.title, ai.level_name(player.level), stone.name))
        self.game = game
        self.history.clear()
        self._state = self._playing
        return "开始{}，{} 路棋盘{}，黑方先走".format(game.title, game.size, self._rule_text(game))

    def _restart_game(self):
        self.game.reset()
        self.history.clear()
        self._state = self._playing
        return "重新开始{}，{} 路棋盘{}，黑方先走".format(self.game.title, self.game.size, self._rule_text(self.game))

    def _place(self, row, col):
        game = self.game
        point = game.board.point(row, col)
        mover = game.current
        memento = game.play(point)
        self.history.push(memento)
        text = "{}落子 {}".format(mover.name, game.label(point))
        effect = game.effect_text(memento)
        if effect:
            text += "，" + effect
        if memento.skipped is not None:
            text += "，{}无处可下，这一轮弃权".format(memento.skipped.name)
        return self._after_move(text)

    def _pass(self):
        mover = self.game.current
        self.history.push(self.game.pass_turn())
        return self._after_move("{}虚着".format(mover.name))

    def _resign(self):
        # 只有一方是真人时，认输的总是真人，不管现在轮到谁
        humans = [s for s in (BLACK, WHITE) if not self.seats[s].is_ai]
        loser = humans[0] if len(humans) == 1 else self.game.current
        self.history.push(self.game.resign(loser))
        return self._finish("棋局结束，{}".format(self.game.result))

    def _finish(self, text):
        """一局刚下完，进入结束阶段，告诉双方结果，登录的玩家借此更新战绩"""
        self._state = self._over
        notes = [self.seats[s].game_finished(self.game.winner is s) for s in (BLACK, WHITE)]
        return "。".join([text] + [n for n in notes if n])

    def _check_human_turn(self):
        player = self.seats[self.game.current]
        if player.is_ai:
            raise CommandNotAllowedError("现在轮到{}，由{}来下，请稍等".format(self.game.current.name, player.name))

    def _after_move(self, text):
        if self.game.over:
            return self._finish("{}。棋局结束，{}".format(text, self.game.result))
        return self._with_notice("{}，轮到{}".format(text, self.game.current.name))

    def _with_notice(self, text):
        # 各棋类自己知道什么时候需要提醒，比如围棋再虚着一次就终局
        notice = self.game.notice()
        return "{}。{}".format(text, notice) if notice else text

    def _ai_move(self):
        game = self.game
        choice = self.seats[game.current].decide(game)
        if choice is None:
            raise CommandNotAllowedError("现在轮到{}，要等{}自己下".format(game.current.name, self.seats[game.current].name))
        if choice == PASS:
            return self._pass()
        return self._place(choice.row, choice.col)

    def _new_ai(self, level):
        if level not in ai.all_levels():
            raise SettingError("AI 的级别可以选 {}".format("、".join(map(str, ai.all_levels()))))
        return AIPlayer(level, self._rng)

    def _member(self, stone, name, password):
        other = self.seats[stone.opponent]
        if not other.is_ai and other.name == name:
            raise AccountError("{} 已经在{}登录了，同一个账号不能自己和自己下".format(name, stone.opponent.name))
        self._accounts.check(name, password)
        return Member(self._accounts, name)

    def _register(self, name, password):
        self._accounts.register(name, password)
        return "已注册账号 {}，现在可以登录了".format(name)

    def _change_seat(self, stone, make_player):
        player = self.seats[stone] = make_player()
        gap = " " if player.name[:1].isascii() else ""      # 中文和英文之间空一格
        record = player.record_text()
        return "{}现在是{}{}{}".format(stone.name, gap, player.name, "，" + record if record else "")

    def _undo(self):
        robots = [s for s in (BLACK, WHITE) if self.seats[s].is_ai]
        if len(robots) == 2:
            raise UndoError("双方都是 AI，不能悔棋")
        moves = self.history.moves()
        if not robots:
            if not moves:
                raise UndoError("还没有可以悔的棋")
            owner, count = moves[-1].stone, 1
        else:
            # 和 AI 下的时候，退回到真人上一手之前，AI 在那之后跟着下的也一起撤掉，只算真人悔了一次
            owner = robots[0].opponent
            count = 1
            while count <= len(moves) and moves[-count].stone is not owner:
                count += 1
            if count > len(moves):
                raise UndoError("{}还没有下过棋，没有可以悔的".format(owner.name))
        undone = []
        for memento in self.history.take_several(count, owner):
            self.game.restore(memento)
            undone.append(self._describe(memento.move))
        return self._with_notice("撤回{}，{}本局还可以悔棋 {} 次".format(
            "、".join(reversed(undone)), owner.name, self.history.undo_left(owner)))

    def _describe(self, move):
        what = "虚着" if move.kind == PASS else "落在 {} 的子".format(self.game.label(move.point))
        return move.stone.name + what

    def _save(self, path):
        replaced = self._storage.save(path, self.game, self.history)
        # 写出完整路径，用户才知道文件存到了哪里
        return "已把当前局面保存到 {}{}".format(os.path.abspath(path), "，覆盖了原来的存档" if replaced else "")

    def _load(self, path):
        saved = self._storage.read(path)
        try:
            game = self._factory.create(saved.key, saved.size, **saved.options)
        except SettingError as e:
            raise StorageError("存档里的开局设置不合法（{}）".format(e))
        history = MoveHistory(self._undo_limit)
        for number, (code, text) in enumerate(saved.moves, 1):
            history.push(self._replay(game, number, Stone.from_code(code), text))
        for stone in (BLACK, WHITE):
            history.restore_undo_used(stone, saved.undo_used.get(stone.code, 0))
        # 全部检查通过才替换，读档失败时原来的棋局不受影响
        self.game, self.history = game, history
        self._state = self._over if game.over else self._playing
        status = "已经结束，{}".format(game.result) if game.over else "轮到{}".format(game.current.name)
        return self._with_notice("已读取 {}，{} {} 路，共 {} 手，{}".format(
            path, game.title, game.size, game.move_count, status))

    @staticmethod
    def _replay(game, number, stone, text):
        try:
            if game.over:
                raise StorageError("棋局在这一步之前已经结束")
            if text == "resign":
                return game.resign(stone)       # 认输不一定是轮到的一方
            if stone is not game.current:
                raise StorageError("这一步应该由{}走".format(game.current.name))
            if text == "pass":
                return game.pass_turn()
            return game.play(game.board.point(*coords.parse(text, game.size)))
        except GameError as e:
            raise StorageError("存档第 {} 步 {} 不合法（{}）".format(number, text, e))

    @staticmethod
    def _rule_text(game):
        options = game.options()
        return "，{}".format(game.scoring.name) if "scoring" in options else ""


class GameView:
    """给客户端看的只读视图。不复制棋盘，每次都直接读平台当前的棋局"""

    def __init__(self, platform):
        self._platform = platform

    @property
    def started(self):
        return self._platform.game is not None

    @property
    def state_name(self):
        return self._platform.state_name

    @property
    def commands(self):
        return self._platform.commands()

    def player(self, stone):
        """坐在 stone 这一方的是谁。只用来显示名字和战绩"""
        return self._platform.seats[stone]

    @property
    def ai_to_move(self):
        """对局正在进行，而且轮到 AI 走"""
        p = self._platform
        return "move" in p.commands() and p.seats[p.game.current].is_ai

    @property
    def title(self):
        return self._platform.game.title

    @property
    def size(self):
        return self._platform.game.size

    @property
    def rule_name(self):
        game = self._platform.game
        return game.scoring.name if hasattr(game, "scoring") else ""

    def stone_at(self, row, col):
        board = self._platform.game.board
        return board.get(board.point(row, col))

    @property
    def current(self):
        return self._platform.game.current

    @property
    def move_count(self):
        return self._platform.game.move_count

    @property
    def on_cells(self):
        return self._platform.game.on_cells

    @property
    def counts(self):
        """双方棋子数，只有按子数定胜负的棋才有，其他返回 None"""
        game = self._platform.game
        if not game.shows_counts:
            return None
        return {stone: game.board.count(stone) for stone in (BLACK, WHITE)}

    def legal_points(self):
        """需要在界面上标出来的可落子位置 {(行, 列)}，不需要标时为空"""
        game = self._platform.game
        if not game.marks_legal_moves:
            return set()
        return {(p.row, p.col) for p in game.legal_moves()}

    @property
    def captures(self):
        return getattr(self._platform.game, "captures", None)

    @property
    def passes(self):
        return getattr(self._platform.game, "passes", None)

    @property
    def over(self):
        return self._platform.game.over

    @property
    def result(self):
        return self._platform.game.result

    @property
    def last_move(self):
        """最后一手的文字说明，没有就返回空字符串"""
        memento = self._platform.history.last()
        if memento is None:
            return ""
        move = memento.move
        if move.point is not None:
            return "{} {}".format(move.stone.name, coords.label(move.point, self.size))
        return "{} {}".format(move.stone.name, "虚着" if move.kind == PASS else "认输")

    @property
    def last_point(self):
        """最后一手落子的位置。最后一手是虚着、认输，或者还没有下棋时返回 None"""
        memento = self._platform.history.last()
        return None if memento is None else memento.move.point

    def undo_left(self, stone):
        return self._platform.history.undo_left(stone)

    @property
    def undo_limit(self):
        return self._platform.history.undo_limit
