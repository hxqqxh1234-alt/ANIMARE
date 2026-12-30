"""Read our own trusted exports using the caller's separately installed Cubism Core."""
import ctypes as ct
from pathlib import Path
import numpy as np
from .model import read_json as read, require
from .bundle import local_file

I,F,U,P=ct.c_int32,ct.c_float,ct.c_uint32,ct.c_void_p
Ptr=ct.POINTER
def block(size):
    buf=ct.create_string_buffer(size+63)
    return buf,(ct.addressof(buf)+63)&~63

class Core:
    def __init__(self,model,library):
        self.dll=ct.CDLL(str(Path(library).resolve(strict=True)))
        def call(name,kind,*args):
            fn=getattr(self.dll,'csm'+name)
            fn.argtypes,fn.restype=args,kind
            return fn
        refs=read(model)['FileReferences']
        labels={row['Id']:row['Name'] for row in read(local_file(model.parent,refs['DisplayInfo']))['Drawables']}
        self.version=call('GetVersion',U)()
        buf=local_file(model.parent,refs['Moc']).read_bytes()
        self.raw,addr=block(len(buf))
        ct.memmove(addr,buf,len(buf))
        moc=call('ReviveMocInPlace',P,P,U)(addr,len(buf))
        require(moc,'could not load moc3')
        length=call('GetSizeofModel',U,P)(moc)
        self.storage,addr=block(length)
        self.model=call('InitializeModelInPlace',P,P,P,U)(moc,addr,length)
        require(self.model,'could not start Cubism Core')
        self.update=call('UpdateModel',None,P)
        def g(name,kind=I): return call('Get'+name,kind,P)(self.model)
        def ids(name): return [s.decode('utf8') for s in g(name+'Ids',Ptr(ct.c_char_p))[:g(name+'Count')]]
        self.pids=ids('Parameter')
        self.names=[labels[k] for k in ids('Drawable')]
        arr=np.ctypeslib.as_array
        self.values=arr(g('ParameterValues',Ptr(F)),(len(self.pids),))
        self.rest=arr(g('ParameterDefaultValues',Ptr(F)),(len(self.pids),)).copy()
        self.ids={k:i for i,k in enumerate(self.pids)}
        require(len(set(self.names))==len(self.names), 'Expected unique exported drawable names')
        self.opacity=arr(g('DrawableOpacities',Ptr(F)),(len(self.names),))
        mask=g('DrawableMasks',Ptr(Ptr(I)))
        counts=g('DrawableMaskCounts',Ptr(I))
        order=g('DrawableDrawOrders',Ptr(I))
        self.masks={k:[self.names[mask[i][j]] for j in range(counts[i])] for i,k in enumerate(self.names) if counts[i]}
        self.order=[self.names[i] for i in sorted(range(len(self.names)),key=order.__getitem__)]
        v=g('DrawableVertexPositions',Ptr(Ptr(F)))
        t=g('DrawableIndices',Ptr(Ptr(ct.c_uint16)))
        nv=g('DrawableVertexCounts',Ptr(I))
        nt=g('DrawableIndexCounts',Ptr(I))
        self.points={k:arr(v[i],(nv[i]*2,)).reshape(-1,2) for i,k in enumerate(self.names)}
        self.tris={k:arr(t[i],(nt[i],)).reshape(-1,3).astype(np.int32) for i,k in enumerate(self.names)}
        sz,center,ppu=(F*2)(),(F*2)(),F()
        call('ReadCanvasInfo',None,P,Ptr(F),Ptr(F),Ptr(F))(self.model,sz,center,ct.byref(ppu))
        self.origin=np.array(center)
        self.scale=np.array([ppu.value,-ppu.value])
        self.dim=list(sz)
        self.apply({})
        self.at_rest={k:self.xy(k) for k in self.names}
        self.groups=np.repeat(np.arange(len(self.names)),[len(item) for item in self.tris.values()])
        starts=np.cumsum([0]+[len(self.points[k]) for k in self.names])
        index=np.vstack([self.tris[k]+starts[i] for i,k in enumerate(self.names)])
        self.ijk=index.T
        self.base=self.areas()
    def apply(self,row):
        self.values[:]=self.rest
        for k,val in row.items(): self.values[self.ids[k]]=val
        self.update(self.model)
    def xy(self,k):
        return self.points[k]*self.scale+self.origin
    def areas(self):
        x,y=np.concatenate(list(self.points.values())).astype('float64').T
        a,b,c=self.ijk
        return (x[b]-x[a])*(y[c]-y[a])-(x[c]-x[a])*(y[b]-y[a])
