"""Lift one moving cutout from an opaque, registered material crop.

Run python -m turnrig.cutout job.json fresh-output at the repository root. Nothing
outside the new output directory is modified. All proposed openings and
line joins remain inspectable, including rejected alternatives.
"""
import argparse
import hashlib
from io import BytesIO
from pathlib import Path
import cv2 as cv
import numpy as np
from PIL import Image
from .aperture import openings
from .continuation import reconnect
from .junctions import infer_order
from .material import transfer
from .model import read_json, write_json
from .sampling import permit, assert_samples
from .underpaint import _alpha, _rgb, split_batch
from .visibility import pose_rgba, sweep

SAMPLING_KEYS = ('layer','above','forbidden','surface')


def crop_permit(rgb, front, samples, *, layer, above, forbidden, surface=None, selected=None):
    """Apply the same receiver checks before and after a local opening edit."""
    source,alpha = _rgb(rgb,front)
    if layer is None or above is None or forbidden is None:
        raise ValueError('supply layer, above and forbidden together')
    if not alpha.any():
        raise ValueError('empty cutout')
    original = np.dstack((source,np.full_like(alpha,255)))
    # An opening changes ownership. Keep the coarse front in the veto so
    # that the exposed interior cannot silently become a colour sample.
    upper = np.maximum(_alpha(above,alpha.shape),alpha)
    current = alpha if selected is None else _alpha(selected,alpha.shape)
    area = (current>0).astype('uint8')*255
    p = permit(original,layer,upper,samples,forbidden,area,surface=surface)
    if p['report']['liveComponents'] > 1:
        raise ValueError('separate disconnected materials into their own local jobs')
    return p


