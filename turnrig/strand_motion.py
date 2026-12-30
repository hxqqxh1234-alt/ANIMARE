"""Flag visible material that connects more clearly to a different motion anchor.

This is a review overlay, never a new alpha mask. Colour continuity cannot
identify hidden roots, depth at a crossing, or motion without a prior.
"""
from __future__ import annotations

import argparse
from itertools import combinations
import json
from math import hypot
from pathlib import Path

import cv2 as cv
import numpy as np
from PIL import Image

from .bundle import digest
from .model import require
from .split_plan import names, pair, plan_actions, read
from .split_stack import Sheet, valid_box


LEVELS = (4, 8, 12, 16, 24, 32, 48)


def _cost(rgb, domain, points):
    # Floating range compares neighbours, not the seed's colour. At level t
    # this is the union of all 4-connected paths with no RGB step above t.
    flags = 4 | cv.FLOODFILL_MASK_ONLY | (2 << 8)
    cost = np.full(domain.shape, 255, np.uint8)
    for t in LEVELS:
        mask = np.pad((~domain).astype(np.uint8), 1, constant_values=1)
        for x, y in points:
            if mask[y+1, x+1] == 0:
                cv.floodFill(rgb, mask, (x, y), 0, (t,)*3, (t,)*3, flags)
        cost[(cost == 255) & (mask[1:-1, 1:-1] == 2)] = t
    return cost


def _bounds(rgb, material, disks):
    """Best and worst costs over independent choices of one point per disk.

    Paths are symmetric at each threshold. To reach a pixel from every
    point of one disk, the centre must reach that pixel AND the entire disk.
    For several disks sharing a role one guaranteed connection suffices.
    """
    high = np.full(material.shape, 255, np.uint8)
    for disk in disks:
        cost = _cost(rgb, material, disk[:1])
        level = max(cost[y, x] for x, y in disk)
        np.minimum(high, np.maximum(cost, level), out=high)
    if all(len(d) == 1 for d in disks):
        return high, high
    return _cost(rgb, material, [p for d in disks for p in d]), high


def predict(rgb, domain, anchors, radius=0):
    """Local xy in each anchor list. Return 1-based role indices, 0 for no opinion."""
    require(rgb.dtype == np.uint8 and rgb.ndim == 3 and rgb.shape[2] == 3 and
            domain.dtype == np.bool_ and domain.shape == rgb.shape[:2], 'expected RGB8 and bool domain')
    require(isinstance(anchors, list) and 2 <= len(anchors) <= 32, 'need two to 32 competing roles')
    require(type(radius) is int and 0 <= radius <= 32, 'expected anchor radius 0..32')
    inner = cv.erode(domain.astype(np.uint8), np.ones((3, 3), np.uint8),
                     borderType=cv.BORDER_CONSTANT, borderValue=0).astype(bool)
    offsets = sorted(((i, j) for i in range(-radius, radius+1) for j in range(-radius, radius+1)
                      if i*i+j*j <= radius*radius), key=lambda p: p[0]**2+p[1]**2)
    seen, groups = {}, []
    for rows in anchors:
        require(isinstance(rows, list) and rows, 'empty anchor list')
        disks = []
        for point in rows:
            x, y = pair(point, 'anchor')
            disk = [(x+i, y+j) for i, j in offsets]
            for u, v in disk:
                require(0 <= v < inner.shape[0] and 0 <= u < inner.shape[1] and inner[v, u]
                        and seen.setdefault((u, v), len(groups)) == len(groups),
                        f'{point}: choose separate anchor disks inside reliable material')
            disks.append(disk)
        groups.append(disks)
    image = np.array(rgb, order='C', copy=True)

    def vote(material):
        low = np.full(material.shape, 255, np.uint8)
        high, other = low.copy(), low.copy()
        owner = np.zeros(material.shape, np.uint8)
        for i, disks in enumerate(groups, 1):
            first, last = _bounds(image, material, disks)
            better = first < low
            other = np.minimum(other, np.maximum(first, low))
            low[better] = first[better]
            high[better] = last[better]
            owner[better] = i
        owner[(high > 24) | (other.astype(np.int16) - high < 8)] = 0
        return owner

    original = vote(domain)
    original[original != vote(inner)] = 0
    return original


def separating(tests, a, b, scale):
    """Do not interpret a simultaneous rigid translation as evidence for an attachment."""
    withdraw, moves = [], []
    for key, test in tests.items():
        table = test['move']
        if (a in table) != (b in table):
            withdraw.append(key)
        x, y = table.get(a, [0, 0]), table.get(b, [0, 0])
        if x is None or y is None or x == y:
            continue
        gap = hypot(*[(u-v)*s for u, v, s in zip(x, y, scale)])
        moves.append(dict(action=key, viewTravel=round(gap, 3)))
    return dict(move=sorted(moves, key=lambda v: -v['viewTravel']), withdraw=withdraw)


