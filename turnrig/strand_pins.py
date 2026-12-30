"""Test a proposed attachment at the actual cutout, not on the union of nearby layers.

This is a rest-space centreline test for translation plans. The blended
hypothesis is separate from the unchanged rigid cutout benchmark.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np

from .bundle import digest
from .model import require
from .split_plan import names, pair, plan_actions, read
from .split_stack import Sheet


def trajectory(path, release, root, free):
    """Move the root with its mount and fade to full free travel along arc length."""
    points = np.asarray(path, float)
    require(points.ndim == 2 and points.shape[0] >= 2 and points.shape[1] == 2
            and np.isfinite(points).all(), 'need a finite xy path from root to free segment')
    spans = np.linalg.norm(np.diff(points, axis=0), axis=1)
    require(np.all(spans > 0) and type(release) in (int, float)
            and 0 < release <= spans.sum(), 'invalid segment or release distance')
    t = np.minimum(1, np.r_[0, np.cumsum(spans)]/release)
    weight = (t*t*(3-2*t))[:, None]
    fixed, target = np.asarray(root, float), np.asarray(free, float)
    require(fixed.shape == target.shape == (2,) and np.isfinite([fixed, target]).all(),
            'expected finite root and free shifts')
    moved = points + (1-weight)*fixed + weight*target
    ratio = np.linalg.norm(np.diff(moved, axis=0), axis=1)/spans
    # Compare to a chain with a free end. Retain each segment's length
    # and aim it toward the next target. Show the resulting tip offset.
    chain = [moved[0]]
    for i, length in enumerate(spans):
        step = moved[i+1]-chain[-1]
        if np.linalg.norm(step) < 1e-9:
            step = points[i+1]-points[i]
        chain.append(chain[-1]+step*(length/np.linalg.norm(step)))
    return dict(points=moved.tolist(), minStretch=float(ratio.min()), maxStretch=float(ratio.max()),
                chain=np.array(chain).tolist(), tipOffset=(chain[-1]-moved[-1]).tolist())


def test_link(sheet, tests, entry, scale):
    require(isinstance(entry, dict) and set(entry) == {'part', 'driver', 'mount', 'path', 'release'},
            'expected part, driver, mount, path and release distance')
    part, driver, mount = entry['part'], entry['driver'], entry['mount']
    require(driver in sheet.roles and mount in sheet.roles and part in sheet.roles[driver]
            and mount != driver, 'check driver, mount and split-map')
    chain = entry['path']
    require(isinstance(chain, list) and len(chain) >= 2, 'need at least two centreline samples')

    def covered(names, point):
        x, y = point
        if not (0 <= x < sheet.size[0] and 0 <= y < sheet.size[1]):
            return False
        return any(k in names and a.getpixel((0, 0)) >= 128
                   for k, _, _, a in sheet._pieces([x, y, x+1, y+1], {}))

    for p in chain:
        require(covered([part], pair(p, 'sample')), f'{part}: centreline outside member at {p}')
    point = chain[0]
    require(covered(sheet.roles[mount], point), 'pin does not touch its named mount at rest')
    rest = trajectory(chain, entry['release'], [0, 0], [0, 0])
    rows, absent = [], []
    for action, test in tests.items():
        a = test['move'].get(driver, [0, 0])
        b = test['move'].get(mount, [0, 0])
        if a is None or b is None:
            absent.append(action)
            continue
        if a == b:
            continue
        for sign, pose in [(1, 'P'), (-1, 'N')]:
            free = np.multiply(a, sign)
            root = np.multiply(b, sign)
            carried = (np.asarray(point)+free-root).tolist()
            on_canvas = all(0 <= u < size for u, size in zip(np.asarray(point)+free, sheet.size))
            mounted = all(0 <= u < size for u, size in zip(np.asarray(point)+root, sheet.size))
            blend = trajectory(chain, entry['release'], root, free)
            rows.append(dict(action=action, pose=pose, rigidOnMount=on_canvas and covered(sheet.roles[mount], carried),
                             rigidViewDrift=float(np.linalg.norm((free-root)*scale)),
                             chainViewOffset=float(np.linalg.norm(np.multiply(blend['tipOffset'], scale))),
                             blendOnMount=mounted, blend=blend))
    require(any(driver in t['move'] for t in tests.values()), 'missing drive action')
    return dict(part=part, driver=driver, mount=mount, rest=rest, states=rows, unavailable=absent,
                slips=sum(not row['rigidOnMount'] for row in rows),
                maxStretch=max([1.]+[row['blend']['maxStretch'] for row in rows]),
                minStretch=min([1.]+[row['blend']['minStretch'] for row in rows]))


def review(source, plan, layout, config, output, *, mapping=None):
    p, spec = read(plan), read(config)
    tests = plan_actions(p)
    sheet = Sheet(layout, p, digest(source), mapping, flat_only=True)
    require(isinstance(spec, dict), 'expected named links')
    names(list(spec), 'links')
    scale = np.divide(p.get('view', sheet.size), sheet.size)
    links = {key: test_link(sheet, tests, entry, scale) for key, entry in spec.items()}
    result = dict(files=sheet.files, plan=digest(plan), config=digest(config), links=links)
    with Path(output).open('x', encoding='utf-8') as f:
        json.dump(result, f, ensure_ascii=False, indent=2, allow_nan=False)
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ('source', 'plan', 'layout', 'config', 'output'):
        parser.add_argument(key, type=Path)
    parser.add_argument('--mapping', type=Path)
    result = review(**vars(parser.parse_args()))
    for k, row in result['links'].items():
        print(k, row['slips'], 'rigid slips in', len(row['states']), 'separating states')
