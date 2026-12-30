"""Pack native head geometry for the offline Studio. No SDK or executable content in the pack."""
from __future__ import annotations
import argparse, base64, hashlib, itertools, json, sys, zlib
from pathlib import Path
import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0,str(ROOT/'.agents/skills/animare/scripts'))
from flow import read, require, sha, private_path
from turn_mesh import Mesh
from turnrig.rebuild import verify_build
from turnrig.bundle import local_file

KEYS = ('ParamHeadYaw','ParamHeadPitch','ParamHeadRoll')
LABELS = ('横转','俯仰','侧倾')

def json_bytes(d):
    return json.dumps(d,ensure_ascii=False,allow_nan=False,separators=(',',':')).encode('utf8')

def digest(data):return hashlib.sha256(data).hexdigest()
def b64(b):return base64.b64encode(b).decode('ascii')

def compressed(raw):
    data=zlib.compress(raw,4)
    return dict(bytes=b64(data),hash=digest(data))

def block(values,axes):
    require(np.isfinite(values).all() and np.abs(values).max()<32767.5,
            'Studio sampled int16 range exceeded. Do not clip positions.')
    # Reversible differences on each pose axis. Int16 wrap is undone in Studio.
    grid=np.rint(values).astype('<i2').reshape(*(len(a) for a in axes.values()),-1)
    for axis in range(len(axes)):
        view=grid.swapaxes(0,axis)
        np.subtract(view[1:],view[:-1],out=view[1:])
    return compressed(grid.tobytes())

def grid(a):
    for vals in itertools.product(*a.values()):
        yield dict(zip(a,vals))

def split_axis(seq,steps=1,spacing=None):
    seq=sorted(set(seq))
    out=[seq[0]]
    for lo,hi in zip(seq,seq[1:]):
        n=steps if spacing is None else int(np.ceil((hi-lo)/spacing))
        out.extend(lo+(hi-lo)*i/n for i in range(1,n+1))
    return out

class Runtime:
    def __init__(self,path,keys=KEYS):
        self.path=path=Path(path).resolve(strict=True)
        self.proof=verify_build(path/'input',path/'build')
        self.spec=spec=read(path/'input/poses.json')
        self.name=spec['name']
        model=path/'build/runtime'/self.name/(self.name+'.model3.json')
        refs=read(model)['FileReferences']
        require(len(refs['Textures'])==1, 'This adapter requires a single native atlas.')
        self.atlas=local_file(model.parent,refs['Textures'][0])
        self.moc=sha(local_file(model.parent,refs['Moc']))
        layout=read(path/'input/layers/layout.json')
        obj=Mesh(model,layout,[],[layout['layers'][0]['name']])
        self.mesh=obj
        self.m=m=obj.obj
        self.keys=keys
        self.order=sorted(m.names,key=lambda n:obj.order[obj.index[n]])
        require(len(set(obj.order[i] for i in obj.index.values()))==len(m.names),'ambiguous native order')
        self.draw_indices=[obj.index[n] for n in self.order]
        self.orders=[obj.order[i] for i in self.draw_indices]
        self.rest=dict(zip(m.pids,map(float,m.rest)))
        self.fixed={}
        self.parts=[]
        start=0
        for j,n in enumerate(self.order):
            count=len(m.at_rest[n])
            mask=self.order.index(m.masks[n][0]) if n in m.masks else -1
            require(mask<j,'mask must precede its layer')
            self.parts.append(dict(name=n,offset=start,count=count,mask=mask,
                                   uv=obj.texture[n].ravel().tolist(),
                                   tri=(m.tris[n]+start).ravel().tolist()))
            start+=count
        self.count=start
        self.stride=start*2+len(self.parts)
        self.axes={}
        for k in keys:
            require(k in m.pids and k in spec['parameters'] and self.rest[k]==0,'Need a neutral head axis: '+k)
            p=spec['parameters'][k]
            require(p['min']<0<p['max'],'expected a two-sided parameter: '+k)
            points={p['min'],0,p['max']}
            for ctrl in spec['controls']:
                for f in ctrl['forms']:
                    if k in f['key']:points.add(f['key'][k])
            for forms in spec['opacity'].values():
                for f in forms:
                    if k in f['key']:points.add(f['key'][k])
            self.axes[k]=split_axis(points,spacing=2 if k==keys[2] else None)
        require(all(len(a)<=256 for a in self.axes.values()),'too many keys')

    def fix(self,values):
        for k,v in values.items():
            require(k in self.spec['parameters'] and k not in self.keys,'fixed parameter not available')
            p=self.spec['parameters'][k]
            require(p['min']<=v<=p['max'],'fixed parameter outside range')
        self.rest.update(values)
        self.fixed=values

    def put(self,row):
        row=self.fixed|row
        self.m.apply(row)
        require(all(abs(self.m.values[self.m.ids[k]]-v)<1e-4 for k,v in row.items()),'input not applied')
        require(all(self.mesh.order[i]==o for i,o in zip(self.draw_indices,self.orders)),
                'dynamic render order is not supported')

    def current(self):
        points=np.concatenate([self.m.points[n] for n in self.order])
        xy=points.astype('float64')*self.m.scale+self.m.origin
        return np.r_[xy.ravel(),self.m.opacity[self.draw_indices]]

    def sample(self,row):
        self.put(row)
        return self.current()

    def table(self):
        total=int(np.prod(list(map(len,self.axes.values())),dtype=float))
        require(2*total*self.stride<=128*1024**2,'base grid exceeds Studio budget')
        rest=self.sample({})
        rows=np.empty((total,self.stride),'float32')
        for j,row in enumerate(grid(self.axes)):
            rows[j]=self.sample(row)-rest
        peak=np.max(np.abs(rows[:,:self.count*2]))
        units=next((q for q in (128,64,32,16) if peak*q<32767.5),None)
        require(units is not None,'even 1/16 px is too fine for this signed range')
        rows[:,:2*self.count]*=units
        rows[:,2*self.count:]*=16384
        one=dict(axes=self.axes,body=0,rest=rest.tolist(),units=units)
        result=dict(rows=total,stride=self.stride,count=self.count,ids={k:k for k in self.keys},
                    variants=dict(A=one,B=one),**block(rows,self.axes))
        return result

