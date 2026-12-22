"""Upper cervical joint in the local frame of the thorax.

The neutral alpha silhouette supplies radius and width. Only exposed sections
of the *posterior* outline can refine the yaw arc. A sliding jaw or a hair
strand is not an attachment point. Source images are in the landmark frame.
"""
from __future__ import annotations
from dataclasses import dataclass
from math import cos, sin, sqrt, tanh
from statistics import median
from .articulation import Ears, Frame, box, clamp, ease, views, observation



def ramp(t):
    """Unit taper, linear in the middle, horizontal at both ends."""
    x=clamp(t,0.,1.)
    edge=.13
    if x<edge: return x*x/(2*edge*(1-edge))
    if x>1-edge: return 1-(1-x)**2/(2*edge*(1-edge))
    return (x-edge*.5)/(1-edge)


def cheek_at(view, side, y):
    keys='jaw'+('L' if side>0 else 'R')+'_'
    points=[p for k in view if k.startswith(keys) and (p:=observation(view,k))]
    points.sort(key=lambda p:p[1])
    for a,b in zip(points,points[1:]):
        if a[1]<=y<=b[1] and a[1]<b[1]:
            return a[0]+(b[0]-a[0])*(y-a[1])/(b[1]-a[1])
    return None


def boundary(img,y,origin,side,width):
    """Select a persistent contrast step near the expected silhouette.
    Contrast is measured between inward and outward runs, with no hue prior.
    Return position and confidence, or no observation for ambiguous rows.
    """
    if img is None or y<0 or y>=img.height: return None
    radius=round(width*.145)
    step=max(1,round(width*.018))
    x0=round(origin)
    if radius<3 or min(x0,img.width-1-x0)<max(radius+4*step,9*step): return None
    row=img.load()
    def colour(x):
        return row[x,y][:3]
    def diff(a,b):
        return sqrt(sum((x-z)**2 for x,z in zip(a,b))/3)
    def centre(px):
        return tuple(median(ch) for ch in zip(*px))
    inside=centre([colour(x0+side*j*step) for j in (5,6,7,8,9)])
    candidates=[]
    for i in range(-radius,radius+1):
        x=x0+i
        a=[colour(x+side*j*step) for j in (1,2,3)]
        b=[colour(x-side*j*step) for j in (1,2,3)]
        ca,cb=centre(a),centre(b)
        contrast=diff(ca,cb)
        noise=median([diff(v,ca) for v in a]+[diff(v,cb) for v in b])
        if contrast<max(13.,3*noise) or diff(inside,ca)>.55*contrast: continue
        step_size=diff(colour(x+side),colour(x-side))
        score=(.62*step_size+.38*contrast-noise)*(.97-.26*(i/radius)**2)
        candidates.append((score,x))
    if not candidates: return None
    score,x=max(candidates)
    if score<11: return None
    return x,clamp((score-11)/40,.05,1.)


def profile(neutral,rect,y,side):
    x,top,width,height=rect
    if neutral is not None:
        local=(neutral.size==(round(width),round(height)))
        v=y-round(top) if local else y
        if 0<=v<neutral.height:
            band=neutral.crop((0,v,neutral.width,v+1)).point(lambda a:255 if a>=128 else 0)
            bounds=band.getbbox()
            if bounds and .45*width<=bounds[2]-bounds[0]<=1.06*width:
                return (x if local else 0)+(bounds[0] if side>0 else bounds[2]-1)
    # Padding-agnostic fallback for vector or missing mattes.
    fraction=.462-.037*ease(((y-top)/height-.42)/.35)
    return x+width*(.5-side*fraction)


@dataclass(frozen=True)
class Sample:
    yaw: float
    midpoint: float
    slope: float
    confidence: float
    count: int


