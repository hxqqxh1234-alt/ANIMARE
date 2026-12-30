"""Where to inspect a registered motion, without editing or judging the art.

Frames are straight uint8 RGBA. Alpha masks belong to the moving group
alone, with its actual transform. All boxes are [left, top, right, bottom)
in pixels. Source-grid comparisons use rounded channels, while display() models area sampling of the signed colour change.
"""
from math import gcd

import cv2 as cv
import numpy as np


# Limit the working set of the filters, signed RGBA and window sums.
_BAND_PIXELS = 128 * 1024


def _grid(frames):
    shape = np.shape(frames[0])
    if (len(shape) != 3 or shape[-1] != 4 or
            any(not isinstance(a, np.ndarray) or a.dtype != np.uint8 or
                a.shape != shape or not a.size for a in frames)):
        raise ValueError('expected nonempty uint8 RGBA arrays on the same grid')
    return shape[:2]


def _sizes(sizes, shape):
    sizes = tuple(sizes)
    if not sizes or any(type(d) is not int or not 1 <= d <= min(shape) for d in sizes):
        raise ValueError('window outside crop')
    return sizes


def _signed(frames, rows, *, rounded):
    # (new pose - new rest) - (old pose - old rest), or just pose - rest.
    signs = (-1, 1) if len(frames) == 2 else (1, -1, -1, 1)
    # Keep the RGB planes contiguous during the integer arithmetic.
    delta = np.zeros((4, *frames[0][rows].shape[:2]), np.int16 if rounded else np.int32)
    for frame, sign in zip(frames, signs):
        t = np.ascontiguousarray(frame[rows].transpose(2, 0, 1), dtype=np.uint16)
        t[:3] *= t[3]
        if rounded:
            t[:3] += 127
            t[:3] //= 255
        (np.add if sign > 0 else np.subtract)(delta, t, out=delta)
    return delta.transpose(1, 2, 0)


