import json
from itertools import combinations
import unittest
from unittest.mock import patch

import numpy as np

from turnrig import motion_review as review


def strongest(data, w, h):
    sums = np.lib.stride_tricks.sliding_window_view(data, (h, w)).sum(axis=(-1, -2))
    y, x = divmod(int(sums.argmax()), sums.shape[1])
    return int(sums[y, x]), [x, y, x+w, y+h]


class SourceWindows(unittest.TestCase):
    def test_signed_premultiplied_motion(self):
        rest = np.zeros((10, 12, 4), np.uint8)
        pose = rest.copy()
        pose[3:6, 4:7] = [255, 100, 0, 255]
        invisible = pose.copy()
        invisible[..., 3] = 0
        for frames in [(rest, pose, rest, pose), (rest, rest, pose, pose),
                       (rest, invisible, rest, rest)]:
            self.assertEqual(review.locations(review.difference(*frames), [1]), {})
        changed = review.difference(pose, rest, rest, pose)
        self.assertEqual(changed.max(), 510)
        self.assertEqual(review.locations(changed, [3]), {'3': [4, 3, 7, 6]})
        rest[..., 3] = pose[..., 3] = 127
        self.assertEqual(review.difference(rest, rest, rest, pose).max(), 127)

    def test_reveal_from_either_version(self):
        a = np.zeros((12, 16, 4), np.uint8)
        b = a.copy()
        b[4:9, 3:8] = [10, 20, 30, 255]
        t, p = a[..., 3], b[..., 3]
        for masks in ([p, t, t, t], [t, t, p, t]):
            result = review.compare([b, a, b, b], masks, (i for i in [5]))
            self.assertEqual(result, dict(maximum=255, changed=25, changedAtReveal=25,
                                          raw={'5': [3, 4, 8, 9]}, restricted={'5': [3, 4, 8, 9]}))
        self.assertEqual(review.compare([b, a, b, b], [t, p, t, p], [5])['restricted'], {})

    def test_raster_ties_and_omitted_zero_borders(self):
        rng = np.random.default_rng(908)
        for shape in [(1, 1), (4, 17), (21, 15)]:
            for points in [1, 3, 100]:
                data = np.zeros(shape, np.uint64)
                data.flat[rng.integers(0, data.size, points)] = 510
                sizes = range(1, min(shape)+1)
                expected = {str(d): strongest(data, d, d)[1] for d in sizes}
                with patch.object(review, '_BAND_PIXELS', 32):
                    self.assertEqual(review.locations(data, sizes), expected)

    def test_all_sparse_two_point_ties(self):
        data = np.zeros((6, 7), np.uint8)
        sizes = range(1, 7)
        for p, q in combinations(range(data.size), 2):
            data.flat[[p, q]] = 1
            expected = {str(d): strongest(data, d, d)[1] for d in sizes}
            self.assertEqual(review.locations(data, sizes), expected, (p, q))
            data.flat[[p, q]] = 0

    def test_leading_padding_before_tie_break(self):
        # The right-hand sample permits an earlier top row. Picking the
        # leftmost maximum on the tight crop first would miss that row.
        alpha = np.zeros((7, 8), np.uint8)
        alpha[3, 6] = alpha[4, 1] = 255
        art = np.zeros((7, 8, 4), np.uint8)
        best = [5, 2, 7, 4]
        windows = review.proposals(art, alpha, np.zeros_like(alpha), [2])
        for row in windows.values():
            self.assertEqual(row['2'], best)
        changed = art.copy()
        changed[..., 3] = alpha
        frames = [a[3:5, 1:7] for a in (art, changed)]
        screen = review.display(frames, canvas=(8, 7), view=(8, 7), origin=(1, 3), window=2)
        self.assertEqual(screen['visible']['windowBox'], best)

    def test_vacancy_and_contrast(self):
        base = np.full((48, 72, 4), 255, np.uint8)
        full = base[..., 3]
        clear = np.zeros_like(full)
        self.assertEqual(review.proposals(base, clear, full, [10]), {})
        base[:, 52:, :3] = 0
        windows = review.proposals(base, full, clear, [10])
        self.assertEqual(windows['area']['10'], [0, 0, 10, 10])
        self.assertEqual(windows['gradient']['10'], [43, 0, 53, 10])
        empty = base.copy()
        empty[..., 3] = 0
        self.assertEqual(review.proposals(empty, full, clear, [10])['gradient']['10'], [0, 0, 10, 10])

    def test_source_reference_across_filter_strips(self):
        # Frozen synthetic reference for the original reveal-window calculation.
        rng = np.random.default_rng(38980)
        art = rng.integers(0, 256, (31, 53, 4), dtype=np.uint8)
        a, b = rng.integers(0, 256, (2, 31, 53), dtype=np.uint8)
        a[:3] = a[:, :9] = a[:, -7:] = a[-4:] = 0
        expected = {
            'area': {'1': [41, 23, 42, 24], '9': [14, 3, 23, 12], '31': [9, 0, 40, 31]},
            'gradient': {'1': [20, 4, 21, 5], '9': [29, 4, 38, 13], '31': [9, 0, 40, 31]},
            'parallel': {'1': [22, 9, 23, 10], '9': [29, 4, 38, 13], '31': [9, 0, 40, 31]}}
        with patch.object(review, '_BAND_PIXELS', 120):
            self.assertEqual(review.proposals(art, a, b, [1, 9, 31]), expected)

    def test_registration_and_range(self):
        a = np.zeros((8, 8, 4), np.uint8)
        mask = a[..., 3]
        self.assertRaises(ValueError, review.difference, a, a, a, a[:1])
        self.assertRaises(ValueError, review.compare, [a]*3, [mask]*4, [1])
        self.assertRaises(ValueError, review.compare, [a]*4, [mask[:1]]*4, [1])
        self.assertRaises(ValueError, review.proposals, a, mask, mask.astype(float), [1])
        for bad in (np.array([[-1]]), np.array([[511]]), mask.astype(float), a):
            self.assertRaises(ValueError, review.locations, bad, [1])
        for sizes in ([], [9], [True], [1.5], [0]):
            self.assertRaises(ValueError, review.proposals, a, mask, mask, sizes)
            self.assertRaises(ValueError, review.locations, mask, sizes)


