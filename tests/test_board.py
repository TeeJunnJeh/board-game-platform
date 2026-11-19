import dataclasses
import unittest

from gameplatform import coords
from gameplatform.board import Board, Point
from gameplatform.errors import IllegalMoveError, SettingError
from gameplatform.stone import BLACK, WHITE, Stone


class StoneTest(unittest.TestCase):
    def test_two_shared_stones(self):
        self.assertIs(BLACK.opponent, WHITE)
        self.assertIs(WHITE.opponent, BLACK)
        self.assertIs(Stone.from_code("B"), BLACK)
        self.assertIs(Stone.from_code("W"), WHITE)

    def test_stone_cannot_change(self):
        with self.assertRaises(dataclasses.FrozenInstanceError):
            BLACK.symbol = "?"

    def test_unknown_code(self):
        with self.assertRaises(ValueError):
            Stone.from_code("R")


class BoardTest(unittest.TestCase):
    def test_size_limits(self):
        for bad in (7, 20, 0, -3, "9", 9.0, True):
            with self.assertRaises(SettingError):
                Board(bad)
        self.assertEqual(Board(8).size, 8)
        self.assertEqual(Board(19).size, 19)

    def test_points_are_reused(self):
        board = Board(9)
        self.assertIs(board.point(2, 3), board.point(2, 3))
        self.assertEqual(len(list(board.points())), 81)

    def test_neighbors(self):
        board = Board(9)
        self.assertEqual(len(board.neighbors(board.point(0, 0))), 2)
        self.assertEqual(len(board.neighbors(board.point(0, 4))), 3)
        self.assertEqual(len(board.neighbors(board.point(4, 4))), 4)

    def test_put_remove_and_full(self):
        board = Board(8)
        p = board.point(1, 1)
        board.put(p, BLACK)
        board.put(p, WHITE)             # 覆盖同一个点不能重复计数
        self.assertIs(board.get(p), WHITE)
        self.assertEqual(board.count(WHITE), 1)
        board.remove(p)
        board.remove(p)
        self.assertTrue(board.is_empty_at(p))
        for q in board.points():
            board.put(q, BLACK)
        self.assertTrue(board.is_full())
        board.clear()
        self.assertEqual(board.count(BLACK), 0)
        self.assertFalse(board.is_full())

    def test_point_outside(self):
        with self.assertRaises(IllegalMoveError):
            Board(9).point(9, 0)

    def test_point_cannot_change(self):
        with self.assertRaises(dataclasses.FrozenInstanceError):
            Point(1, 2).row = 3


class CoordsTest(unittest.TestCase):
    def test_round_trip(self):
        board = Board(19)
        for p in board.points():
            self.assertEqual(coords.parse(coords.label(p, 19), 19), (p.row, p.col))

    def test_examples(self):
        self.assertEqual(coords.parse("a9", 9), (0, 0))
        self.assertEqual(coords.parse(" J1 ", 9), (8, 8))
        self.assertEqual(coords.label(Point(0, 8), 9), "J9")

    def test_bad_text(self):
        for bad in ("", "4D", "D", "I5", "DD", "D-1", "D 4"):
            with self.assertRaises(IllegalMoveError):
                coords.parse(bad, 9)

    def test_outside(self):
        for bad in ("K1", "A10", "A0"):
            with self.assertRaises(IllegalMoveError):
                coords.parse(bad, 9)


if __name__ == "__main__":
    unittest.main()
