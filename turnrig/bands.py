"""Local ablation options for broad strokes interrupted by an occluder.

The same visible ends admit both a connection and two separate marks.
Expose alternatives, never use colour compatibility alone as a verdict.
All endpoints, colours and widths are estimated on the visible sides.
"""
import cv2 as cv
import numpy as np
from .underpaint import _rgb, _alpha


def _distance(a,b):
    return np.abs(a-b).max(axis=-1)


def _profile(src, start, valid, inward, contrast):
    """Run lengths across the contact; median over four samples along it."""
    rows = np.arange(len(start))[:,None]
    cols = start[:,None] - inward*np.arange(1,5)
    usable = ((cols>=0) & (cols<src.shape[1])).all(1)
    cols = cols.clip(0,src.shape[1]-1)
    usable &= valid[rows,cols].all(1)
    colour = np.median(src[rows,cols],axis=1)
    step = _distance(colour[1:],colour[:-1])
    candidates = np.flatnonzero((step>=contrast) & usable[:-1] & usable[1:])
    if len(candidates) < 2:
        return []
    # Collapse antialiased transitions, without merging two distinct strokes.
    peaks = [int(q[step[q].argmax()])+1 for q in
             np.split(candidates, np.flatnonzero(np.diff(candidates)>2)+1)]
    runs = []
    for lo,hi in zip(peaks,peaks[1:]):
        n = hi-lo
        flank = min(6,max(2,n//3))
        a,b = lo-flank,hi+flank
        if n<3 or a<0 or b>len(usable) or not usable[a:b].all():
            continue
        tone = np.median(colour[lo:hi],axis=0)
        upper = np.median(colour[a:lo],axis=0)
        lower = np.median(colour[hi:b],axis=0)
        strength = min(_distance(upper,tone), _distance(lower,tone))
        if (strength < contrast*1.5 or _distance(upper,lower) > .55*strength or
                np.median(_distance(colour[lo:hi],tone)) > .22*strength):
            continue
        # A space between two parallel marks itself has two contrasting
        # sides. Require more support along this contact for the flanking
        # material than for the putative mark. Abstain on ties.
        seen = colour[usable]
        tone_hits = _distance(seen,tone) < .3*strength
        flank_hits = np.minimum(_distance(seen,upper),_distance(seen,lower)) < .3*strength
        if np.count_nonzero(tone_hits) >= np.count_nonzero(flank_hits):
            continue
        center = np.median(start[lo:hi])
        if np.max(np.abs(start[a:b]-center)) > max(5,n*.65):
            continue
        runs.append(dict(center=np.array([center,(lo+hi-1)*.5]),width=n,
                         tone=tone,above=upper,below=lower,contrast=strength))
    return runs


def _pair(left,right):
    delta = right['center']-left['center']
    if delta[0]<3 or abs(delta[1]) > delta[0]*.36:
        return
    a,b = left['width'],right['width']
    scale = min(left['contrast'],right['contrast'])
    colour = _distance(left['tone'],right['tone'])/scale
    ground = max(_distance(left[k],right[k]) for k in ('above','below'))/scale
    if min(a,b) < .6*max(a,b) or colour > .28 or ground > .55:
        return
    return float(colour + ground*.5 + abs(a-b)/max(a,b) + abs(delta[1])/delta[0])


def _traces(src, gap, known, angle, contrast):
    h,w = gap.shape
    size = int(np.ceil(np.hypot(h,w)))+2
    transform = cv.getRotationMatrix2D(((w-1)/2,(h-1)/2),float(angle),1)
    transform[:,2] += .5*np.array([size-w,size-h])

    def rotate(x):
        return cv.warpAffine(x,transform,(size,size),flags=cv.INTER_NEAREST)

    paint = rotate(src)
    visible = rotate(known.astype('uint8'))>0
    mask = rotate(gap.astype('uint8'))
    _,lab,stats,_ = cv.connectedComponentsWithStats(mask,connectivity=4)
    for i,(x,y,cols,rows,n) in enumerate(stats.tolist()[1:],1):
        if n<9 or cols<3 or rows<7:
            continue
        piece = lab[y:y+rows,x:x+cols]==i
        l = x + np.argmax(piece,axis=1)
        r = x + cols-1-np.argmax(piece[:,::-1],axis=1)
        # Forbid jumping across a second hole, another part or protected ink.
        solid = (r-l+1)==piece.sum(1)
        window = slice(y,y+rows)
        valid = visible[window]&solid[:,None]
        a = _profile(paint[window],l,valid,1,contrast)
        b = _profile(paint[window],r,valid,-1,contrast)
        for c in a+b:
            c['center'][1] += y
        for u in a:
            for v in b:
                score = _pair(u,v)
                if score is None:
                    continue
                back = cv.invertAffineTransform(transform)
                ends = [back[:,:2]@e['center']+back[:,2] for e in (u,v)]
                yield dict(contacts=[p.tolist() for p in ends],rank=score,angle=float(angle),
                           widths=[u['width'],v['width']],
                           **{k:[e[k].tolist() for e in (u,v)] for k in ('tone','above','below')})


def _strip(shape, row):
    a,b = np.array(row['contacts'])
    angle = np.deg2rad(row['angle'])
    xaxis = np.array([np.cos(angle),np.sin(angle)])
    yaxis = np.array([-xaxis[1],xaxis[0]])
    span = (b-a)@xaxis
    if not np.isfinite(span) or span < 1 or min(row['widths']) < 1:
        raise ValueError('inconsistent band endpoints')
    y,x = np.indices(shape,dtype=float)
    x -= a[0]
    y -= a[1]
    u = (x*xaxis[0] + y*xaxis[1])/span
    v = yaxis[0]*x + yaxis[1]*y - u*((b-a)@yaxis)
    wa,wb = row['widths']
    width = wa+(wb-wa)*u.clip(0,1)
    active = (np.abs(v)<width*.5+1.5)&(u>=-.25)&(u<=1.25)
    return active, u, v, width, span


def _domain(gap, active, u, v, width):
    core = (np.abs(v)<width*.3)&(u>=.15)&(u<=.85)
    if not core.any() or not gap[core].all():
        return None
    _, labels = cv.connectedComponents((gap & active).astype('uint8'), connectivity=4)
    components = np.unique(labels[core])
    if len(components) != 1 or components[0] == 0:
        return None
    return labels == components[0]


def bands(rgb, repair, *, samples=None, contrast=32, angles=tuple(range(0,180,30)), limit=16):
    """Find pairs to review. Inputs are a local RGB crop and disjoint binary masks.

    Results are geometry/colour proposals sorted by endpoint agreement.
    Ranking does not measure whether an invisible interruption exists.
    Angles describe the scan direction in image coordinates, in degrees.
    """
    src, mask = _rgb(rgb,repair)
    gap = mask!=0
    seen = 255-mask if samples is None else _alpha(samples,mask.shape)
    known = seen==255
    if (not gap.any() or not known.any() or np.any(known&gap)
            or np.any(gap & (mask!=255)) or np.any((seen!=0)&~known)
            or type(limit) is not int or not 1<=limit<=128
            or type(contrast) is not int or not 1<=contrast<=255
            or not isinstance(angles,(list,tuple)) or not 1<=len(angles)<=36
            or any(type(a) not in (int,float) or not np.isfinite(a) for a in angles)):
        raise ValueError('invalid sampling, scan angle or repair domain')
    clean = np.where(known[:,:,None],src,0).astype(np.uint8)
    proposals = [row for angle in angles for row in _traces(clean,gap,known,angle,contrast)]
    selected, masks = [], []
    for row in sorted(proposals,key=lambda r:r['rank']):
        active,u,v,width,span = _strip(gap.shape,row)
        # The middle of the entire segment must lie inside one interruption.
        ink = _domain(gap,active,u,v,width)
        if ink is None:
            continue
        if any((other&ink).any() for other in masks):
            continue
        row.update(pixels=int(ink.sum()),id=len(selected)+1)
        selected.append(row)
        masks.append(ink)
        if len(selected)>=limit:
            break
    return selected


def variant(base, repair, row, *, stop=None):
    """Interpolate across one nominated pair, on the supplied backing only.

    stop=None joins. A [start,end] interval in [0,1] specifies which part
    of the hidden span must stay bare. This interval is a user choice,
    never a fact deduced from the exposed colours. Return a new image and
    its work area, leaving the original arrays unchanged.
    """
    src, mask = _rgb(base,repair)
    if np.any((mask!=0)&(mask!=255)):
        raise ValueError('repair must be binary')
    active,u,v,width,span = _strip(mask.shape,row)
    area = _domain(mask>0,active,u,v,width)
    if area is None:
        raise ValueError('pair outside the nominated gap')
    t = u[area].clip(0,1)
    z,w = v[area],width[area]
    def field(k):
        a,b = np.asarray(row[k],float)
        return a+t[:,None]*(b-a)
    amount = np.clip(.5+w*.5-np.abs(z),0,1)
    if stop is not None:
        if (not isinstance(stop,(tuple,list)) or len(stop)!=2
                or not all(type(a) in (int,float) for a in stop) or not 0<=stop[0]<stop[1]<=1):
            raise ValueError('expected an ordered normalised interruption interval')
        d = np.maximum(stop[0]-t,t-stop[1])*span
        amount *= np.clip(.5+d,0,1)
        if stop[0]==0:amount[t<=stop[1]-.5/span] = 0
        if stop[1]==1:amount[t>=stop[0]+.5/span] = 0
    k = (.5 + z/(w+1)).clip(0,1)[:,None]
    ground = field('above')*(1-k) + field('below')*k
    target = ground + amount[:,None]*(field('tone')-ground)
    out = src.copy()
    out[area] = np.rint(target).clip(0,255).astype(np.uint8)
    return out, area.astype(np.uint8)*255
