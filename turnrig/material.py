"""Directional colour transfer for a local, already planned material.

Propagate from observed samples, then trace local tangents.
Only the observed samples can donate colour.
"""
import cv2 as cv
import numpy as np
from .underpaint import _alpha, _rgb

_CROSS = np.array([[0,1,0],[1,0,1],[0,1,0]],'uint8')


def _propagate(rgb, donor, solid):
    # The one-pixel frame makes all four offsets valid at image boundaries.
    ready = np.pad(donor,1)
    active = np.pad(solid & ~donor,1)
    h,w = ready.shape
    data = np.zeros((h*w,3),np.float32)
    data[ready.ravel()] = rgb[donor]
    step = np.array([-1,1,-w,w])
    frontier = np.flatnonzero(active & (cv.dilate(ready.astype('uint8'),_CROSS)>0))
    known,todo = ready.ravel(),active.ravel()
    while frontier.size:
        around = frontier[:,None]+step
        data[frontier] = data[around].sum(axis=1) / known[around].sum(axis=1)[:,None]
        known[frontier] = True
        todo[frontier] = False
        frontier = np.unique(around[todo[around]])
    base = data.reshape(h,w,3)[1:-1,1:-1].copy()
    mask = ready[1:-1,1:-1].copy()
    def neighbors(x):
        return cv.filter2D(x,-1,_CROSS.astype('float32'),borderType=cv.BORDER_CONSTANT)
    denom = np.maximum(1,neighbors(mask.astype('float32')))
    for _ in range(6):
        np.copyto(base,neighbors(base)/denom[:,:,None],where=(mask & ~donor)[:,:,None])
    return np.rint(base).clip(0,255).astype('uint8'),mask


def _field(rgb,valid,solid):
    # No derivative straddles a masked colour. Doubled angles let opposite
    # tangents vote for the same line.
    allowed = cv.erode(valid.astype('uint8'),np.ones((3,3),'uint8'),borderType=cv.BORDER_CONSTANT)
    gray = cv.cvtColor(rgb,cv.COLOR_RGB2GRAY).astype('float32')
    dx = cv.Sobel(gray,-1,1,0,scale=.125)
    dy = cv.Sobel(gray,-1,0,1,scale=.125)
    power = dx**2+dy**2
    factor = allowed/np.sqrt(power+9)
    raw = np.stack([(dy*dy-dx*dx)*factor,-2*dx*dy*factor,power*factor,allowed],axis=2)
    sums = np.zeros_like(raw)
    for r in (3,6,10,16,24,36,55):
        avg = cv.boxFilter(raw,-1,(2*r+1,2*r+1),borderType=cv.BORDER_CONSTANT)
        sums += avg/(r**1.6)
    # Retain the energy plane. Even dropping it after the tensor solve
    # changes OpenCV's remap rounding (the walk compounds those errors).
    q = np.empty((*solid.shape,3),np.float32)
    q[:,:,:2] = sums[:,:,:2]/np.maximum(sums[:,:,2:3]+.45*sums[:,:,3:4],1.e-6)
    q[:,:,2] = sums[:,:,2]/np.maximum(sums[:,:,3],1.e-6)
    q[~solid] = 0
    return cv.GaussianBlur(q,(3,3),.65)


def _sample(image,points):
    # Keep remap's destination dimensions in range even for long strokes.
    n = len(points)
    if not n:
        return np.empty((0,image.shape[2]),'float32')
    grid = np.pad(points,((0,(-n)%128),(0,0))).reshape(-1,128,2)
    return cv.remap(image,grid,None,cv.INTER_LINEAR,borderMode=cv.BORDER_CONSTANT).reshape(-1,image.shape[2])[:n]


def _vectors(angles):
    theta = np.arctan2(angles[:,1],angles[:,0])*.5
    return np.stack([np.cos(theta),np.sin(theta)],axis=1)