def visible(sheet, box, roles, source=None):
    # A tint on top invalidates the previous owner. Native near-opaque pixels
    # only qualify if no layer below contributes AND source RGBA matches exactly.
    lookup = {name: i for i, role in enumerate(roles, 1) for name in sheet.roles[role]}
    current = np.zeros((box[3]-box[1], box[2]-box[0]), np.uint8)
    occupied = np.zeros(current.shape, bool)
    for name, (x, y), tile, alpha in sheet._pieces(box, {}):
        a = np.asarray(alpha)
        at = np.s_[y:y+a.shape[0], x:x+a.shape[1]]
        view = current[at]
        view[a > 0] = 0
        if name in lookup:
            opaque = a == 255
            if source is not None:
                opaque &= source[at][..., 3] == 255
            view[opaque] = lookup[name]
            if source is not None:
                native = (a >= 250) & (a < 255) & ~occupied[at]
                if native.any():
                    native[native] = np.all(source[at][native] == np.asarray(tile)[native], axis=1)
                    view[native] = lookup[name]
        occupied[at] |= a > 0
    return current


def conflicts(current, predicted, roles, tests, scale, origin):
    marks = (current != predicted) & (predicted > 0)
    rows = []
    for a, b in combinations(range(1, len(roles)+1), 2):
        r, s = roles[a-1], roles[b-1]
        tests_ab = separating(tests, r, s, scale)
        for i, j in [(a, b), (b, a)]:
            hit = marks & (current == i) & (predicted == j)
            if not hit.any():
                continue
            _, _, stats, _ = cv.connectedComponentsWithStats(hit.astype(np.uint8), connectivity=4)
            largest = sorted(stats[1:].tolist(), key=lambda x: -x[4])[:6]
            regions = [dict(pixels=n, box=[origin[0]+x, origin[1]+y, origin[0]+x+w, origin[1]+y+h])
                       for x, y, w, h, n in largest]
            rows.append(dict(current=roles[i-1], inspect=roles[j-1], pixels=int(hit.sum()),
                             viewArea=round(hit.sum().item()*scale[0]*scale[1], 2),
                             largest=regions, **tests_ab))
    return marks, sorted(rows, key=lambda x: -x['pixels'])


def review(source, plan, layout, config, out, *, mapping=None, barrier=None):
    spec = read(config)
    require(isinstance(spec, dict) and {'anchors', 'box'} <= set(spec) <= {'anchors', 'box', 'radius'}
            and isinstance(spec['anchors'], dict), 'expected box and anchors')
    motion = read(plan)
    tests = plan_actions(motion)
    sheet = Sheet(layout, motion, digest(source), mapping, flat_only=True)
    box = spec['box']
    require(valid_box(box, sheet.size), 'expected half-open canvas box')
    roles = names(list(spec['anchors']), 'roles')
    require(set(roles) <= set(sheet.roles), 'anchors must use plan roles')
    points = []
    for role, row in spec['anchors'].items():
        require(isinstance(row, list), f'{role}: expected list of anchor points')
        points.append([[x-box[0], y-box[1]] for x, y in (pair(p, role) for p in row)])
    with Image.open(source, formats=['PNG']) as im:
        require(list(im.size) == sheet.size and im.mode in ('RGBA', 'RGB') and
                im.n_frames == 1, 'expected registered source PNG')
        crop = np.asarray(im.crop(box).convert('RGBA'))
    current = visible(sheet, box, roles, crop)
    domain = current > 0
    if barrier:
        with Image.open(barrier, formats=['PNG']) as im:
            require(im.mode == 'L' and im.size == domain.shape[::-1] and im.n_frames == 1
                    and not sum(im.histogram()[1:-1]), 'expected 0/255 barrier in the crop')
            domain &= np.asarray(im) == 0
    view = motion.get('view', sheet.size)
    scale = [a/b for a, b in zip(view, sheet.size)]
    radius = spec.get('radius', min(32, round(1/min(scale))))
    try:
        predicted = predict(crop[..., :3], domain, points, radius)
    except ValueError as exc:
        raise ValueError(f'{exc} (local xy, canvas origin {box[:2]}, radius {radius})') from exc
    flags, entries = conflicts(current, predicted, roles, tests, scale, box[:2])
    report = dict(files=sheet.files, plan=digest(plan), config=digest(config),
                  barrier=digest(barrier) if barrier else None, box=box, roles=roles, view=view,
                  eligible=int(domain.sum()), unknown=int((domain & (predicted == 0)).sum()),
                  radius=radius, native=int((domain & (crop[..., 3] < 255)).sum()),
                  flagged=int(flags.sum()), conflicts=entries)
    out = Path(out)
    out.mkdir(parents=True, exist_ok=False)
    Image.fromarray(predicted).save(out/'suggested.png')
    Image.fromarray(flags.astype(np.uint8)*255).save(out/'inspect.png')
    preview = crop.copy()
    preview[flags] = [255, 70, 90, 255]
    Image.fromarray(preview).save(out/'review.png')
    (out/'report.json').write_text(json.dumps(report, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')
    return report


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for k in ('source', 'plan', 'layout', 'config', 'out'):
        parser.add_argument(k, type=Path)
    for k in ('mapping', 'barrier'):
        parser.add_argument('--'+k, type=Path)
    result = review(**vars(parser.parse_args()))
    print(result['flagged'], 'pixels to inspect,', result['unknown'], 'unresolved')