def reference(frames, mask, view, window):
    """Expand a tiny complete canvas onto a common integer grid, then pool."""
    h, w = mask.shape
    vw, vh = view
    dw, dh = min(window, vw), min(window, vh)
    def pool(a):
        repeated = a.repeat(vh, axis=0).repeat(vw, axis=1)
        return repeated.reshape(vh, h, vw, w, -1).sum(axis=(1, 3))
    def composite(a, grey):
        alpha = a[..., 3:].astype(np.int64)
        return pool(a[..., :3]*alpha + grey*(255-alpha))
    def signal(grey):
        old, posed, new, changed = [composite(a, grey) for a in frames]
        d = np.abs((changed-new) - (posed-old)).max(axis=2)
        return np.where(pool(mask)[..., 0] > 0, d, 0)
    result = {}
    unit = 255*w*h
    dark, light = signal(24), signal(240)
    for name, data in [('dark', dark), ('light', light), ('visible', np.maximum(dark, light))]:
        mass, box = strongest(data, dw, dh)
        y, x = divmod(int(data.argmax()), vw)
        l, t, r, b = box
        result[name] = dict(peak=int(data.max())/unit, peakAt=[x, y],
                            area2=int((data >= 2*unit).sum()), area8=int((data >= 8*unit).sum()),
                            area16=int((data >= 16*unit).sum()), mass=int(data.sum())/unit,
                            windowMass=mass/unit, windowBox=box,
                            sourceBox=[l*w//vw, t*h//vh, (r*w+vw-1)//vw, (b*h+vh-1)//vh])
    return result


class Display(unittest.TestCase):
    def test_registered_crop_matches_full_view_and_independent_composite(self):
        rng = np.random.default_rng(414)
        full = np.zeros((4, 13, 17, 4), np.uint8)
        crop = full[:, 4:10, 3:12]
        crop[:] = rng.integers(0, 256, size=crop.shape, dtype=np.uint8)
        mask = np.zeros(full.shape[1:3], bool)
        mask[4:10:2, 3:12:3] = True
        original = full.copy()
        for view in [(17, 13), (7, 5), (17, 5), (9, 13), (1, 1), (2, 3)]:
            for window in (1, 3, 22):
                opts = dict(canvas=(17, 13), view=view, window=window)
                expected = reference(full, mask, view, window)
                with patch.object(review, '_BAND_PIXELS', 10):
                    clipped = review.display(crop, mask=mask[4:10, 3:12], origin=(3, 4), **opts)
                vw, vh = view
                self.assertEqual(clipped.pop('box'), [3*vw//17, 4*vh//13, (12*vw+16)//17, (10*vh+12)//13])
                whole = review.display(full, mask=mask, **opts)
                whole.pop('box')
                self.assertEqual(whole, expected)
                self.assertEqual(clipped, expected)
                json.dumps(clipped, allow_nan=False)
        np.testing.assert_array_equal(full, original)

    def test_opposite_changes_cancel_inside_a_screen_pixel(self):
        a = np.array([[[0, 0, 0, 255], [255, 255, 255, 255]]], np.uint8)
        b = a[:, ::-1]
        mask = np.array([[True, False]])
        for frames in ([a, b], [b, a, a, b]):
            result = review.display(frames, canvas=(2, 1), view=(1, 1), mask=mask)['visible']
            self.assertEqual(result, dict(peak=0., peakAt=None, area2=0, area8=0, area16=0,
                                          mass=0., windowMass=0., windowBox=None, sourceBox=None))
        full = review.display([b, a, a, b], canvas=(2, 1), view=(2, 1))['visible']
        self.assertEqual(full['peak'], 510)
        self.assertEqual(full['mass'], 1020)

    def test_shift_by_one_changes_sampling_phase(self):
        a = np.zeros((1, 2, 4), np.uint8)
        a[..., 3] = 255
        b = np.full_like(a, 255)
        def sample(offset):
            return review.display([a, b], canvas=(8, 1), view=(4, 1), origin=(offset, 0))['visible']
        self.assertEqual(sample(2)['peak'], 255)
        self.assertEqual(sample(3)['peak'], 127.5)
        self.assertEqual(sample(3)['area16'], 2)
        self.assertEqual(sample(3)['mass'], sample(2)['mass'])

    def test_keep_thin_edges_and_opacity_on_both_backgrounds(self):
        a = np.zeros((48, 1, 4), np.uint8)
        b = np.full_like(a, 255)
        a[..., 3] = 255
        narrow = review.display([a, b], origin=(5, 0), canvas=(32, 48), view=(8, 12))['visible']
        self.assertEqual(narrow['peak'], 63.75)
        self.assertEqual(narrow['area16'], 12)
        self.assertEqual(narrow['windowMass'], 8*63.75)
        a[:] = [173, 20, 14, 0]
        b[:] = [24, 24, 24, 127]
        grey = review.display([a, b], canvas=(1, 48), view=(1, 48))
        self.assertEqual(grey['dark']['peak'], 0.)
        self.assertEqual(grey['light']['peak'], 216*127/255)
        self.assertEqual(grey['visible'], grey['light'])

    def test_validation(self):
        a = np.zeros((2, 4, 4), np.uint8)
        args = dict(frames=[a, a], canvas=(4, 2), view=(2, 1))
        for invalid in (dict(frames=[a]*3), dict(view=(5, 1)), dict(view=(2, 0)), dict(window=-1),
                        dict(window=True), dict(mask=a[..., 3]), dict(mask=np.ones((1, 4), bool)),
                        dict(origin=(1, 0)), dict(origin=(-1, 0)), dict(canvas=(4., 2))):
            with self.assertRaises(ValueError):
                review.display(**(args | invalid))
