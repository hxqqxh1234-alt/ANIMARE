"""Cropped, order-preserving PNG rehearsal for split_review. No mesh deformation."""
from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
from io import BytesIO
from pathlib import Path

import numpy as np
from PIL import Image, ImageChops

from .bundle import digest, local_file
from .model import require
from .split_plan import names, pair, read, resolve_roles


def union(boxes):
    return [fn(b[i] for b in boxes) for i, fn in enumerate((min, min, max, max))]


def valid_box(box, canvas):
    return (isinstance(box, list) and len(box) == 4 and all(type(i) is int for i in box)
            and 0 <= box[0] < box[2] <= canvas[0] and 0 <= box[1] < box[3] <= canvas[1])


@dataclass
class Region:
    box: list
    alpha: Image.Image

    def mask(self, bounds):
        x, y = self.box[:2]
        a, b, c, d = bounds
        return np.asarray(self.alpha.crop((a-x, b-y, c-x, d-y)))


@dataclass
class Frame:
    rgba: np.ndarray
    group: np.ndarray
    top: np.ndarray | None
    present: set


class Sheet:
    """One immutable set of crops. Only method arguments change during a rehearsal."""
    def __init__(self, layout, plan, source_hash, mapping=None, *, opacity=None, clips=None, flat_only=False):
        path = Path(layout)
        manifest = read(path)
        self.size = plan['canvas']
        self.map = {} if mapping is None else read(mapping)
        self.root = None if mapping is None else Path(mapping).parent
        self.files = dict(source=source_hash, layout=digest(path), mapping=digest(mapping) if mapping else None,
                          tiles={}, masks={})
        rig = manifest.get('format') == 'psd2live-layout'
        if rig:
            require(not flat_only, 'flat stacks only; export rig opacity and clipping explicitly first')
            require(manifest['version'] == 1, 'expected psd2live-layout v1')
            size = [manifest['canvas'][k] for k in ('width', 'height')]
        else:
            require(manifest['origin'] == 'top-left' and manifest['order'] == 'bottom-to-top'
                    and manifest['source'] == source_hash, 'expected registered flat stack and source')
            require(not opacity and not clips, 'flat stacks require normal visible layers')
            size = [manifest['width'], manifest['height']]
        require(pair(size, 'layout size') == self.size, 'plan and layer canvas differ')
        self.tiles, self.rect = {}, {}
        opacity = opacity or {}
        self.clips = clips or {}
        self.keys = names([r['name' if rig else 'id'] for r in manifest['layers']], 'layers')
        require((set(opacity) | set(self.clips)) <= set(self.keys), 'unknown opacity or clip child')
        self.index = {k: i for i, k in enumerate(self.keys, 1)}
        self.roles = resolve_roles(plan, self.map, self.index)
        self.files['opacity'] = {k: float(v) for k, v in opacity.items() if v != 1}
        self.files['clips'] = self.clips
        for name, row in zip(self.keys, manifest['layers']):
            if name in self.clips:
                require(self.clips[name] in self.tiles, f'{name}: clipping mask must precede child')
            if rig:
                rel = row['image']['path']
                x, y, w, h = (row['rect'][k] for k in ('left', 'top', 'width', 'height'))
            else:
                rel = row['path']
                x, y, w, h = (row[k] for k in ('x', 'y', 'w', 'h'))
            require(all(type(k) is int for k in (x, y, w, h)) and w > 0 and h > 0,
                    f'{name}: invalid bounds')
            box = [x, y, x+w, y+h]
            # Rig exports may keep a bleed outside the canvas. _pieces crops
            # after displacement, so paint entering the frame is preserved.
            require(rig or valid_box(box, size), f'{name}: crop must fit the document')
            binary = local_file(path.parent, rel).read_bytes()
            key = self.files['tiles'][name] = sha256(binary).hexdigest()
            require(rig or key == row['hash'], f'{name}: tile hash mismatch')
            with Image.open(BytesIO(binary), formats=['PNG']) as tile:
                require(tile.mode == 'RGBA' and tile.size == (w, h) and tile.n_frames == 1,
                        f'{name}: single RGBA layer required')
                pixels = tile.copy()
            value = opacity.get(name, 1)
            require(type(value) in (float, int) and 0 <= value <= 1, f'{name}: invalid opacity')
            if value != 1:
                pixels.putalpha(pixels.getchannel('A').point([round(i*value) for i in range(256)]))
            self.tiles[name], self.rect[name] = pixels, box

    def region(self, value):
        """A binary local mask with a canvas origin, or an exact half-open rectangle."""
        if isinstance(value, list):
            require(valid_box(value, self.size), 'rectangle must fit canvas [left, top, right, bottom)')
            x, y, r, b = value
            return Region(value, Image.new('L', (r-x, b-y), 255))
        require(isinstance(value, dict) and set(value) <= {'path', 'origin', 'sha256'}, 'invalid mask')
        x, y = pair(value['origin'], 'mask origin')
        raw = local_file(self.root, value['path']).read_bytes()
        key = self.files['masks'][value['path']] = sha256(raw).hexdigest()
        require(key == value.get('sha256', key), 'mask changed: ' + value['path'])
        with Image.open(BytesIO(raw), formats=['PNG']) as im:
            box = [x, y, x+im.width, y+im.height]
            require(im.mode == 'L' and im.n_frames == 1 and valid_box(box, self.size)
                    and not sum(im.histogram()[1:-1]), 'expected registered 0/255 PNG')
            return Region(box, im.copy())

    def positions(self, test):
        return {layer: delta for role, delta in test['move'].items() for layer in self.roles[role]}

    def bounds(self, test, margin):
        area = union([self.rect[name] for name in self.positions(test)])
        box = [max(0, area[0]-margin), max(0, area[1]-margin),
               min(self.size[0], area[2]+margin), min(self.size[1], area[3]+margin)]
        require(valid_box(box, self.size), 'moving group outside the document')
        return box

    def _pieces(self, area, shifts):
        """Apply each clip once at its actual position, including indirect children."""
        l, t, r, b = area
        targets = set(self.clips.values())
        masks = {}
        for name in self.keys:
            vector = shifts.get(name, (0, 0))
            if vector is None:
                continue
            x, y, right, bottom = self.rect[name]
            dx, dy = vector
            x, y = x+dx, y+dy
            i, j, u, v = max(l, x), max(t, y), min(r, right+dx), min(b, bottom+dy)
            if i >= u or j >= v:
                continue
            tile = self.tiles[name].crop((i-x, j-y, u-x, v-y))
            a = tile.getchannel('A')
            if name in self.clips:
                ref = masks.get(self.clips[name])
                if ref is None:
                    continue
                mask, mx, my = ref
                a = ImageChops.multiply(a, mask.crop((i-mx, j-my, u-mx, v-my)))
                tile.putalpha(a)
            if name in targets:
                masks[name] = (a, i, j)
            yield name, (i-l, j-t), tile, a

    def draw(self, area, shifts, track, *, owners=False):
        """Top records the uppermost half-opaque contributor, not a material classification."""
        size = area[2]-area[0], area[3]-area[1]
        result, group = Image.new('RGBA', size), Image.new('RGBA', size)
        top = np.zeros(size[::-1], np.int32) if owners else None
        present = set()
        for name, pos, tile, alpha in self._pieces(area, shifts):
            result.alpha_composite(tile, pos)
            if name in track:
                group.alpha_composite(tile, pos)
                if alpha.getbbox():
                    present.add(name)
            if owners:
                x, y = pos
                top[y:y+tile.height, x:x+tile.width][np.asarray(alpha) >= 128] = self.index[name]
        return Frame(np.asarray(result), np.asarray(group.getchannel('A')), top, present)

    def surface(self, area, name):
        """Maximum effective upper alpha. Only an opaque layer certifies full coverage.

        Even a faint shadow disallows sampling. Several translucent overlays
        may round to 255 when composited but cannot certify a hidden repair.
        """
        size = area[2]-area[0], area[3]-area[1]
        base = Image.new('RGBA', size)
        above = np.zeros(size[::-1], dtype=np.uint8)
        for key, pos, tile, alpha in self._pieces(area, {}):
            if key == name:
                base.paste(tile, pos)
            elif self.index[key] > self.index[name]:
                x, y = pos
                part = above[y:y+tile.height, x:x+tile.width]
                np.maximum(part, np.asarray(alpha), out=part)
        return np.asarray(base), above
