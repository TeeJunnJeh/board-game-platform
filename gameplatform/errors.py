"""后端抛给客户端的错误。消息会直接显示给用户，所以都写成完整的中文句子。"""


class GameError(Exception):
    """所有可以提示给用户的错误"""


class SettingError(GameError):
    """开始游戏时的设置不对，比如棋盘大小或游戏类型"""


class IllegalMoveError(GameError):
    """落子、虚着不符合规则"""


class UndoError(GameError):
    """无棋可悔，或者悔棋次数用完"""


class CommandNotAllowedError(GameError):
    """当前阶段不能执行这个操作，比如还没开始就落子"""


class StorageError(GameError):
    """保存失败，或者读取的存档不合法"""


class AccountError(GameError):
    """注册或登录不成功，比如用户名已被占用、密码不对"""


class NetworkError(GameError):
    """联机时连不上、建不了房，或者联机时不能做的操作"""
