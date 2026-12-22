"""Character-relative geometry for generating ear and upper-neck keyforms.

Landmarks use screen left/right (earL_* is on the left in the input drawing).
Layers use anatomical sides (ear_R is on the left in an unmirrored view).
An observation can be missing or [x, y, confidence]. Missing data has no weight.
Control units map to an adjustable *projector* angle, not a measured camera pose.
"""
from __future__ import annotations
from dataclasses import dataclass
from math import atan2, cos, sin, radians, isfinite, hypot
from statistics import median
import re

from .model import require

SIDES = {'ear_R': 1, 'ear_L': -1}
PARTS = ('top', 'edge', 'lobe')


def clamp(x, lo, hi):
    return max(lo, min(hi, x))


def ease(t):
    t = clamp(t, 0., 1.)
    return t*t*(3.-2.*t)


def observation(view, key):
    raw = view.get(key)
    if raw is None:
        return None
    if isinstance(raw, dict):
        weight = raw.get('confidence', 1.)
        raw = raw.get('xy')
        if raw is None:
            return None
    else:
        weight = raw[2] if len(raw) > 2 else 1.
    if weight is None or weight <= 0 or raw[0] is None or raw[1] is None:
        return None
    require(all(isfinite(v) for v in (raw[0], raw[1], weight)), 'non-finite '+key)
    return float(raw[0]), float(raw[1]), min(1., float(weight))


def box(layout, name):
    for layer in layout.get('layers', ()):
        if layer['name'] != name:
            continue
        r = layer['rect']
        if r['width'] > 0 and r['height'] > 0:
            return tuple(float(r[k]) for k in ('left', 'top', 'width', 'height'))
    return None


def views(data):
    for key, view in data.items():
        match = re.fullmatch(r'([LR])(\d+(?:\.\d+)?)', key)
        if match and float(match[2]) > 0:
            yield (-1 if match[1]=='L' else 1)*float(match[2]), view


@dataclass(frozen=True)
class Frame:
    cx: float
    width: float
    eye_y: float
    chin_y: float
    yaw_limit: float
    projection: float

    @classmethod
    def fit(cls, front, layout, yaw_limit=30., projection=30.):
        face = box(layout, 'face_base')
        l, r = (observation(front, k) for k in ('eyeL_outer','eyeR_outer'))
        chin = observation(front, 'chin')
        if face:
            x, y, width, height = face
            middle = x + width*.5
            eyeline = y + height*.54
            jaw = y + height*.98
        else:
            require(l and r and r[0]>l[0], 'need a frontal face box or two eye corners')
            middle = (l[0]+r[0])*.5
            width = (r[0]-l[0]) / .74
            eyeline = (l[1]+r[1])*.5
            jaw = eyeline + .52*width
        if l and r:
            eyeline = (l[1]+r[1])*.5
        if chin:
            middle = clamp(chin[0], middle-width*.04, middle+width*.04)
            jaw = chin[1]
        require(width>0 and jaw>eyeline and yaw_limit>0 and 0<projection<85, 'invalid cranial calibration')
        return cls(middle, width, eyeline, jaw, float(yaw_limit), radians(projection))

    def theta(self, yaw):
        return yaw / self.yaw_limit * self.projection


def robust_sine(samples, prior, scale, prior_weight):
    """Huber IRLS on image displacements; samples are (sin(theta), delta, confidence)."""
    value = prior
    for _ in range(5):
        num, den = prior*prior_weight, prior_weight
        for sine, delta, trust in samples:
            weight = trust * scale/max(scale, abs(sine*value-delta))
            num += weight*sine*delta
            den += weight*sine*sine
        value = num/den
    return value


