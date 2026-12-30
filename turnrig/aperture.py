"""Find possible negative space inside a coarse cutout. No ground truth inputs."""
import cv2 as cv
import numpy as np
from .underpaint import _rgb, _alpha, smooth_surface, crossed_surface


def _nearest(rgb, samples):
    distance, ids = cv.distanceTransformWithLabels(
        (~samples).astype('uint8'), cv.DIST_L2, 5, labelType=cv.DIST_LABEL_PIXEL)
    palette = np.empty((int(ids.max())+1, 3), dtype=np.uint8)
    palette[ids[samples]] = rgb[samples]
    return palette[ids], distance


def _error(x, y):
    return np.abs(x.astype(np.int16)-y).max(axis=-1)


def _inner_band(flat, base, core, valid, width):
    """Estimate edge coverage against a local rim colour. Never chase a gradient out of the frame."""
    dist = cv.distanceTransform((~core).astype('uint8'), cv.DIST_L2, 5)
    candidates = (dist <= width) & valid
    rim = (dist > width) & (dist <= width+2) & valid & (_error(flat, base) >= 36)
    result = np.full(core.shape, 255, np.uint8)
    result[core] = 0
    if not rim.any():
        return result
    edge, distance = _nearest(flat, rim)
    u, v = flat.astype(np.float32)-base, edge.astype(np.float32)-base
    frac = ((u*v).sum(2) / np.maximum(1., (v*v).sum(2))).clip(0,1)
    residual = np.abs(u - frac[:,:,None]*v).max(2)
    good = (candidates & (distance <= width+2) & (residual <= 7) &
            (np.abs(v).max(2) >= 36) & (frac < .98))
    # Retain coverage at the boundary. A true inner core must remain open.
    good &= (~core | (frac >= .06) &
             (cv.erode(core.astype('uint8'), np.ones((3,3), 'uint8')) == 0))
    result[good] = np.rint(255*frac[good]).astype('uint8')
    return result


