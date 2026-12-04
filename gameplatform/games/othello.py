"""黑白棋。"""

from ..errors import IllegalMoveError
from ..record import PLACE, Move, MoveMemento
from ..stone import BLACK, WHITE
from .base import Game

DIRECTIONS = ((-1, -1), (-1, 0), (-1, 1), (0, -1), (0, 1), (1, -1), (1, 0), (1, 1))


class OthelloGame(Game):
    """每一步都要在某个方向上夹住对方的子，夹住的子全部翻成自己的颜色。
    一方无处可下时自动弃权，由对方接着走；双方都无处可下或者棋盘下满时，棋子多的一方获胜"""

    title = "黑白棋"
    key = "othello"
    sizes = range(8, 19, 2)     # 开局的四个子要放在正中间，边长只能是双数
    on_cells = True
    shows_counts = True
    marks_legal_moves = True

    def _reset_rules(self):
        board = self.board
        a, b = self.size // 2 - 1, self.size // 2
        for row, col, stone in ((a, a, WHITE), (b, b, WHITE), (a, b, BLACK), (b, a, BLACK)):
            board.put(board.point(row, col), stone)

    def flips(self, point, stone):
        """stone 一方下在 point 时会被翻过来的对方棋子"""
        board = self.board
        result = []
        for dr, dc in DIRECTIONS:
            line = []
            r, c = point.row + dr, point.col + dc
            while board.inside(r, c):
                p = board.point(r, c)
                s = board.get(p)
                if s is None:
                    break
                if s is stone:
                    result.extend(line)
                    break
                line.append(p)
                r, c = r + dr, c + dc
        return result

    def is_legal(self, point, stone):
        return self.board.is_empty_at(point) and bool(self.flips(point, stone))

    def effect_text(self, memento):
        return "翻转{} {} 子".format(memento.move.stone.opponent.name, len(memento.flipped))

    def _check_point(self, point):
        if not self.flips(point, self.current):
            # 按列字母、再按行号排，读起来顺一些
            choices = [self.label(p) for p in sorted(self.legal_moves(), key=lambda p: (p.col, -p.row))]
            raise IllegalMoveError("{} 夹不住{}的子，不能下在这里。现在可以下的位置有 {}".format(
                self.label(point), self.current.opponent.name, "、".join(choices)))

    def _place(self, point):
        board = self.board
        stone = self.current
        flipped = self.flips(point, stone)
        board.put(point, stone)
        for p in flipped:
            board.put(p, stone)
        flipped.sort(key=lambda p: (p.row, p.col))
        skipped = None
        if not self.has_legal_move(stone.opponent) and self.has_legal_move(stone):
            skipped = stone.opponent
        return MoveMemento(Move(PLACE, stone, point), flipped=tuple(flipped), skipped=skipped)

    def _judge(self, memento):
        if self.board.is_full():
            self._finish("棋盘已经下满")
        elif memento.skipped is None and not self.has_legal_move(self.current.opponent):
            # 对方没被跳过又无处可下，说明自己也无处可下了
            self._finish("双方都无处可下")

    def _finish(self, reason):
        black, white = self.board.count(BLACK), self.board.count(WHITE)
        winner = None if black == white else (BLACK if black > white else WHITE)
        self._end(winner, "{}，黑方 {} 子，白方 {} 子".format(reason, black, white))
