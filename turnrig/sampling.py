"""Visible source-colour permissions for one registered receiver material.

Coordinates refer to the original pixel grid. A mask describes a pool of
possible observations. A fitted colour may depend on many observations.
"""
import cv2 as cv
import numpy as np
from .underpaint import _alpha


def _binary(mask, shape):
    values = _alpha(mask, shape)
    if np.any((values != 0) & (values != 255)):
        raise ValueError('expected binary 0/255 masks')
    return values != 0


def permit(source, layer, above, allowed, forbidden, repair, *, surface=None):
    """Find eligible source coordinates and unsupported repair requests.

    source and layer are straight uint8 RGBA. above is the effective uint8
    alpha of all higher layers, including shadows. All other masks are
    registered uint8 0/255. allowed identifies the same material by hand or
    by an independent partition. forbidden excludes observations only.
    Outside surface, neither observation nor propagation is permitted.

    Only four-connected paths through clean observations or requested
    repairs count. Use samples and (repair & ~pending) with a component-
    aware solver. A global fit must be restricted to one component.
    Rejection counts partition allowed by the first applicable reason.
    """
    source, layer = np.asarray(source), np.asarray(layer)
    if (source.ndim != 3 or source.shape[2] != 4 or source.dtype != np.uint8 or
            layer.shape != source.shape or layer.dtype != np.uint8):
        raise ValueError('expected registered uint8 RGBA source and receiver')
    shape = source.shape[:2]
    above = _alpha(above, shape)
    take = _binary(allowed, shape)
    block = _binary(forbidden, shape)
    target = _binary(repair, shape)
    scope = np.ones(shape, bool) if surface is None else _binary(surface, shape)
    requested = int(take.sum())
    rejected = {}

    def exclude(reason, mask):
        rejected[reason] = int(np.count_nonzero(take & mask))
        take[mask] = False

    exclude('repair', target)
    exclude('outsideSurface', ~scope)
    exclude('forbidden', block)
    exclude('sourceAlpha', source[:, :, 3] != 255)
    exclude('layerAlpha', layer[:, :, 3] != 255)
    exclude('covered', above != 0)
    exclude('differentRGB', (source[:, :, :3] != layer[:, :, :3]).any(axis=2))

    inside = target & scope
    n, ids = cv.connectedComponents((take | inside).astype('uint8'), connectivity=4)
    has_target = np.zeros(n, bool)
    has_sample = np.zeros(n, bool)
    has_target[ids[inside]] = True
    has_sample[ids[take]] = True
    exclude('disconnected', ~has_target[ids])
    pending = target & ~has_sample[ids]
    report = dict(allowed=requested, samples=int(take.sum()), rejected=rejected,
                  repair=int(target.sum()), pending=int(pending.sum()),
                  outsideSurface=int((target & ~scope).sum()),
                  liveComponents=int((has_target & has_sample).sum()),
                  emptyComponents=int((has_target & ~has_sample).sum()),
                  status='manual' if pending.any() else 'ok' if target.any() else 'no-repair')
    return dict(samples=take.astype('uint8')*255, pending=pending.astype('uint8')*255,
                repair=target.astype('uint8')*255, report=report)


def assert_samples(permission, declared, *, for_repair=None):
    """Reject a declared observation outside the permitted source pool.

    For a single fit, pass its nonempty target mask as for_repair to
    disallow mixing even independently supported components.
    """
    shape = permission['samples'].shape
    allowed = _binary(permission['samples'], shape)
    claimed = _binary(declared, shape)
    if for_repair is not None:
        target = _binary(for_repair, shape)
        live = _binary(permission['repair'], shape) & ~_binary(permission['pending'], shape)
        if not target.any() or (target & ~live).any():
            raise ValueError('need a supported repair target')
        _, ids = cv.connectedComponents((allowed | live).astype('uint8'), connectivity=4)
        groups = np.unique(ids[target])
        if len(groups) != 1:
            raise ValueError('separate disconnected fits')
        allowed &= ids == groups[0]
    excess = claimed & ~allowed
    if excess.any():
        y, x = np.unravel_index(excess.argmax(), shape)
        raise ValueError(f'{int(excess.sum())} samples outside permission, first at ({x}, {y})')
    return int(claimed.sum())
