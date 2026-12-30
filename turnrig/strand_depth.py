"""Test a proposed change of drawing depth without changing the motion controller.

Each trial moves one existing cutout. Compare against the current stack, never
assume an identical composite at rest establishes the order at a crossing.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
from PIL import Image

from .bundle import digest
from .model import require
from .split_plan import plan_actions, read
from .split_stack import Sheet


def _states(sheet, tests):
    yield None, 'rest', {}
    for name, test in tests.items():
        moves = sheet.positions(test)
        for pose in test['poses']:
            sign = 1 if pose == 'P' else -1
            shifts = {k: None if d is None or pose == 'off' else (d[0]*sign, d[1]*sign)
                      for k, d in moves.items()}
            yield name, pose, shifts


def _bounds(sheet, part, shifts):
    d = shifts.get(part, (0, 0))
    if d is None:
        return None
    l, t, r, b = sheet.rect[part]
    w, h = sheet.size
    l, t = max(0, l+d[0]), max(0, t+d[1])
    r, b = min(w, r+d[0]), min(h, b+d[1])
    return (l, t, r, b) if l < r and t < b else None


def _difference(sheet, part, crossed, order, shifts):
    box = _bounds(sheet, part, shifts)
    if box is None:
        return None
    l, t, r, b = box
    tiles = {k: (tile, xy) for k, xy, tile, _ in sheet._pieces(box, shifts)}
    if crossed.isdisjoint(tiles):
        return None

    def render(keys):
        image = Image.new('RGBA', (r-l, b-t))
        for k in keys:
            if k in tiles:
                image.alpha_composite(*tiles[k])
        return image.convert('RGBa')

    a, z = render(sheet.keys), render(order)
    if a.tobytes() == z.tobytes():
        return None
    # Changed alpha or premultiplied colour. Fully transparent RGB cannot trigger this.
    delta = np.abs(np.asarray(a).astype(np.int16)-np.asarray(z)).max(axis=2)
    y, x = np.nonzero(delta)
    return dict(pixels=int(y.size), peak=int(delta.max()),
                box=[int(x.min())+l, int(y.min())+t, int(x.max())+l+1, int(y.max())+t+1])


def trial(sheet, tests, part, before):
    """Place part immediately below before in bottom-to-top order. None means top."""
    require(not sheet.clips, 'depth trials require normal layers without clipping')
    require(isinstance(part, str) and part in sheet.index and part != before and
            (before is None or isinstance(before, str) and before in sheet.index),
            'expected existing part and different destination layer or null')
    order = list(sheet.keys)
    i = order.index(part)
    order.pop(i)
    j = len(order) if before is None else order.index(before)
    crossed = order[min(i, j):max(i, j)]
    order.insert(j, part)
    rest = None
    count, changed = 0, []
    crossing = set(crossed)
    for name, pose, shifts in _states(sheet, tests):
        diff = _difference(sheet, part, crossing, order, shifts) if crossed else None
        if name is None:
            rest = diff
        else:
            count += 1
            if diff:
                changed.append(dict(action=name, pose=pose, **diff))
    return dict(part=part, before=before, crossed=crossed, rest=rest,
                tested=count, changes=changed, indistinguishable=rest is None and not changed)


def review(source, plan, layout, config, output, *, mapping=None):
    p, spec = read(plan), read(config)
    tests = plan_actions(p)
    require(isinstance(spec, dict) and spec, 'provide layer names and candidate depths')
    sheet = Sheet(layout, p, digest(source), mapping, flat_only=True)
    rows = []
    for part, targets in spec.items():
        require(isinstance(targets, list) and targets and
                all(k is None or isinstance(k, str) for k in targets) and len(set(targets)) == len(targets),
                f'{part}: expected distinct destination layers or null')
        rows.extend(trial(sheet, tests, part, before) for before in targets)
    result = dict(files=sheet.files, plan=digest(plan), config=digest(config), trials=rows)
    with Path(output).open('x', encoding='utf-8') as f:
        json.dump(result, f, ensure_ascii=False, indent=2)
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ('source', 'plan', 'layout', 'config', 'output'):
        parser.add_argument(key, type=Path)
    parser.add_argument('--mapping', type=Path)
    for row in review(**vars(parser.parse_args()))['trials']:
        print(row['part'], 'before', row['before'], 'rest', (row['rest'] or {}).get('pixels', 0),
              'changed states', len(row['changes']), '/', row['tested'])
