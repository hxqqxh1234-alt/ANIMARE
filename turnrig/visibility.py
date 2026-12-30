"""Evaluate moving normal-over masks. Coordinates are pixels, not atlas UVs.

Use placed alpha planes from the actual pose, or place source planes by
affine transforms for pre-rig trials. A layer's scope travels with the
layer, independently of the receiving surfaces. No image is mutated.
"""
import cv2 as cv
import numpy as np


def _alpha(a, shape):
    a = np.asarray(a)
    if a.ndim != 2 or not a.size or a.shape != shape or a.dtype != np.uint8:
        raise ValueError('expected registered 8-bit alpha')
    return a


def _affine(m):
    a = np.asarray(m, dtype=np.float64)
    if a.shape == (2, 3):
        a = np.vstack([a, (0., 0., 1.)])
    if (a.shape != (3, 3) or not np.isfinite(a).all() or
            not np.array_equal(a[2], [0., 0., 1.]) or abs(np.linalg.det(a[:2,:2])) < 1e-9):
        raise ValueError('expected an invertible affine transform')
    return a


def place(alpha, matrix, shape):
    """Place a crop by its forward map, first texel centre at (0,0)."""
    m = _affine(matrix)
    a = _alpha(alpha, np.shape(alpha))
    if len(shape) != 2 or any(type(s) is not int or s <= 0 for s in shape):
        raise ValueError('invalid output shape')
    return cv.warpAffine(a, m[:2], (shape[1], shape[0]), flags=cv.INTER_LINEAR,
                         borderMode=cv.BORDER_CONSTANT, borderValue=0)


def _union(planes, shape):
    # Quantise only after the last receiver. Overlapping translucent
    # receivers have greater coverage than either alone.
    transmittance = np.ones(shape, np.float32)
    for plane in planes:
        transmittance *= 1. - plane.astype(np.float32) / 255.
    return 1. - transmittance


def _rules(order, links, scopes):
    found = set()
    if len(set(order)) != len(order) or not set(links) <= set(order) or not set(scopes) <= set(links):
        raise ValueError('unknown layer, duplicate ID or unused clipping scope')
    for name in order:
        if name in links:
            hosts = links[name]
            if (not isinstance(hosts, (list, tuple)) or not hosts or
                    len(hosts) != len(set(hosts)) or not set(hosts) <= found):
                raise ValueError('clip needs distinct, earlier receivers')
        found.add(name)


def single_clips(order, links):
    """Translate only simple whole-piece clips into a TurnRig poses.clips dict."""
    _rules(order, links, {})
    if any(len(hosts) != 1 or hosts[0] in links for hosts in links.values()):
        raise ValueError('split or bake multi-receiver/nested clips before native export')
    return {name: hosts[0] for name, hosts in links.items()}


def clip_stack(alphas, links, *, scopes=None):
    """Evaluate a bottom-to-top ordered mapping of already placed alpha planes.

    links[target] is a list of receivers. A scope is a placed 8-bit
    fraction of the target subject to the clip, not its source alpha.
    For fractional placement use pose_rgba() instead. A moving
    shadow and solid cloth on the same pixel require separate layers.
    """
    scopes = {} if scopes is None else scopes
    _rules(list(alphas), links, scopes)
    if not alphas:
        raise ValueError('empty stack')
    shape = np.shape(next(iter(alphas.values())))
    result = {}
    for name, plane in alphas.items():
        a = _alpha(plane, shape)
        if name not in links:
            result[name] = a
            continue
        mask = _union((result[k] for k in links[name]), shape)
        if name in scopes:
            fraction = _alpha(scopes[name], shape).astype(np.float32) / 255.
            mask = 1. - fraction * (1. - mask)
        result[name] = np.rint(a * mask).astype(np.uint8)
    return result


