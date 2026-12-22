import unittest
from PIL import Image
from turnrig.review import alignment, compare


class Review(unittest.TestCase):
    def test_stationary_scale_and_omission(self):
        r = alignment({"a": [[1, 1], [2, 1]], "b": [[2, 4], [5, 10]], "hidden": None})
        self.assertEqual(r["scale"], 3)
        self.assertEqual(r["offset"], [-1, -2])
        self.assertEqual(r["rmsPx"], 0)
        self.assertEqual(r["omitted"], ["hidden"])

    def test_no_evidence_for_fit(self):
        with self.assertRaisesRegex(ValueError, "stationary"):
            alignment({"a": [[1, 0], [0, 1]]})
        with self.assertRaisesRegex(ValueError, "coincide"):
            alignment({"a": [[1, 1], [0, 1]], "b": [[1, 1], [1, 0]]})

    def test_hidden_rgb_and_flat_reference(self):
        x = Image.new("RGBA", (10, 12), (0, 0, 0, 0))
        y = Image.new("RGBA", x.size, (255, 255, 255, 0))
        result = compare(x, y)
        self.assertEqual(result["light"]["rms8"], 0)
        self.assertEqual(result["dark"]["peak8"], 0)
        self.assertIsNone(result["light"]["signedRetention"])
        x.putpixel((2, 2), (255, 255, 255, 255))
        lost = compare(x, y)
        self.assertEqual(lost["lostCoveragePx"], 1)
        self.assertEqual(lost["light"]["peak8"], 0)
        self.assertGreater(lost["dark"]["peak8"], 200)

    def test_moved_line_retains_energy(self):
        a, b = (Image.new("RGB", (18, 18), "white") for _ in range(2))
        a.paste("black", (5, 0, 7, 18))
        b.paste("black", (9, 0, 11, 18))
        m = compare(a, b)["light"]
        self.assertAlmostEqual(m["gradientRatio"], 1)
        self.assertAlmostEqual(m["signedRetention"], 0)
        with self.assertRaisesRegex(ValueError, "match camera"):
            compare(a, b.resize((36, 36)))
        with self.assertRaisesRegex(ValueError, "crop"):
            compare(a, b, (0, -1, 5, 8))
