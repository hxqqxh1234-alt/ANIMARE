"""Read-only verification of a flat, bottom-to-top stack of positioned RGBA PNGs."""
import argparse
import hashlib
import json
from pathlib import Path

from PIL import Image, ImageChops


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def check_png(image, size, label):
    if (image.format != 'PNG' or image.mode != 'RGBA' or image.size != size
            or getattr(image, 'n_frames', 1) != 1):
        raise ValueError(f'{label}: expected one RGBA PNG {size}, got '
                         f'{image.format} {image.mode} {image.size}')


def check(layout, source, composite):
    data = json.loads(layout.read_bytes())
    if not isinstance(data, dict) or (data.get('origin'), data.get('order')) != ('top-left', 'bottom-to-top'):
        raise ValueError('expected a static top-left, bottom-to-top layout')
    if data.get('source') != digest(source):
        raise ValueError('source SHA-256 mismatch')
    layers = data.get('layers')
    if not isinstance(layers, list) or not layers:
        raise ValueError('missing or empty layer list')
    size = data['width'], data['height']
    if any(type(n) is not int or n < 1 for n in size):
        raise ValueError('invalid canvas size')
    with Image.open(composite) as ref:
        check_png(ref, size, composite)
        expected = ref.convert('RGBa')

    root = layout.parent.resolve()
    ids, groups = set(), set()
    canvas = Image.new('RGBA', size)
    for index, part in enumerate(layers):
        if not isinstance(part, dict) or not all(
                isinstance(part.get(k), str) and part[k].strip()
                for k in ('id', 'name', 'group', 'path', 'hash')):
            raise ValueError(f'layers[{index}]: missing layer metadata')
        key = part['id']
        if key in ids:
            raise ValueError(f'{key}: duplicate layer ID')
        ids.add(key)
        groups.add(part['group'])
        rect = [part.get(k) for k in ('x', 'y', 'w', 'h')]
        x, y, w, h = rect
        if (any(type(n) is not int for n in rect) or min(x, y) < 0 or min(w, h) < 1
                or x + w > size[0] or y + h > size[1]):
            raise ValueError(f'{key}: invalid bounds {rect} on {size}')
        rel = Path(part['path'])
        if rel.anchor or '..' in rel.parts or not (root / rel).resolve().is_relative_to(root):
            raise ValueError(f'{key}: part outside layout directory')
        path = root / rel
        if digest(path) != part['hash']:
            raise ValueError(f'{key}: PNG SHA-256 mismatch')
        with Image.open(path) as image:
            check_png(image, (w, h), key)
            if image.getchannel('A').getbbox() is None:
                raise ValueError(f'{key}: empty layer')
            canvas.alpha_composite(image, (x, y))

    # RGBa is Pillow's premultiplied mode. Include RGB-only changes even when alpha matches.
    diff = ImageChops.difference(canvas.convert('RGBa'), expected)
    maxima = [high for _, high in diff.getextrema()]
    r, g, b, a = diff.split()
    changed = ImageChops.lighter(ImageChops.lighter(r, g), ImageChops.lighter(b, a))
    return dict(layers=len(ids), groups=len(groups), alphaMax=maxima[3],
                premultipliedRGBMax=max(maxima[:3]), changedPixels=sum(changed.histogram()[1:]),
                differenceBox=changed.getbbox())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('layout', 'source', 'composite'):
        parser.add_argument(name, type=Path)
    parser.add_argument('--allow-rgb-rounding', action='store_true',
                        help='allow a one-level premultiplied RGB difference, still require exact alpha')
    args = parser.parse_args()
    try:
        result = check(args.layout, args.source, args.composite)
    except (OSError, KeyError, ValueError, Image.DecompressionBombError) as exc:
        parser.error(str(exc))
    result['passed'] = (result['alphaMax'] == 0
                        and result['premultipliedRGBMax'] <= int(args.allow_rgb_rounding))
    print(json.dumps(result, indent=2))
    return 0 if result['passed'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
