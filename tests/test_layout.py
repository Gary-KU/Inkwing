"""Offline checks for selection, translation and toolbar geometry."""

import unittest

from crow_overlay_app.ui.core.geometry import GAP, layout, resize


class LayoutTests(unittest.TestCase):
    area = (0, 0, 1000, 600)
    region = (420, 260, 680, 410)
    panel = (260, 100)
    bar = (336, 40)

    def place(self, region, pinned=None):
        return layout(region, self.area, self.panel, self.bar, pinned)

    def test_centered_above_and_below(self):
        self.assertEqual(self.place(self.region), ((420, 148), (382, 422)))
        self.assertEqual(self.place((0, 260, 100, 410)), ((0, 148), (0, 422)))

    def test_swap_stack_and_sides(self):
        self.assertEqual(self.place((250, 62, 700, 384)), ((345, 396), (307, 10)))
        self.assertEqual(self.place((420, 8, 680, 80)), ((420, 92), (382, 204)))
        self.assertEqual(self.place((420, 30, 680, 578)), ((692, 254), (72, 284)))

    def test_negative_monitor(self):
        self.assertEqual(
            layout((-580, -340, -320, -190), (-1000, -600, 0, 0), self.panel, self.bar),
            ((-580, -452), (-618, -178)),
        )

    def test_manual_pin(self):
        self.assertEqual(self.place(self.region, (10, 8))[1], (10, 8))
        self.assertEqual(self.place(self.region, (-50, -100))[1], (0, 0))
        self.assertEqual(self.place(self.region, (420, 410))[1], (420, 422))

    def test_no_room(self):
        self.assertIsNone(self.place(self.area))
        self.assertIsNone(layout(self.region, self.area, (1001, 80), self.bar))

    def test_non_overlap(self):
        for x in (0, 50, 400, 800):
            for y in (0, 90, 300, 420):
                rect = (x, y, x + 200, y + 180)
                for pin in (None, (0, 0), (x, y)):
                    p, q = self.place(rect, pin)
                    boxes = [rect]
                    for (left, top), (w, h) in ((p, self.panel), (q, self.bar)):
                        self.assertTrue(0 <= left <= 1000 - w and 0 <= top <= 600 - h)
                        for a, b, c, d in boxes:
                            self.assertGreaterEqual(
                                max(a - left - w, b - top - h, left - c, top - d), GAP
                            )
                        boxes.append((left, top, left + w, top + h))

    def test_edges_and_corners(self):
        for edge in ("w", "e", "n", "s", "nw", "ne", "se", "sw"):
            expected = tuple(
                coord + (10 if key in edge else 0) for coord, key in zip(self.region, "wnes")
            )
            self.assertEqual(resize(self.region, self.area, edge, 10, 10), expected)
        self.assertEqual(resize(self.region, self.area, "nw", 500, 500), (656, 398, 680, 410))
        self.assertEqual(resize(self.region, self.area, "se", 900, 900), (420, 260, 1000, 600))

    def test_move(self):
        self.assertEqual(resize(self.region, self.area, "move", 800, -800), (740, 0, 1000, 150))
        self.assertEqual(
            resize((-400, 0, -60, 12), (-500, 0, 0, 500), "move", -300, 300), (-500, 300, -160, 312)
        )


if __name__ == "__main__":
    unittest.main()