def side_sample(yaw,view,img,neutral,rect,top,base):
    # No reference images are necessary for the analytic solution.
    if img is None: return None
    side=1 if yaw>0 else -1
    amount=base-top
    width=rect[2]
    lines=[]
    for y in range(round(top+.40*amount),round(top+.79*amount),max(1,round(.018*amount))):
        rest=profile(neutral,rect,y,side)
        jaw=cheek_at(view,side,y)
        if jaw is not None and side*(jaw-rest)<.085*width: continue
        point=boundary(img,y,rest,side,width)
        if not point: continue
        x,c=point
        if jaw is not None and side*(jaw-x)<.075*width: continue
        lines.append((x-rest,(y-top)/amount,c))
    if len(lines)<5: return None
    # Robust line on the middle section only. Theil-Sen rejects the last
    # chin pixel or an isolated crossing hair. Retain a broad enough span.
    slopes=[(e-d)/(v-u) for d,u,_ in lines for e,v,_ in lines if v-u>.085]
    if not slopes: return None
    slope=clamp(median(slopes),-.22*width,.22*width)
    mid=median(d-(u-.60)*slope for d,u,c in lines)
    inliers=[(d,u,c) for d,u,c in lines if abs(d-mid-(u-.60)*slope)<.026*width]
    if len(inliers)<max(5,.60*len(lines)): return None
    if inliers[-1][1]-inliers[0][1]<.155: return None
    confidence=median(c for d,u,c in inliers)*len(inliers)/len(lines)
    return Sample(yaw,clamp(mid,-.085*width,.085*width),slope,confidence,len(inliers))


def silhouette(obs,v):
    # Smoothly flatten an extrapolated, occluded upper segment. Join the
    # terminal tangent to the fixed collar with a cubic Hermite segment.
    if v<.45:
        h=clamp((v-.16)/.29,0.,1.)
        v=.45-.145*(1-h*h)
    if v<=.74:
        return obs.midpoint+(v-.60)*obs.slope
    t=clamp((v-.74)/.26,0.,1.)
    return (obs.midpoint+.14*obs.slope)*(1-ease(t))+obs.slope*.26*t*(1-t)**2


