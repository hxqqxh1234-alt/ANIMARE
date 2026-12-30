"""Recompose the actual cuts. Find review locations, never grade artistic intent."""
from __future__ import annotations

import hashlib
import json
import math

import cv2
import numpy as np
from PIL import Image, ImageChops

from turnrig.bundle import digest, local_file
from turnrig.fidelity import trace_stages
from turnrig.model import read_json, require

FORMAT = 'animare.art-qc/1'


def fingerprint(data):
    raw = json.dumps(data, sort_keys=True, ensure_ascii=False, allow_nan=False, separators=(',', ':'))
    return hashlib.sha256(raw.encode('utf-8')).hexdigest()


def box_of(mask, dx=0, dy=0):
    x = np.flatnonzero(mask.any(axis=0))
    y = np.flatnonzero(mask.any(axis=1))
    return [int(x[0])+dx, int(y[0])+dy, int(x[-1])+dx+1, int(y[-1])+dy+1]


def registered(image, size, rect):
    """Only a declared registration may reposition the original. Never fit against the result."""
    x, y, w, h = rect
    require(all(type(v) is int for v in rect) and x >= 0 and y >= 0 and min(w,h)>0
            and x+w <= size[0] and y+h <= size[1], 'sourceRect must be inside the canvas')
    require(abs(w*image.height - h*image.width) <= max(image.size),
            'sourceRect must preserve the original aspect ratio')
    if (w,h) != image.size:
        image = image.resize((w,h), Image.Resampling.LANCZOS)
    if image.size == size:
        return image
    placed = Image.new('RGBA', size)
    placed.paste(image, (x,y))
    return placed


def default_state(spec, config):
    if spec is None:
        return config.get('opacity', {}), config.get('clips', {})
    opacity = {}
    for layer, forms in spec['opacity'].items():
        neutral = [f['opacity'] for f in forms
                   if all(spec['parameters'][p]['default']==v for p,v in f['key'].items())]
        require(len(neutral)==1, f'{layer}: expected one default opacity')
        opacity[layer] = neutral[0]
    clips = spec['clips']
    for name, value in config.get('opacity', {}).items():
        require(opacity.get(name, 1)==value, f'{name}: static opacity differs from poses.json')
    if 'clips' in config:
        require(config['clips']==clips, 'static clips differ from poses.json')
    return opacity, clips


