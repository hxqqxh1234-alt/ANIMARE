"""Optional local readback of TurnRig drawables. Alpha estimates are separate from native frames."""
import ctypes as ct
from pathlib import Path
import numpy as np
from PIL import Image

from flow import configured, read, sha, require
from turnrig.bundle import local_file
from turnrig.fidelity import material_map, mesh_grid

from turnrig import core_reader


def edge_band(strip, x, origin, cutoff):
    """Five horizontal scan lines. Never join separate locks into a valid chord."""
    rows = []
    runs = []
    for row in strip:
        idx = np.flatnonzero(row>=cutoff)
        if len(idx)<2:
            continue
        count = int(1+np.count_nonzero(np.diff(idx)>1))
        a,b = origin+idx[0]+.5, origin+idx[-1]+.5
        rows.append((a,b,(x-a)/(b-a)))
        runs.append(count)
    med = np.median(rows,axis=0).tolist() if rows else [None]*3
    # A single surviving scan line or a span across a gap is only a hint.
    valid = len(runs)==5 and max(runs)==1 and all(a<=x<=b for a,b,_ in rows)
    return dict(rows=len(rows), maxRuns=max(runs,default=0), left=med[0], right=med[1],
                rawFraction=med[2], fraction=med[2] if valid else None)


def compose(stack, targets, probes=None, *, edges=None, origin=0, cutoff=.5):
    """Inputs front to back, after clipping. Separate coverage from opacity and hiding."""
    trans = 1.
    result, local = {}, {}
    for name, surface, clipped, opacity in stack:
        alpha = clipped*opacity
        for key, x, y in (probes or {}).get(name, ()):
            box = np.s_[y-1:y+2,x-1:x+2]
            own = float(alpha[box].mean())
            shown = float((alpha[box]*(trans if np.isscalar(trans) else trans[box])).mean())
            local[key] = dict(own=own, shown=shown, exposure=shown/own if own else None)
            if edges and key in edges:
                strip = alpha[y-2:y+3]
                front = trans if np.isscalar(trans) else trans[y-2:y+3]
                local[key]['outline'] = dict(own=edge_band(strip,edges[key],origin,cutoff),
                                             shown=edge_band(strip*front,edges[key],origin,cutoff))
        if name in targets:
            projected, masked, own = float(surface.sum()), float(clipped.sum()), float(alpha.sum())
            shown = float((alpha*trans).sum())
            result[name] = dict(projected=projected, clipped=masked, opacity=opacity,
                                own=own, shown=shown, exposure=shown/own if own else None)
        trans = trans*(1.-alpha)
    return result, local


class Mesh:
    def __init__(self, model, layout, marks, targets, *, edges=(), cutoff=.5):
        library = configured('ANIMARE_CORE')
        require(library and library.is_file(), 'Set ANIMARE_CORE to a trusted Cubism Core library or use --design.')
        self.signature = dict(reader=sha(Path(core_reader.__file__)), core=sha(library))
        self.obj = m = core_reader.Core(model,library)
        self.signature['version'] = m.version
        require(len(set(m.names)) == len(m.names) and set(m.names)=={p['name'] for p in layout['layers']}
                and np.allclose(m.dim, [layout['canvas'][k] for k in ('width','height')]),
                'Runtime and layer names or canvas disagree')
        self.index = {n:i for i,n in enumerate(m.names)}
        self.maps = {}
        for key in marks:
            try:
                self.maps[key] = material_map(m.at_rest[key[0]], m.tris[key[0]], [key[1:]])
            except ValueError as error:
                raise ValueError(f'Check the native mesh at {key}: {error}') from error
        self.targets = set(targets)
        self.edges, self.cutoff = set(edges), cutoff
        if not self.targets and not self.maps:
            return
        def array(name, kind=ct.c_int32):
            fn = getattr(m.dll, 'csmGetDrawable'+name)
            fn.argtypes, fn.restype = [ct.c_void_p], ct.POINTER(kind)
            return fn(m.model)
        pages = array('TextureIndices')
        uv = array('VertexUvs', ct.POINTER(ct.c_float))
        self.order = array('RenderOrders')
        self.flags = array('DynamicFlags', ct.c_ubyte)
        constants = array('ConstantFlags', ct.c_ubyte)
        require(all(constants[i]==4 for i in range(len(m.names))) and
                all(len(v)==1 and v[0] not in m.masks for v in m.masks.values()),
                'Estimate supports normal, double-sided layers and simple non-inverted masks only')
        refs = read(model)['FileReferences']['Textures']
        self.atlas, self.texture = {}, {}
        loaded = {}
        for n, i in self.index.items():
            page = pages[i]
            require(0 <= page < len(refs), 'Missing atlas page')
            if page not in loaded:
                with Image.open(local_file(model.parent, refs[page])) as img:
                    loaded[page] = np.asarray(img.convert('RGBA').getchannel('A'))
            self.atlas[n] = loaded[page]
            h,w = self.atlas[n].shape
            data = np.ctypeslib.as_array(uv[i], (2*len(m.at_rest[n]),)).reshape(-1,2)
            self.texture[n] = data*[w,-h]+[0,h]

    def sample(self, row):
        m = self.obj
        m.apply(row)
        require(all(abs(m.values[m.ids[k]]-v) < 1.e-4 for k,v in row.items()), 'Native parameters differ')
        xy = {n:m.xy(n) for n in {p[0] for p in self.maps}}
        points = {k:f(xy[k[0]])[0] for k,f in self.maps.items()}
        if not self.targets and not points:
            return points, {}, {}
        import cv2
        order = sorted(m.names, key=lambda n:self.order[self.index[n]], reverse=True)
        require(len(set(self.order[i] for i in self.index.values())) == len(order),
                'Ambiguous native render order')
        sample_layers = self.targets | set(xy)
        order = order[:1+max(order.index(n) for n in sample_layers)]
        bounds = self.targets | {key[0] for key in self.edges}
        cloud = np.vstack([m.xy(n) for n in bounds]+list(points.values()))
        lo = np.floor(cloud.min(0)).astype(int)-3
        width, height = np.ceil(cloud.max(0)).astype(int)+3-lo
        require(0 < width < 32767 and 0 < height < 32767 and width*height <= 32_000_000,
                'Check visibility region or use --design with a manual visibility review')
        probes = {}
        for key, pos in points.items():
            probes.setdefault(key[0],[]).append((key,*np.floor(pos-lo).astype(int)))
        cache = {}
        def raster(n):
            if n not in cache:
                grid = mesh_grid(m.xy(n)-lo, m.tris[n], width, height, values=self.texture[n])
                cache[n] = cv2.remap(self.atlas[n], np.nan_to_num(grid,nan=-2)-.5, None,
                                     cv2.INTER_LINEAR).astype('f')/255.
            return cache[n]
        mask_sources = {mask[0] for mask in m.masks.values()}
        def stack():
            for n in order:
                i = self.index[n]
                opacity = float(m.opacity[i]) if self.flags[i] & 1 else 0.
                if not opacity and n not in sample_layers:
                    continue
                alpha = raster(n)
                clipped = alpha*raster(m.masks[n][0]) if n in m.masks else alpha
                yield n, alpha, clipped, opacity
                if n not in mask_sources:
                    cache.pop(n, None)
        x = {key:float(points[key][0]) for key in self.edges}
        return points, *compose(stack(),self.targets,probes,edges=x,origin=int(lo[0]),cutoff=self.cutoff)