@dataclass(frozen=True)
class Neck:
    frame: Frame
    cx: float
    width: float
    top: float
    base: float
    pivot: float
    samples: tuple
    rect: tuple

    @classmethod
    def fit(cls,ears,data,layout,neutral=None,images=None):
        rect=box(layout,'neck')
        w=ears.frame.width
        if rect is None:
            rect=(ears.frame.cx-.19*w,ears.frame.chin_y-.32*w,.38*w,.46*w)
        x,top,width,height=rect
        flower=box(layout,'flower')
        base=top+.78*height
        if flower and .54*height<=flower[1]-top<=.96*height:
            base=flower[1]-.024*height
        if neutral is not None and neutral.mode!='L':
            neutral=neutral.getchannel('A') if 'A' in neutral.getbands() else None
        samples=[]
        if images:
            for yaw,view in views(data):
                obs=side_sample(yaw,view,images.get(yaw),neutral,rect,top,base)
                if obs: samples.append(obs)
        # Skull base follows only a short arc of the auditory-axis radius;
        # the parent's sternum and balance displacement are already applied.
        radius=clamp(.09*(ears.right.depth+ears.left.depth),.051*width,.145*width)
        cage=(x-.28*width,top-.125*height,width*1.56,height*1.28)
        return cls(ears.frame,x+.5*width,width,top,base,radius,tuple(samples),cage)

    def posterior(self,yaw,arc,v):
        if not yaw: return 0.
        a=sin(self.frame.theta(yaw))/sin(self.frame.projection)
        num=den=0.
        for sample in self.samples:
            if sample.yaw*yaw<=0: continue
            s=sin(self.frame.theta(sample.yaw))/sin(self.frame.projection)
            weight=sample.confidence/(1+65*(a-s)**2)
            num+=s*weight*silhouette(sample,v)
            den+=s*s*weight
        # Only a fraction of the skeletal translation belongs to an
        # apparent contour. Use a bounded, zero-slope correction at rest.
        prior=.34*arc-.012*self.width*a*a*ramp(1-v)
        blend=ease(abs(a)*1.92)
        return prior+(num*a-den*prior)*blend/(den+.034)

    def point(self,x,y,yaw,pitch):
        a=yaw/self.frame.yaw_limit
        b=pitch/self.frame.yaw_limit
        h=self.base-self.top
        r=2*(x-self.cx)/self.width
        t=ramp((self.base-y)/h)
        lateral=t*self.pivot*sin(self.frame.theta(yaw))
        # Decompose into translation and a small width change. The posterior
        # contour can differ from the spinous axis without pulling the chin.
        posterior=self.posterior(yaw,lateral,(y-self.top)/h)
        side=1 if yaw>0 else -1
        rim=clamp(-r*side,-1.05,1.05)
        split=clamp(posterior-lateral,-.122*self.width,.122*self.width)
        # An apparent boundary cannot prescribe the width of hidden skin.
        # Keep a constant share for translation along the entire axis.
        # Limit only the radial component: a second, position-dependent
        # blend creates a visible kink when the chest counter-rolls.
        cap=.022*self.width
        limited=cap*tanh(split/cap)
        support=lateral+.48*split+.52*rim*limited
        # Nodding chiefly changes height. Its lateral coupling belongs to
        # the centre, with a smaller change in apparent width at the rim.
        x_motion=support-t*self.width*b*(.014*a+.008*r)
        y_motion=t*h*(-.082*b-.022*a*a+.028*r*a-.015*r*a*b)
        return x+x_motion,y+y_motion

    def roll(self,x,y,angle):
        # Match the rotating skull base at the upper edge. The layer
        # approaches the thorax tangentially without rotating the collar.
        h=self.base-self.top
        amount=1-ease((y-self.top)/h)
        theta=-.60*self.frame.theta(angle)
        u=x-self.cx
        # A neck transmits rotation at its upper cross-section. Rotating
        # every row about the skull would carry the belly of the neck out
        # twice, first through the lever arm and then through the taper.
        dx=u*(cos(theta)-1)+.04*h*sin(theta)
        # Maintain hidden overlap when the head and chest counter-roll.
        dy=u*sin(theta)-.41*h*sin(theta)**2*amount
        return x+amount*dx,y+amount*dy

    def bind(self,plan,layers,ax,ay,az):
        limit=self.frame.yaw_limit
        keys=[-limit,-limit/2,0,limit/2,limit]
        def transform(x,y,**kw): return self.point(x,y,kw[ax],kw[ay])
        plan.warp('UpperNeck',layers,self.rect,(6,16),{ax:keys,ay:[-limit,0,limit]},transform)
        x,y,w,h=self.rect
        plan.warp('NeckRoll',layers,(x,y-.10*h,w,h*1.14),(6,16),{az:keys},
                  lambda x,y,**kw:self.roll(x,y,kw[az]))


def calibrate(land,layout,neutral_path=None,aligned=None,*,yaw_limit=30.,projection=30.):
    """Fit both joints from the caller's registered views, with no character paths."""
    from PIL import Image
    ears=Ears.fit(land,layout,yaw_limit,projection)
    neutral=None
    if neutral_path is not None and neutral_path.is_file():
        with Image.open(neutral_path) as im:
            if 'A' in im.getbands():
                neutral=im.getchannel('A')
            elif im.mode=='L':
                neutral=im.copy()
    images={}
    for angle,_ in views(land) if aligned is not None else ():
        name=('R' if angle>0 else 'L')+format(abs(angle),'g')
        path=aligned/(name+'.png')
        if path.is_file():
            with Image.open(path) as im:
                if im.size==tuple(layout['canvas'][k] for k in ['width','height']):
                    images[angle]=im.convert('RGB')
    return ears,Neck.fit(ears,land,layout,neutral,images)
