import heapq
from itertools import product
import json
from pathlib import Path
import tempfile
import unittest

import numpy as np
from PIL import Image

from turnrig.bundle import digest
from turnrig.split_plan import plan_actions
from turnrig.strand_motion import LEVELS, _cost, predict, review, separating, visible


def paths(image, valid, seeds):
    """Independent minimax Dijkstra, then quantize to the tested levels."""
    best = np.full(valid.shape, 256, int)
    q = []
    for x, y in seeds:
        best[y, x] = 0
        heapq.heappush(q, (0, x, y))
    pix = image.astype(int)
    while q:
        value, x, y = heapq.heappop(q)
        if best[y, x] != value:
            continue
        for i, j in ((x-1, y), (x+1, y), (x, y-1), (x, y+1)):
            if not (0 <= j < valid.shape[0] and 0 <= i < valid.shape[1] and valid[j, i]):
                continue
            cost = max(value, max(abs(pix[j, i]-pix[y, x])))
            if cost < best[j, i]:
                best[j, i] = cost
                heapq.heappush(q, (cost, i, j))
    return np.array([*LEVELS, 255])[np.searchsorted(LEVELS, best)]


class StrandTest(unittest.TestCase):
    def test_path_cost_and_channel_order(self):
        gen = np.random.default_rng(393)
        for _ in range(12):
            img = gen.integers(0, 62, (15, 18, 3), dtype=np.uint8)
            before = img.copy()
            valid = gen.random((15, 18)) > .2
            seeds = [(1, 1), (8, 13), (12, 2)]
            for x, y in seeds:
                valid[y, x] = True
            np.testing.assert_array_equal(_cost(img, valid, seeds), paths(img, valid, seeds))
            np.testing.assert_array_equal(img, before)

    def test_gradients_shared_pigment_and_air(self):
        rgb = np.zeros((13, 40, 3), np.uint8)
        rgb[:, :, 1] = np.arange(40)*4
        a = [[[6, 5]], [[33, 5]]]
        ok = np.ones(rgb.shape[:2], bool)
        self.assertFalse(predict(rgb, ok, a).any())  # both have an equally easy path
        ok[:, 20] = False
        ok[6, 20] = True
        self.assertFalse(predict(rgb, ok, a).any())  # dispute at a thin bridge
        ok[6, 20] = False
        p = predict(rgb, ok, a)
        self.assertEqual((p[6, 16], p[6, 20], p[6, 24]), (1, 0, 2))
        ok[:, 11] = False
        self.assertEqual(predict(rgb, ok, a)[6, 16], 0)  # no visible root in this panel

    def test_disk_decisions_hold_for_every_anchor_choice(self):
        # Includes two distant anchors for a single role and a thin highlight.
        rgb = np.full((14, 30, 3), 200, np.uint8)
        rgb[:, :9] = 50
        rgb[:, 17:] = 10
        rgb[3, 4] = 162
        anchors = [[(4, 4), (6, 9)], [(24, 4)]]
        valid = np.ones(rgb.shape[:2], bool)
        safe = predict(rgb, valid, [[list(p) for p in group] for group in anchors], 1)
        self.assertTrue(np.all(safe[6, [5, 13, 23]] == (1, 0, 2)))
        choices = [[[x+i, y+j] for i, j in ((0, 0), (-1, 0), (1, 0), (0, -1), (0, 1))]
                   for group in anchors for x, y in group]
        for a, b, c in product(*choices):
            p = predict(rgb, valid, [[a, b], [c]])
            self.assertFalse(((safe > 0) & (safe != p)).any())

    def test_reject_bad_or_ambiguous_anchors(self):
        img = np.zeros((15, 20, 3), np.uint8)
        valid = np.ones(img.shape[:2], bool)
        for a, b in [([1, 2], [9, 8]), ([4, 5], [4, 7]), ([-4, 5], [9, 2]),
                     ([True, 4], [5, 8]), ([11, 9], [12, 9])]:
            with self.assertRaises(ValueError):
                predict(img, valid, [[a], [b]], 1)
        with self.assertRaises(ValueError):
            predict(img, valid, [[[4, 5]], [[9, 9]]], -1)

    def test_relative_displacement_and_shared_switch(self):
        tests = plan_actions(dict(format='animare.split/1', canvas=[200, 100],
                                  actions=dict(root=dict(shift=[12, -8], followers=['lock']),
                                               tail=dict(shift=[12, -8]), shade=dict(shift=None)),
                                  together=dict(both=['root', 'tail'])))
        self.assertEqual(separating(tests, 'root', 'lock', [1, 1]), dict(move=[], withdraw=[]))
        moves = separating(tests, 'root', 'tail', [.25, .5])
        self.assertEqual(moves['withdraw'], ['root', 'tail'])
        self.assertEqual(moves['move'], [dict(action=k, viewTravel=5) for k in ['root', 'tail']])
        self.assertEqual(separating(tests, 'root', 'shade', [1, 1])['withdraw'], ['root', 'shade', 'both'])

    def test_near_opaque_needs_identical_source_and_no_other_contributor(self):
        class Stack:
            roles = {'r': ['hair']}
            def _pieces(self, area, shifts):
                for k, a in [('body', [0, 0, 1, 0, 0, 0, 0, 0]),
                             ('hair', [250, 249, 254, 254, 253, 255, 255, 255]),
                             ('fog',  [0, 0, 0, 0, 1, 0, 1, 0])]:
                    tile = np.zeros((1, len(a), 4), np.uint8)
                    tile[0, :, 3] = a
                    yield k, (0, 0), Image.fromarray(tile), Image.fromarray(tile[..., 3])
        flat = np.zeros((1, 8, 4), np.uint8)
        flat[0, :, 3] = [250, 249, 254, 254, 253, 255, 255, 254]
        flat[0, 3, 2] = 1
        mask = visible(Stack(), [0, 0, 8, 1], ['r'], flat)
        np.testing.assert_array_equal(mask, [[1, 0, 0, 0, 0, 1, 0, 0]])

    def test_review_rejects_colour_contamination_and_honours_barrier(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            def cfg(name, value):
                p = folder/name
                p.write_text(json.dumps(value), encoding='utf-8')
                return p
            src = np.full((22, 40, 4), 255, np.uint8)
            src[:, :20, :3] = 36
            src[:, 20:, :3] = 128
            source = folder/'input.png'
            Image.fromarray(src).save(source)
            layers = []
            def layer(name, x, w, alpha=255):
                p = folder/(name+'.png')
                part = src[:, x:x+w].copy()
                part[:, :, 3] = alpha
                Image.fromarray(part).save(p)
                layers.append(dict(id=name, path=p.name, x=x, y=0, w=w, h=22, hash=digest(p)))
            layer('A', 0, 25)
            layer('B', 25, 15)
            layer('fog', 21, 1, 1)
            plan = cfg('plan', dict(format='animare.split/1', canvas=[40, 22],
                                    actions=dict(A=dict(shift=[1, 0]), B=dict(shift=[-3, 1]))))
            layout = cfg('layout', dict(source=digest(source), width=40, height=22,
                                        origin='top-left', order='bottom-to-top', layers=layers))
            config = cfg('guides', dict(box=[1, 1, 39, 21], anchors=dict(A=[[10, 10]], B=[[30, 10]])))
            a = review(source, plan, layout, config, folder/'before')
            self.assertEqual(a['flagged'], 2*18)
            self.assertEqual(a['conflicts'][0]['largest'][0]['box'], [23, 2, 25, 20])
            barrier = folder/'stop.png'
            line = np.zeros((20, 38), np.uint8)
            line[:, 24] = 255
            Image.fromarray(line).save(barrier)
            b = review(source, plan, layout, config, folder/'after', barrier=barrier)
            self.assertEqual(b['flagged'], 0)
            with self.assertRaises(FileExistsError):
                review(source, plan, layout, config, folder/'before')
            self.assertEqual(digest(source), a['files']['source'])
