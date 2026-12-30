"""Find poses that expose disagreements between two local separations.

Both pairs use an opaque backing and a straight-alpha foreground.
No truth image is required. No option is chosen or applied.
"""
import argparse
import hashlib
from pathlib import Path
import numpy as np
from PIL import Image
from turnrig.model import read_json, write_json
from turnrig.visibility import _affine, pose_rgba


def _delta(a, b):
    return np.abs(a.astype(np.int16)-b).max(axis=2).astype('uint8')


def _stats(d):
    return dict(peak=int(d.max()), nonzero=int(np.count_nonzero(d)), above8=int((d>8).sum()),
                total=int(d.sum()))


def _registered(context, states):
    """Validate a common ordered stack, in local job coordinates."""
    if not isinstance(context,(list,tuple)):
        raise ValueError('context must be a sequence')
    below,above = [],[]
    for layer in context:
        if (not isinstance(layer,dict) or set(layer)-{'side','rgba','offset','states'} or
                layer.get('side') not in ('below','above') or
                (layer['side']=='below' and above)):
            raise ValueError('supply common layers bottom to top, below first')
        offset = layer.get('offset',[0,0])
        poses = layer.get('states',{})
        src = np.asarray(layer.get('rgba'))
        if (not isinstance(offset,(tuple,list)) or len(offset)!=2 or
                any(type(x) is not int for x in offset) or
                src.ndim!=3 or src.shape[-1]!=4 or src.dtype!=np.uint8 or not src.size or
                not isinstance(poses,dict) or not set(poses)<=set(states)):
            raise ValueError('expected RGBA tile, integer offset and known states')
        origin = np.eye(3)
        origin[:2,2] = offset
        placed = {k:None if tx is None else _affine(tx)@origin for k,tx in poses.items()}
        (below if layer['side']=='below' else above).append((src,origin,placed))
    return below,above


def compare(source, a, b, states, *, withdraw=(), save=None, context=()):
    """Evaluate an existing cutout motion plan with both registered pairs.

    For each screen pixel take the absolute RGB channel maximum of A-B.
    Rank motions by the sum of positive increases over the neutral delta
    on that same screen grid. This measures where to look, not correctness.
    'rest' is always rendered. Null transforms are inspections, even if
    their names were omitted from the list. No time interpolation.
    """
    src = np.asarray(source)
    if src.dtype!=np.uint8 or src.ndim!=3 or src.shape[-1]!=3 or not src.size:
        raise ValueError('expected opaque source RGB')
    shape = src.shape[:2]
    for pair in (a,b):
        if not isinstance(pair,(tuple,list)) or len(pair)!=2:
            raise ValueError('expected backing and moving foreground')
        for arr,c in zip(pair,(3,4)):
            if np.shape(arr)!=(*shape,c) or np.asarray(arr).dtype!=np.uint8:
                raise ValueError('expected registered RGB backing and RGBA foreground')
    if (not isinstance(states,dict) or not states or 'rest' in states or
            not all(isinstance(k,str) and k for k in states) or
            not isinstance(withdraw,(list,tuple)) or not set(withdraw)<=set(states)):
        raise ValueError('invalid motion states or withdrawals')

    below,above = _registered(context,states)

    def shared(layers,label):
        tiles = []
        for art,origin,poses in layers:
            matrix = poses.get(label,origin)
            if matrix is not None:
                tiles.append(Image.fromarray(pose_rgba(art,matrix,shape)))
        return tiles

    def render(pair, tx, lower, upper):
        background, piece = map(np.asarray,pair)
        image = Image.fromarray(background).convert('RGBA')
        for tile in lower:
            image.alpha_composite(tile)
        if tx is not None:
            image.alpha_composite(Image.fromarray(pose_rgba(piece,tx,shape)))
        for tile in upper:
            image.alpha_composite(tile)
        return np.array(image.convert('RGB'))

    steps = {'rest':np.eye(3)}
    steps.update((k,None if v is None else _affine(v)) for k,v in states.items())
    rows = []
    motion = np.zeros(shape,'uint8')
    inspection = np.zeros_like(motion)
    for i,(label,tx) in enumerate(steps.items()):
        lower,upper = shared(below,label),shared(above,label)
        x,y = render(a,tx,lower,upper),render(b,tx,lower,upper)
        delta = _delta(x,y)
        if not i:
            neutral = delta
            fidelity = {k:_stats(_delta(img,src)) for k,img in [('a',x),('b',y)]}
        extra = np.maximum(0,delta.astype(np.int16)-neutral).astype('uint8')
        test = label in withdraw or tx is None or any(
            label in poses and poses[label] is None for _,_,poses in below+above)
        np.maximum(inspection, extra, out=inspection)
        if not test:
            np.maximum(motion,extra,out=motion)
        rows.append(dict(id=i, name=label, inspection=test, difference=_stats(delta), increase=_stats(extra)))
        if save is not None:
            for tag,img in [('a',x),('b',y),('difference',delta),('increase',extra)]:
                save(f'{i:03d}-{tag}',img)
    if save is not None:
        save('motion',motion)
        save('inspection',inspection)
    view = [r for r in rows if not r['inspection'] and r['increase']['total']>0]
    view.sort(key=lambda r:-r['increase']['total'])
    return dict(neutral=fidelity, poses=rows, motion=_stats(motion), inspection=_stats(inspection),
                focus=[r['name'] for r in view])


