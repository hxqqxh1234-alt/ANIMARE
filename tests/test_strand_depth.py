import json
from pathlib import Path
import tempfile
import unittest

import numpy as np
from PIL import Image

from turnrig.bundle import digest
from turnrig.split_plan import plan_actions
from turnrig.split_stack import Sheet
from turnrig.strand_depth import review, trial


class DepthTests(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.root = Path(d.name)
        self.source = self.root/'ref.png'
        self.size = (16, 9)
        Image.new('RGBA', self.size).save(self.source)
        self.plan = dict(format='animare.split/1', canvas=list(self.size),
                         actions={'knot': {'shift': [5, 0]}, 'tail': {'shift': [-6, 0]},
                                  'window': {'shift': None}}, together={'all': ['knot', 'tail']})
        self.actor = {'tail': ['root', 'tip']}
        self.layers = []
        for key, l, t, w, h, rgba in [
                ('root', 2, 2, 4, 4, (228, 31, 52, 255)),
                ('knot', 2, 2, 5, 4, (22, 151, 82, 128)),
                ('tip', 12, 3, 4, 4, (20, 112, 241, 255)),
                ('window', 2, 2, 4, 4, (100, 100, 100, 255))]:
            img = Image.new('RGBA', (w, h), rgba)
            if key == 'tip':
                img.putpixel((0, 0), (239, 11, 35, 0))
            path = self.root/(key+'.png')
            img.save(path)
            self.layers.append(dict(id=key, path=path.name, x=l, y=t, w=w, h=h, hash=digest(path)))
        self.layout = self.cfg('layout', dict(width=16, height=9, source=digest(self.source),
                               origin='top-left', order='bottom-to-top', layers=self.layers))
        self.motion = self.cfg('plan', self.plan)
        self.mapping = self.cfg('roles', dict(roles=self.actor))
        self.sheet = Sheet(self.layout, self.plan, digest(self.source), self.mapping)
        self.actions = plan_actions(self.plan)

    def cfg(self, name, item):
        p = self.root/name
        p.write_text(json.dumps(item), encoding='utf-8')
        return p

    def test_rest_can_conceal_wrong_z(self):
        t = trial(self.sheet, self.actions, 'root', 'tip')
        self.assertIsNone(t['rest'])
        self.assertEqual(t['crossed'], ['knot'])
        self.assertFalse(t['indistinguishable'])
        self.assertEqual(t['tested'], 10)
        self.assertEqual([(v['action'], v['pose'], v['pixels']) for v in t['changes']],
                         [('window', 'off', 16)])

    def test_distant_cutout_only_collides_under_motion(self):
        t = trial(self.sheet, self.actions, 'tip', 'knot')
        self.assertIsNone(t['rest'])
        self.assertTrue(any(x['pose'] == 'P' and x['action'] == 'tail' for x in t['changes']))
        self.assertTrue(trial(self.sheet, self.actions, 'tip', 'window')['indistinguishable'])

    def test_against_full_canvas(self):
        s = self.sheet
        def draw(keys, offsets):
            out = Image.new('RGBA', self.size)
            for k in keys:
                shift = offsets.get(k, (0, 0))
                if shift is None:
                    continue
                x, y = s.rect[k][:2]
                out.alpha_composite(s.tiles[k], (x+shift[0], y+shift[1]))
            return np.asarray(out.convert('RGBa')).astype(int)

        for part in s.keys:
            for before in [None, *s.keys]:
                if part == before:
                    continue
                seq = [k for k in s.keys if k != part]
                seq.insert(seq.index(before) if before else len(seq), part)
                actual = trial(s, self.actions, part, before)
                changed = {(r['action'], r['pose']): r for r in actual['changes']}
                for name, test in [(None, {'move': {}, 'poses': ['rest']}), *self.actions.items()]:
                    for pose in test['poses']:
                        shifts = {k: None if m is None or pose == 'off' else
                                  [v if pose == 'P' else -v for v in m] for k, m in s.positions(test).items()}
                        z = np.abs(draw(s.keys, shifts)-draw(seq, shifts)).max(axis=2)
                        row = changed.get((name, pose)) if name else actual['rest']
                        if not z.any():
                            self.assertIsNone(row)
                        else:
                            y, x = np.nonzero(z)
                            self.assertEqual([row['pixels'], row['peak'], row['box']],
                                             [len(x), z.max(), [x.min(), y.min(), x.max()+1, y.max()+1]])
        self.assertEqual(s.keys, ['root', 'knot', 'tip', 'window'])

    def test_scope_inputs_and_no_overwrite(self):
        def run(config):
            return review(self.source, self.motion, self.layout, self.cfg('trials', config),
                          self.root/'result', mapping=self.mapping)
        for bad in [{}, {'root': 'knot'}, {'root': ['root']}, {'absent': [None]},
                    {'root': ['knot', 'knot']}, {'root': [{}]}, {'root': ['absent']}]:
            with self.assertRaises(ValueError):
                run(bad)
        result = run({'root': [None, 'knot']})
        self.assertEqual(result, json.loads((self.root/'result').read_bytes()))
        with self.assertRaises(FileExistsError):
            run({'tip': [None]})
        self.sheet.clips = {'tip': 'knot'}
        with self.assertRaises(ValueError):
            trial(self.sheet, self.actions, 'tip', None)