def pose_rgba(image, matrix, shape, *, receivers=(), scope=None):
    """Warp straight RGBA and limit it to the union of placed receiver planes.

    Scope travels with the target. Split solid and shadow contributions
    in premultiplied colour BEFORE sampling to avoid tinting the solid
    or cutting it at a filter edge. Returns straight RGBA.
    """
    src = np.asarray(image)
    if src.ndim != 3 or not src.size or src.shape[2] != 4 or src.dtype != np.uint8:
        raise ValueError('expected a straight RGBA crop')
    if len(shape) != 2 or any(type(s) is not int or s <= 0 for s in shape):
        raise ValueError('invalid output shape')
    if scope is not None and not receivers:
        raise ValueError('scope needs a receiver')
    m = _affine(matrix)
    def warp(values):
        return cv.warpAffine(values, m[:2], shape[::-1], flags=cv.INTER_LINEAR,
                             borderMode=cv.BORDER_CONSTANT)
    premul = src.astype(np.float32)
    premul[:,:,:3] *= premul[:,:,3:] / 255.
    out = warp(premul)
    if receivers:
        gate = _union((_alpha(a, shape) for a in receivers), shape)
        if scope is None:
            out *= gate[:,:,None]
        else:
            frac = _alpha(scope, src.shape[:2]).astype(np.float32) / 255.
            out -= warp(premul * frac[:,:,None]) * (1. - gate[:,:,None])
    out[:,:,:3] *= (255. / np.maximum(out[:,:,3:], .5))
    result = np.rint(out).clip(0,255).astype(np.uint8)
    result[result[:,:,3] == 0] = 0
    return result


def sweep(footprint, backing, covers, states, *, withdraw=(), guard=0):
    """Compute actual reveal and missing support in backing coordinates.

    footprint is the intended material domain, backing the material
    actually present. covers contains registered neutral alpha planes.
    states[name][id] maps each cover from rest into backing coordinates.
    None removes the cover. To use posed geometry/opacity or actual
    cutouts supply a placed uint8 plane instead of a transform. Use
    inv(backing_pose) @ cover_pose for transforms in a common canvas.
    'rest' is implicit. Withdrawals are extra inspections, not motion.
    """
    shape = np.shape(footprint)
    base = _alpha(footprint, shape)
    have = _alpha(backing, shape)
    if (not covers or not states or 'rest' in states or not set(withdraw) <= set(states)
            or type(guard) is not int or not 0 <= guard <= max(shape)):
        raise ValueError('invalid covers, states, withdrawal or guard')
    rest = _union((_alpha(v, shape) for v in covers.values()), shape)
    missing = np.maximum(base.astype(np.int16) - have, 0)
    peak, inspection = np.zeros_like(base), np.zeros_like(base)
    first = np.zeros(shape, np.int32)
    rows = []
    for i, (name, pose) in enumerate(states.items(), 1):
        if set(pose) != set(covers):
            raise ValueError('each pose must account for every cover')
        planes = []
        for key, transform in pose.items():
            if transform is None:
                continue
            if isinstance(transform, np.ndarray) and transform.dtype == np.uint8:
                planes.append(_alpha(transform, shape))
            else:
                planes.append(place(covers[key], transform, shape))
        gain = np.maximum(rest - _union(planes, shape), 0)
        revealed = np.rint(base * gain).astype(np.uint8)
        absent = np.rint(missing * gain).astype(np.uint8)
        removal = name in withdraw
        if not removal:
            first[(first == 0) & (revealed > 0)] = i
            np.maximum(peak, revealed, out=peak)
        np.maximum(inspection, revealed, out=inspection)
        rows.append(dict(name=name, withdrawal=removal, exposed=int(np.count_nonzero(revealed)),
                         missing=int(np.count_nonzero(absent)), deficit=int(absent.sum())))
    def needed(delta):
        area = delta > 0
        if guard:
            window = cv.getStructuringElement(cv.MORPH_ELLIPSE, (2*guard+1,)*2)
            area = cv.dilate(area.astype(np.uint8), window) > 0
        return area & (rest > 0) & (base > 0)
    return dict(poses=rows, motion=needed(peak), required=needed(inspection),
                gain=peak, inspectGain=inspection, first=first,
                missing=needed(peak) & (missing > 0), inspectMissing=needed(inspection) & (missing > 0))
