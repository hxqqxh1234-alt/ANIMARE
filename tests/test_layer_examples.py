"""The downloadable examples must be reconstructible from geometry alone."""
from base64 import b64decode
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory
import unittest
from xml.etree import ElementTree

from tools import split_example, strand_example
from turnrig.split_board import write_board
from turnrig.split_plan import read


def embedded(page, name):
    node = re.search(r'<script type="application/json" id="'+name+r'">(.*?)</script>', page, re.S)
    return json.loads(node.group(1))


class LayerExamples(unittest.TestCase):
    def test_embedded_demo_contains_only_the_generated_report_and_its_pngs(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)/'sample'
            split_example.example(root, standalone=True)
            page = (root/'preview.html').read_text('utf8')
            report = read(root/'review/report.json')
            self.assertEqual(embedded(page, 'data'), report)
            assets = embedded(page, 'assets')
            images = {p.relative_to(root/'review').as_posix(): p for p in (root/'review').rglob('*.png')}
            self.assertEqual(assets.keys(), images.keys())
            for name, path in images.items():
                header, data = assets[name].split(',', 1)
                self.assertEqual(header, 'data:image/png;base64')
                self.assertEqual(b64decode(data, validate=True), path.read_bytes())
            figure = ElementTree.parse(root/'comparison.svg')
            self.assertEqual(len(figure.findall('.//{*}image')), 0)
            self.assertIn('Δ 60 px', ''.join(figure.getroot().itertext()))
            self.assertEqual(report['status'], 'review')
            self.assertEqual(report['blockers'], [])
            for stage in ('current', 'previous'):
                self.assertEqual(report['neutral'][stage]['pixels'], 0)
            poses = report['actions']['Buckle']['poses']
            self.assertEqual([poses[k]['delta']['changed'] for k in ('P', 'N', 'off')], [60, 36, 156])
            self.assertEqual(report['actions']['Stud']['poses']['N']['delta']['changed'], 1)
            with self.assertRaises(FileExistsError):
                split_example.example(root, standalone=True)

    def test_user_labels_are_plain_data(self):
        with TemporaryDirectory() as temp:
            folder = Path(temp)
            payload = {'label': 'Gold & blue </script> 金線 <b>sample</b>'}
            write_board(folder, payload)
            page = (folder/'index.html').read_text('utf8')
            self.assertNotIn('<b>sample</b>', page)
            self.assertEqual(embedded(page, 'data'), payload)
            self.assertEqual(embedded(page, 'assets'), {})

    def test_colour_attachment_and_depth_are_separate_questions(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)/'ribbons'
            strand_example.example(root)
            self.assertEqual(read(root/'review/report.json')['neutral']['current']['pixels'], 0)
            cue = read(root/'roots/report.json')['conflicts'][0]
            self.assertEqual((cue['current'], cue['inspect']), ('Outer', 'Inner'))
            self.assertEqual(cue['largest'], [{'box': [96, 48, 108, 132], 'pixels': 12*84}])
            link = read(root/'contact.json')['links']['ribbon']
            self.assertEqual((link['slips'], len(link['states'])), (4, 6))
            trial = read(root/'depth.json')['trials'][0]
            self.assertIsNone(trial['rest'])
            self.assertEqual(trial['tested'], 12)
            self.assertEqual([(s['action'], s['pose'], s['pixels']) for s in trial['changes']],
                             [('Outer', 'P', 660), ('Inner', 'P', 220), ('Cross', 'P', 2200)])