def sample_tests(base,trial,probes):
    require(base.axes==trial.axes and base.parts==trial.parts and sha(base.atlas)==sha(trial.atlas),
            'test and baseline require the same pose knots, atlas, topology, masks and draw order')
    require(all(trial.rest.get(k)==v for k,v in base.rest.items()),'baseline defaults differ')
    axes={k:split_axis(seq,steps=3) if j==0 else (split_axis([seq[0],0,seq[-1]],spacing=6) if j==2 else seq)
          for j,(k,seq) in enumerate(base.axes.items())}
    yaw=base.keys[0]
    rows=list(grid(axes))
    require(len(rows)*trial.stride*8<300*1024**2,'experiment grid too large')
    base0=np.array([base.sample(p) for p in rows])
    source=np.array([trial.sample(p) for p in rows])
    neutral_error=float(np.abs(source-base0).max())
    require(neutral_error<2,'large drift with all probes off')
    del base0
    packed=[]
    seen=set()
    for definition in probes:
        key=definition['key']
        require(key in trial.rest and key not in base.rest and key not in seen and trial.rest[key]==0,'bad probe axis')
        seen.add(key)
        layers=definition['layers']
        indices=[trial.order.index(n) for n in layers]
        require(len(indices)==len(set(indices)) and indices,'duplicate or missing test layer')
        choose=np.concatenate([np.arange(2*base.parts[i]['offset'],2*(base.parts[i]['offset']+base.parts[i]['count'])) for i in indices])
        stay=np.ones(base.stride,dtype=bool)
        stay[choose]=False
        gains=[0.,.25,.5,.75,1.]
        different=[np.zeros((len(rows),len(choose)))]
        worst,low=0.,1.
        for g in gains[1:]:
            delta=np.empty_like(different[0])
            for j,p in enumerate(rows):
                v=g*p[yaw]/abs(axes[yaw][-1 if p[yaw]>0 else 0])
                frame=trial.sample({**p,key:v})
                diff=frame-source[j]
                worst=max(worst,float(abs(diff[stay]).max()))
                delta[j]=diff[choose]
                low=min(low,float((trial.m.areas()/trial.m.base).min()))
            different.append(delta)
        require(low>0 and worst<.001,'unintended change or flipped triangle for '+key)
        values=np.vstack(different)
        peak=float(np.linalg.norm(values.reshape(-1,2),axis=1).max())
        print(key,'peak',round(peak,2),'protected',worst,'min oriented area ratio',round(low,4),flush=True)
        packed.append(dict(title=definition['title'],tip=definition['tip'],key=key,layers=indices,
                           axes={'Gain':gains,**axes},rows=len(rows)*len(gains),
                           peak=peak,protected=worst,minRatio=low,**block(values*128,{'Gain':gains,**axes})))
    return dict(tests=packed,controlDrift=neutral_error,trial=trial.proof,trialMoc=trial.moc)

def join_candidate(base,other,main):
    """Two independent native exports. Never rescale either character or infer a correspondence."""
    require(base.m.dim==other.m.dim and base.parts==other.parts and sha(base.atlas)==sha(other.atlas),
            'Different layer geometry, mask topology or atlas. Use separate Studio files.')
    require(base.rest==other.rest,'different fixed input sets or defaults')
    for name in base.keys:
        a,b=base.axes[name],other.axes[name]
        require((a[0],a[-1])==(b[0],b[-1]),'head ranges differ')
    second=other.table()
    require(2*(main['rows']+second['rows'])*base.stride<=128*1024**2,'two grids exceed the Studio budget')
    data=b''.join(zlib.decompress(base64.b64decode(x['bytes'])) for x in (main,second))
    main['variants']['B']={**second['variants']['A'],'body':main['rows']}
    main.update(compressed(data))
    main['rows']+=second['rows']

