"""图形界面用的棋子图片。

不带图片文件，运行时按需要的大小画出来，编码成 PNG 交给 tkinter。
PNG 带透明度，棋子边缘用半透明过渡，看起来不毛糙。
"""

import base64
import math
import struct
import tkinter as tk
import zlib

from gameplatform.stone import BLACK, WHITE

# 高光处、背光处、边缘的颜色
COLORS = {
    BLACK: ((96, 96, 96), (12, 12, 12), (0, 0, 0)),
    WHITE: ((255, 255, 255), (204, 204, 198), (120, 120, 112)),
}


def stone_png(diameter, light, dark, rim):
    """画一颗圆形棋子，左上方有高光，返回 PNG 文件的内容"""
    r = diameter / 2
    raw = bytearray()
    for y in range(diameter):
        raw.append(0)       # 每行开头写过滤方式，0 表示不过滤
        for x in range(diameter):
            dx, dy = x + 0.5 - r, y + 0.5 - r
            d = math.hypot(dx, dy)
            # 离高光点越远颜色越深，最外一圈再往边缘色过渡，白子放在浅色棋盘上也看得清轮廓
            t = min(1.0, math.hypot(dx + r / 3, dy + r / 3) / (1.4 * r))
            e = min(1.0, max(0.0, d - (r - 2)) / 2)
            color = [a + (b - a) * t for a, b in zip(light, dark)]
            color = [c + (k - c) * e for c, k in zip(color, rim)]
            alpha = min(1.0, max(0.0, r - d))
            raw += bytes(round(c) for c in color) + bytes([round(255 * alpha)])
    return _png(diameter, diameter, bytes(raw))


def _png(width, height, raw):
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    header = struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0)      # 每个通道 8 位，RGBA
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b"")


class StoneImages:
    """同一种棋子、同一个大小只生成一张图片，棋盘上所有这种棋子都引用它（享元模式）"""

    def __init__(self, master):
        self._master = master
        self._cache = {}

    def get(self, stone, diameter):
        key = (stone, diameter)
        if key not in self._cache:
            data = base64.b64encode(stone_png(diameter, *COLORS[stone])).decode("ascii")
            self._cache[key] = tk.PhotoImage(master=self._master, data=data)
        return self._cache[key]