def lift(rgb, front, samples, *, protect=None, ink=None, release=(), refine=False,
         fallback=None, radius=None, max_lift=0, layer=None, above=None,
         forbidden=None, surface=None):
    """Propose a backing and a separated RGBA tile in source coordinates.

    In legacy jobs samples (0/255) and coarse foreground must be disjoint.
    Supply layer, above and forbidden together to check samples as a
    same-material allowlist against visible original paint. The optional
    surface limits both observation and repair. A protect mask vetoes hole
    edits. Ink marks observed receiver strokes. release accepts explicit
    island IDs or 'field' for high-evidence recommendations. A precomputed
    fallback is accepted in legacy jobs only.
    """
    source,alpha = _rgb(rgb,front)
    shape = alpha.shape
    anchors = _alpha(samples,shape)
    if np.any((anchors!=0)&(anchors!=255)) or type(refine) is not bool:
        raise ValueError('need binary samples and a boolean refine setting')
    if fallback is not None and refine:
        raise ValueError('choose supplied backing or a direction update')
    rules = dict(layer=layer,above=above,forbidden=forbidden,surface=surface)
    checked = any(a is not None for a in rules.values())
    if checked:
        if fallback is not None:
            raise ValueError('cannot verify external fallback colours against sample permissions')
        if protect is not None:
            _alpha(protect,shape)
        initial = crop_permit(source,alpha,anchors,**rules)
        observed = initial['samples']
        if observed.any():
            blocked = initial['pending']>0
            window = np.where(blocked,0,alpha)
            # The front is read only as evidence for opening geometry.
            visible = np.where(((observed|window)>0)[:,:,None],source,0)
            result = openings(visible,window,observed,protect=protect)
            for key in ('proposal','coverage'):
                result[key][blocked] = alpha[blocked]
        else:
            result = dict(proposal=alpha.copy(),coverage=alpha.copy(),islands=[],
                          release=np.zeros(shape,np.int32),estimate=None,field=None)
    else:
        result = openings(source,alpha,anchors,protect=protect)
    if release == 'field':
        ids = [item['id'] for item in result['islands'] if item['status']=='open']
    else:
        if (not isinstance(release,(list,tuple)) or any(type(i) is not int or i<1 for i in release) or
                not set(release) <= set(np.unique(result['release']))):
            raise ValueError('choose only proposed opening IDs or field')
        ids = list(release)
    changed = np.isin(result['release'],ids)
    revised = np.where(changed,result['proposal'],alpha)
    holes = changed & (revised==0)
    repair = (revised>0).astype('uint8')*255
    if not repair.any():
        raise ValueError('the selection removes the entire cutout')
    if checked:
        current = crop_permit(source,alpha,anchors,selected=revised,**rules) if holes.any() else initial
        trusted = current['samples']
        request = repair & ~current['pending']
        if ink is not None:
            assert_samples(current,(_alpha(ink,shape)>0).astype('uint8')*255)
        # Even an auxiliary probe (e.g. testing an existing stroke in the
        # fallback) must be unable to see unapproved colours near the gap.
        texture = np.where(trusted[:,:,None]>0,source,0)
    else:
        trusted = np.where(holes,255,anchors).astype('uint8')
        texture,request = source,repair
    if fallback is None:
        if request.any():
            ground, pending = transfer(texture,request,trusted,refine=refine)
        else:
            ground, pending = texture.copy(),np.zeros(shape,bool)
        if checked:
            if pending.any():
                raise ValueError('transfer missed a supported component')
            pending = current['pending']>0
    else:
        supplied,_ = _rgb(fallback,repair)
        ground = source.copy()
        ground[repair>0] = supplied[repair>0]
        pending = np.zeros(shape,bool)
    # Separate materials cannot share a slope fit, palette or stroke pair.
    domain = (trusted|request) != 0
    count, groups = cv.connectedComponents(domain.astype('uint8'),connectivity=4)
    live = np.unique(groups[(repair!=0)&~pending])
    if len(live)>1:
        raise ValueError('separate disconnected materials into their own local jobs')
    allow = (groups==live[0]) if live.size else np.zeros(shape,bool)
    if live.size and np.any(allow & (trusted!=0)):
        view = np.where(allow, trusted, 0).astype('uint8')
        line = reconnect(texture,np.where(allow,request,0).astype('uint8'),samples=view,
                         ink=ink,fallback=ground,radius=radius)
        backing = line['rgb'].copy()
    else:
        line = dict(ports=[],pairs=[],unresolved=[{'reason':'no-observations'}],decisions=[],
                    applied=np.zeros_like(alpha),ink=np.zeros_like(alpha),suggested=ground)
        backing = ground.copy()
    # Use the exterior-only surface if there are no observed strokes entering
    # the gap. Do not turn a low-rank estimate into evidence for a line join.
    use_field = (fallback is None and not pending.any() and result['estimate'] is not None
                 and (not checked or np.array_equal(observed,trusted))
                 and not line['ports'] and not line['unresolved'])
    if use_field:
        backing[repair>0] = result['estimate'][repair>0]
    if checked:
        # Restore untouched pixels only after the last colour decision.
        for canvas in (ground,backing,line['suggested'],line.get('bare')):
            if canvas is not None:
                canvas[request==0] = source[request==0]
    else:
        # Known colour showing through a confirmed opening stays with the receiver.
        backing[changed] = result['backing'][changed]
    h,w = shape
    base,tiles,proof = split_batch(source,{'front':dict(box=[0,0,w,h],coverage=revised,
        repair=repair,underlay=backing,maxAlphaLift=max_lift)})
    fg = tiles['front']
    assembled = Image.fromarray(base).convert('RGBA')
    assembled.alpha_composite(Image.fromarray(fg))
    rejoined = np.asarray(assembled.convert('RGB'))
    delta = np.abs(rejoined.astype(np.int16)-source).max(2).astype(np.uint8)
    if np.any(delta[repair==0]) or np.any(fg[:,:,3][holes]):
        raise ValueError('edit outside the repair permission')
    report = dict(released=sorted(ids),directionUpdate=refine,supplied=fallback is not None,
                  islands=result['islands'],surface=result['field'],usedSurface=use_field,
                  unreached=int(pending.sum()),
                  transfer=proof['front'],recomposition=dict(max=int(delta.max()),aboveOne=int((delta>1).sum())),
                  strokes={k:line[k] for k in ('ports','pairs','decisions','unresolved')})
    images = dict(rough=alpha,proposal=result['proposal'],field=result['coverage'],selected=revised,
                  observed=trusted,repair=repair,unreached=pending.astype('uint8')*255,
                  direction=ground,receiver=base,foreground=fg,ink=line['ink'],stroke=line['applied'],
                  alternative=line['suggested'],assembled=rejoined,error=delta)
    if line.get('bare') is not None:
        images['noStroke']=line['bare']
    if checked:
        report['sampling'] = current['report']
        if holes.any():
            images['openingObserved'] = observed
            report['openingSampling'] = initial['report']
    return images,report


