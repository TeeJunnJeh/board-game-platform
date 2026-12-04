"""局面的保存和读取。

存档记下开局设置和每一步棋，读取时由平台按顺序重放，所以存档里的每一步都要再经过一遍规则检查。
这里只检查文件格式，规则上是否合法交给棋局自己判断，避免同一套规则写两遍。
"""

import errno
import json
import os
import tempfile
import time
from dataclasses import dataclass, field

from . import coords
from .errors import StorageError
from .record import PASS, PLACE, RESIGN
from .stone import BLACK, WHITE

FORMAT = "board-game-platform"
VERSION = 2
READABLE = (1, 2)               # 第 1 版是第一阶段的存档，没有记双方是谁，照样能读
MAX_SAVE_BYTES = 1 << 20        # 一局 19 路围棋的存档也只有十几 KB，超过 1 MB 的肯定不是存档
PLAYER_TYPES = {"guest": (), "user": (("name", str),), "ai": (("level", int),), "remote": (("name", str),)}


@dataclass(frozen=True)
class SavedGame:
    key: str
    size: int
    options: dict
    moves: tuple        # 每一项是 (棋子代号, "D4" 或 "pass" 或 "resign")
    undo_used: dict     # {"B": 次数, "W": 次数}
    players: dict = field(default_factory=dict)     # {"B": {"type": "user", "name": "alice"}, ...}，旧存档为空


class GameStorage:
    def save(self, path, game, history, players=None):
        """保存当前局面。每一步都按顺序记下来，读档和回放时照着重走一遍，所以也就记下了局面变化的全过程。
        返回 True 表示覆盖了原来的存档，False 表示新建了文件"""
        replaced = self._check_target(path)
        data = {
            "format": FORMAT,
            "version": VERSION,
            "game": game.key,
            "size": game.size,
            "options": game.options(),
            "players": {s.code: p.to_dict() for s, p in (players or {}).items()},
            "saved_at": time.strftime("%Y-%m-%d %H:%M:%S"),
            "result": game.result,
            "moves": [[m.stone.code, self._move_text(m, game.size)] for m in history.moves()],
            "undo_used": {s.code: history.undo_used(s) for s in (BLACK, WHITE)},
        }
        text = json.dumps(data, ensure_ascii=False, indent=1)
        temp = None
        # 先写临时文件再替换，写到一半出错时原来的存档还在。临时文件名由系统生成，不会撞上已有的文件
        try:
            handle, temp = tempfile.mkstemp(prefix=".", suffix=".tmp", dir=os.path.dirname(os.path.abspath(path)))
            with open(handle, "w", encoding="utf-8") as f:
                f.write(text)
            os.replace(temp, path)
        except OSError as e:
            if temp is not None:
                try:
                    os.remove(temp)
                except OSError:
                    pass
            raise StorageError("保存到 {} 失败（{}）".format(path, self._reason(e)))
        return replaced

    def _check_target(self, path):
        """目标已经存在时，只允许覆盖本平台的存档，免得一个 save 把别的文件冲掉"""
        if not os.path.exists(path):
            return False
        if os.path.isdir(path):
            raise StorageError("保存到 {} 失败（这是一个文件夹）".format(path))
        try:
            if os.path.getsize(path) <= MAX_SAVE_BYTES:
                with open(path, encoding="utf-8") as f:
                    data = json.load(f)
                if isinstance(data, dict) and data.get("format") == FORMAT:
                    return True
        except ValueError:
            pass                    # 不是 UTF-8 文本或者不是 JSON，都不是存档
        except OSError as e:
            raise StorageError("保存到 {} 失败（{}）".format(path, self._reason(e)))
        raise StorageError("{} 已经存在，而且不是本平台的存档，为了不覆盖它，请换一个文件名".format(path))

    def read(self, path):
        if os.path.isdir(path):
            raise StorageError("读取 {} 失败（这是一个文件夹）".format(path))
        try:
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
        except FileNotFoundError:
            raise StorageError("找不到存档文件 {}".format(path))
        except OSError as e:
            raise StorageError("读取 {} 失败（{}）".format(path, self._reason(e)))
        except (UnicodeDecodeError, json.JSONDecodeError):
            raise StorageError("{} 不是本平台的存档，内容无法解析".format(path))
        return self._check(data, path)

    def _check(self, data, path):
        def bad(what):
            return StorageError("{} 不是合法的存档（{}）".format(path, what))

        if not isinstance(data, dict) or data.get("format") != FORMAT:
            raise bad("缺少本平台的格式标记")
        if data.get("version") not in READABLE:
            raise bad("版本 {!r} 无法识别".format(data.get("version")))
        key, size, options = data.get("game"), data.get("size"), data.get("options", {})
        moves, undo_used, players = data.get("moves"), data.get("undo_used", {}), data.get("players", {})
        if not isinstance(key, str):
            raise bad("没有游戏类型")
        if type(size) is not int:
            raise bad("棋盘大小不是整数")
        if not isinstance(options, dict) or not all(isinstance(k, str) and isinstance(v, str) for k, v in options.items()):
            raise bad("开局设置的格式不对")
        if not isinstance(moves, list):
            raise bad("没有着法记录")
        for i, item in enumerate(moves, 1):
            if not (isinstance(item, list) and len(item) == 2 and item[0] in (BLACK.code, WHITE.code)
                    and isinstance(item[1], str)):
                raise bad("第 {} 步的格式不对".format(i))
        if not isinstance(undo_used, dict):
            raise bad("悔棋次数的格式不对")
        if not (isinstance(players, dict) and all(self._is_player(k, v) for k, v in players.items())):
            raise bad("对弈双方的格式不对")
        return SavedGame(key, size, dict(options), tuple((c, t) for c, t in moves), dict(undo_used), dict(players))

    @staticmethod
    def _is_player(code, info):
        if code not in (BLACK.code, WHITE.code) or not isinstance(info, dict):
            return False
        required = PLAYER_TYPES.get(info.get("type"))
        return required is not None and all(type(info.get(name)) is kind for name, kind in required)

    @staticmethod
    def _move_text(move, size):
        if move.kind == PLACE:
            return coords.label(move.point, size)
        return {PASS: "pass", RESIGN: "resign"}[move.kind]

    @staticmethod
    def _reason(error):
        if isinstance(error, FileNotFoundError):
            return "所在的文件夹不存在"
        if isinstance(error, IsADirectoryError):
            return "这是一个文件夹"
        if isinstance(error, PermissionError):
            return "没有权限，或者文件正被占用"
        reasons = {errno.EINVAL: "文件名里有系统不允许的字符", errno.ENAMETOOLONG: "文件名太长",
                   errno.ENOSPC: "磁盘空间不够"}
        return reasons.get(error.errno) or "系统提示 {}".format(error.strerror or error)
