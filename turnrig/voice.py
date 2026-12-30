"""Offline speech cues for one speaker. Requires a take and five isolated vowel references."""
from __future__ import annotations

import argparse
from copy import deepcopy
from itertools import product
from pathlib import Path
from tempfile import TemporaryDirectory
import wave

import numpy as np

from .model import read_json, require, write_json
from .motion import motion

SAMPLE, RATE = 22050, 30
STRIDE = SAMPLE // RATE
VOWELS = 'AIUEO'
LEVEL = 'ParamVoiceLevel'
CHANNELS = [LEVEL] + ['ParamVowel' + k for k in VOWELS]


def load_wave(path):
    with wave.open(str(path), 'rb') as f:
        require((f.getframerate(), f.getnchannels(), f.getsampwidth()) == (SAMPLE, 1, 2),
                'Expected 22050 Hz mono PCM16')
        count = f.getnframes()
        data = f.readframes(count)
        require(count and len(data) == 2 * count, 'Empty or incomplete WAV file')
        return np.frombuffer(data, dtype='<i2').astype(float) / 32768


def features(pcm):
    """Centered frames. Include an endpoint so the clip covers the last partial frame."""
    pcm = np.asarray(pcm, dtype=float)
    require(pcm.ndim == 1 and pcm.size and np.isfinite(pcm).all(), 'Expected a finite mono signal')
    size = 1324
    half = size // 2
    padded = np.pad(pcm, (half, half + (-len(pcm)) % STRIDE))
    frames = np.lib.stride_tricks.sliding_window_view(padded, size)[::STRIDE]
    rms = np.empty(len(frames))
    freq = np.fft.rfftfreq(2048, 1 / SAMPLE)
    bands = [130, 310, 480, 660, 850, 1040, 1250, 1470, 1700, 1970, 2290, 2640, 3020, 3500, 4100]
    filters = np.array([np.maximum(0, np.minimum((freq-l)/(m-l), (h-freq)/(h-m)))
                        for l,m,h in zip(bands, bands[1:], bands[2:])])
    # Bound the size of FFT work arrays on a long take.
    power = np.empty((len(frames), len(filters)))
    voiced = np.empty(len(frames))
    window = np.hanning(size)
    for start in range(0, len(frames), 512):
        batch = slice(start, start + 512)
        rms[batch] = np.sqrt(np.mean(frames[batch]**2, axis=1))
        energy = np.abs(np.fft.rfft(frames[batch] * window, 2048))**2
        power[batch] = energy @ filters.T
        voiced[batch] = energy[:, freq < 3500].sum(axis=1) / np.maximum(1.e-7, energy.sum(axis=1))
    compressed = np.log(power + np.maximum(1.e-7, .002 * power.max(axis=1, keepdims=True)))
    centered = compressed - compressed.mean(axis=1, keepdims=True)
    unit = centered / np.maximum(1.e-6, np.linalg.norm(centered, axis=1, keepdims=True))
    return rms, unit, voiced


def reference(folder):
    basis = []
    for k in VOWELS:
        rms, spec, _ = features(load_wave(Path(folder) / (k + '.wav')))
        require(rms.max() > .004, f'{k}.wav is too quiet for a vowel reference')
        vector = spec[rms > .5 * rms.max()].mean(axis=0)
        norm = np.linalg.norm(vector)
        require(norm > 1.e-6, f'{k}.wav has no stable spectral profile')
        basis.append(vector / norm)
    return np.stack(basis)


def analyze(pcm, basis):
    """Estimate broad spectral affinities. No word, phoneme or language recognition."""
    rms, unit, voiced = features(pcm)
    basis = np.asarray(basis, dtype=float)
    require(basis.shape == (5, unit.shape[1]) and np.isfinite(basis).all()
            and np.allclose(np.linalg.norm(basis, axis=1), 1.), 'Expected five normalized vowel references')
    high = max(.04, float(np.quantile(rms, .967)))
    loud = np.clip((rms - .004) / (high - .004), 0, 1)**.65

    def smooth(x, weights):
        return np.convolve(np.pad(x, 1), weights, mode='valid')

    level = np.minimum(.91, smooth(loud, [.16, .63, .21]))
    scores = unit @ basis.T
    w = np.exp((scores - 1) * 10)
    trust = np.clip((scores.max(axis=1) - .36) / .36, 0, 1) * np.clip(voiced * 1.6 - .6, 0, 1)
    weight = w / w.sum(axis=1, keepdims=True) * (np.minimum(1, loud * 2.7) * trust)[:, None]
    weight = np.stack([smooth(v, [.18, .64, .18]) for v in weight.T], axis=1)
    gate = level < .045
    level[gate] = 0
    weight[gate] = 0
    return [dict(zip(CHANNELS, [round(float(x), 5) for x in (a, *b)], strict=True))
            for a, b in zip(level, weight, strict=True)]


def dual_aperture(warp, mouth='ParamMouthOpenY', voice=LEVEL):
    """Extend an existing [0,1] mouth grid without giving the voice track ownership of live input."""
    require(mouth and voice and mouth != voice and warp['kind'] == 'warp', 'Use two distinct inputs on a warp')
    forms = warp['forms']
    require(len(forms) >= 2 and all(set(f['key']) == {mouth} for f in forms),
            'Start with a one-axis aperture control')
    forms = sorted(forms, key=lambda f: f['key'][mouth])
    keys = [f['key'][mouth] for f in forms]
    require(keys[0] == 0 and keys[-1] == 1 and all(a < b for a,b in zip(keys,keys[1:])),
            'Use distinct keyforms covering the normalized aperture from 0 to 1')
    values = np.asarray([f['offsets'] for f in forms], dtype=float)
    require(values.shape == (len(keys), (warp['cols']+1)*(warp['rows']+1), 2)
            and np.isfinite(values).all(), 'Invalid aperture offsets')

    def at(value):
        if value in keys:
            return deepcopy(forms[keys.index(value)]['offsets'])
        i = np.searchsorted(keys, value)
        t = (value - keys[i-1]) / (keys[i] - keys[i-1])
        return np.round((1-t)*values[i-1] + t*values[i], 6).tolist()

    result = deepcopy(warp)
    result['forms'] = [dict(key={mouth:a, voice:b},
                            offsets=at(max(a,b) + .12*min(a,b)*(1-max(a,b))))
                       for a,b in product(keys, repeat=2)]
    return result


def convert(take, refs, output):
    output = Path(output)
    require(output.name.lower().endswith('.motion3.json'), 'Choose a new *.motion3.json file')
    rows = analyze(load_wave(take), reference(refs))
    spec = {k:dict(min=0, max=1) for k in CHANNELS}
    clip = motion(rows, RATE, spec)
    with TemporaryDirectory() as d:
        staged = Path(d) / 'voice.motion3.json'
        write_json(staged, clip)
        require(read_json(staged) == clip, 'Motion changed during serialization')
        output.parent.mkdir(parents=True, exist_ok=True)
        with output.open('xb') as stream:
            stream.write(staged.read_bytes())
    return len(rows)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('take', type=Path)
    parser.add_argument('references', type=Path, help='Folder with A.wav I.wav U.wav E.wav O.wav')
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    try:
        print(convert(args.take, args.references, args.output), 'samples per channel at', RATE, 'Hz')
    except (OSError, ValueError, EOFError, wave.Error) as exc:
        parser.error(str(exc))
