import unittest
from pathlib import Path
import tempfile
from PIL import Image
import numpy as np
import cv2 as cv

from turnrig.fidelity import (recover_foreground, edge_metrics, mesh_coverage, shape_metrics,
                              stage_report, trace_stages, surface_noise, mesh_grid, sample_cover)
from turnrig.underpaint import reveal_zone, smooth_surface, continue_line, split_batch


class FidelityTest(unittest.TestCase):
    def test_first_cumulative_drop_and_ungradable_regions(self):
        a = np.full((48, 48, 3), 220, np.uint8)
        a[11:14] = 20
        b, c = a.copy(), a.copy()
        b[11:14], c[11:14] = 34, 47
        plan = dict(ink=[0, 0, 48, 48], blank=[6, 32, 41, 48])
        stages = dict(source=a, cut=b, assembled=c)
        limits = dict(min_aligned=.9, max_weak=.1)
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)/'test'
            results = stage_report(stages, plan, root, **limits)['regions']
            self.assertEqual(results['ink']['first'], dict(before='cut', after='assembled', reason='total'))
            self.assertEqual(results['blank']['first']['reason'], 'insufficient')
            with Image.open(root/'01.png') as im:
                self.assertEqual(im.size, (240, 48))
            with self.assertRaises(FileExistsError):
                stage_report(stages, plan, root, **limits)
        for invalid in ({'x': a}, {'x': a, 'y': b[3:]}, {'x': a, 'y': c.astype(float)}):
            with self.assertRaises(ValueError):
                trace_stages(invalid, plan, **limits)
        with self.assertRaises(ValueError):
            trace_stages(stages, dict(edge=[-1, 0, 20, 8]), **limits)

    def test_small_alpha_boundary_loss_not_diluted_by_dense_linework(self):
        a = np.full((64, 96, 3), 240, np.uint8)
        a[::4] = 20
        b = a.copy()
        b[:, :6] = 222
        matte = np.full(a.shape[:2], 255, np.uint8)
        matte[:, :5] = 100
        limits = dict(min_aligned=.9, max_weak=.16)
        images, roi = dict(source=a, cut=b), dict(hair=[0, 0, 96, 64])
        self.assertIsNone(trace_stages(images, roi, **limits)['hair']['first'])
        drop = trace_stages(images, roi, matte=matte, **limits)['hair']['first']
        self.assertEqual(drop['reason'], 'boundaryStep')
        with self.assertRaises(ValueError):
            trace_stages(images, roi, matte=matte[:-1], **limits)

    def test_texture_scale_excludes_outside_ink(self):
        y, x = np.indices((80, 90))
        keep = (x-45)**2+(y-40)**2 < 32**2
        art = np.zeros((*keep.shape, 3), np.uint8)
        art[keep] = [240, 203, 185]
        self.assertLess(surface_noise(art, keep, 2)['rms'], .001)
        art[keep & ((x-y) % 12 < 6)] -= 13
        self.assertGreater(surface_noise(art, keep, 2)['rms'], 1.)
        with self.assertRaises(ValueError):
            surface_noise(art, x < 2, 2)

    def test_straight_ink_over_forehead(self):
        rng = np.random.default_rng(34)
        base = rng.integers(0, 256, (55, 53, 3), dtype=np.uint8)
        rgb = rng.integers(0, 256, base.shape, dtype=np.uint8)
        a = rng.integers(0, 256, base.shape[:2], dtype=np.uint8)
        base[0] = [0, 255, 20]
        rgb[0] = [255, 0, 0]
        copy = a.copy()
        fg = recover_foreground(rgb, base, a)
        factor = fg[:, :, 3:] / 255.
        back = np.rint(fg[:, :, :3]*factor + base*(1-factor))
        np.testing.assert_array_equal(back[a > 0], rgb[a > 0])
        self.assertTrue((fg[a == 0] == 0).all())
        self.assertTrue((fg[:, :, 3] >= a).all())
        np.testing.assert_array_equal(a, copy)
        capped = recover_foreground(rgb, base, a, ceiling=a)
        np.testing.assert_array_equal(capped[:, :, 3], a)
        with self.assertRaises(ValueError):
            recover_foreground(rgb, base, a, ceiling=np.zeros_like(a))
        with self.assertRaises(ValueError):
            recover_foreground(rgb, base, a[:1])

    def test_aligned_not_energy_alone(self):
        a = np.full((31, 52, 3), 240, np.uint8)
        a[11:13] = 30
        b = np.roll(a, 3, axis=0)
        shifted = edge_metrics(a, b)
        self.assertAlmostEqual(shifted['strength'], 1.)
        self.assertLess(shifted['aligned'], .1)
        self.assertGreater(shifted['weakened'], 0)
        self.assertLess(edge_metrics(a, cv.GaussianBlur(a, (0, 0), 2))['aligned'], .5)
        self.assertAlmostEqual(edge_metrics(a, a)['aligned'], 1.)
        self.assertIsNone(edge_metrics(a[:7], a[:7])['aligned'])
        with self.assertRaises(ValueError):
            edge_metrics(a, a, region=np.zeros(a.shape[:2]))
        with self.assertRaises(ValueError):
            edge_metrics(a, b[1:])

    def test_mesh_pixel_centres(self):
        xy = [[1, 0], [3.48, 0], [3.48, 3], [1, 3]]
        want = np.array([[0, 1, 1, 0]]*3, bool)
        for tris in [[[0, 1, 2], [0, 2, 3]], [[0, 2, 1], [0, 3, 2], [0, 0, 0]]]:
            np.testing.assert_array_equal(mesh_coverage(xy, tris, 4, 3), want)
        with self.assertRaises(ValueError):
            mesh_coverage(xy, [[0, -1, 2]], 4, 3)

    def test_material_space_and_screen_space_are_not_interchangeable(self):
        tile = np.array([[0, 0], [8, 0], [8, 6], [0, 6]], float)
        triangles = [[0, 1, 2], [0, 2, 3]]
        screen = tile @ np.array([[0, 1], [-1, 0]]) + [85, 202]
        tracked = mesh_grid(tile, triangles, 10, 6, screen)
        self.assertTrue(np.isnan(tracked[:, 8:]).all())
        np.testing.assert_allclose(tracked[2, 3], [82.5, 205.5])
        tex = np.full((6, 8), 255, np.uint8)
        tex[1:4, 4:6] = 0
        alpha = sample_cover(tracked, screen, triangles, tile, tex, scale=1)
        np.testing.assert_allclose(alpha[:, :8]*255, tex)
        self.assertTrue(np.isnan(alpha[:, 8:]).all())
        moved = sample_cover(tracked, screen+[0, 2], triangles, tile, tex, scale=1)
        self.assertFalse(moved[:, :2].any())
        np.testing.assert_allclose(moved[:, 2:8]*255, tex[:, :6])
        with self.assertRaises(ValueError):
            sample_cover(tracked*100000, screen, triangles, tile, tex)
        with self.assertRaises(ValueError):
            mesh_grid(tile, triangles, 8, 6, screen[1:])

    def test_rigid_and_nonrigid(self):
        p = np.array([[0., 0.], [1., 0.], [1., 1.], [0., 1.]])
        q = p @ np.array([[0, 2], [-2, 0]]) + [42, 11]
        r = shape_metrics(p, q)
        self.assertLess(r['residual'], 1.e-8)
        self.assertAlmostEqual(r['scale'], 2)
        self.assertFalse(r['reflected'])
        self.assertTrue(shape_metrics(p, p*[1, -1])['reflected'])
        self.assertAlmostEqual(shape_metrics(p, p*[1, 1.4])['anisotropy'], 1.4)
        self.assertIsNone(shape_metrics(p, p*0)['anisotropy'])
        with self.assertRaises(ValueError):
            shape_metrics(p*[1, 0], q)