def recompose(layout_path, original, spec, config, proof_path, files):
    """Use layer order, cropped alpha and default tracks. Do not apply the rig deformation."""
    from check_layers import check, check_png
    layout = read_json(layout_path)
    root = layout_path.parent
    if layout.get('format') == 'psd2live-layout':
        require(layout['version']==1, 'expected psd2live-layout v1')
        size = tuple(layout['canvas'][d] for d in ('width','height'))
        rows = [(g['name'],g['image']['path'],[g['rect'][k] for k in ('left','top','width','height')])
                for g in layout['layers']]
    else:
        require(spec is None and not config.get('opacity') and not config.get('clips'),
                'flat layout requires all layers visible with no clips or pose tracks')
        composite = local_file(root,'Composite.png')
        require(not check(layout_path, original, composite)['changedPixels'], 'static Composite.png mismatch')
        files['composite'] = digest(composite)
        size = (layout['width'],layout['height'])
        rows = [(g['id'],g['path'],[g[k] for k in ('x','y','w','h')]) for g in layout['layers']]
    names = [name for name,_,_ in rows]
    require(rows and len(names)==len(set(names)) and all(type(n) is str and n for n in names)
            and all(type(d) is int and d>0 for d in size), 'invalid layer identities or canvas')
    opacity, clips = default_state(spec, config)
    require((set(opacity)|set(clips)) <= set(names), 'unknown default layer')
    # A binding that leaves the artwork unchanged can reuse a pre-binding review.
    files['defaultState'] = fingerprint(({n:float(v) for n,v in opacity.items() if v!=1},clips))
    proof = read_json(proof_path) if proof_path.is_file() else {}
    require(set(proof)<=set(names), 'proof contains a layer absent from layout')
    if proof:
        files['proof'] = digest(proof_path)
    canvas = Image.new('RGBA',size)
    owner = np.zeros(size[::-1],np.int32)
    repaired = np.zeros_like(owner,dtype=bool)
    claimed = np.zeros_like(repaired)
    support, boundaries = {}, {}
    for index,(name,path,rect) in enumerate(rows,1):
        x,y,w,h = rect
        require(all(type(k) is int for k in rect) and w>0 and h>0, f'{name}: bad rect')
        p = local_file(root,path)
        files['tiles'][name] = digest(p)
        with Image.open(p) as tile:
            check_png(tile,(w,h),name)
            a = tile.getchannel('A')
            value = opacity.get(name,1)
            require(type(value) in (int,float) and 0<=value<=1, f'{name}: bad default opacity')
            if value!=1:
                a = a.point([round(i*value) for i in range(256)])
            if name in clips:
                parent = clips[name]
                require(parent in support, f'{name}: missing or incorrectly ordered clip {parent}')
                mask,px,py = support[parent]
                a = ImageChops.multiply(a,mask.crop((x-px,y-py,x-px+w,y-py+h)))
            support[name] = (a,x,y)
            left,top,right,bottom = max(0,x),max(0,y),min(size[0],x+w),min(size[1],y+h)
            if value==0 or left>=right or top>=bottom:
                continue
            tile.putalpha(a)
            canvas.alpha_composite(tile,(left,top),(left-x,top-y,right-x,bottom-y))
            s = np.s_[top:bottom,left:right]
            aa = np.asarray(a)[top-y:bottom-y,left-x:right-x]
            # Capture only the nearest opaque repaired surface *before* replacing its owner.
            # Discard contacts buried under another layer after the complete stack is known.
            if repaired[s].any():
                strip = cv2.erode(aa,np.ones((7,7),np.uint8),borderType=cv2.BORDER_CONSTANT,borderValue=0)
                v,u = np.nonzero(repaired[s] & (aa==255) & (strip<128))
                if len(u):
                    boundaries[index] = (u+left,v+top,owner[s][v,u])
            # A translucent pixel above a surface disqualifies it from solid-owner attribution.
            owner[s][aa>0] = -1
            owner[s][aa==255] = index
            for tag,field in [('restored',repaired),('visible',claimed)]:
                field[s][aa>0] = False
                entry = proof.get(name,{}).get(tag)
                if entry is None:
                    continue
                p = local_file(proof_path.parent,entry['path'])
                require(digest(p)==entry['sha256'], f'{name}/{tag}: mask changed')
                u,v = entry['origin']
                with Image.open(p) as im:
                    require(im.mode=='L' and type(u) is int and type(v) is int and min(u,v)>=0
                            and u+im.width<=size[0] and v+im.height<=size[1], f'{name}/{tag}: bad mask')
                    flag = np.asarray(im.crop((left-u,top-v,right-u,bottom-v)))>=128
                    field[s][flag & (aa==255)] = True
    return canvas, support, owner, repaired, claimed, boundaries


