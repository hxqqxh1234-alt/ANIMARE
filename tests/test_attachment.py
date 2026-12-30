import unittest

import numpy as np
from turnrig.attachment import mount, design_shape
from turnrig.fidelity import material_map
from turnrig.headcheck import field
from turnrig.model import Plan, validate


class MountTest(unittest.TestCase):
    def setUp(self):
        p = self.plan = Plan('Mount', scale=2)
        for k in ('yaw', 'wind', 'body'):
            p.param(k, -1, 1)
        self.grid = (6, 8, 32, 26)
        self.pivot = (20, 19)
        self.probes = np.array([[20, 19], [13, 18], [27, 18], [16, 23], [24, 23]])*2
        self.layout = dict(format='psd2live-layout', version=1, layers=[
            dict(name=n) for n in ['hair', 'badge', 'tie', 'loose']])
        p.warp('body', ['hair', 'badge', 'tie'], (0, 0, 60, 60), (2, 2), dict(body=[-1, 0, 1]),
               lambda x, y, body: (x+3*body, y))
        p.warp('scalp', ['hair'], self.grid, (3, 4),
               dict(yaw=[-1, 0, 1], wind=[-1, 0, 1]),
               lambda x, y, yaw, wind: (x+(.22*x-2)*yaw, y+2*wind))

    def test_pivot_tracks_interpolation_and_ignores_wind(self):
        p = self.plan
        mount(p, 'seat', ['badge', 'tie'], 'scalp', self.grid, self.pivot, follow=['yaw'])
        validate(p.spec, self.layout)
        axis = np.linspace(-1, 1, 21)
        fn = field(p.spec, dict(yaw=axis, body=-axis, wind=axis*0), ['badge', 'hair'])
        actual = fn('badge', [self.pivot])
        np.testing.assert_allclose(actual, fn('hair', [self.pivot]), atol=1e-5)
        gust = field(p.spec, dict(yaw=axis, body=-axis, wind=axis), ['badge', 'hair'])
        np.testing.assert_allclose(actual, gust('badge', [self.pivot]), atol=1e-5)
        self.assertGreater(abs(gust('hair', [self.pivot])-actual).max(), 1)
        for layer, ratio in [('hair', 1/.78), ('badge', 1), ('tie', 1)]:
            tests = design_shape(p.spec, layer, self.probes, ['yaw', 'wind', 'body'])
            self.assertEqual(len(tests), 27)
            self.assertAlmostEqual(max(r['anisotropy'] for r in tests), ratio, places=5)
            self.assertLess(max(r['affineFraction'] for r in tests), 1e-5)

    def test_explicit_projected_pose_and_rejections(self):
        p = self.plan
        for members, pivot in [(['loose'], self.pivot), (['hair'], self.pivot),
                               (['badge'], (-1, -2)), ([], self.pivot)]:
            with self.assertRaises(ValueError):
                mount(p, 'seat', members, 'scalp', self.grid, pivot)
        with self.assertRaises(ValueError):
            mount(p, 'seat', ['badge'], 'scalp', self.grid, self.pivot, pose=lambda key: (0, -1, 1))
        mount(p, 'seat', ['badge'], 'scalp', self.grid, self.pivot,
              pose=lambda key: (10*key['yaw'], 1-.2*abs(key['yaw']), 1))
        validate(p.spec, self.layout)
        tests = design_shape(p.spec, 'badge', self.probes, ['yaw', 'wind'])
        self.assertAlmostEqual(max(r['anisotropy'] for r in tests), 1.25, places=5)
        self.assertLess(max(r['affineFraction'] for r in tests), 1.e-5)

    def test_material_probes_do_not_snap_to_unrelated_edges(self):
        v = np.array([[1, 2], [5, 2], [5, 6], [1, 6]])
        faces = [[0, 1, 2], [0, 3, 2], [0, 0, 0]]
        probes = np.array([[1, 2], [4, 3], [3, 4], [2, 5]])
        evaluate = material_map(v, faces, probes)
        np.testing.assert_allclose(evaluate(v), probes)
        np.testing.assert_allclose(evaluate(v*[.8, 1.2]+3), probes*[.8, 1.2]+3)
        with self.assertRaises(ValueError):
            evaluate(v[:-1])
        with self.assertRaises(ValueError):
            material_map(v, faces, [[6, 2]])
        with self.assertRaises(ValueError):
            material_map(v, [[1, 1, 1]], probes)
