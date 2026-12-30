"""Contain edges that already include a painted aperture.

Use visibility.pose_rgba for uncut paint (product alpha). This separate
operation is a ceiling for a pre-bounded asset, not a replacement for
normal clipping. It never tries to infer the missing opaque original.
"""
import cv2 as cv
import numpy as np
from .visibility import _affine, _alpha, _union, pose_rgba


def bounded_pose(image, matrix, shape, *, receivers, scope=None):
    """Limit placed coverage, without multiplying a baked edge twice.

    The foreground is straight RGBA, receivers are already placed 8-bit
    masks on the output canvas. Only the moving fraction specified by
    scope is limited. With no scope the whole foreground is bounded.
    Use the gate constructed for this pose, including at neutral. Check
    rest and return; a mismatched gate can legitimately remove paint.
    """
    if not receivers:
        raise ValueError('provide at least one placed receiving surface')
    src = np.asarray(image)
    shape = tuple(shape)
    if (src.ndim != 3 or not src.size or src.shape[2] != 4 or src.dtype != np.uint8 or
            len(shape) != 2 or any(type(n) is not int or n <= 0 for n in shape)):
        raise ValueError('expected a straight RGBA crop and a positive canvas shape')
    gate = _union((_alpha(a,shape) for a in receivers), shape)
    if scope is None:
        out = pose_rgba(src, matrix, shape)
        np.minimum(out[:,:,3], np.rint(255*gate).astype(np.uint8), out=out[:,:,3])
        out[out[:,:,3] == 0] = 0
        return out

    # Splitting colour before the warp prevents a coloured shadow from
    # contaminating an unbounded cloth edge during sub-pixel sampling.
    trans = _affine(matrix)
    fraction = _alpha(scope,src.shape[:2]).astype(np.float32)[:,:,None]/255.
    base = src.astype(np.float32)
    base[:,:,:3] *= base[:,:,3:]/255.

    def warp(v):
        return cv.warpAffine(v, trans[:2], shape[::-1], flags=cv.INTER_LINEAR,
                             borderMode=cv.BORDER_CONSTANT)

    moving = warp(base*fraction)
    body = warp(base*(1.-fraction))
    scale = np.minimum(1., 255.*gate/np.maximum(1.e-8, moving[:,:,3]))
    pixels = body + moving*scale[:,:,None]
    pixels[:,:,:3] *= 255./np.maximum(.5,pixels[:,:,3:])
    result = np.rint(pixels).clip(0,255).astype(np.uint8)
    result[result[:,:,3] == 0] = 0
    return result


def rest_excess(image, receivers, *, scope=None):
    """Alpha that the supplied neutral gate would already remove."""
    src = np.asarray(image)
    shape = src.shape[:2]
    at_rest = bounded_pose(src, np.eye(3), shape, receivers=receivers, scope=scope)
    return np.maximum(0, src[:,:,3].astype(np.int16)-at_rest[:,:,3]).astype(np.uint8)