def _island_evidence(source, samples, island, front, tol):
    """Texture fallback: an observed island with its own contrast rim.

    This can flag a gap between two strands where a smooth fit fails.
    A similarly painted inlay is a counterexample, so this evidence is
    never sufficient for automatic removal.
    """
    kernel = cv.getStructuringElement(cv.MORPH_CROSS,(3,3))
    border = island & (cv.erode(island.astype('uint8'),kernel)==0)
    exposed = (cv.erode((front>=245).astype('uint8'),kernel)==0) & border
    if exposed.sum() > .15*border.sum() or not border.any():
        return None
    ring = (cv.dilate(island.astype('uint8'),np.ones((5,5),'uint8'))!=0) & ~island & (front>=128)
    if ring.sum() < .75*border.sum():
        return None
    inside = source[island]
    if np.ptp(np.percentile(inside,[10,90],axis=0),axis=0).max() <= 2:
        return None  # uniform insert on a nonuniform receiver
    _,counts = np.unique(inside,axis=0,return_counts=True)
    if counts.max() > len(inside)*.5:
        return None
    tone = np.median(inside,axis=0)
    outside = np.abs(source[ring]-tone).max(1)
    lo, mid = np.percentile(outside,[15,50])
    if lo < tol*.75 or mid < 2*tol:
        return None
    # Require support from opposite directions, not just one nearest patch.
    y,x = np.where(samples & (np.abs(source-tone).max(2)<=tol))
    if len(y)<6:
        return None
    yy,xx = np.where(island)
    vec = np.column_stack([x-xx.mean(),y-yy.mean()])
    angle = np.sort(np.arctan2(vec[:,1],vec[:,0]))
    spread = 2*np.pi-np.diff(angle,append=angle[0]+2*np.pi).max()
    if spread < 2*np.pi/3:
        return None
    # Checking just mean colour mistakes bright paint gradients for holes.
    # Require agreement with the exterior palette across the island.
    palette = source[samples]
    observed = inside[::max(1,(len(inside)+511)//512)]
    palette = palette[::max(1,(len(palette)+8191)//8192)]
    errors,_ = cv.batchDistance(np.float32(observed),np.float32(palette),
                                cv.CV_32F,normType=cv.NORM_L2,K=1)
    high = float(np.percentile(errors,90))
    if high > max(3,tol*.25):
        return None
    return dict(rim=round(float(mid),2),sectorDegrees=round(float(np.degrees(spread)),1),
                palette90=round(high,2))


def openings(rgb, front, donors, *, protect=None, tolerance=16, edge=2, min_area=5):
    """Compare enclosed islands to a smooth material visible outside the front.

    RGB is the composite. front is coarse 8-bit coverage. donors are
    trusted, *visible* receiver samples at full coverage, not the hidden
    image. protect is an optional nonzero veto. No learned palette. Work
    per local material/attachment. A complete colour match on a flat
    surface is observationally ambiguous and yields a proposal only.
    Returns suggested alpha, a separate less conservative proposal, the
    receiver estimate for changed pixels, island IDs and decision records.
    """
    src, alpha = _rgb(rgb, front)
    shape = alpha.shape
    trusted = _alpha(donors, shape) == 255
    locked = np.zeros(shape, bool) if protect is None else _alpha(protect, shape) > 0
    if (not trusted.any() or not alpha.any() or np.any(trusted & (alpha > 0)) or
            type(tolerance) is not int or not 1 <= tolerance <= 64 or
            type(edge) is not int or not 0 <= edge <= 8 or
            type(min_area) is not int or min_area < 1):
        raise ValueError('provide separate front and trusted receiver samples, and valid limits')
    accepted, proposal, patch = alpha.copy(), alpha.copy(), src.copy()
    near, distance = _nearest(src, trusted)
    try:
        field, evidence = crossed_surface(src, trusted.astype('uint8')*255, alpha)
    except ValueError:
        field = None
    prediction = near if field is None else field
    seed = (_error(src, prediction) <= tolerance*2) & (alpha >= 245)
    # A thin fringe against existing air is not a concealed hole.
    _, groups, stats, _ = cv.connectedComponentsWithStats(seed.astype('uint8'), connectivity=4)
    safe = cv.erode((alpha >= 245).astype('uint8'), np.ones((3,3), 'uint8'),
                    borderType=cv.BORDER_CONSTANT, borderValue=0) != 0
    depth = cv.distanceTransform((alpha >= 245).astype('uint8'), cv.DIST_L2,5)
    extent = np.count_nonzero(alpha)
    ids = np.zeros(shape, np.int32)
    release = np.zeros(shape, np.int32)
    cases = []
    for label, (x, y, w, h, area) in enumerate(stats[1:].tolist(), 1):
        if area < min_area or not (x and y) or x+w==shape[1] or y+h==shape[0]:
            continue
        here = np.s_[y:y+h, x:x+w]
        one = groups[here] == label
        mouth = int(np.count_nonzero(~safe[here][one]))
        if mouth and (depth[here][one].max() < max(3,2*edge) or
                      area > extent*.6 or mouth > 2*np.sqrt(area)):
            continue
        key = len(cases) + 1
        ids[here][one] = key
        item = dict(id=key, box=[x, y, x+w, y+h], area=area, mouth=mouth, status='review')
        cases.append(item)
        if locked[here][one].any():
            item.update(status='keep', reason='protected')
            continue
        pad = max(edge+4, int(2.5 * distance[here][one].max()), max(w,h))
        box = np.s_[max(0,y-pad):y+h+pad, max(0,x-pad):x+w+pad]
        anchor = trusted[box]
        island = groups[box] == label
        valid = (alpha[box] >= 245) & ~locked[box] & ((groups[box] == 0) | island)
        # The nearest visible sample may be many pixels away on a ramp.
        # Fit a collar beyond the seed; re-grow only through compatible colours.
        radius = max(edge+3, (max(w, h)+1)//2)
        edit = cv.dilate(island.astype('uint8'), np.ones((2*radius+1,)*2, 'uint8')) > 0
        edit &= valid
        if field is not None:
            ground = field[box]
            item.update(fit='cross')
            scatter = evidence['held97']
        else:
            try:
                ground, fit = smooth_surface(src[box], anchor.astype('uint8')*255,
                                             edit.astype('uint8')*255, variation_limit=tolerance*.55)
            except ValueError:
                info = _island_evidence(src[box],anchor,island,alpha[box],tolerance)
                if info is None:
                    item.update(reason='unresolved-material')
                else:
                    # Keep the original colour in the hole on the receiver.
                    # Leave the unobserved mate and mixed edge to review.
                    item.update(reason='textured-window',**info)
                    proposal[box][island] = 0
                    release[box][island] = key
                continue
            item.update(fit=fit['fit'])
            scatter = fit['residual80']
        # Extrapolation from a single side is insufficient to infer ownership.
        hull = cv.convexHull(cv.findNonZero(anchor.astype('uint8')))
        inside = cv.fillConvexPoly(np.zeros_like(anchor, 'uint8'), hull, 1)
        if not inside[island].all():
            item.update(reason='one-sided')
            continue
        # Refine candidate coverage after the exterior-only fit.
        residual = _error(src[box], ground)
        core = island & (residual <= tolerance)
        item.update(median=float(np.median(residual[island])),
                    scatter=round(float(scatter),3))
        if core.sum() < max(min_area, .55*area):
            item.update(status='keep', reason='different-material')
            continue
        _, parts = cv.connectedComponents(((residual <= tolerance) & edit).astype('uint8'), connectivity=4)
        core = np.isin(parts, np.unique(parts[core]))
        if (not mouth and not safe[box][core].all()) or locked[box][core].any():
            item.update(reason='unbounded')
            continue
        if mouth:
            exposed_ends = core & ~safe[box]
            near_donor = cv.dilate(anchor.astype('uint8'),np.ones((5,5),'uint8')) != 0
            if (not exposed_ends.any() or not near_donor[exposed_ends].all() or
                    exposed_ends.sum() > 2*np.sqrt(core.sum())):
                item.update(reason='unbounded')
                continue
        if (cv.dilate(core.astype('uint8'), np.ones((3,3), 'uint8')).astype(bool) & ~edit & valid).any():
            item.update(reason='unbounded')
            continue
        band = _inner_band(src[box], ground, core, valid & edit, edge)
        exposed = core & (band == 0)
        if exposed.sum() < min_area:
            item.update(reason='no-clean-core')
            continue
        err = residual[exposed]
        pred = ground[exposed].astype(np.float32)
        obs = src[box][exposed].astype(np.float32)
        variation = np.ptp(np.percentile(pred, [5,95], axis=0), axis=0).max()
        centred = obs - obs.mean(axis=0)
        direction = pred - pred.mean(axis=0)
        score = float((centred*direction).sum() /
                      max(1.e-6, np.linalg.norm(centred)*np.linalg.norm(direction)))
        item.update(span=round(float(variation),3), alignment=round(score,4),
                    error90=float(np.percentile(err,90)), pixels=int(exposed.sum()))
        if item['error90'] > max(5., .65*tolerance):
            item.update(reason='weak-fit')
            continue
        change = (band < proposal[box]) & valid
        proposal[box][change] = band[change]
        release[box][change] = key
        patch[box][change] = ground[change]
        # Repeated beads or a coincident solid fill can look exactly like holes.
        # Require a varying, aligned interior signal to recommend opening them.
        if variation >= max(4, 3*item['scatter']) and score >= .83 and item['error90'] <= max(3, .35*tolerance):
            accepted[box][change] = band[change]
            item.update(status='open', reason='continued-field')
        else:
            item.update(reason='colour-only')
    return dict(coverage=accepted, proposal=proposal, backing=patch, ids=ids, islands=cases,release=release,
                estimate=field, field=evidence if field is not None else None)
