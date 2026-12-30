import unittest

import numpy as np

from turnrig.mesh_opening import Opening, demo


class OpeningTests(unittest.TestCase):
    points = np.array([[-4,-3],[4,-3],[4,3],[-4,3],[-2,-1],[2,-1],[2,1],[-2,1]],float)
    faces = np.array([[i,(i+1)%4,4+i] for i in range(4)] +
                     [[(i+1)%4,(i+1)%4+4,4+i] for i in range(4)])

    def test_equal_areas_different_angle(self):
        result = demo()
        self.assertAlmostEqual(result['rest']['gapArea'], 8)
        self.assertAlmostEqual(result['rest']['materialArea'], 64)
        for key in ('smaller','tilted'):
            self.assertAlmostEqual(result[key]['gapArea'], 5.12)
            self.assertAlmostEqual(result[key]['areaOverChord'], .8)
        self.assertAlmostEqual(result['smaller']['deltaDegrees'], 0)
        self.assertAlmostEqual(result['tilted']['deltaDegrees'], 30)

    def test_same_endpoints_after_stretch(self):
        probe = Opening(self.points, self.faces, [0,0])
        self.assertEqual(probe.rest, probe.measure(self.points+[40,-60]))
        self.assertEqual(probe.rest['materialArea'], 40)
        changed = probe.measure(self.points*[1,2])
        self.assertAlmostEqual(changed['gapArea'], 16)
        self.assertAlmostEqual(changed['deltaDegrees'], np.degrees(np.arctan(1/3)))
        with self.assertRaises(ValueError):
            probe.measure(self.points*[-1,1])
        with self.assertRaises(ValueError):
            probe.measure(self.points[1:])

    def test_invalid_hole(self):
        for seed in ([3,0], [2,0], [np.nan,1]):
            with self.assertRaises(ValueError):
                Opening(self.points,self.faces,seed)
        for faces in (self.faces-1, self.faces.astype(float), self.faces[:-1],
                      np.vstack([self.faces,self.faces[0]])):
            with self.assertRaises(ValueError):
                Opening(self.points,faces,[0,0])
        with self.assertRaises(ValueError):
            Opening(np.vstack([self.points,self.points+20]),
                    np.vstack([self.faces,self.faces+8]),[0,0])
