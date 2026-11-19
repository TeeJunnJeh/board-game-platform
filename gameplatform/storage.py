"""局面的保存和读取。

存档记下开局设置和每一步棋，读取时由平台按顺序重放，所以存档里的每一步都要再经过一遍规则检查。
这里只检查文件格式，规则上是否合法交给棋局自己判断，避免同一套规则写两遍。
"""

import json
import os
from dataclasses import dataclass

from . import coords
from .errors import StorageError
from .record import PASS, PLACE, RESIGN
from .stone import BLACK, WHITE

FORMAT = "board-game-platform"
VERSION = 1


@dataclass(frozen=True)
class SavedGame:
    key: str
    size: int
    options: dict
    moves: tuple        # 每一项是 (棋子代号, "D4" 或 "pass" 或 "resign")
    undo_used: dict     # {"B": 次数, "W": 次数}


class GameStorage:
    def save(self, path, game, history):
        data = {
            "format": FORMAT,
            "version": VERSION,
            "game": game.key,
            "size": game.size,
            "options": game.options(),
            "moves": [[m.stone.code, self._move_text(m, game.size)] for m in history.moves()],
            "undo_used": {s.code: history.undo_used(s) for s in (BLACK, WHITE)},
        }
        text = json.dumps(data, ensure_ascii=False, indent=1)
        temp = path + ".tmp"
        # 先写临时文件再替换，写到一半出错时原来的存档还在
        try:
            with open(temp, "w", encoding="utf-8") as f:
                f.write(text)
            os.replace(temp, path)
        except OSError as e:
            try:
                os.remove(temp)
            except OSError:
                pass
            raise StorageError("保存到 {} 失败（{}）".format(path, self._reason(e)))

    def read(self, path):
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
        if data.get("version") != VERSION:
            raise bad("版本 {!r} 无法识别".format(data.get("version")))
        key, size, options = data.get("game"), data.get("size"), data.get("options", {})
        moves, undo_used = data.get("moves"), data.get("undo_used", {})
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
        return SavedGame(key, size, dict(options), tuple((c, t) for c, t in moves), dict(undo_used))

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
        return error.strerror or str(error)
