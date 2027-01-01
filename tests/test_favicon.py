import sys
import unittest

import helpers

sys.path.insert(0, str(helpers.ROOT / "scripts"))
from favicon import BORDER, BORDER_COLOR, SIZE, circle_icon  # noqa: E402
from PIL import Image  # noqa: E402


class FaviconTest(unittest.TestCase):
    def test_round_and_transparent_corners(self):
        icon = circle_icon(Image.new("RGB", (300, 300), (200, 30, 30)))
        self.assertEqual(icon.size, (SIZE, SIZE))
        self.assertEqual(icon.mode, "RGBA")
        for corner in [(0, 0), (SIZE - 1, 0), (0, SIZE - 1), (SIZE - 1, SIZE - 1)]:
            self.assertEqual(icon.getpixel(corner)[3], 0)
        self.assertEqual(icon.getpixel((SIZE // 2, SIZE // 2)), (200, 30, 30, 255))
        self.assertEqual(icon.getpixel((SIZE // 2, 1))[3] > 0, True)

    def test_ring(self):
        icon = circle_icon(Image.new("RGB", (300, 300), (200, 30, 30)))
        r, g, b, a = icon.getpixel((SIZE // 2, 2))  # inside the ring, top edge
        self.assertEqual(a, 255)
        # Downscaling shifts channels by a few levels.
        for got, want in zip((r, g, b), BORDER_COLOR):
            self.assertLessEqual(abs(got - want), 6)
        r, g, b, _ = icon.getpixel((SIZE // 2, BORDER + 3))  # just inside it
        self.assertEqual((r, g, b), (200, 30, 30))
        plain = circle_icon(Image.new("RGB", (300, 300), (200, 30, 30)), border=0)
        self.assertEqual(plain.getpixel((SIZE // 2, 2))[:3], (200, 30, 30))


if __name__ == "__main__":
    unittest.main()
