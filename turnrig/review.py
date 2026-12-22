"""Read-only checks for the two common confounds in an art comparison.

First estimate alignment from genuinely stationary references. Once the frames
share coordinates, measure alpha and apparent detail separately. Never resample
or overwrite the source to improve a score.
"""
from __future__ import annotations
import argparse
import json
from pathlib import Path
import sys

import numpy as np
from PIL import Image
from .model import read_json, require


def alignment(anchors):
    """Estimate front = scale * view + offset in pixels with no reflection or shear.

    Use independent pins on an object that should stay still. Exclude eyes,
    jaw and other features whose displacement the experiment is trying to see.
    """
    keep = [(key, pair) for key, pair in anchors.items() if pair is not None]
    require(len(keep) >= 2, "need at least two visible stationary anchors")
    points = np.asarray([p for _, p in keep], dtype=float)
    require(points.shape == (len(keep), 2, 2) and np.isfinite(points).all(), "bad reference pair")
    source, front = points[:, 0], points[:, 1]
    u, v = source - source.mean(axis=0), front - front.mean(axis=0)
    radius = float(np.sum(u*u))
    require(radius > 0, "all view points coincide")
    scale = float(np.sum(u*v))/radius
    require(scale > 0, "check for reflection or reversed correspondence")
    offset = front.mean(axis=0) - scale*source.mean(axis=0)
    residuals = np.linalg.norm(scale*source + offset - front, axis=1)
    return dict(scale=scale, offset=offset.tolist(), visible=len(keep),
                omitted=[k for k, pair in anchors.items() if pair is None],
                errorPx={k: float(r) for (k, _), r in zip(keep, residuals)},
                rmsPx=float(np.sqrt(np.mean(residuals**2))))


def _gradient(rgb):
    gray = np.asarray(rgb, dtype=np.float32) @ np.array([.299, .587, .114], dtype=np.float32)
    return np.stack(np.gradient(gray), axis=-1)


def _screen(a, b, color):
    bg = Image.new("RGBA", a.size, color)
    first, second = (Image.alpha_composite(bg, image).convert("RGB") for image in (a, b))
    diff = np.asarray(second, dtype=np.float32) - np.asarray(first, dtype=np.float32)
    g, h = _gradient(first), _gradient(second)
    energy = float(np.sum(g*g, dtype=np.float64))
    return dict(rms8=float(np.sqrt(np.mean(diff*diff, dtype=np.float64))),
                peak8=int(np.max(np.abs(diff))),
                gradientRatio=float(np.sqrt(np.sum(h*h, dtype=np.float64)/energy)) if energy else None,
                signedRetention=float(np.sum(g*h, dtype=np.float64)/energy) if energy else None)


def compare(a, b, box=None):
    """Compare the same view and pose. A shifted line can have unchanged energy."""
    require(a.size == b.size, "match camera and pixel dimensions first")
    if box is not None:
        x, y, right, bottom = box
        require(0 <= x < right <= a.width and 0 <= y < bottom <= a.height, "invalid crop")
        a, b = a.crop(box), b.crop(box)
    require(min(a.size) >= 2, "need at least 2 by 2 pixels")
    a, b = a.convert("RGBA"), b.convert("RGBA")
    aa = np.asarray(a.getchannel("A"), dtype=np.int16)
    bb = np.asarray(b.getchannel("A"), dtype=np.int16)
    return dict(size=list(a.size), changedAlpha=int(np.count_nonzero(aa != bb)),
                lostCoveragePx=float(np.maximum(aa-bb, 0).sum()/255),
                gainedCoveragePx=float(np.maximum(bb-aa, 0).sum()/255),
                light=_screen(a, b, "#ffffff"), dark=_screen(a, b, "#101c20"))


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    sub = cli.add_subparsers(dest="action", required=True)
    sub.add_parser("align", help="fit scale and translation").add_argument("pairs", type=Path)
    test = sub.add_parser("compare", help="measure two registered stills")
    test.add_argument("reference", type=Path)
    test.add_argument("candidate", type=Path)
    test.add_argument("--box", type=int, nargs=4, metavar=("LEFT", "TOP", "RIGHT", "BOTTOM"))
    args = cli.parse_args()
    if args.action == "align":
        return alignment(read_json(args.pairs))
    with Image.open(args.reference) as a, Image.open(args.candidate) as b:
        return compare(a, b, args.box)


if __name__ == "__main__":
    try:
        print(json.dumps(main(), ensure_ascii=False, allow_nan=False, indent=2))
    except (ValueError, TypeError, AttributeError, OSError) as exc:
        sys.exit(f"ANIMARE: {exc}")