def read_crop_png(data, mode='L', *, checked=False):
    """Decode the same bytes that were hashed for a local job."""
    with Image.open(BytesIO(data)) as im:
        if im.format!='PNG':
            raise ValueError('use PNG inputs')
        if checked and mode!='IDs':
            # Pillow silently reduces 16-bit colour channels to 8 bits.
            if (data[24]!=8 or getattr(im,'n_frames',1)!=1 or 'transparency' in im.info or
                    im.mode not in (('RGB','RGBA') if mode=='RGB' else (mode,))):
                raise ValueError('expected single 8-bit '+mode+' PNG')
        if mode=='RGBA':
            return np.array(im)
        if mode=='RGB':
            if im.convert('RGBA').getchannel('A').getextrema()!=(255,255):
                raise ValueError('use an opaque material crop')
            return np.array(im.convert('RGB'))
        if im.mode not in (('L','I','I;16') if mode=='IDs' else ('L',)):
            raise ValueError('use grayscale masks')
        return np.array(im)


def run(job, output):
    job = Path(job).resolve(strict=True)
    output = Path(output)
    spec = read_json(job)
    checked = any(k in spec for k in SAMPLING_KEYS)
    keys = {'source','front','samples','owners','protect','ink','release','refine','fallback',
            'radius','maxAlphaLift','origin','states','withdraw',*SAMPLING_KEYS}
    if set(spec)-keys or not {'source','front','samples'} <= set(spec):
        raise ValueError('missing inputs or unknown job keys')
    hashes = {'job':hashlib.sha256(job.read_bytes()).hexdigest()}
    def get(key,mode='L'):
        if key not in spec:
            return None
        if not isinstance(spec[key],str) or not spec[key]:
            raise ValueError('expected PNG path for '+key)
        file = (job.parent/spec[key]).resolve(strict=True)
        if not file.is_relative_to(job.parent):
            raise ValueError('use local job inputs')
        data = file.read_bytes()
        hashes[key] = hashlib.sha256(data).hexdigest()
        return read_crop_png(data,mode,checked=checked)
    origin = spec.get('origin',[0,0])
    if not isinstance(origin,list) or len(origin)!=2 or not all(type(n) is int for n in origin):
        raise ValueError('expected integer crop origin')
    src = get('source','RGB')
    owners = get('owners','IDs')
    images,report = lift(src,get('front'),get('samples'),protect=get('protect'),ink=get('ink'),
                         release=spec.get('release',[]),refine=spec.get('refine',False),
                         layer=get('layer','RGBA'),above=get('above'),forbidden=get('forbidden'),
                         surface=get('surface'),
                         fallback=get('fallback','RGB'),radius=spec.get('radius'),max_lift=spec.get('maxAlphaLift',0))
    report.update(inputs=hashes,origin=origin)
    shape = src.shape[:2]
    if owners is not None:
        if owners.shape != shape:
            raise ValueError('owner map must be registered')
        report['order'] = infer_order(owners)
    states = spec.get('states',{})
    withdraw = spec.get('withdraw',[])
    if not isinstance(states,dict) or not isinstance(withdraw,list) or not set(withdraw)<=states.keys():
        raise ValueError('unknown withdrawn state')
    if states:
        fg = images['foreground']
        carrier = (images['repair'] | images['observed'])
        placed = {k:{'piece':tx} for k,tx in states.items()}
        r = sweep(carrier,carrier-images['unreached'],{'piece':fg[:,:,3]},placed,withdraw=withdraw)
        report['poses'] = r['poses']
        images.update(exposure=r['gain'],inspection=r['inspectGain'])
        for i,(name,tx) in enumerate(states.items()):
            page = Image.fromarray(images['receiver']).convert('RGBA')
            if tx is not None:
                page.alpha_composite(Image.fromarray(pose_rgba(fg,tx,shape)))
            images['pose%03d'%i] = np.array(page)
    output.mkdir(parents=True,exist_ok=False)
    for name,image in images.items():
        Image.fromarray(image).save(output/(name+'.png'))
    write_json(output/'report.json',report,pretty=True)
    return report


if __name__=='__main__':
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('job')
    ap.add_argument('output')
    args = ap.parse_args()
    result = run(args.job,args.output)
    print('reassembly',result['recomposition'],'unreached',result['unreached'])
    if result.get('sampling',{}).get('status')=='manual':
        print('Manual repair required. See unreached.png and report.json.')