def difference(old_neutral, old_pose, new_neutral, new_pose):
    """Maximum absolute premultiplied RGBA motion change, int16, 0..510."""
    frames = (old_neutral, old_pose, new_neutral, new_pose)
    h, w = _grid(frames)
    result = np.empty((h, w), np.int16)
    step = max(1, _BAND_PIXELS // w)
    for start in range(0, h, step):
        rows = slice(start, start + step)
        signed = _signed(frames, rows, rounded=True)
        np.abs(signed, out=signed)
        np.max(signed, axis=2, out=result[rows])
    return result


def _best(data, width, height, origin=(0, 0)):
    """Max sum of nonnegative samples. Ties prefer top, then left.

    data can omit a zero border. Restore the leading margin before
    breaking ties: two equal sums can extend different distances upwards.
    Trailing padding cannot improve a nonnegative sum or win a tie.
    """
    left, top = min(width-1, origin[0]), min(height-1, origin[1])
    if left or top:
        data = np.pad(data, ((top, 0), (left, 0)))
    h, w = data.shape
    dw, dh = min(width, w), min(height, h)
    # Vertical moving sums followed by horizontal prefix sums. No full
    # canvas integral image or window-by-pixel tensor, even for large boxes.
    step = max(1, _BAND_PIXELS // w)
    # Very large, nearly 1:1 coprime display ratios can exceed 64 bits
    # when a window approaches the entire view. Keep exact tie-breaking.
    dtype = object if data.dtype == np.int64 and int(data.max())*w*dh > 2**63-1 else np.int64
    first = data[:dh].sum(axis=0, dtype=dtype)
    best = -1
    for start in range(0, h-dh+1, step):
        last = min(h-dh, start+step-1)
        band = np.empty((last-start+1, w+1), dtype)
        band[:, 0] = 0
        band[0, 1:] = first
        np.subtract(data[start+dh:last+dh], data[start:last], dtype=dtype, out=band[1:, 1:])
        np.cumsum(band, axis=0, out=band)
        if last < h-dh:
            first = band[-1, 1:] - data[last] + data[last+dh]
        np.cumsum(band, axis=1, out=band)
        scores = band[:, dw:] - band[:, :-dw]
        index = int(scores.argmax())
        if scores.flat[index] > best:
            best = int(scores.flat[index])
            dy, x = divmod(index, scores.shape[1])
            y = start + dy
    x += origin[0] - left
    y += origin[1] - top
    return best, [x, y, x+width, y+height]


def _bounds(mask):
    xs = np.flatnonzero(mask.any(axis=0))
    if not xs.size:
        return None
    ys = np.flatnonzero(mask.any(axis=1))
    return int(xs[0]), int(ys[0]), int(xs[-1])+1, int(ys[-1])+1


def locations(delta, sizes=(64,)):
    """One highest-mass square per size on the source grid, or {}."""
    if (not isinstance(delta, np.ndarray) or delta.ndim != 2 or not delta.size or
            delta.dtype.kind not in 'iu' or delta.min() < 0 or delta.max() > 510):
        raise ValueError('expected an integer signal from 0 to 510')
    sizes = _sizes(sizes, delta.shape)
    bounds = _bounds(delta)
    if bounds is None:
        return {}
    x, y, r, b = bounds
    data = delta[y:b, x:r].astype(np.int16, copy=False)
    return {str(d): _best(data, d, d, (x, y))[1] for d in sizes}


def compare(frames, coverages, sizes=(64,)):
    """Compare old rest/pose, new rest/pose. Restrict to either group's loss."""
    if len(frames) != 4 or len(coverages) != 4:
        raise ValueError('need old rest, old pose, new rest, new pose')
    shape = _grid(frames)
    sizes = _sizes(sizes, shape)
    if any(not isinstance(m, np.ndarray) or m.dtype != np.uint8 or m.shape != shape for m in coverages):
        raise ValueError('expected four registered uint8 alpha masks')
    signal = difference(*frames)
    result = dict(maximum=int(signal.max()), changed=int(np.count_nonzero(signal)),
                  raw=locations(signal, sizes))
    a, b, c, d = coverages
    step = max(1, _BAND_PIXELS // shape[1])
    for start in range(0, shape[0], step):
        rows = slice(start, start+step)
        signal[rows] *= (b[rows] < a[rows]) | (d[rows] < c[rows])
    result.update(changedAtReveal=int(np.count_nonzero(signal)), restricted=locations(signal, sizes))
    return result


def _gradients(field):
    return tuple(cv.Sobel(field, cv.CV_32F, x, y, ksize=3, scale=.25,
                          borderType=cv.BORDER_REPLICATE) for x, y in ((1, 0), (0, 1)))


def _weights(withdrawn, neutral, moved, bounds):
    x, y, r, b = bounds
    shape = (b-y, r-x)
    weights = dict(area=np.empty(shape, np.uint16), gradient=np.empty(shape, np.int32),
                   parallel=np.empty(shape, np.int32))
    # The normal uses a radius-four blur followed by radius-one Sobel.
    # Keep the original scanline width. Changing the vectorised/scalar
    # tail of GaussianBlur can change a rounded weight by one unit.
    step = max(1, _BAND_PIXELS // neutral.shape[1])
    for top in range(y, b, step):
        bottom = min(top+step, b)
        first = max(0, top-5)
        halo = slice(first, bottom+5)
        core = np.s_[top-first:bottom-first, x:r]
        occupied = neutral[halo].astype(np.float32)
        freed = np.maximum(0, occupied[core] - moved[top:bottom, x:r]) / 255.
        rgba = withdrawn[halo]
        gx, gy = _gradients(rgba[..., :3].astype(np.float32) * (rgba[..., 3:].astype(np.float32)/255.))
        gx, gy = gx[core], gy[core]
        nx, ny = _gradients(cv.GaussianBlur(occupied, (9, 9), 1.5, borderType=cv.BORDER_REPLICATE))
        den = np.maximum(4, np.hypot(nx, ny))
        nx /= den
        ny /= den
        slope = np.sqrt((gx*gx + gy*gy).max(axis=2))
        aligned = np.abs(gx*nx[core][..., None] + gy*ny[core][..., None]).max(axis=2)
        rows = slice(top-y, bottom-y)
        weights['area'][rows] = np.rint(freed * 256)
        weights['gradient'][rows] = np.rint(freed * (2+slope) * 256)
        weights['parallel'][rows] = np.rint(freed * (2+aligned) * 256)
    return weights


def proposals(withdrawn, neutral, moved, window_sizes=(64,)):
    """Rank newly uncovered areas by area, contrast and aligned contrast."""
    shape = _grid((withdrawn,))
    if any(not isinstance(m, np.ndarray) or m.dtype != np.uint8 or m.shape != shape for m in (neutral, moved)):
        raise ValueError('expected two registered uint8 alpha masks')
    sizes = _sizes(window_sizes, shape)
    bounds = _bounds(neutral > moved)
    if bounds is None:
        return {}
    return {k: {str(d): _best(data, d, d, bounds[:2])[1] for d in sizes}
            for k, data in _weights(withdrawn, neutral, moved, bounds).items()}


def _ceil(n, d):
    return (n+d-1) // d


def _project(data, axis, origin, start, end, canvas, view):
    """Exact box integrals. Each output cell spans canvas/view source texels.

    Measure lengths in units of 1/view texels. Sample the piecewise-linear
    prefix sum at global output edges before subtracting adjacent values.
    Clamping the *edges*, without renormalising, pads the crop with zeros.
    """
    if canvas == view:
        return data
    source = np.moveaxis(data, axis, 0)
    edges = np.arange(start, end+1, dtype=np.int64)*canvas - origin*view
    index, fraction = np.divmod(edges.clip(0, len(source)*view), view)
    prefix = np.empty((len(source)+1,) + source.shape[1:], np.int64)
    prefix[0] = 0
    np.cumsum(source, axis=0, out=prefix[1:])
    values = prefix[index] * view
    values += source[index.clip(max=len(source)-1)] * fraction[:, None, None]
    return np.moveaxis(np.diff(values, axis=0), 0, axis)


def _screen_signals(frames, mask, origin, scale, box):
    ox, oy = origin
    cw, ch, vw, vh = scale
    left, top, right, bottom = box
    unit = 255*cw*ch
    dtype = np.int32 if 510*unit <= 2**31-1 else np.int64
    dark = np.empty((bottom-top, right-left), dtype)
    light = np.empty_like(dark)
    h, w = frames[0].shape[:2]
    step = max(1, _BAND_PIXELS // w)
    carry = None
    for first in range(0, h, step):
        end = min(h, first+step)
        y0 = (oy+first)*vh // ch
        y1 = _ceil((oy+end)*vh, ch)
        data = _signed(frames, slice(first, end), rounded=False)
        if mask is not None:
            data = np.concatenate((data, mask[first:end, :, None]), axis=2)
        data = _project(data, 1, ox, left, right, cw, vw)
        data = _project(data, 0, oy+first, y0, y1, ch, vh)
        # A screen row may straddle many input strips. Finish its signed
        # sum before taking any absolute value or selecting a colour channel.
        if carry is not None:
            data[0] += carry
            carry = None
        if end < h and (oy+end)*vh % ch:
            carry = data[-1].copy()
            data = data[:-1]
        if mask is not None:
            data[data[..., 4] == 0] = 0
        for plane, background in ((dark, 24), (light, 240)):
            value = np.abs(data[..., :3] - background*data[..., 3:4]).max(axis=2)
            plane[y0-top:y0-top+len(data)] = value
    return dark, light, unit


def _summary(signal, unit, origin, scale, window):
    cw, ch, vw, vh = scale
    peak = int(signal.max())
    if not peak:
        return dict(peak=0., peakAt=None, area2=0, area8=0, area16=0,
                    mass=0., windowMass=0., windowBox=None, sourceBox=None)
    y, x = divmod(int(signal.argmax()), signal.shape[1])
    m, box = _best(signal, *window, origin)
    l, t, r, b = box
    source = [l*cw//vw, t*ch//vh, _ceil(r*cw, vw), _ceil(b*ch, vh)]
    total = signal.sum(dtype=object if signal.size*peak > 2**63-1 else np.int64)
    areas = {f'area{v}': int(np.count_nonzero(signal >= v*unit)) for v in (2, 8, 16)}
    return dict(peak=peak/unit, peakAt=[x+origin[0], y+origin[1]], **areas,
                mass=int(total)/unit, windowMass=m/unit, windowBox=box, sourceBox=source)


def display(frames, *, canvas, view, origin=(0, 0), mask=None, window=8):
    """Measure a motion (rest, pose) or a motion change (old pair, new pair).

    canvas and view are the full document and its displayed size (w, h).
    Each axis may shrink or stay the same. origin is the crop's document
    (x, y). Outside the crop, change is assumed zero. A bool mask selects
    intersecting screen pixels AFTER resampling, preserving cancellations
    inside each pixel. Include all relevant neighbours in the input crop.

    Area-average the signed premultiplied changes in encoded RGB, without
    byte rounding. Composite over 24 and 240 grey, then take the largest
    absolute RGB channel per pixel. visible takes the larger of the two.
    Peak and sums use levels (0..255 per pixel, or 0..510 for two versions).
    areaN counts screen pixels >= N. windowMass is the strongest local sum,
    window clipped per axis to the full view. box, peakAt and windowBox
    are global screen coordinates. sourceBox encloses that window on the
    document grid. This is a review cue, not a calibrated visibility test.
    """
    if len(frames) not in (2, 4):
        raise ValueError('expected a rest/pose pair or two such pairs')
    h, w = _grid(frames)
    for pair in (canvas, view, origin):
        if (not isinstance(pair, (list, tuple)) or len(pair) != 2 or
                any(type(v) is not int or not 0 <= v < 2**31 for v in pair)):
            raise ValueError('expected nonnegative integer coordinate pairs')
    cw, ch = canvas
    vw, vh = view
    ox, oy = origin
    if not (1 <= vw <= cw and 1 <= vh <= ch and ox+w <= cw and oy+h <= ch):
        raise ValueError('view and crop must fit the document')
    if type(window) is not int or window < 1:
        raise ValueError('expected a positive integer window size')
    if mask is not None and (not isinstance(mask, np.ndarray) or
                             mask.dtype != np.bool_ or mask.shape != (h, w)):
        raise ValueError('expected a registered boolean mask')
    window = min(vw, window), min(vh, window)
    dx, dy = gcd(cw, vw), gcd(ch, vh)
    scale = cw, ch, vw, vh = cw//dx, ch//dy, vw//dx, vh//dy
    if 510*255*cw*ch > 2**63-1:
        raise ValueError('display ratio exceeds integer sampling range')
    box = [ox*vw//cw, oy*vh//ch, _ceil((ox+w)*vw, cw), _ceil((oy+h)*vh, ch)]
    dark, light, unit = _screen_signals(frames, mask, origin, scale, box)
    args = unit, box[:2], scale, window
    return dict(box=box, dark=_summary(dark, *args), light=_summary(light, *args),
                visible=_summary(np.maximum(dark, light, out=dark), *args))
