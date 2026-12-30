"""Deterministic broad-band noise, no speech material required."""
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
import wave

import numpy as np

from turnrig import voice
from turnrig.model import read_json


def save(path, samples, rate=voice.SAMPLE):
    with wave.open(str(path), 'wb') as stream:
        stream.setparams((1, 2, rate, 0, 'NONE', 'NONE'))
        stream.writeframes(np.asarray(samples, '<i2').tobytes())


def reference_files(folder):
    rng = np.random.default_rng(719)
    for k, low in zip(voice.VOWELS, (280, 760, 1200, 1800, 2700)):
        n = 12*voice.STRIDE
        bins = np.fft.rfftfreq(n, 1/voice.SAMPLE)
        spectrum = np.fft.rfft(rng.normal(size=n))
        spectrum[(bins < low) | (bins > low+180)] = 0
        save(folder/(k+'.wav'), np.fft.irfft(spectrum)*24000)


class VoiceTests(unittest.TestCase):
    def test_silence_short_take_and_batch_boundary(self):
        for count in (1, voice.STRIDE, voice.STRIDE+7, 512*voice.STRIDE):
            rows = voice.analyze(np.zeros(count), np.eye(5, 13))
            self.assertEqual(len(rows), 1+(count+voice.STRIDE-1)//voice.STRIDE)
            self.assertEqual(rows, [dict.fromkeys(voice.CHANNELS, 0)]*len(rows))
        for bad in ([], [float('nan')], [[0.0]]):
            with self.assertRaises(ValueError):
                voice.features(bad)
        for bad in (np.ones((5,13)), np.zeros((4,13)), np.full((5,13), np.nan)):
            with self.assertRaises(ValueError):
                voice.analyze([0], bad)

    def test_reference_and_motion(self):
        with TemporaryDirectory() as d:
            root = Path(d)
            reference_files(root)
            basis = voice.reference(root)
            for k in voice.VOWELS:
                data = voice.load_wave(root/(k+'.wav'))
                rows = voice.analyze(data, basis)
                self.assertEqual(len(rows), 13)
                self.assertGreater(rows[6]['ParamVowel'+k], .8)
                self.assertGreater(rows[6][voice.LEVEL], .4)
                self.assertTrue(all(sum(frame[c] for c in voice.CHANNELS[1:]) <= 1.00003 for frame in rows))
            clip = root/'result/take.motion3.json'
            source = root/'U.wav'
            self.assertEqual(voice.convert(source, root, clip), 13)
            motion = read_json(clip)
            self.assertEqual(motion['Meta']['Fps'], 30)
            self.assertAlmostEqual(motion['Meta']['Duration'], .4)
            self.assertEqual([c['Id'] for c in motion['Curves']], voice.CHANNELS)
            self.assertNotIn('ParamMouthOpenY', clip.read_text())
            saved = clip.read_bytes()
            with self.assertRaises(FileExistsError):
                voice.convert(source, root, clip)
            self.assertEqual(saved, clip.read_bytes())
            with self.assertRaises(ValueError):
                voice.convert(source, root, root/'take.json')

    def test_bad_wav(self):
        with TemporaryDirectory() as d:
            root = Path(d)
            path = root/'A.wav'
            save(path, [], 22050)
            with self.assertRaises(ValueError):
                voice.load_wave(path)
            save(path, [200], 44100)
            with self.assertRaises(ValueError):
                voice.load_wave(path)
            save(path, [0]*64)
            with self.assertRaisesRegex(ValueError, 'too quiet'):
                voice.reference(root)
            path.write_bytes(path.read_bytes()[:-4])
            with self.assertRaisesRegex(ValueError, 'incomplete'):
                voice.load_wave(path)

    def test_joint_aperture_preserves_both_edges(self):
        warp = dict(kind='warp', cols=1, rows=1, forms=[
            dict(key={'open':v}, offsets=[[v, -v] for _ in range(4)]) for v in (0, .5, 1)])
        original = deepcopy(warp)
        table = voice.dual_aperture(warp, 'open', 'voice')
        self.assertEqual(original, warp)
        rows = {(f['key']['open'],f['key']['voice']):f['offsets'][0][0] for f in table['forms']}
        self.assertEqual(len(rows), 9)
        for v in (0, .5, 1):
            self.assertEqual(rows[0,v], v)
            self.assertEqual(rows[v,0], v)
            self.assertEqual(rows[1,v], 1)
        self.assertAlmostEqual(rows[.5,.5], .53)
        with self.assertRaises(ValueError):
            voice.dual_aperture(warp, 'open', 'open')
        with self.assertRaises(ValueError):
            voice.dual_aperture(table, 'open', 'voice')
        warp['forms'][1]['key']['open'] = 1
        with self.assertRaises(ValueError):
            voice.dual_aperture(warp, 'open', 'voice')
