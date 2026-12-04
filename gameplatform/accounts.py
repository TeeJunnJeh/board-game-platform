"""用户账户。

账号、战绩和录像列表都存在一个本地 JSON 文件里。密码不存原文，只存加盐以后的哈希，
文件被别人看到也拿不到密码。写文件的方式和存档一样，先写临时文件再替换。
"""

import hashlib
import hmac
import json
import os
import re
import secrets
import tempfile

from .errors import AccountError, StorageError

FORMAT = "board-game-platform-accounts"
VERSION = 1
DEFAULT_PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "accounts.json")
NAME = re.compile(r"\w{2,12}")          # 字母、数字、下划线和汉字都算 \w
RESERVED = ("游客", "guest", "ai")      # 和界面上的显示混在一起分不清
MIN_PASSWORD = 4
ROUNDS = 100000


def _hash(password, salt):
    return hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), bytes.fromhex(salt), ROUNDS).hex()


class AccountStore:
    def __init__(self, path=DEFAULT_PATH):
        self.path = path

    def register(self, name, password):
        if not NAME.fullmatch(name):
            raise AccountError("用户名要 2 到 12 个字，只能用汉字、字母、数字和下划线")
        if name.lower() in RESERVED:
            raise AccountError("{} 是界面上用来显示的名字，不能用作用户名".format(name))
        if len(password) < MIN_PASSWORD:
            raise AccountError("密码至少要 {} 位".format(MIN_PASSWORD))
        accounts = self._read()
        if any(existing.lower() == name.lower() for existing in accounts):
            raise AccountError("用户名 {} 已经有人用了，换一个吧".format(name))
        salt = secrets.token_hex(16)
        accounts[name] = {"salt": salt, "hash": _hash(password, salt), "games": 0, "wins": 0, "replays": []}
        self._write(accounts)

    def check(self, name, password):
        """用户名和密码都对时正常返回，否则抛出 AccountError"""
        account = self._read().get(name)
        # 用户名不存在和密码不对给同样的提示，不让人借此试出有哪些用户名
        if account is None or not hmac.compare_digest(_hash(password, account["salt"]), account["hash"]):
            raise AccountError("用户名或密码不对")

    def stats(self, name):
        account = self._read().get(name, {})
        return account.get("games", 0), account.get("wins", 0)

    def record_result(self, name, won):
        accounts = self._read()
        account = accounts[name]
        account["games"] += 1
        if won:
            account["wins"] += 1
        self._write(accounts)
        return account["games"], account["wins"]

    def add_replay(self, name, path):
        accounts = self._read()
        replays = accounts[name].setdefault("replays", [])
        if path in replays:
            replays.remove(path)
        replays.append(path)
        self._write(accounts)

    def replays(self, name):
        return list(self._read().get(name, {}).get("replays", []))

    def _read(self):
        if not os.path.exists(self.path):
            return {}
        try:
            with open(self.path, encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError) as e:
            raise StorageError("账号文件 {} 读不出来（{}），为了不弄丢里面的账号，先不做改动".format(self.path, e))
        if not isinstance(data, dict) or data.get("format") != FORMAT or not isinstance(data.get("accounts"), dict):
            raise StorageError("{} 不是本平台的账号文件，为了不覆盖它，先不做改动".format(self.path))
        return data["accounts"]

    def _write(self, accounts):
        folder = os.path.dirname(os.path.abspath(self.path))
        text = json.dumps({"format": FORMAT, "version": VERSION, "accounts": accounts}, ensure_ascii=False, indent=1)
        temp = None
        try:
            os.makedirs(folder, exist_ok=True)
            handle, temp = tempfile.mkstemp(prefix=".", suffix=".tmp", dir=folder)
            with open(handle, "w", encoding="utf-8") as f:
                f.write(text)
            os.replace(temp, self.path)
        except OSError as e:
            if temp is not None and os.path.exists(temp):
                os.remove(temp)
            raise StorageError("账号文件 {} 写不进去（{}）".format(self.path, e.strerror or e))