def run(job, output, *, a, b, context=None):
    job = Path(job).resolve(strict=True)
    out = Path(output)
    p = read_json(job)
    src = (job.parent/p['source']).resolve(strict=True)
    if not src.is_relative_to(job.parent):
        raise ValueError('the reference composite must be local to the job')
    hashes = {'job':hashlib.sha256(job.read_bytes()).hexdigest()}

    def get(file,key,fg=False):
        hashes[key] = hashlib.sha256(Path(file).read_bytes()).hexdigest()
        with Image.open(file) as im:
            if im.format!='PNG' or im.mode not in (('RGBA',) if fg else ('RGB','RGBA')):
                raise ValueError('expected RGB/RGBA PNGs')
            if not fg and im.convert('RGBA').getchannel(3).getextrema()!=(255,255):
                raise ValueError('sample only over one opaque local backing')
            return np.array(im if fg else im.convert('RGB'))

    def pair(paths,key):
        back,front = paths
        return get(back,key+'-back'),get(front,key+'-front',True)

    common = []
    if context is not None:
        path = Path(context).resolve(strict=True)
        hashes['context'] = hashlib.sha256(path.read_bytes()).hexdigest()
        fields = read_json(path)
        if not isinstance(fields,list):
            raise ValueError('context must be a list')
        for i,layer in enumerate(fields):
            if not isinstance(layer,dict) or 'image' not in layer or 'rgba' in layer:
                raise ValueError('each context layer needs a PNG path')
            tile = (path.parent/layer.pop('image')).resolve(strict=True)
            if not tile.is_relative_to(path.parent):
                raise ValueError('keep shared layer files local to the context')
            common.append(dict(**layer,rgba=get(tile,'shared-'+str(i),True)))

    created = False
    def save(name,arr):
        nonlocal created
        if not created:
            out.mkdir(parents=True,exist_ok=False)
            created = True
        with (out/(name+'.png')).open('xb') as f:
            Image.fromarray(arr).save(f,format='PNG')
    report = compare(get(src,'source'),pair(a,'a'),pair(b,'b'),p['states'],
                     withdraw=p.get('withdraw',[]),save=save,context=common)
    report['inputs'] = hashes
    write_json(out/'report.json',report,pretty=True)
    return report


if __name__=='__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('job')
    parser.add_argument('output')
    parser.add_argument('--a',nargs=2,metavar=('BACK','FRONT'),required=True)
    parser.add_argument('--b',nargs=2,metavar=('BACK','FRONT'),required=True)
    parser.add_argument('--context',help='ordered shared RGBA layer list in JSON')
    result = run(**vars(parser.parse_args()))
    print('inspect first',result['focus'][:3],'neutral vs composite',result['neutral'])