@dataclass(frozen=True)
class Ear:
    frame: Frame
    side: int
    radius: float
    depth: float
    vertical: float
    anchors: tuple
    width: float
    residuals: tuple
    count: int
    tangent: float
    last_visible: float

    @classmethod
    def fit(cls, frame, layer, data, layout):
        side = SIDES[layer]
        prefix = 'earL_' if side>0 else 'earR_'
        start = data['F00']
        head = frame.width
        art = box(layout, layer)
        if art is None:
            art = (frame.cx-side*.46*head-.11*head, frame.eye_y-.03*head, .22*head,.30*head)
        u,v,w,h = art
        default = ((u+w*(.2 if side>0 else .8),v+.05*h),
                   (u+w*(.04 if side>0 else .96),v+.36*h),
                   (u+w*(.74 if side>0 else .26),v+.94*h))
        present = [observation(start, prefix+k) for k in PARTS]
        pts = tuple(p[:2] if p else d for p,d in zip(present,default))
        if not pts[0][1]<pts[1][1]<pts[2][1]:
            pts = tuple((p[0],d[1]) for p,d in zip(pts,default))
        # The contact band is medial to the helix. Use a fixed, signed side
        # for the entire path, including turns through the frontal view.
        pivot = .75*pts[2][0]+.25*pts[1][0]
        radius = clamp(side*(frame.cx-pivot),.27*head,.65*head)
        samples = []
        vertical = []
        obs = []
        for angle, view in views(data):
            t=frame.theta(angle)
            if abs(t)>1.55:
                continue
            for j,part in enumerate(PARTS):
                point=observation(view,prefix+part)
                if not (point and present[j]):
                    continue
                x,y,conf=present[j]
                tx,ty,weight=point
                # Fit the effective depth including the image-plane pivot.
                # The solver must not receive the legacy Yaw_ear offsets.
                trust=weight*conf*(1. if j==2 else .72)
                dx=tx-x-(frame.cx-x)*(1-cos(t))
                dy=ty-y
                samples.append((sin(t),dx,trust))
                vertical.append((sin(t),dy,trust))
                obs.append((j,angle,tx-x,dy,trust))
        depth=clamp(robust_sine(samples,.23*head,.029*head,.085),.075*head,.45*head)
        rise=clamp(robust_sine(vertical,0.,.016*head,.09),-.055*head,.055*head)
        # Small local contour corrections fade with the viewing angle. Their
        # derivative is zero at centre, so a one-sided mark cannot kink it.
        residuals=[]
        for direction in (-1,1):
            group=[]
            for j in range(len(PARTS)):
                ux=uy=0.
                den=.32
                for part,angle,dx,dy,confidence in obs:
                    if j!=part or angle*direction<=0:
                        continue
                    theta=frame.theta(angle)
                    residual=dx-depth*sin(theta)-side*radius*(1-cos(theta))
                    vertical_gap=dy-rise*sin(theta)
                    a=min(1.,abs(angle/frame.yaw_limit))
                    weight=confidence*min(1.,(.04*head)/max(.04*head,hypot(residual,vertical_gap)))
                    ux+=weight*a*a*clamp(residual,-.065*w,.065*w)
                    uy+=weight*a*a*clamp(vertical_gap,-.045*h,.045*h)
                    den+=weight*a**4
                group.append((ux/den,uy/den))
            residuals.append(tuple(group))
        # The contact-to-rim span determines the angular extent of the
        # projecting cartilage. Missing views are not negative observations.
        span=clamp(side*(pivot-pts[1][0]),.21*w,.84*w)
        tangent=atan2(span,.46*head)/frame.projection*frame.yaw_limit
        seen=max([-side*a for _,a,_,_,c in obs if c>=.35 and a*side<0] or [0.])
        return cls(frame,side,radius,depth,rise,pts,w,tuple(residuals),len(obs),
                   clamp(tangent,.40*frame.yaw_limit,.85*frame.yaw_limit),min(seen,frame.yaw_limit))

    def anchor(self, yaw):
        a=self.frame.theta(yaw)
        return (self.depth*sin(a) + self.side*self.radius*(1-cos(a)), self.vertical*sin(a))

    def offset(self, x, y, yaw):
        dx,dy=self.anchor(yaw)
        t=yaw/self.frame.yaw_limit
        rows=self.residuals[int(t>0)]
        # Blend adjacent observed ear features along the painted helix.
        i=int(y>self.anchors[1][1])
        a,b=self.anchors[i][1],self.anchors[i+1][1]
        q=ease((y-a)/(b-a))
        rx,ry=[(p+(v-p)*q)*t*t for p,v in zip(rows[i],rows[i+1])]
        # Foreshorten only the free helix as it turns edge-on. Its root
        # keeps the signed trajectory. Reliable far observations constrain
        # their own shape and are never forced to disappear.
        away=max(0.,-yaw*self.side-self.last_visible)
        theta=self.frame.theta(min(away,self.tangent))
        contact=self.frame.cx-self.side*self.radius
        extent=clamp(self.side*(contact-x),0.,.75*self.width)
        slope=clamp(.32*self.frame.width/self.depth,.75,1.65)
        shrink=min(.47,(1-cos(theta)+slope*sin(theta))*ease(away/self.tangent))
        # Helix marks describe the outer silhouette. Extrapolating their
        # whole residual across the width drags the medial attachment along
        # with the free rim. Fade it at the skull and release it again at
        # the lobe. Projective travel always remains common to the whole ear.
        span=max(.24*self.width,self.side*(contact-self.anchors[1][0]))
        rim=ease(extent/span)
        mid,low=self.anchors[1][1],self.anchors[2][1]
        lobe=ease((y-mid)/(low-mid))**2
        freedom=rim+(1-rim)*lobe
        return dx+freedom*rx+self.side*extent*shrink,dy+freedom*ry

    def project(self,x,y,yaw,pitch):
        """Absolute coordinates for one local yaw/pitch form, before parent roll.

        Match the head generator's nod convention. Only the depth relative to
        the translating pivot is rotated: offset() already contains the yaw
        pivot. All lengths follow the registered facial frame.
        """
        dx,dy=self.offset(x,y,yaw)
        if not pitch:
            return x+dx,y+dy
        f=self.frame
        width=f.width
        h=y-f.eye_y-.02*width
        u=clamp(x-f.cx,-.46*width,.46*width)
        a,b=f.theta(yaw),.236*f.theta(pitch)
        sx,sy=sin(a),sin(b)
        nod=sy/sin(.236*f.projection)
        dz=self.depth-.045*width
        projected=dz*cos(a)-.34*u*sx
        cross=(dz*(cos(b)-1.)+.26*h*sy-.008*width*nod)*sx
        vertical=h*(cos(b)-1.)-projected*sy-.009*width*nod
        return x+dx+cross,y+dy+vertical

    def visibility(self,aperture=False):
        limit=self.frame.yaw_limit
        # Templates with layered occlusion must not fade the ear a second time.
        if aperture:
            return [(-limit,1.),(0.,1.),(limit,1.)]
        start,end=.30,1.
        rows={-limit:1.,0.:1.,limit:1.}
        for i in range(6):
            fraction=start+(end-start)*(i/5)
            distance=self.last_visible+fraction*self.tangent
            if distance>=limit:break
            rows[-self.side*distance]=round(1-ease(i/5),5)
        progress=((limit-self.last_visible)/self.tangent-start)/(end-start)
        rows[-self.side*limit]=round(1-ease(progress),5)
        return sorted(rows.items())


