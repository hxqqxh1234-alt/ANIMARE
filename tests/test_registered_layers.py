"""Exercise the project CLI against a temporary, non-square two-layer control."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from PIL import Image

TOOL = Path(__file__).resolve().parents[1] / '.agents/skills/animare/scripts/check_layers.py'


def write_png(path, size, color):
    Image.new('RGBA', size, color).save(path)
    return hashlib.sha256(path.read_bytes()).hexdigest()


class Layers(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.parts = []
        for name, x, color in [('底', 0, (10, 20, 30, 255)), ('扣', 1, (50, 60, 70, 255))]:
            png = self.root / (name + '.png')
            self.parts.append(dict(id=name, group='衣', name=name, x=x, y=0, w=2, h=1,
                                   path=png.name, hash=write_png(png, (2, 1), color)))
        self.data = dict(width=3, height=1, origin='top-left', order='bottom-to-top',
                         source=write_png(self.root/'F00.png', (3, 1), 'white'), layers=self.parts)
        self.ref()

    def ref(self, color=(50, 60, 70, 255)):
        image = Image.new('RGBA', (3, 1), color)
        image.putpixel((0, 0), (10, 20, 30, 255))
        image.save(self.root/'Composite.png')

    def run_check(self, status, *opts):
        (self.root/'layout.json').write_text(json.dumps(self.data), encoding='utf8')
        before = {p: p.read_bytes() for p in self.root.iterdir()}
        result = subprocess.run([sys.executable, '-B', '-E', '-s', '-X', 'utf8', TOOL, 'layout.json',
                                 'F00.png', 'Composite.png', *opts], cwd=self.root,
                                capture_output=True, encoding='utf8', timeout=20)
        self.assertEqual(before, {p: p.read_bytes() for p in self.root.iterdir()})
        self.assertEqual(result.returncode, status, result.stderr or result.stdout)
        self.assertNotIn('Traceback', result.stderr)
        if status != 2:
            out = json.loads(result.stdout)
            self.assertEqual(out['passed'], status == 0)
            return out

    def test_valid_then_lost_layer(self):
        self.assertEqual(self.run_check(0)['changedPixels'], 0)
        self.parts.pop()
        self.assertEqual(self.run_check(1)['differenceBox'], [1, 0, 3, 1])

    def test_order_and_shift(self):
        self.parts.reverse()
        self.assertEqual(self.run_check(1)['differenceBox'], [1, 0, 2, 1])
        self.parts.reverse()
        self.parts[1]['x'] = 0
        self.assertEqual(self.run_check(1)['alphaMax'], 255)

    def test_bad_metadata(self):
        for k, value in [('id','底'), ('path','../F00.png'), ('x',2), ('y',-1), ('w',1), ('hash','stale')]:
            with self.subTest(k=k):
                old = self.parts[1][k]
                self.parts[1][k] = value
                self.run_check(2)
                self.parts[1][k] = old
        self.data['source'] = 'wrong'
        self.run_check(2)

    def test_empty_and_missing(self):
        self.parts[1]['hash'] = write_png(self.root/'扣.png', (2, 1), (50, 60, 70, 0))
        self.run_check(2)
        self.parts[1]['path'] = 'missing.png'
        self.run_check(2)

    def test_rounding_is_explicit_rgb_only(self):
        self.ref((51, 60, 70, 255))
        self.assertEqual(self.run_check(1)['premultipliedRGBMax'], 1)
        self.run_check(0, '--allow-rgb-rounding')
        self.ref((52, 60, 70, 255))
        self.run_check(1, '--allow-rgb-rounding')
        self.ref((50, 60, 70, 254))
        self.assertEqual(self.run_check(1, '--allow-rgb-rounding')['alphaMax'], 1)


if __name__ == '__main__':
    unittest.main(verbosity=2)
