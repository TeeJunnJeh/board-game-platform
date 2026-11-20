"""界面的设计和建造，控制台和图形界面共用。

导演者决定界面由哪些组件组成、按什么顺序，建造者把组件逐个建出来，最后得到的屏幕可以反复刷新（建造者模式）。
控制台的建造者建文字组件，图形界面的建造者建窗口组件，导演者是同一个。
"""

from abc import ABC, abstractmethod


class ScreenBuilder(ABC):
    """抽象建造者，每种组件一个建造方法"""

    @abstractmethod
    def reset(self): ...

    @abstractmethod
    def build_title(self): ...

    @abstractmethod
    def build_welcome(self): ...

    @abstractmethod
    def build_board(self): ...

    @abstractmethod
    def build_status(self): ...

    @abstractmethod
    def build_hints(self): ...

    @abstractmethod
    def build_hint_reminder(self): ...

    @abstractmethod
    def build_message(self): ...

    @abstractmethod
    def result(self): ...


class ScreenDirector:
    """导演者，决定界面由哪些组件组成、先后顺序如何，不关心组件具体怎么画、摆在哪里"""

    def construct(self, builder, started, show_hints):
        builder.reset()
        builder.build_title()
        if started:
            builder.build_board()
            builder.build_status()
        else:
            builder.build_welcome()
        if show_hints:
            builder.build_hints()
        else:
            builder.build_hint_reminder()
        builder.build_message()         # 消息放在最后，紧挨着输入指令的地方
        return builder.result()