def reveal_checks(boundaries,owner,support,plan,alerts,layout_path,joined,paper,evidence):
    """Find omitted carrier/cover windows at actual visible edges, not deep hidden interiors."""
    roles = {role:row['layer'] for role,row in plan.get('roles',{}).items()}
    windows = {}
    for key,row in plan.get('exposures',{}).items():
        for front in row['covers']:
            pair = (roles[row.get('target',key)],roles[front])
            windows.setdefault(pair,[]).append(row['box'])
    names = list(support)
    layers = read_json(layout_path)['layers']
    h,w = owner.shape
    count = 0
    for index,(xs,ys,under) in boundaries.items():
        adjacent = np.zeros(len(xs),bool)
        for d in (-3,-2,-1,1,2,3):
            adjacent |= (owner[ys,np.clip(xs+d,0,w-1)]==under)
            adjacent |= (owner[np.clip(ys+d,0,h-1),xs]==under)
        visible = adjacent & (owner[ys,xs]==index)
        for lower in np.unique(under[visible]):
            host,cover = names[lower-1],names[index-1]
            missing = visible & (under==lower)
            for x,y,r,b in windows.get((host,cover),[]):
                missing &= ~((xs>=x)&(xs<r)&(ys>=y)&(ys<b))
            if not missing.any():
                continue
            xx,yy = xs[missing],ys[missing]
            box = [int(xx.min()),int(yy.min()),int(xx.max()+1),int(yy.max()+1)]
            count += 1
            item = dict(kind='uncovered-repair-edge',layers=[host,cover],box=box,
                        pixels=len(xx),sample=[int(xx[0]),int(yy[0])],sheet=f'under-{count:03d}.png')
            alerts[f'under/{lower}/{index}'] = item
            if evidence is not None:
                # Show the neutral stack beside the actual carrier, not a synthesized replacement.
                l,t,r,b = max(0,box[0]-24),max(0,box[1]-24),min(w,box[2]+24),min(h,box[3]+24)
                layer = layers[lower-1]
                path = layer['image']['path'] if 'image' in layer else layer['path']
                mask,u,v = support[host]
                with Image.open(local_file(layout_path.parent,path)) as im:
                    carrier = im.crop((l-u,t-v,r-u,b-v))
                carrier.putalpha(mask.crop((l-u,t-v,r-u,b-v)))
                sheet = Image.new('RGB',(2*(r-l),b-t),tuple(paper))
                left = joined.crop((l,t,r,b))
                sheet.paste(left,(0,0),left.getchannel('A'))
                sheet.paste(carrier,(r-l,0),carrier.getchannel('A'))
                sheet.save(evidence/item['sheet'])


def inspect_contacts(sketch, config, plan, support, size, alerts, blockers):
    """A shared attachment or overlapping cut needs real material at its declared sample."""
    bindings = {k:v['layer'] for k,v in plan.get('roles',{}).items()}
    aliases = config.get('contactLayers',{})
    records = []
    contacts = list(config.get('contacts',[]))
    if sketch is not None:
        from check_contacts import evaluate
        estimates = evaluate(sketch)['contacts']
        contacts += sketch['contacts']
    seen = set()
    for c in contacts:
        key = c['id']
        require(isinstance(key,str) and key.strip() and key not in seen and c['points'],
                'empty or duplicate contact ID or no points')
        seen.add(key)
        layers = []
        for role in (c['front'],c['behind']):
            name = aliases.get(role,role if role in support else bindings.get(role))
            if name not in support:
                blockers.append(f'{key}: map {role} to a real layer in art-qc.json contactLayers')
                continue
            layers.append(name)
        if len(layers)!=2:
            continue
        if layers[0]==layers[1] and c.get('relation')!='continuous':
            alerts['mapping/'+key] = dict(kind='same-layer-contact',layers=layers)
        if sketch is not None and key in estimates and estimates[key].get('overAllowance'):
            alerts['motion/'+key] = dict(kind='sketch-over-allowance',sample=estimates[key]['riskSample'])
        for i,p in enumerate(c['points']):
            x,y = p['at'] if isinstance(p,dict) else p
            require(all(type(k) in (int,float) and math.isfinite(k) for k in (x,y)), f'{key}: bad contact')
            if not (0<=x<size[0] and 0<=y<size[1]):
                blockers.append(dict(kind='outside-canvas',id=key,at=[x,y]))
                continue
            values = []
            for name in layers:
                a,u,v = support[name]
                ix,iy = int(x)-u,int(y)-v
                values.append(a.getpixel((ix,iy)) if 0<=ix<a.width and 0<=iy<a.height else 0)
            row = dict(id=key,at=[x,y],layers=layers,alpha=values)
            records.append(row)
            if min(values)<128:
                alerts[f'contact/{key}/{i}'] = dict(kind='low-contact-alpha',**row)
    if not contacts and plan.get('exposures'):
        alerts['contacts/none'] = dict(kind='no-material-samples-for-planned-overlaps')
    return records


