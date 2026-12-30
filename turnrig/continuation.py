"""Evidence for continuing isolated paint across a local opaque interruption.

All observations are made outside the write domain. The two-end test is a
hypothesis about visible ink, not evidence that a hidden motif must join.
"""
from itertools import combinations
import cv2 as cv
import numpy as np
from .underpaint import _rgb, _alpha, smooth_surface
from .aperture import _nearest


def _ridges(rgb, valid, radius, threshold):
    # Opposite neighbours must see a similar field and a colour excursion
    # on both sides. A single boundary between two flat colours is not ink.
    near, _ = _nearest(rgb, valid)
    pad = np.pad(near.astype(np.int16), ((radius,radius),(radius,radius),(0,0)), mode='edge')
    h,w = valid.shape
    def read(x,y):
        return pad[radius+y:radius+h+y,radius+x:radius+w+x]
    center = read(0,0)
    peaks = np.zeros_like(valid)
    for size in sorted({2, max(2,radius//2), radius}):
        d = max(1,round(.707*size))
        for u,v in [(size,0),(0,size),(d,d),(d,-d)]:
            l, r = read(u,v), read(-u,-v)
            contrast = np.abs(2*center-l-r).max(2)
            across = np.abs(l-r).max(2)
            peaks |= (contrast >= 2*threshold) & (contrast > 2*across)
    return peaks & valid


def _sample(image, xy, method=cv.INTER_LINEAR):
    return cv.remap(image, xy.astype(np.float32), None, method, borderMode=cv.BORDER_CONSTANT)


def _runs(mask):
    r = np.diff(np.pad(mask.astype(np.int8),1))
    return zip(np.where(r==1)[0], np.where(r==-1)[0])


def _probe(src, ink, valid, p, away, normal, width, length):
    """Follow the centre crossing successive slices, heading away from the hole."""
    limit = int(np.clip(max(2*width, .55*length), 7, 30))
    side = int(np.ceil(width+limit*.72+3))
    offsets = np.arange(-2*side, 2*side+1) * .5
    rays = p + np.arange(limit)[:,None,None]*away + offsets[None,:,None]*normal
    samples = _sample(ink, rays, cv.INTER_NEAREST)
    allowed = _sample(valid, rays, cv.INTER_NEAREST)
    colours = _sample(src,rays,cv.INTER_NEAREST)
    centers = []
    last = 0.
    for i, row in enumerate(samples):
        intervals = [(offsets[a],offsets[b-1]) for a,b in _runs(row) if
                     a and b<len(row) and allowed[i,a-1] and allowed[i,b]]
        if intervals:
            lo,hi = min(intervals,key=lambda seg:abs(.5*sum(seg)-last))
            middle = (lo+hi)*.5
            if abs(middle-last) <= max(1.8, width*.45) and hi-lo <= 2*width+2:
                tone = colours[i,int(round(2*(middle+side)))].astype(float)
                if len(centers)>1 and np.abs(tone-previous).max()>44:
                    # On a one-pixel antialiased line the darkest tap
                    # can jump sideways while the geometric centre moves.
                    segment = colours[i,int(2*(lo+side)):int(2*(hi+side))+1]
                    error = np.abs(segment-previous).max(1)
                    if error.min()>68:
                        break
                    tone = segment[error.argmin()].astype(float)
                previous = tone
                last = middle
                centers.append([i,middle,hi-lo+.5])
                continue
        if i>max(3,width*.6) and (not centers or centers[-1][0] < i-1):
            break
    if len(centers) < 2:
        return None
    d,v,s = np.array(centers).T
    if d[0] > max(3,width*.55):
        return None
    # Slope and residual in the chord frame. Reject flares, corners and T bars.
    unstable = np.flatnonzero(np.abs(s-np.median(s[:3])) > max(1.85,.45*np.median(s[:3])))
    short = len(centers) < 5 or bool(len(unstable))
    if len(unstable):
        end = int(unstable[0])
        if end<2:
            return None
        d,v,s = d[:end],v[:end],s[:end]
    slope, intercept = (0.,np.median(v)) if short else np.polyfit(d,v,1)
    residual = np.percentile(np.abs(v-(slope*d+intercept)),90)
    size = float(np.median(s))
    if np.ptp(np.percentile(s,[10,90])) > max(1.65, .48*size) or residual > max(.7,.14*size):
        return None
    # Median cross sections preserve the actual line colour and edge transition.
    positions = np.linspace(-1.,1.,2*int(max(16,2*size))+1)
    delta = positions*(size/2+2)
    rays = p + d[:,None,None]*away + (d[:,None,None]*slope + intercept +
                                      delta[None,:,None])*normal
    ok = _sample(valid, rays, cv.INTER_LINEAR).min(1) == 255
    if ok.sum() < 1:
        return None
    short |= bool(ok.sum() < 3)
    profile = np.median(_sample(src, rays[ok]).astype(float),axis=0)
    middle = profile[np.abs(delta) <= max(.3,.26*size)]
    colour = np.median(middle,axis=0)
    left,right = profile[0],profile[-1]
    contrast = min(np.abs(colour-left).max(),np.abs(colour-right).max())
    return dict(center=float(intercept), slope=float(slope), width=size, length=int(d[-1]+1), short=short,
                profile=profile, colour=colour, contrast=float(contrast),
                flank=float(np.abs(left-right).max()))


def _pair(src, ink, valid, hole, a, b, threshold):
    p, q = np.array(a['xy']), np.array(b['xy'])
    length = np.linalg.norm(q-p)
    if length < 3:
        return None
    axis = (q-p)/length
    normal = np.array([-axis[1],axis[0]])
    def on_gap(xy):
        inside = _sample(hole, xy[None,1:-1], cv.INTER_NEAREST)[0]
        hits = np.flatnonzero(inside)
        return (len(hits) >= max(1, .78*inside.size) and
                hits[-1] - hits[0] + 1 == len(hits))
    steps = np.linspace(0,1,max(6,round(length*2)))[:,None]
    if not on_gap(p+steps*(q-p)):
        return None
    row = dict(ports=[a['id'], b['id']], span=round(float(length),3),
               status='review', reason='unreliable-end')
    left = _probe(src,ink,valid,p,-axis,normal,a['width'],length)
    right = _probe(src,ink,valid,q,axis,normal,b['width'],length)
    if not left or not right:
        return row
    w, z = left['width'], right['width']
    c = min(left['contrast'],right['contrast'])
    colour = float(np.max(np.abs(left['colour']-right['colour'])))
    width_ratio = max(w,z)/min(w,z)
    s,t = -left['slope'], right['slope']
    row.update(widths=[w,z], slopes=[round(s,4),round(t,4)], contrast=round(c,3),
               colourGap=round(colour,3))
    if c < .8*threshold or max(left['flank'], right['flank']) > max(.58*c, threshold):
        row.update(reason='edge-or-junction')
        return row
    if colour > max(21, .40*c) or (width_ratio > 1.65 and abs(w-z)>1.5):
        row.update(status='separate', reason='different-paint')
        return row
    # In the chord frame the two inward tangents must face one another.
    # Parallel but offset stubs are not evidence for an S-shaped bridge.
    allowance = .10 + min(.24, .48*(w+z)/length)
    if max(abs(s),abs(t)) > .78 or abs(s+t) > 2*allowance:
        row.update(status='separate', reason='incompatible-tangents')
        return row
    if max(abs(s),abs(t)) > .45 and min(left['length'],right['length']) < .36*length:
        row.update(reason='short-support')
        return row
    offset, end = left['center'],right['center']
    controls = np.array([p+normal*offset, p+normal*offset+(axis+s*normal)*(length/3),
                         q+normal*end-(axis+t*normal)*(length/3), q+normal*end])
    u = steps
    path = np.hstack(((1-u)**3,3*u*(1-u)**2,3*u*u*(1-u),u**3)) @ controls
    if not on_gap(path):
        row.update(reason='outside-domain')
        return row
    score = (abs(s+t)+.35*(abs(s)+abs(t))+.55*(width_ratio-1)+
             colour/c+.006*length/min(w,z))
    row.update(reason='plausible', score=round(float(score),5),
               controls=controls.tolist(), profiles=[left['profile'],right['profile']])
    if left['short'] or right['short']:
        repeat = _repeat(row,src,valid)
        if repeat is None or repeat.get('conflict'):
            del row['profiles'],row['score']
            row.update(reason='short-support')
        else:
            row['repeat'] = repeat
    return row


def _ribbon(record, hole, y, x):
    """Rasterise two sampled profiles along the chord using Hermite offsets."""
    ctrl = np.array(record['controls'])
    axis = ctrl[-1]-ctrl[0]
    length = np.linalg.norm(axis)
    axis /= length
    normal = np.array([-axis[1],axis[0]])
    points = np.column_stack((x,y))-ctrl[0]
    u = np.clip((points@axis)/length,0,1)
    a,b = (ctrl[1:-1]-ctrl[0]) @ normal
    offset = 3*u*(1-u)*((1-u)*a+u*b)
    dist = points@normal-offset
    left,right = record['widths']
    width = (1-u)*left+u*right
    side = np.abs(dist)-width/2
    active = ((side < 1.5) & (points@axis >= -.5) & (points@axis <= length+.5) & hole[y,x])
    # Use the sampled flanks only as a soft margin.
    blend = np.clip(1.5-side[active],0,1)
    t = u[active,None]
    def lookup(profile):
        k = (dist[active]/(width[active]*.5+2)+1.)*.5
        return np.stack([np.interp(k,np.linspace(0,1,len(profile)),v)
                         for v in profile.T],axis=1)
    lp,rp = record['profiles']
    return active,blend[:,None],(1-t)*lookup(lp)+t*lookup(rp)


def _repeat(record, visible, known):
    """Test a common period from *complete* runs on both sides of a straight gap."""
    if max(map(abs,record['slopes'])) > .2:
        return None
    a,_,_,b = np.array(record['controls'])
    length = np.linalg.norm(b-a)
    v = (b-a)/length
    normal = np.array([-v[1],v[0]])
    starts, lengths, pitch = [], [], []
    limit = min(max(visible.shape),int(8*length+40))
    for i,(p,sign) in enumerate(((a,-1),(b,1))):
        profile = record['profiles'][i]
        bed = (profile[0]+profile[-1])*.5
        paint = profile[len(profile)//2]-bed
        energy = paint@paint
        if energy < 1:
            return None
        width = record['widths'][i]
        # Allow drift of the fitted centreline, but never extrapolate
        # across another gap or sample right up to a crop boundary.
        reach = np.minimum(3*width,.35*width+.12*np.arange(limit))
        offset = reach[:,None]*np.linspace(-1,1,25)
        center = p + sign*np.arange(limit)[:,None]*v
        xy = center[:,None,:]+offset[:,:,None]*normal
        valid = _sample(known,xy)==255
        stops = np.flatnonzero(~valid[3:].all(1))
        size = int(stops[0]+3) if stops.size else limit
        delta = _sample(visible,xy[:size]).astype(float) - bed - paint
        on = np.min((delta*delta).sum(2),axis=1) < energy*.22
        pulses = [(l,h) for l,h in _runs(on) if l>1 and h<size and h-l>=3]
        if not pulses:
            return None
        positions = sorted((.5-h if i==0 else length+l-.5) for l,h in pulses)
        starts.extend(positions)
        lengths.extend(h-l for l,h in pulses)
        pitch.extend(np.diff(positions))
    if len(pitch)<2:
        return None
    conflict = dict(conflict=True,observed=len(starts))
    dx = np.median(pitch)
    if dx < 6 or np.ptp(pitch)>max(2,.12*dx) or np.ptp(lengths)>max(2,.12*dx):
        return conflict
    idx = np.rint((np.array(starts)-starts[0])/dx)
    cycle, start = np.polyfit(idx,starts,1)
    duration = float(np.median(lengths))
    if (cycle-duration<2 or np.abs(start+cycle*idx-starts).max()>1.25 or
            np.any(np.mod(np.array([0.,length])-start+.5,cycle)>duration+1)):
        return conflict
    return dict(period=float(cycle),start=float(start),span=duration,observed=len(starts))


def _dash(repeat, distance):
    phase = (distance-repeat['start']+.5*repeat['period']-.5*repeat['span'])%repeat['period']
    return np.clip(repeat['span']*.5+.5-np.abs(phase-.5*repeat['period']),0,1)


def _present(record, base, hole):
    """Test the existing reconstruction for a surviving paint ridge, allowing drift."""
    ctrl = np.array(record['controls'])
    u = np.linspace(.05,.95,max(5,int(record['span'])))[:,None]
    mid = np.hstack(((1-u)**3, 3*u*(1-u)**2, 3*u*u*(1-u), u**3)) @ ctrl
    v = ctrl[3]-ctrl[0]
    normal = np.array([-v[1],v[0]]) / np.linalg.norm(v)
    w,z = record['widths']
    scale = w*(1-u)+z*u
    coords = mid[:,None,:] + (scale*np.linspace(-.6,.6,9))[:,:,None]*normal
    def contrast(profile):
        return profile[len(profile)//2] - (profile[0]+profile[-1])*.5
    lp,rp = record['profiles']
    paint = (1-u)*contrast(lp)+u*contrast(rp)
    surface = (1-u)*(lp[0]+lp[-1])*.5+u*(rp[0]+rp[-1])*.5
    delta = _sample(base,coords) - surface[:,None,:]
    values = (delta*paint[:,None,:]).sum(2)/np.maximum(1.,(paint*paint).sum(1))[:,None]
    use = _sample(hole,mid[None],cv.INTER_NEAREST)[0] > 0
    if not use.any():
        return False
    return bool(np.mean(values[use].max(1) >= .45) >= .75)


def _bare(src, valid, ridge, gap):
    """Suppress the colour halo of a diffused line only on a well-supported field."""
    exclude = cv.dilate(ridge.astype('uint8'), np.ones((3,3),'uint8'))
    clean = valid & (exclude == 0)
    if clean.sum() < 64 or clean.sum() < .60 * valid.sum():
        return None
    try:
        plain, fit = smooth_surface(src, clean.astype('uint8')*255, gap.astype('uint8')*255,
                                    variation_limit=5.)
    except ValueError:
        return None
    if fit['inliers'] < .92 * fit['samples']:
        return None
    hull = cv.convexHull(cv.findNonZero(clean.astype('uint8')))
    inside = cv.fillConvexPoly(np.zeros_like(clean,'uint8'), hull, 1)
    if not inside[gap].all():
        return None
    return plain


def reconnect(rgb, repair, *, samples=None, ink=None, fallback=None, radius=None, contrast=24):
    """Suggest and render compatible pairs on a local colour repair.

    repair is binary 0/255, samples are trusted visible material (default
    all nonrepair). ink, if supplied, marks only observed strokes. fallback
    defaults to local Navier-Stokes inpainting. Uncertain strokes keep
    this baseline; their colour there is not a prediction of termination.
    Set radius just beyond the widest stroke to inspect, in crop pixels.
    """
    src, area = _rgb(rgb, repair)
    shape = area.shape
    if radius is None:
        radius = max(3, min(shape)//8)
    gap = area > 0
    valid = ~gap if samples is None else _alpha(samples, shape) == 255
    if (not gap.any() or not valid.any() or (valid & gap).any() or
            np.any((area!=0) & (area!=255)) or min(shape)<3 or
            type(radius) is not int or not 2 <= radius <= max(shape) or
            type(contrast) is not int or not 1 <= contrast <= 255):
        raise ValueError('need binary repair, separate observations and valid ink settings')
    visible = src.copy()
    if not (valid|gap).all():
        _,parts = cv.connectedComponents((valid|gap).astype('uint8'),connectivity=4)
        relevant = np.unique(parts[gap])
        if len(relevant) != 1:
            raise ValueError('trace disconnected materials separately')
        valid = valid & (parts==relevant[0])
        if not valid.any():
            raise ValueError('no connected observations')
    visible[~valid] = 0
    if ink is None:
        ridge = _ridges(visible, valid, radius, contrast)
    else:
        ridge = _alpha(ink, shape) != 0
        if (ridge & ~valid).any():
            raise ValueError('stroke cue on unobserved pixels')
    out = src.copy()
    if fallback is None:
        if (valid|gap).all():
            base = cv.inpaint(visible, area, 3, cv.INPAINT_NS)
        else:
            from .material import transfer
            base,_ = transfer(visible,area,valid.astype('uint8')*255)
    else:
        base, _ = _rgb(fallback, area)
    out[gap] = base[gap]
    suggested = out.copy()
    decisions = []
    plain = _bare(visible, valid, ridge, gap) if ridge.any() else None
    count, regions = cv.connectedComponents(gap.astype('uint8'), connectivity=4)
    ports, pairs, unresolved = [], [], []
    cross = cv.getStructuringElement(cv.MORPH_CROSS, (3,3))
    lines, known = ridge.astype('uint8'), valid.astype('uint8')*255
    applied, cleared = np.zeros(shape, np.uint8), np.zeros(shape, np.uint8)
    for k in range(1,count):
        hole = regions == k
        edge = (cv.dilate(hole.astype('uint8'),cross)!=0) & ridge
        _, _, stats, centers = cv.connectedComponentsWithStats(edge.astype('uint8'), connectivity=8)
        start = len(ports)
        for stats_i, center in zip(stats[1:],centers[1:]):
            ports.append(dict(id=len(ports), region=k, xy=center.tolist(),
                              width=float(max(stats_i[2:4]))))
        if len(ports)-start > 32:
            unresolved.append(dict(region=k,reason='crowded'))
            continue
        candidates = []
        raw = hole.astype('uint8')
        for a,b in combinations(ports[start:],2):
            ans = _pair(visible, lines, known, raw, a, b, contrast)
            if ans is not None:
                pairs.append(ans)
                if 'profiles' in ans:
                    candidates.append(ans)
        y,x = np.where(hole)
        plans = []
        for c in candidates:
            rivals = [d['score'] for d in candidates if c is not d and
                      not set(c['ports']).isdisjoint(d['ports'])]
            if rivals and min(rivals) <= c['score']+.30:
                c.update(reason='competing-end')
                continue
            active, blend, colour = _ribbon(c, hole, y,x)
            plans.append((c,active,blend,colour))
        chosen = []
        for c,active,blend,colour in plans:
            if any(c is not d and (active & other).any() for d,other,_,_ in plans):
                c.update(reason='crossing')
                continue
            if active.any():
                chosen.append((c,active,blend,colour))
        split = (len(ports)-start==2 and pairs and pairs[-1]['ports']==[start,start+1]
                 and pairs[-1]['status']=='separate')
        for c,_,_,_ in chosen:
            recurrence = c.get('repeat') or _repeat(c,visible,known)
            if recurrence is not None and recurrence.get('conflict'):
                c.update(reason='irregular', observations=recurrence['observed'])
            elif recurrence is not None:
                c['repeat'] = recurrence
        chosen = [plan for plan in chosen if plan[0]['reason']!='irregular']
        covered = {i for c,_,_,_ in chosen for i in c['ports']}
        keep = {tuple(c['ports']) for c,_,_,_ in chosen
                if fallback is not None and 'repeat' not in c and _present(c, out, raw)}
        if plain is not None and (split or (chosen and len(covered)==len(ports)-start)):
            suggested[hole] = plain[hole]
            if not keep:
                out[hole] = plain[hole]
                cleared[hole] = 255
        for c,active,blend,colour in chosen:
            idx = y[active], x[active]
            interrupted = False
            if 'repeat' in c:
                a,_,_,b = np.array(c['controls'])
                s = (np.column_stack(idx[::-1])-a)@(b-a)/np.linalg.norm(b-a)
                amount = _dash(c['repeat'],s)[:,None]
                interrupted = bool(np.any(amount<.5))
                if interrupted:
                    left,right = c['profiles']
                    u = np.clip(s/np.linalg.norm(b-a),0,1)[:,None]
                    bed = (plain[idx] if plain is not None else
                           (1-u)*(left[0]+left[-1])*.5 + u*(right[0]+right[-1])*.5)
                    colour = amount*colour + (1-amount)*bed
            suggested[idx] = np.rint((1-blend)*suggested[idx]+blend*colour).clip(0,255).astype('uint8')
            preserved = tuple(c['ports']) in keep
            if not preserved:
                out[idx] = np.rint((1-blend)*out[idx]+blend*colour).clip(0,255).astype('uint8')
                applied[idx] = np.rint(255*blend[:,0]).astype('uint8')
            decisions.append(dict(ports=c['ports'], choice='existing' if preserved else 'candidate',
                                  evidence='periodic' if 'repeat' in c else 'ends-only'))
            c.update(status='separate' if interrupted else 'join',
                     reason='repeated-break' if interrupted else 'paired',pixels=int(active.sum()))
        for c in candidates:
            del c['profiles']
        free = set(range(start,len(ports))) - covered
        if free:
            unresolved.append(dict(region=k,reason='unpaired',ports=sorted(free)))
    if plain is not None:
        plain[~gap] = src[~gap]
    return dict(rgb=out, ink=lines*255, applied=applied, cleared=cleared, bare=plain,
                suggested=suggested, decisions=decisions,
                ports=ports, pairs=pairs, unresolved=unresolved)