class ExposureTest(unittest.TestCase):
    def test_surrounded_curve_and_unbounded_extrapolation(self):
        y, x = np.indices((79, 95))
        source = np.rint([211, 186, 153]+(.012*(x-46)**2+.004*(y-40)**2)[:, :, None]).astype('uint8')
        hold = (abs(x-46) < 18) & (abs(y-40) < 14)
        observed = source.copy()
        observed[hold] = 0
        keep, fill = np.uint8(~hold)*255, np.uint8(hold)*255
        flat, _ = smooth_surface(observed, keep, fill, variation_limit=20, curved=False)
        curved, report = smooth_surface(observed, keep, fill, variation_limit=20)
        self.assertEqual(report["fit"], "quadratic")
        def error(a):
            return abs(a[hold].astype(int)-source[hold]).mean()
        self.assertLess(error(curved), error(flat)*.25)
        for anchors in [x < 26, y > 60]:
            _, report = smooth_surface(observed, np.uint8(anchors)*255, fill, variation_limit=20)
            self.assertEqual(report["fit"], "plane")

    def test_batch_crops_overlap_but_strokes_do_not(self):
        raw = np.full((60, 80, 3), 200, np.uint8)
        raw[10:15, 10:26] = 125
        raw[10:15, 43:61] = 50
        a = np.zeros((50, 44), np.uint8)
        a[6:11, 5:21] = 255
        b = np.zeros((50, 40), np.uint8)
        b[6:11, 5:23] = 255
        jobs = dict(left=dict(box=[5, 4, 49, 54], repair=a, coverage=a//2, samples=255-a,
                              material=np.full_like(a,255)),
                    right=dict(box=[38, 4, 78, 54], repair=b, coverage=b//3,
                               underlay=np.full((50, 40, 3), 200, np.uint8)))
        with self.assertRaisesRegex(ValueError, "anchor on a lifted"):
            split_batch(raw, jobs)
        jobs['left']['samples'][:, 36:] = 0
        jobs['left']['material'][9, 9] = 128
        with self.assertRaisesRegex(ValueError, "crosses material"):
            split_batch(raw, jobs)
        jobs['left']['material'][9, 9] = 255
        base, tiles, data = split_batch(raw, jobs)
        self.assertTrue((base == 200).all())
        self.assertEqual(data['left']['peak'], 0)
        self.assertGreater(data['right']['peak'], 25)
        self.assertEqual(data['right']['lifted'], 0)
        jobs['right']['maxAlphaLift'] = 120
        _, tiles, data = split_batch(raw, jobs)
        self.assertEqual(data['right']['peak'], 0)
        self.assertEqual(data['right']['lifted'], 90)
        self.assertFalse(tiles['right'][b == 0].any())
        with self.assertRaisesRegex(ValueError, "overlapping"):
            split_batch(raw, dict(jobs, other=jobs['left']))
        self.assertEqual(raw[10, 43, 0], 50)

    def test_guard_never_exposes_a_fixed_cover(self):
        all_on = np.full((18, 19), 255, np.uint8)
        moving, fixed = np.zeros_like(all_on), np.zeros_like(all_on)
        fixed[:, 9:12] = 255
        moving[:, 7:19] = 255
        area = reveal_zone(all_on, [(moving, (0, 2, 0, 0)), (fixed, (0, 0, 0, 0))], guard=4)
        self.assertFalse(area[:, 9:12].any())
        self.assertTrue(area[6, 12])
        self.assertFalse(area[6, 13])
        self.assertFalse(reveal_zone(all_on, [(moving, (0, 0, 0, 0))], guard=4).any())
        extended = reveal_zone(all_on, [(moving, (0, 2, 0, 0)), (fixed, (0, 0, 0, 0))], seam=1)
        self.assertTrue(extended[6, 6])
        self.assertFalse(extended[:, 9:12].any())
        self.assertFalse(extended[6, 5])

    def test_exposure_agrees_with_all_integer_poses(self):
        base = np.full((13, 29), 255, np.uint8)
        base[:2] = 0
        a, b = np.zeros_like(base), np.zeros_like(base)
        a[1:12, 4:20] = 255
        a[3:5, 8:12] = 115
        b[4:11, 5:24] = 255
        # Brute force over two independently moving occluders.
        def at(layer, x, y):
            shift = np.float32([[1, 0, x], [0, 1, y]])
            return cv.warpAffine(layer, shift, base.shape[::-1])
        possible = np.zeros_like(base, float)
        for i in range(-2, 6):
            for j in range(-1, 3):
                for k in range(4):
                    now = (1-at(a, i, j)/255.)*(1-at(b, 0, k)/255.)
                    possible = np.maximum(possible, now)
        expected = np.rint((possible-(1-a/255.)*(1-b/255.))*base)
        got = reveal_zone(base, [(a, (-2, 5, -1, 2)), (b, (0, 0, 0, 3))])
        np.testing.assert_array_equal(got, expected)
        self.assertFalse(reveal_zone(base, [(a, (0, 0, 0, 0))]).any())
        np.testing.assert_array_equal(reveal_zone(base, [(a, (0, 35, 0, 0))]), np.minimum(base, a))
        with self.assertRaises(ValueError):
            reveal_zone(base, [(a, (3, 5, -1, 2))])
        with self.assertRaises(ValueError):
            reveal_zone(base, [])

    def test_tone_preserves_real_skin_and_ignores_sparse_ink(self):
        y, x = np.mgrid[:56, :72]
        clean = np.rint([200, 170, 160]+(.05*x+.085*y)[:, :, None]).astype('uint8')
        plate = clean.copy()
        plate[:25] = 0
        plate[26::9, ::4] = [37, 18, 49]
        samples = np.uint8((y >= 25)*255)
        area = 255-samples
        engine, stats = smooth_surface(plate, samples, area)
        np.testing.assert_array_equal(engine[25:], plate[25:])
        self.assertLess(np.max(abs(engine[:25].astype(int)-clean[:25])), 2)
        self.assertLess(stats["inliers"], stats["samples"])
        for bad in (area, np.uint8((y == 27)*255), np.zeros_like(area)):
            with self.assertRaises(ValueError):
                smooth_surface(plate, bad, area)
        plate[25::2] = [91, 161, 111]
        with self.assertRaises(ValueError):
            smooth_surface(plate, samples, area)

    def test_annotated_bridge_is_local(self):
        source = np.full((29, 57, 3), 200, np.uint8)
        area = np.zeros(source.shape[:2], np.uint8)
        area[:, 20:33] = 255
        controls = [[8, 7], [18, 14], [33, 14], [42, 7]]
        out = continue_line(source, area, controls, [50, 40, 40], 1.3)
        np.testing.assert_array_equal(out[area == 0], source[area == 0])
        self.assertTrue((out[:, 20:33, 1].min(axis=0) < 130).all())
        self.assertTrue(((out[:, :, 1] < 150).sum(axis=0) < 3).all())
        with self.assertRaises(ValueError):
            continue_line(source, area, [[0, 0]]*4, [10, 10, 10], .5)