def flat(im,paper):
    result = Image.new('RGB',im.size,tuple(paper))
    result.paste(im,mask=im.getchannel('A'))
    return np.asarray(result)


def delta(a,b):
    return np.max(np.abs(a.astype(np.int16)-b),axis=2).astype(np.uint8)


def visible_changes(original,matte,joined,paper,owner,repaired,claimed,names,alerts,original_alpha):
    """Examine the whole image even outside hand-picked stroke windows."""
    front,final = flat(original,paper),flat(joined,paper)
    ref = matte if matte is not None else original
    reference = flat(matte,paper) if matte is not None else front
    reference_a = np.asarray(ref.getchannel('A'))
    final_a = np.asarray(joined.getchannel('A'))
    change = np.maximum(delta(front,final),delta(reference,final))
    if matte is not None:
        np.maximum(change,delta(front,reference),out=change)
    # A flattened, opaque paper drawing does not supply a silhouette alpha.
    for stage in (original,matte):
        if stage is not None and (stage is matte or original_alpha):
            np.maximum(change,delta(np.asarray(stage.convert('RGBa')),
                                    np.asarray(joined.convert('RGBa'))),out=change)
    solid = (owner>0) & (reference_a==255) & (final_a==255)
    # Same review cue as fidelity.edge_metrics. Never infer intent from a pixel count.
    changed = (change>8) | (solid & (repaired|claimed) & (change>1))
    h,w = changed.shape
    # Spatial grouping bounds the number of decisions without discarding isolated pixels.
    for row in range(4):
        for col in range(4):
            x,y = w*col//4,h*row//4
            s = np.s_[y:h*(row+1)//4,x:w*(col+1)//4]
            found = changed[s]
            if not found.any():
                continue
            known = found & solid[s]
            owners,areas = np.unique(owner[s][found & (owner[s]>0)],return_counts=True)
            ids,counts = np.unique(owner[s][known & repaired[s]],return_counts=True)
            alerts[f'area/{row}/{col}'] = dict(kind='visible-difference',box=box_of(found,x,y),
                pixels=int(found.sum()),peak=int(change[s].max()),claimed=int((known&claimed[s]).sum()),
                topLayers={names[i-1]:int(n) for i,n in zip(owners,areas)},
                restored={names[i-1]:int(n) for i,n in zip(ids,counts)})
    return change, changed, [front,reference,final]


def straight_cuts(owner, repaired, changed, names, alerts):
    """Locate long, exposed hard joins. A real seam or rigid ornament can be intentional."""
    minimum = max(8,round(min(owner.shape)*.01))
    for direction in ('vertical','horizontal'):
        a,b,c = (owner,repaired,changed) if direction=='vertical' else (owner.T,repaired.T,changed.T)
        left,right = a[:,:-1],a[:,1:]
        mask = (left>0)&(right>0)&(left!=right)
        # Only consider runs bordering reconstructed material or visible differences.
        mask &= (b[:,:-1]|b[:,1:]|c[:,:-1]|c[:,1:])
        starts = np.ones_like(mask)
        starts[1:] = (~mask[:-1])|(left[1:]!=left[:-1])|(right[1:]!=right[:-1])
        ends = np.ones_like(mask)
        ends[:-1] = starts[1:]|~mask[1:]
        cols,lo = np.nonzero((mask&starts).T)
        _,hi = np.nonzero((mask&ends).T)
        for j in np.flatnonzero(hi-lo+1>=minimum):
            x,y,end = int(cols[j]),int(lo[j]),int(hi[j])+1
            box = [x,y,x+2,end] if direction=='vertical' else [y,x,end,x+2]
            alerts[f'seam/{direction}/{x}/{y}'] = dict(kind='straight-cut',box=box,
                layers=[names[left[y,x]-1],names[right[y,x]-1]],length=end-y)


def decisions(version, report, evidence):
    """Only current, localised findings can be explained. Structural errors are never waived."""
    path = version/'source/art-review.json'
    accepted, invalid = {}, []
    if path.is_file():
        doc = read_json(path)
        if doc.get('fingerprint')!=report['fingerprint']:
            invalid.append('stale art-review.json: regenerate the template for this material')
        else:
            rows = doc['decisions']
            require(isinstance(rows,dict), 'expected keyed art review decisions')
            for key,row in rows.items():
                if key not in report['alerts']:
                    invalid.append('unknown review item: '+key)
                    continue
                if not row.get('decision'):
                    continue
                if (row['decision'] not in ('intentional','false-positive')
                        or not isinstance(row.get('reason'),str) or not row['reason'].strip()
                        or not isinstance(row.get('evidence'),str) or not row['evidence'].strip()):
                    invalid.append('need a specific decision, reason and evidence: '+key)
                    continue
                try:
                    proof = local_file(version,row['evidence'])
                    with Image.open(proof) as im:
                        require(im.format in ('PNG','JPEG','WEBP'), 'expected a local review image')
                        im.verify()
                    accepted[key] = dict(row,sha256=digest(proof))
                except (OSError,ValueError,SyntaxError) as exc:
                    invalid.append(f'{key}: invalid review image: {exc}')
    report['blockers'].extend(invalid)
    pending = sorted(set(report['alerts'])-set(accepted))
    report.update(accepted=accepted,pending=pending)
    status = ('blocked' if report['blockers'] else 'review' if pending else
              'explained' if accepted else 'clear')
    if evidence is not None:
        from turnrig.model import write_json
        template = {k:dict(decision='',reason='',evidence='') for k in report['alerts']}
        for k,row in accepted.items():
            template[k] = {v:row[v] for v in ('decision','reason','evidence')}
        write_json(evidence/'review-template.json',
                   dict(fingerprint=report['fingerprint'],decisions=template),pretty=True)
    return dict(format=FORMAT,status=status,fingerprint=report['fingerprint'],
                review=fingerprint(accepted),alerts=len(report['alerts']),pending=len(pending),
                blockers=len(report['blockers']),contacts=len(report['contacts']))


def audit(version, original, layout_path, poses_path, parts_review, *, evidence=None):
    """Run on the actual source stack or frozen input. Never trust a supplied flattened preview."""
    from turnrig.model import write_json
    from turnrig.fidelity import stage_report
    src = version/'source'
    files = dict(original=digest(original),layout=digest(layout_path),tiles={})
    def optional(name, default):
        if not (src/name).exists():
            return default
        p = local_file(src,name)
        files[name] = digest(p)
        return read_json(p)
    config = optional('art-qc.json',{})
    require(set(config)<={'sourceRect','protect','contacts','contactLayers','opacity','clips'},
            'unexpected art-qc.json option')
    plan = optional('parts.json',{})
    strokes = optional('strokes.json',None)
    sketch = optional('sketch.json',None)
    spec = read_json(poses_path) if poses_path.is_file() else None
    joined,support,owner,repaired,claimed,boundaries = recompose(
        layout_path,original,spec,config,src/'proof/regions.json',files)
    with Image.open(original) as im:
        raw = im.convert('RGBA')
    size = joined.size
    require(raw.size==size or 'sourceRect' in config,
            'different canvases: declare sourceRect [left,top,width,height] in source/art-qc.json')
    rect = config.get('sourceRect',[0,0,*raw.size])
    original_alpha = raw.getextrema()[3][0]<255
    front = registered(raw,size,rect)
    alerts, blockers = {}, []
    contacts = inspect_contacts(sketch,config,plan,support,size,alerts,blockers)
    matte = None
    paper = [255,255,255]
    if strokes is not None:
        paper = strokes['paper']
        require(len(paper)==3 and all(type(v) is int and 0<=v<=255 for v in paper),'bad strokes paper')
        if strokes.get('matte'):
            paths = [p for name,p in strokes['stages'] if name==strokes['matte']]
            require(len(paths)==1, 'need one named matte in source/strokes.json')
            path = local_file(src,paths[0])
            files['matte'] = digest(path)
            with Image.open(path) as im:
                require('A' in im.getbands() or 'transparency' in im.info,'matte needs alpha')
                require(im.size in (raw.size,size),'matte differs from source and canvas')
                matte = im.convert('RGBA')
                if matte.size!=size:
                    matte = registered(matte,size,rect)
    change,changed,(first,base,last) = visible_changes(
        front,matte,joined,paper,owner,repaired,claimed,list(support),alerts,original_alpha)
    straight_cuts(owner,repaired,changed,list(support),alerts)
    reveal_checks(boundaries,owner,support,plan,alerts,layout_path,joined,paper,evidence)
    if 'protect' in config:
        path = local_file(src,config['protect'])
        files['protect'] = digest(path)
        with Image.open(path) as im:
            require(im.mode=='L' and im.size==size and im.getbbox(), 'need a nonempty canvas L protect mask')
            # An opaque white mark disappearing into white paper is still a lost mark.
            keep = np.asarray(im)>0
            alpha_loss = np.abs(np.asarray(front.getchannel('A'),np.int16) -
                                np.asarray(joined.getchannel('A')))
            change[keep] = np.maximum(change[keep],alpha_loss[keep])
            bad = keep & (change>1)
        if bad.any():
            changed |= bad
            blockers.append(dict(kind='protected-original',pixels=int(bad.sum()),box=box_of(bad)))
    if strokes is not None:
        stages = dict(original=first)
        if matte is not None:
            stages['matte'] = base
        stages['assembled'] = last
        edge = None if matte is None and not original_alpha else (matte or front).getchannel('A')
        windows = strokes['regions']
        limits = strokes['limits']
        require(set(limits)<={'min_aligned','max_weak','contrast','min_samples'}
                and {'min_aligned','max_weak'}<=set(limits), 'invalid strokes limits')
        if evidence is None:
            trace = trace_stages(stages,windows,matte=edge,**limits)
        else:
            trace = stage_report(stages,windows,evidence/'strokes',matte=edge,**limits)['regions']
        for key,row in trace.items():
            if row['first']:
                alerts['stroke/'+key] = dict(kind='stroke',box=windows[key],**row['first'])
    elif spec is not None:
        blockers.append('Missing source/strokes.json for rigged artwork')
    for i,item in enumerate(parts_review):
        alerts[f'parts/{i}'] = dict(kind='material-review',**item)
    from split_qc import attach
    split = attach(version, layout_path, default_state(spec, config), front, rect, raw.size,
                   files, alerts, blockers, evidence)
    token = fingerprint(dict(format=FORMAT,files=files,alerts=alerts,contacts=contacts,blockers=blockers))
    report = dict(format=FORMAT,fingerprint=token,files=files,canvas=size,contacts=contacts,
                  paper=paper,sourceRect=rect,
                  scope=dict(poses=spec is not None,strokes=strokes is not None,
                             matte=matte is not None,protected='protect' in config,
                             regions='proof' in files,exposures=len(plan.get('exposures',{}))),
                  changedPixels=int(changed.sum()),alerts=alerts,blockers=blockers)
    if split is not None:
        report['scope']['split'] = split
    summary = decisions(version,report,evidence)
    report['summary'] = summary
    if evidence is not None:
        front.save(evidence/'registered.png')
        joined.save(evidence/'assembled.png')
        Image.fromarray(np.minimum(change.astype(np.uint16)*3,255).astype(np.uint8)).save(evidence/'difference.png')
        write_json(evidence/'report.json',report,pretty=True)
    return report
