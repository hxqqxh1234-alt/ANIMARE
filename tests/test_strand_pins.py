from pathlib import Path
import json
import tempfile
import unittest

import numpy as np
from PIL import Image

from turnrig import strand_pins as pins
from turnrig.bundle import digest


class PinTest(unittest.TestCase):
    def test_root_and_free_travel_are_distinct_and_chain_preserves_lengths(self):
        path = [[10, 8], [10, 10], [10, 16], [10, 22], [10, 32]]
        dist = np.linalg.norm(np.diff(path, axis=0), axis=1)
        for root, free in [([2, 0], [9, 1]), ([0, -3], [-6, 1]), ([1, 2], [1, 2])]:
            result = pins.trajectory(path, 14, root, free)
            moved = np.array(result['points'])
            chain = np.array(result['chain'])
            np.testing.assert_array_equal(moved[0], np.add(path[0], root))
            np.testing.assert_array_equal(chain[0], moved[0])
            np.testing.assert_array_equal(moved[-1], np.add(path[-1], free))
            np.testing.assert_allclose(np.linalg.norm(np.diff(chain, axis=0), axis=1), dist)
            np.testing.assert_allclose(result['tipOffset'], chain[-1]-moved[-1])
            if free == root:
                np.testing.assert_array_equal(moved, np.add(path, root))
                np.testing.assert_array_equal(chain, moved)

    def test_folded_segment_and_illegal_release(self):
        result = pins.trajectory([[0, 0], [0, 3]], 3, [0, 0], [0, -3])
        self.assertEqual(result['minStretch'], 0)
        self.assertEqual(result['chain'], [[0., 0.], [0., 3.]])
        for path, release in [([[0, 0]], 3), ([[0, 0], [1, 1]], 2),
                              ([[0, 0], [0, 0]], 1), ([[0, 0], [1, 2]], -1)]:
            with self.assertRaises(ValueError):
                pins.trajectory(path, release, [0, 0], [0, 0])

    def test_depth_and_mount_are_independent(self):
        with tempfile.TemporaryDirectory() as temp:
            d = Path(temp)
            def cfg(name, doc):
                p = d/name
                p.write_text(json.dumps(doc), encoding='utf-8')
                return p
            src = d/'flat.png'
            Image.new('RGBA', (40, 36), (10, 10, 10, 255)).save(src)
            layers = []
            # The large middle opaque layer cannot certify contact with the pin.
            for k, x, y, w, h in [('under', 7, 6, 3, 23), ('panel', 0, 0, 40, 36),
                                  ('outer', 3, 4, 5, 26), ('button', 5, 3, 7, 6)]:
                path = d/(k+'.png')
                Image.new('RGBA', (w, h), (10, 10, 10, 255)).save(path)
                layers.append(dict(id=k, x=x, y=y, w=w, h=h, path=path.name, hash=digest(path)))
            doc = cfg('layout', dict(origin='top-left', order='bottom-to-top',
                      width=40, height=36, source=digest(src), layers=layers))
            plan = cfg('plan', dict(format='animare.split/1', canvas=[40, 36], view=[20, 18],
                       actions=dict(ribbon=dict(shift=[7, 0]), button=dict(shift=[7, 0])),
                       together=dict(together=['ribbon', 'button'])))
            mapping = cfg('mapping', dict(roles=dict(ribbon=['outer', 'under'])))
            item = dict(part='under', driver='ribbon', mount='button', path=[[8, 6], [8, 28]], release=20)
            def run(spec):
                return pins.review(src, plan, doc, cfg('spec', {'link':spec}), d/'out', mapping=mapping)
            for changes in [dict(path=[[8, 16], [8, 28]], release=10),
                            dict(path=[[8, 6], [5, 25]], release=12), dict(driver='button')]:
                with self.assertRaises(ValueError):
                    run({**item, **changes})
            report = run(item)['links']['link']
            self.assertEqual(report['slips'], 4)
            self.assertTrue(all(t['blendOnMount'] for t in report['states']))
            self.assertEqual({t['action'] for t in report['states']}, {'ribbon', 'button'})
            self.assertEqual({t['rigidViewDrift'] for t in report['states']}, {3.5})
            with self.assertRaises(FileExistsError):
                run(item)
