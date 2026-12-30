import tempfile
import unittest
from pathlib import Path

import numpy as np
from PIL import Image

from turnrig.bundle import digest
from turnrig.layercheck import audit, drivers, save_regions
from turnrig.model import Plan, write_json, read_json


class InventoryTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.layout = self.root / 'layout.json'
        self.poses = self.root / 'poses.json'
        self.regions = self.root / 'regions.json'
        stack = []
        for part, left, width in [('back', 1, 80), ('cover', 8, 58), ('pin', 24, 14)]:
            Image.new('RGBA', (width, 64), '#f5cbc0').save(self.root/(part+'.png'))
            stack.append(dict(id=part, name=part, image=dict(path=part+'.png', width=width, height=64),
                              rect=dict(left=left, top=1, width=width, height=64)))
        write_json(self.layout, dict(format='psd2live-layout', version=1, canvas=dict(width=82, height=66),
                                    layers=stack, name="Badge"))
        p = Plan('Badge')
        for key in ('turn', 'sway', 'unused', 'blink'):
            p.param(key, -1, 1)
        p.warp('head', ['cover', 'pin'], (0, 0, 82, 66), (1, 1), dict(turn=[-1, 0, 1]),
               lambda x, y, turn: (x+turn*42, y))
        p.warp('hair', ['cover'], (0, 0, 82, 66), (1, 1),
               dict(sway=[-1, 0, 1], unused=[-1, 0, 1], turn=[-1, 0, 1]),
               lambda x, y, sway, unused, turn: (x, y+sway*turn))
        p.opacity(['cover'], 'blink', [(-1, 0), (0, 1), (1, 1)])
        write_json(self.poses, p.spec)
        self.spec = p.spec
        self.inventory = dict(schema=1, canvas=[82, 66], roles={
            'base': dict(layer='back', masks=['rebuilt'], mustIgnore=['turn']),
            'head': dict(layer='cover', above=['back'], mustMove=['turn', 'sway']),
            'metal': dict(layer='pin', above=['cover'], probes=[[12, 8, 0, 0], [24, 8, 252, 255]],
                          area=[800, 1000], mustMove=['turn'], mustIgnore=['sway', 'unused'],
                          shape=dict(axes=['turn', 'sway'], reviewStretch=1.1, reviewBend=.02))
        }, exposures={'gap': dict(target='base', box=[10, 5, 50, 52], proof=['rebuilt'],
                                  covers={'head': [0, 42, 0, 0]}, smooth=dict(radius=1, reviewAbove=.4))})
        self.gap = self.inventory['exposures']['gap']
        self.roles = self.inventory['roles']
        self.masks = {}
        self.register('rebuilt', Image.new('L', (40, 47), 255))

    def register(self, name, image, origin=(10, 5)):
        path = self.root/(name+'.png')
        image.save(path)
        self.masks[name] = dict(path=path.name, sha256=digest(path), origin=origin)
        write_json(self.regions, dict(back=self.masks))

    def inspect(self, **kwargs):
        return audit(self.layout, self.poses, self.inventory, regions=self.regions, **kwargs)

    def test_matches_conditional_motion_and_hidden_surface(self):
        self.assertEqual(drivers(self.spec)['cover'], {'turn', 'sway', 'blink'})
        result = self.inspect(sheets=self.root/'shots')
        self.assertTrue(result['passed'])
        self.assertEqual(len(result['roles']['metal']['shape']['samples']), 9)
        self.assertFalse(result['review'])
        row = result['exposures']['gap']
        self.assertEqual((row['pixels'], row['holes'], row['unaccounted']), (1880, 0, 0))
        self.assertTrue((self.root/'shots'/row['sheet']).is_file())
        self.assertLess(row['smooth']['result']['rms'], .001)
        with self.assertRaises(FileExistsError):
            self.inspect(sheets=self.root/'shots')

    def test_merging_or_swapping_is_detected(self):
        self.roles['head']['mustMove'].append('blink')
        self.assertIn("missing motion", str(self.inspect()['issues']))
        self.roles['metal']['layer'] = 'cover'
        self.roles['tail'] = {'layer': 'absent'}
        self.roles['head'].update(clip='back', mustMove=['unused'])
        errors = str(self.inspect()['issues'])
        for problem in ('combined', 'missing layer', 'unexpected motion', 'alpha area', 'alpha 255',
                        'expected clip', 'missing motion', 'must sit above'):
            self.assertIn(problem, errors)

    def test_hole_and_unaccounted_are_independent(self):
        self.register('rebuilt', Image.new('L', (39, 47), 255))
        path = self.root/'back.png'
        with Image.open(path) as img:
            a = img.copy()
        a.putpixel((15, 18), (0, 0, 0, 0))
        a.save(path)
        data = self.inspect()
        self.assertFalse(data['passed'])
        row = data['exposures']['gap']
        self.assertEqual((row['holes'], row['unaccounted']), (1, 47))
        # Independent intended material excludes the final column, not the hole.
        self.register('intended', Image.new('L', (39, 47), 255))
        self.roles['base']['masks'].append('intended')
        self.gap['footprint'] = 'intended'
        row = self.inspect()['exposures']['gap']
        self.assertEqual((row['holes'], row['unaccounted']), (1, 0))
        self.gap['proof'].append('intended')
        with self.assertRaises(ValueError):
            self.inspect()

    def test_corruption_or_misregistration_is_fatal(self):
        Image.new('L', (40, 47), 1).save(self.root/'rebuilt.png')
        with self.assertRaisesRegex(ValueError, 'fingerprint'):
            self.inspect()
        self.register('rebuilt', Image.new('L', (40, 47), 255), (48, 20))
        with self.assertRaisesRegex(ValueError, 'misaligned'):
            self.inspect()
        self.register('rebuilt', Image.new('L', (40, 47), 0))
        with self.assertRaisesRegex(ValueError, 'empty'):
            self.inspect()

    def test_record_tight_evidence_in_canvas_units(self):
        data = np.pad(np.full((47, 40), 200, np.uint8), ((2, 4), (2, 7)))
        self.regions = save_regions(self.root/'proof', {'back': {'rebuilt': (data, (8, 3))}})
        saved = read_json(self.regions)['back']['rebuilt']
        self.assertEqual(saved['origin'], [10, 5])
        with Image.open(self.regions.parent/saved['path']) as im:
            self.assertEqual(im.size, (40, 47))
        self.assertTrue(self.inspect()['passed'])
        with self.assertRaises(FileExistsError):
            save_regions(self.root/'proof', {'back': {'rebuilt': (data, (8, 3))}})

    def test_zero_motion_and_missing_proof_do_not_certify(self):
        self.gap['covers']['head'] = [0]*4
        self.gap['guard'] = 3
        data = self.inspect()
        self.assertEqual(data['exposures']['gap']['pixels'], 0)
        self.assertIn('no exposure', str(data['review']))
        self.assertIsNone(data['exposures']['gap']['smooth']['result'])
        # A crop must include real context at all four edges, even with motion.
        self.gap.update(box=[24, 22, 40, 46], covers={'head': [-2, 3, -5, 2]})
        self.assertEqual(self.inspect()['exposures']['gap']['pixels'], 0)
        self.gap['covers']['head'] = [-58, 0, 0, 0]
        self.gap.pop('proof')
        data = self.inspect()
        self.assertIsNone(data['exposures']['gap']['unaccounted'])
        self.assertIn('no repair evidence', str(data['review']))

    def test_texture_warning_is_not_a_transparency_failure(self):
        a = np.full((64, 80, 4), 255, np.uint8)
        a[::3, :, :3] = 100
        Image.fromarray(a).save(self.root/'back.png')
        data = self.inspect()
        self.assertTrue(data['passed'])
        self.assertIn('texture above', str(data['review']))
        self.gap.pop('smooth')
        self.assertFalse(self.inspect()['review'])

    def test_invalid_plans(self):
        for key, bad in [('box', [-1, 1, 4, 5]), ('covers', {'head': [2, 5, 0, 0]}),
                         ('covers', {'none': [0]*4}), ('guard', -1), ('smooth', {}),
                         ('proof', ['other']), ('footprint', 'rebuilt'), ('cover', 1)]:
            with self.subTest(key=key), self.assertRaises(ValueError):
                self.inventory['exposures']['gap'] = {**self.gap, key: bad}
                self.inspect()
