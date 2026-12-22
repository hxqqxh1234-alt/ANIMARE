"""Pre-export regressions on interpolated cages, separate from Cubism mesh QA.

Runs on any compatible signed-yaw template. Reference sites are chosen from the
model's own face, helix and throat. No drawing-specific landmarks or timings.
"""
from __future__ import annotations
import numpy as np
from .model import positions, require

AX,AY='ParamAngleX','ParamAngleY'


def weights(axis,values):
    """Piecewise-linear interpolation of a single Cubism parameter."""
    axis=np.asarray(axis,dtype=float)
    require(len(axis)>1 and (np.diff(axis)>0).all(),'invalid pose axis')
    values=np.clip(values,axis[0],axis[-1])
    lo=np.clip(np.searchsorted(axis,values,side='right')-1,0,len(axis)-2)
    k=(values-axis[lo])/(axis[lo+1]-axis[lo])
    iden=np.eye(len(axis))
    return (1-k[:,None])*iden[lo]+k[:,None]*iden[lo+1]


class Grid:
    def __init__(self,c):
        self.name=c['id']
        self.cols,self.rows=c['cols'],c['rows']
        self.rect=c['rect']
        self.points=np.array(positions(c['rect'],self.cols,self.rows)).reshape(self.rows+1,self.cols+1,2)
        self.axes=[np.unique([f['key'][k] for f in c['forms']]) for k in (AX,AY)]
        forms={(f['key'][AX],f['key'][AY]):f['offsets'] for f in c['forms']}
        self.data=np.array([[forms[x,y] for x in self.axes[0]] for y in self.axes[1]],float)
        self.data=self.data.reshape(*self.data.shape[:2],*self.points.shape)
        require(np.isfinite(self.data).all(),'non-finite grid '+self.name)

    def nearest(self,x,y):
        row,col=np.unravel_index(((self.points-[x,y])**2).sum(axis=-1).argmin(),self.points.shape[:2])
        return int(col),int(row)

    def sample(self,x,y):
        # Displacement of a material point in this cage only.
        wx=weights(self.points[0,:,0],np.atleast_1d(x))
        wy=weights(self.points[:,0,1],np.atleast_1d(y))
        return np.einsum('yxjik,aj,ai->yxak',self.data,wy,wx)

    def corners(self,size=41):
        # Evaluate both splits of every deformed quad. Limit memory to
        # one pitch slice regardless of the number of interpolation steps.
        ax,ay=self.axes
        wx=weights(ax,np.linspace(ax[0],ax[-1],size))
        wy=weights(ay,np.linspace(ay[0],ay[-1],size))
        bx=np.einsum('ij,kjabc->kiabc',wx,self.data)
        low=float('inf')
        bad=0
        for axis in wy:
            pts=self.points+np.einsum('i,ijabc->jabc',axis,bx)
            u=np.diff(pts,axis=2)
            v=np.diff(pts,axis=1)
            for a in (u[:,:-1],u[:,1:]):
                for b in (v[:,:,:-1],v[:,:,1:]):
                    ratio=(a[...,0]*b[...,1]-a[...,1]*b[...,0])*(self.cols*self.rows/(self.rect[2]*self.rect[3]))
                    low=min(low,float(ratio.min()))
                    bad+=int(np.count_nonzero(ratio<=0))
        return dict(minimumRatio=low,nonPositive=bad,samples=size**2,quads=self.rows*self.cols)


def audit(spec,trace,steps=41):
    grids={c['id']:Grid(c) for c in spec['controls'] if c['kind']=='warp'
           and set(c['forms'][0]['key'])=={AX,AY}}
    bounds={k:v.corners(steps) for k,v in grids.items()}
    broken=['fold/'+k for k,v in bounds.items() if v['nonPositive']]
    checks={}
    hair=grids['Orbit_hair']
    f=trace['ears']['frame']
    for label,layer in [('right','ear_R'),('left','ear_L')]:
        ear=trace['ears'][label]
        direction=ear['side']
        pos=(f['cx']-direction*ear['radius'],ear['anchors'][1][1])
        cage=grids['Orbit_'+layer]
        i,j=cage.nearest(*pos)
        u,v=hair.nearest(*pos)
        x,y=cage.axes
        require(all(np.array_equal(k,l) for k,l in zip(hair.axes,cage.axes)),'yaw grid mismatch')
        ix,iy=list(x).index(0),list(y).index(0)
        require(0<ix<len(x)-1,'missing bilateral ear forms')
        raw=cage.data[:,:,j,i,0]
        lock=hair.data[:,:,v,u,0]
        miss=ix-direction
        dx=raw[:,miss]-raw[:,ix]
        hx=lock[:,miss]-lock[:,ix]
        width=ear['width']
        slope=np.diff(raw,axis=1)/np.diff(x)
        cusp=np.abs(slope[:,ix]-slope[:,ix-1])*min(np.diff(x)[ix-1:ix+1])
        checks[layer]=row=dict(index=[i,j],lockIndex=[u,v],farAX=float(x[miss]),
             earDX=float(dx[iy]),lockDX=float(hx[iy]),relativePX=float(abs(dx[iy]-hx[iy])),
             backwardWidths=max(0.,float(max(direction*dx)/width)),cuspWidths=float(max(cusp)/width),
             relativeWidths=float(max(abs(dx-hx))/width),relativeHead=float(max(abs(dx-hx))/f['width']),
             slopes=[float(n) for n in slope[iy,ix-1:ix+1]])
        # Guard discontinuities at the frontal view only. Perspective can
        # legitimately reverse an outer point near a grazing view.
        if row['backwardWidths']>.08:broken.append(layer+'/reversal')
        if row['cuspWidths']>.29:broken.append(layer+'/kink')
        if row['relativeWidths']>.35:broken.append(layer+'/lock')
    neck=trace['neck']
    ctl=grids['UpperNeck']
    top,base=neck['top'],neck['base']
    cx,w=neck['cx'],neck['width']
    heights=np.linspace(top,base,21)
    centre=ctl.sample(np.full(len(heights),cx),heights)[:,:,:,0]
    y0=list(ctl.axes[1]).index(0)
    yaw=centre[y0]
    mid=yaw[:,8:]
    neckCheck=dict(horizontalWidths=float(np.max(abs(yaw))/w),
          middleWidths=float(np.max(np.ptp(mid,axis=-1))/w),
          upperGradient=float(np.max(abs(np.diff(yaw,axis=1)))/np.diff(heights)[0]),
          midSagWidths=float(np.max(abs(mid-np.linspace(mid[:,0],mid[:,-1],mid.shape[1]).T))/w),
          collarWidths=float(np.max(abs(centre[:,:,-1]))/w),
          shiftAtFiveLevels=[[float(v) for v in line[::5]] for line in yaw])
    if neckCheck['horizontalWidths']>.135 or neckCheck['middleWidths']>.087:broken.append('neck/common-travel')
    if neckCheck['collarWidths']>.012:broken.append('neck/collar')
    return dict(scope='local bilinear control grids; excludes hierarchy, visibility, physics and compiled meshes',
                ok=not broken,problems=broken,ears=checks,neck=neckCheck,cages=bounds)
