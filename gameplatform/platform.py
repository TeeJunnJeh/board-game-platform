"""平台后端的外观。"""

import os
import random

from . import ai, coords
from .accounts import AccountStore
from .errors import AccountError, CommandNotAllowedError, GameError, SettingError, StorageError, UndoError
from .games.factory import GameFactory
from .history import DEFAULT_UNDO_LIMIT, MoveHistory
from .players import AIPlayer, Guest, Member, recorded_player
from .record import PASS, RESIGN
from .replay import Replay
from .states import IdleState, OverState, PlayingState, ReplayState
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
        self._replay = None
        self._listeners = []        # 想知道开局和每一步的观察者，联机时把本地的走法发给对方
        # 状态对象各建一次，切换阶段时只换引用
        self._idle, self._playing, self._over = IdleState(), PlayingState(), OverState()
        self._replaying = ReplayState()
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

    def ai_move(self, choice=None):
        """让轮到的 AI 走一步。choice 是事先用 ai_plan() 算好的位置，不给就现算"""
        return self._state.ai_move(self, choice)

    def ai_plan(self):
        """把轮到的 AI 要做的计算包成一个函数返回，函数在复制出来的棋局上算，不碰正在下的这一局，
        可以放到后台线程里跑，界面不会卡住。算出来的位置交给 ai_move()"""
        if not self.view.ai_to_move:
            raise CommandNotAllowedError("现在不是轮到 AI 走")
        game = self.game.clone()
        player = self.seats[game.current]
        return lambda: player.decide(game)

    def set_ai(self, stone, level):
        return self._state.change_seat(self, stone, lambda: self._new_ai(level))

    def set_guest(self, stone):
        """换回没登录的真人，登录的用户也是这样退出登录"""
        return self._state.change_seat(self, stone, Guest)

    def login(self, stone, name, password):
        return self._state.change_seat(self, stone, lambda: self._member(stone, name, password))

    def register(self, name, password):
        return self._state.register(self, name, password)

    def replay(self, path):
        """读取存档进入回放，从开局开始一步一步看"""
        return self._state.replay(self, path)

    def step_forward(self):
        return self._state.step(self, True)

    def step_back(self):
        return self._state.step(self, False)

    def jump(self, number):
        return self._state.jump(self, number)

    def stop_replay(self):
        return self._state.stop_replay(self)

    def records(self):
        """登录的玩家各自保存过的录像"""
        lines = []
        for stone in (BLACK, WHITE):
            player = self.seats[stone]
            paths = player.saved_replays()
            if paths is None:
                continue
            if not paths:
                lines.append("{} 还没有保存过录像".format(player.name))
                continue
            lines.append("{} 保存过 {} 个录像".format(player.name, len(paths)))
            for i, path in enumerate(paths, 1):
                lines.append("  {}. {}{}".format(i, path, "" if os.path.exists(path) else "（文件已经不在了）"))
        if not lines:
            raise CommandNotAllowedError("还没有人登录。登录以后保存的对局会记到自己的录像列表里")
        return "\n".join(lines)

    def add_listener(self, listener):
        """listener 要有 game_started(kind, size, options)、game_restarted()、move_made(move, label) 三个方法"""
        self._listeners.append(listener)

    def remove_listener(self, listener):
        if listener in self._listeners:
            self._listeners.remove(listener)

    def seat_remote(self, stone, player):
        """联机时把网络对手放到 stone 这一方。和换人一样，只能在开局前或一局结束后"""
        return self._state.change_seat(self, stone, lambda: player)

    def drop_remote(self, stone):
        """联机断开以后，对方那一方换回游客。正在下的这一局可以由这台电脑上的人接着下完"""
        if self.seats[stone].is_remote:
            self.seats[stone] = Guest()

    def remote_move(self, text):
        """执行网络对手发来的一步，写法和存档里一样，比如 D4、pass 或 resign"""
        game = self.game
        # 认输不用等轮到自己，其他的只能在轮到网络对手时
        if game is None or (not self.seats[game.current].is_remote and text != "resign"):
            raise CommandNotAllowedError("现在不是轮到网络对手走")
        return self._state.remote_move(self, text)

    def shown_player(self, stone):
        """界面上显示的某一方。回放时显示存档里记下的人，平时显示现在坐着的人"""
        if self._replay is not None:
            return self._replay.players[stone]
        return self.seats[stone]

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
        if self._undo_refusal() is not None:
            names = tuple(n for n in names if n != "undo")
        return names

    # 以下由状态对象调用，调用时已经确认当前阶段允许这样做

    def _start_game(self, kind, size, options):
        game = self._factory.create(kind, size, **options)     # 设置不对会在这里出错，原来的棋局不受影响
        for stone, player in self.seats.items():
            if player.is_ai and player.level not in ai.levels(game.key):
                raise SettingError("{}没有{} AI，请先给{}换一个级别".format(
                    game.title, ai.level_name(player.level), stone.name))
        self.game = game
        self.history = MoveHistory(self._undo_limit)
        self._replay = None
        self._state = self._playing
        for listener in list(self._listeners):
            listener.game_started(kind, size, dict(options))
        return "开始{}，{} 路棋盘{}，黑方先走".format(game.title, game.size, self._rule_text(game))

    def _restart_game(self):
        self.game.reset()
        self.history.clear()
        self._state = self._playing
        for listener in list(self._listeners):
            listener.game_restarted()
        return "重新开始{}，{} 路棋盘{}，黑方先走".format(self.game.title, self.game.size, self._rule_text(self.game))

    def _place(self, row, col):
        memento = self.game.play(self.game.board.point(row, col))
        self.history.push(memento)
        self._notify_move()
        return self._after_move(self._move_text(memento))

    def _pass(self):
        memento = self.game.pass_turn()
        self.history.push(memento)
        self._notify_move()
        return self._after_move(self._move_text(memento))

    def _move_text(self, memento):
        """一步棋的说明，下棋和回放共用，比如“黑方落子 E5，提掉白方 1 子”"""
        move, game = memento.move, self.game
        if move.kind == PASS:
            return "{}虚着".format(move.stone.name)
        if move.kind == RESIGN:
            return "{}认输".format(move.stone.name)
        text = "{}落子 {}".format(move.stone.name, game.label(move.point))
        effect = game.effect_text(memento)
        if effect:
            text += "，" + effect
        if memento.skipped is not None:
            text += "，{}无处可下，这一轮弃权".format(memento.skipped.name)
        return text

    def _resign(self):
        # 只有一方由这台电脑上的人来下时（另一方是 AI 或网络对手），认输的总是这个人，不管现在轮到谁
        humans = [s for s in (BLACK, WHITE) if not self.seats[s].automatic]
        loser = humans[0] if len(humans) == 1 else self.game.current
        self.history.push(self.game.resign(loser))
        self._notify_move()
        return self._finish("棋局结束，{}".format(self.game.result))

    def _finish(self, text):
        """一局刚下完，进入结束阶段，告诉双方结果，登录的玩家借此更新战绩"""
        self._state = self._over
        notes = [self.seats[s].game_finished(self.game.winner is s) for s in (BLACK, WHITE)]
        return "。".join([text] + [n for n in notes if n])

    def _check_human_turn(self):
        player = self.seats[self.game.current]
        if player.automatic:
            raise CommandNotAllowedError("现在轮到{}，由{}来下，请稍等".format(self.game.current.name, player.name))

    def _after_move(self, text):
        if self.game.over:
            return self._finish("{}。棋局结束，{}".format(text, self.game.result))
        return self._with_notice("{}，轮到{}".format(text, self.game.current.name))

    def _with_notice(self, text):
        # 各棋类自己知道什么时候需要提醒，比如围棋再虚着一次就终局
        notice = self.game.notice()
        return "{}。{}".format(text, notice) if notice else text

    def _remote_move(self, text):
        game = self.game
        if text == "resign":
            remote = [s for s in (BLACK, WHITE) if self.seats[s].is_remote]
            if not remote:
                raise CommandNotAllowedError("现在没有联机")
            self.history.push(game.resign(remote[0]))
            self._notify_move()
            return self._finish("棋局结束，{}".format(game.result))
        if text == "pass":
            return self._pass()
        return self._place(*coords.parse(text, game.size))

    def _notify_move(self):
        memento = self.history.last()
        move = memento.move
        label = self.game.label(move.point) if move.point is not None else move.kind
        for listener in list(self._listeners):
            listener.move_made(move, label)

    def _ai_move(self, choice):
        game = self.game
        player = self.seats[game.current]
        if not player.is_ai:
            raise CommandNotAllowedError("现在轮到{}，要等{}自己下".format(game.current.name, player.name))
        if choice is None:
            choice = player.decide(game)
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

    def _undo_refusal(self):
        """由谁坐在两边决定的不能悔棋的原因，能悔时返回 None。可用指令里去不去掉悔棋也看这个"""
        if any(self.seats[s].is_remote for s in (BLACK, WHITE)):
            return "联机对局不能悔棋，悔棋要两边都同意"
        if all(self.seats[s].is_ai for s in (BLACK, WHITE)):
            return "双方都是 AI，不能悔棋"
        return None

    def _undo(self):
        refusal = self._undo_refusal()
        if refusal is not None:
            raise UndoError(refusal)
        robots = [s for s in (BLACK, WHITE) if self.seats[s].is_ai]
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
        replaced = self._storage.save(path, self.game, self.history, self.seats)
        full = os.path.abspath(path)
        # 写出完整路径，用户才知道文件存到了哪里
        text = "已把当前局面保存到 {}{}".format(full, "，覆盖了原来的存档" if replaced else "")
        notes = [self.seats[s].replay_saved(full) for s in (BLACK, WHITE)]
        return "。".join([text] + [n for n in notes if n])

    def _load(self, path):
        saved = self._storage.read(path)
        game = self._new_game_from(saved)
        history = MoveHistory(self._undo_limit)
        for number, (code, text) in enumerate(saved.moves, 1):
            history.push(self._apply_step(game, number, Stone.from_code(code), text))
        for stone in (BLACK, WHITE):
            history.restore_undo_used(stone, saved.undo_used.get(stone.code, 0))
        # 全部检查通过才替换，读档失败时原来的棋局不受影响
        self.game, self.history, self._replay = game, history, None
        self._state = self._over if game.over else self._playing
        status = "已经结束，{}".format(game.result) if game.over else "轮到{}".format(game.current.name)
        text = "已读取 {}，{} {} 路，共 {} 手，{}".format(path, game.title, game.size, game.move_count, status)
        return self._with_notice("。".join([text] + self._seat_ais_from(saved.players, game)))

    def _seat_ais_from(self, recorded, game):
        """存档里是 AI 的一方继续由同级的 AI 来下；存档里是真人、现在却坐着 AI 的，换回游客。
        登录的玩家要输密码，不能靠读档换人，所以真人的座位不动"""
        notes = []
        for stone in (BLACK, WHITE):
            info = recorded.get(stone.code)
            if info is None:
                continue
            if info["type"] == "ai" and info["level"] in ai.levels(game.key):
                if not (self.seats[stone].is_ai and self.seats[stone].level == info["level"]):
                    self.seats[stone] = AIPlayer(info["level"], self._rng)
                    notes.append("{}按存档由 {}来下".format(stone.name, self.seats[stone].name))
            elif info["type"] != "ai" and self.seats[stone].is_ai:
                self.seats[stone] = Guest()
                notes.append("{}按存档换回真人".format(stone.name))
        return notes

    def _new_game_from(self, saved):
        try:
            return self._factory.create(saved.key, saved.size, **saved.options)
        except SettingError as e:
            raise StorageError("存档里的开局设置不合法（{}）".format(e))

    def _start_replay(self, path):
        saved = self._storage.read(path)
        game = self._new_game_from(saved)
        steps = [(Stone.from_code(code), text) for code, text in saved.moves]
        players = {s: recorded_player(saved.players.get(s.code)) for s in (BLACK, WHITE)}
        replay = Replay(game, steps, players, self._apply_step)
        # 先整局走一遍，有不合法的步在这里就报错，回放到一半才发现就晚了
        replay.jump(replay.total)
        replay.jump(0)
        self.game, self.history, self._replay = game, replay.history, replay
        self._state = self._replaying
        return "开始回放 {}，{} {} 路，共 {} 步，现在是开局".format(path, game.title, game.size, replay.total)

    def _step(self, forward):
        replay = self._replay
        if forward:
            memento = replay.forward()
            return "第 {} 步，{}".format(replay.position, self._step_text(memento))
        replay.backward()
        return "退回到" + self._position_text()

    def _jump(self, number):
        replay = self._replay
        if not 0 <= number <= replay.total:
            raise CommandNotAllowedError("这个存档一共 {} 步，可以跳到 0 到 {} 步，0 是开局".format(replay.total, replay.total))
        replay.jump(number)
        text = "跳到" + self._position_text()
        if replay.position > 0:
            text += "，" + self._step_text(replay.history.last())
        return text

    def _stop_replay(self):
        self.game, self.history, self._replay = None, MoveHistory(self._undo_limit), None
        self._state = self._idle
        return "已结束回放"

    def _position_text(self):
        return "开局" if self._replay.position == 0 else "第 {} 步".format(self._replay.position)

    def _step_text(self, memento):
        text = self._move_text(memento)
        if self.game.over:
            text += "。棋局结束，" + self.game.result
        return text

    @staticmethod
    def _apply_step(game, number, stone, text):
        """按存档走第 number 步，读档和回放共用。不合法时说明是第几步出的问题"""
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
        """界面上显示的 stone 这一方，回放时是存档里记下的人。只用来显示名字和战绩"""
        return self._platform.shown_player(stone)

    def seat(self, stone):
        """现在实际坐在 stone 这一方的是谁，换人的下拉框按这个显示"""
        return self._platform.seats[stone]

    @property
    def replay_progress(self):
        """回放时返回 (已经走到第几步, 一共几步)，不在回放时返回 None"""
        replay = self._platform._replay
        return None if replay is None else (replay.position, replay.total)

    @property
    def position_key(self):
        """能区分不同局面的一个值。AI 在后台算完时拿它对一下，局面在这期间变了（比如悔棋了）就不用算出来的结果"""
        p = self._platform
        return id(p.game), len(p.history), p.game.move_count if p.game else 0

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