@dataclass(frozen=True)
class Ears:
    frame: Frame
    right: Ear
    left: Ear

    @classmethod
    def fit(cls,data,layout,yaw_limit=30.,projection=30.):
        frame=Frame.fit(data['F00'],layout,yaw_limit,projection)
        return cls(frame,*(Ear.fit(frame,k,data,layout) for k in ('ear_R','ear_L')))

    def ear(self,layer):
        return self.right if SIDES[layer]>0 else self.left

    def visibility(self,layer,aperture=False):
        return self.ear(layer).visibility(aperture)

    def seat(self,layer,x,y,yaw,source=None):
        if layer in SIDES:
            # Intentionally discard any old complete keyform for a hidden ear.
            return self.ear(layer).offset(x,y,yaw)
        if layer!='face' or not yaw:
            return source
        side=self.right if yaw>0 else self.left
        w=self.frame.width
        lobe=side.anchors[2][1]
        # Carry the cheek underneath the cartilage over the shared contact
        # region. Blend onto the independent lower jaw before the lobe.
        amount=ease(((self.frame.cx-x)*side.side/w-.145)/.18)
        amount*=1-ease((y-lobe+.075*w)/(.215*w))
        px,py=side.anchor(yaw)
        return px*amount+source[0]*(1-amount),py*amount+source[1]*(1-amount)