def package(base,settings=None):
    settings=settings or {}
    require(len(set(base.keys))==3,'the three head controls must be distinct')
    base.fix(settings.get('fixed',{}))
    main=base.table()
    w,h=map(int,base.m.dim)
    fields=dict(zip(base.keys,LABELS))
    atlas=base.atlas.read_bytes()
    views=dict(full=['全身',w//2,h//2,w,h],daily=['半身',w//2,round(h*.4),round(w*.9),round(h*.8)],
               head=['头部',w//2,round(h*.275),round(w*.7),round(h*.55)])
    views.update(settings.get('views',{}))
    entry=dict(format='animare.turn/1',packing='axis-diff-i16',keys=base.keys,base=base.proof,reader=base.mesh.signature,
               tests=[],hide=[base.order.index(n) for n in settings.get('hide',[])],
               start=settings.get('start',[0,0,0]),defaultView=settings.get('defaultView','daily'))
    entry.update(captions='studio/1', builtinViews=[k for k in ('full','head','daily') if k not in settings.get('views',{})])
    require(len(entry['start'])==3 and all(base.axes[k][0]<=v<=base.axes[k][-1] for k,v in zip(base.keys,entry['start'])),
            'initial pose outside the model range')
    require(entry['defaultView'] in views and all(len(v) in (4,5) and 0<=v[1]<=w and 0<=v[2]<=h and
            int(v[1])==v[1] and int(v[2])==v[2] and min(v[3:])>=1 for v in views.values()),'invalid camera preset')
    second='加强'
    if settings.get('against'):
        require(not settings.get('probes'),'choose a candidate or a test rig, not both')
        candidate=Runtime(settings['against'],base.keys)
        candidate.fix(base.fixed)
        join_candidate(base,candidate,main)
        second=settings.get('otherName',candidate.path.name)
        entry.update(candidate=candidate.proof,candidateMoc=candidate.moc)
    if settings.get('probes'):
        trial=Runtime(settings['trial'],base.keys)
        trial.fix(base.fixed)
        entry.update(sample_tests(base,trial,settings['probes']))
        if 'join' in settings:
            layers=[l for test in entry['tests'] for l in test['layers']]
            require(len(layers)==len(set(layers)),'compound comparison requires disjoint layers')
            entry['join']=settings['join']
    manual=dict(title='转头验收',icon='manual',fps=1,mode='原生网格采样',
                status='三轴 · 固定神态和次级通道',tip='左键拖动转头，松开定住。按住 Shift 横拖侧倾。',read=[[s,k] for k,s in fields.items()])
    meta=dict(format='animare.frame/1',model=base.name,moc=base.moc,mix='fixed-head-grid',rest=base.rest,extra=[])
    rig=dict(parts=base.parts,count=base.count,streams=dict(manual=main),anchors={})
    return dict(format='animare.project/1',kind='turn-review',name=settings.get('title',base.name),
                width=w,height=h,buildId=base.proof['receipt'],rig=rig,meta=meta,actions={'manual':manual},
                views=views,axes=fields,models=dict(A=settings.get('baseName',base.path.name),B=second),
                badges=dict(A='原版',B='候选对照' if settings.get('against') else '定位对照'),compare=['manual',0],review=entry,atlas=b64(atlas),atlasHash=digest(atlas))

def embed(ui,raw):
    # Keep the program and project distinct. Embed the exact user-openable blob in a private copy only.
    require(4*((len(raw)+2)//3)<=192*1024**2,'single page exceeds the Studio base64 limit, choose .animare')
    anchor=b'<script id="entry" type="application/octet-stream"></script>'
    require(ui.count(anchor)==1,'expected an empty Studio 07')
    return ui.replace(anchor,anchor.replace(b'></script>',b'>'+base64.b64encode(raw)+b'</script>'))

def emit(path,data):
    if path.exists():
        require(path.read_bytes()==data,'keep the original, choose a new output: '+str(path))
    else:
        path.parent.mkdir(parents=True,exist_ok=True)
        with path.open('xb') as f:f.write(data)
    print(path.name,len(data),digest(data),flush=True)

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('version',type=Path,help='verified TurnRig version with input/ and build/')
    ap.add_argument('out',type=Path,help='new .animare or one-click .html')
    ap.add_argument('--keys',nargs=3,default=KEYS,metavar=('YAW','PITCH','ROLL'))
    ap.add_argument('--against',type=Path,help='second verified version with matching topology and atlas')
    ap.add_argument('--study',type=Path,help='optional diagnostic controls and lens file')
    args=ap.parse_args()
    args.out=private_path(args.out)
    cfg=read(args.study) if args.study else {}
    if cfg.get('trial'):cfg['trial']=args.study.resolve().parent/cfg['trial']
    if args.against:cfg['against']=args.against.resolve(strict=True)
    base=Runtime(args.version,args.keys)
    data=json_bytes(package(base,cfg))
    require(args.out.suffix.lower() in ('.animare','.html'),'choose .animare or .html')
    require(len(data)<=192*1024**2,'package exceeds Studio budget')
    if args.out.suffix.lower()=='.html':
        data=embed((HERE/'index.html').read_bytes(),data)
    emit(args.out,data)

if __name__=='__main__':main()