def _walk(start,v,field,palette,support):
    n = len(start)
    pos = start.copy()
    picked = np.zeros((n,3),'float32')
    distance = np.zeros(n,'float32')
    idx = np.arange(n)
    h,w = support.shape
    for i in range(1,85):
        if not idx.size:
            break
        old = np.rint(pos).astype(int)
        pos += v*.9
        x,y = np.rint(pos).astype(int).T
        ok = (x>=0)&(y>=0)&(x<w)&(y<h)
        x,y = x.clip(0,w-1),y.clip(0,h-1)
        ok &= support[y,x]&support[old[:,1],x]&support[y,old[:,0]]
        idx,pos,v = idx[ok],pos[ok],v[ok]
        z = _sample(palette,pos)
        hit = z[:,3]>.65
        picked[idx[hit]] = z[hit,:3]/z[hit,3,None]
        distance[idx[hit]] = i*.9
        idx,pos,v = idx[~hit],pos[~hit],v[~hit]
        if not idx.size:
            break
        q = _sample(field,pos)
        direction = _vectors(q)
        direction[(v*direction).sum(axis=1)<0] *= -1
        weight = np.minimum(1,np.hypot(q[:,0],q[:,1])*1.5)*.67
        v += weight[:,None]*(direction-v)
        v /= np.maximum(.001,np.linalg.norm(v,axis=1))[:,None]
    return picked,distance


def _trace(rgb,known,solid,base, *, refine=False):
    palette = np.dstack((rgb,known)).astype('float32')
    field = _field(rgb,known,solid)
    y,x = np.where(solid & ~known)
    pos = np.stack([x,y],axis=1).astype('float32')
    local = field[y,x]
    background = base[y,x]
    first = _estimate(pos,local,field,palette,solid,background)
    base[y,x] = first
    if refine:
        # One update to direction only. Predictions cannot raise confidence
        # or enter the palette, even when the first pass was very sharp.
        filled = np.where(solid[:,:,None],base,0)
        cue = _field(filled,solid,solid)[y,x,:2]
        s = local[:,:2]
        gain = np.linalg.norm(s,axis=1)[:,None]
        unit = cue*(gain/np.maximum(1.e-5,np.linalg.norm(cue,axis=1)[:,None]))
        turn = s + (unit-s)*.75
        field[y,x,:2] = turn*gain/np.maximum(1.e-5,np.linalg.norm(turn,axis=1)[:,None])
        base[y,x] = _estimate(pos,field[y,x],field,palette,solid,background)


def _estimate(pos,local,field,palette,solid,background):
    direction = _vectors(local)
    left,a = _walk(pos,-direction,field,palette,solid)
    right,b = _walk(pos,direction,field,palette,solid)
    t = a/np.maximum(a+b,.0001)
    t[a==0],t[b==0] = 1.,0.
    value = left*(1-t[:,None])+right*t[:,None]
    default = background.astype('float32')
    strength = np.hypot(local[:,0],local[:,1])
    weight = np.clip((strength-.23)/.42,0,1)
    length = np.maximum(a,b)
    weight *= np.where((a>0)&(b>0),1.,np.clip((24.-length)/19.,0,1))
    weight *= np.clip((80.-length)/42.,0,1)
    weight[length==0] = 0
    return np.rint(default+weight[:,None]*(value-default)).clip(0,255).astype('uint8')


def transfer(rgb, repair, samples=None, *, refine=False):
    """Return RGB plus a boolean mask of unanswered requests.

    Masks are disjoint and binary (0 or 255). Neither mask includes
    transparent holes, other surfaces or mixed pixels. Unsupported
    components keep their original value and MUST be reviewed.
    """
    source,area = _rgb(rgb,repair)
    take = 255-area if samples is None else _alpha(samples,area.shape)
    if (np.any((area!=0)&(area!=255)) or np.any((take!=0)&(take!=255))
            or not area.any() or (area&take).any()):
        raise ValueError('need disjoint binary colour permissions')
    donors = take>0
    region = area>0
    solid = donors | region
    base, reached = _propagate(source,donors,solid)
    _,ids,stats,_ = cv.connectedComponentsWithStats(solid.astype('uint8'),connectivity=4)
    out = source.copy()
    for k in np.unique(ids[region & reached]):
        x,y,w,h,_ = stats[k]
        sub = np.s_[y:y+h,x:x+w]
        island = ids[sub]==k
        clean = donors[sub]&island
        masked = np.where(clean[:,:,None],source[sub],0)
        ground = base[sub]
        if w*h>=9:
            _trace(masked,clean,island,ground,refine=refine)
        keep = island & ~clean
        out[sub][keep] = ground[keep]
    return out,region & ~reached
