"""Measure a horizontal turn. A material chord is not a visible outline or a beauty score."""
import math
from pathlib import Path
import numpy as np
from PIL import Image

from flow import BRIDGE, RIG, SKILL, configured, read, render, require, sha, write_new
from physics_qc import load_unique
from turnrig.bundle import local_file
from turnrig.fidelity import shape_metrics
from turnrig.headcheck import field

FORMAT = 'animare.turn-qc/1'


def chord(points):
    """M along and normal to oriented LR, in lengths of LR. Don't clamp an overshoot."""
    a, m, b = np.asarray(points, dtype=float)
    v, d = b-a, m-a
    w = float(np.linalg.norm(v))
    require(np.isfinite([a,m,b]).all() and w > 1.e-6, 'Non-finite or collapsed material chord')
    return dict(fraction=float(d@v)/w**2, normal=float(v[0]*d[1]-v[1]*d[0])/w**2,
                width=w, points=[a.tolist(),m.tolist(),b.tolist()])


def schedule(params, yaw, pitch):
    def axis(name, u):
        r = params[name]
        zero = r['default']
        require(r['min']<=zero<=r['max'] and r['min']<r['max'], 'Invalid turn range: '+name)
        return zero+abs(u)*(r['max' if u>=0 else 'min']-zero)
    require(yaw in params and pitch != yaw and (pitch is None or pitch in params), 'Unknown or repeated turn axis')
    poses = {}
    for j in ([0,-100,100] if pitch else [0]):
        if j and axis(pitch,j/100)==params[pitch]['default']:
            continue
        for i in (0,-20,20,-50,50,-100,100):
            row = {yaw:axis(yaw,i/100)}
            if i and row[yaw]==params[yaw]['default']:
                continue
            if pitch:
                row[pitch] = axis(pitch,j/100)
            poses[f'X{i}Y{j}'] = row
    return poses


def text(value):
    return isinstance(value,str) and bool(value.strip())


def protocol(plan, spec, layout, layers):
    require(plan.get('format')==FORMAT and text(plan.get('intent')), 'Set the art intent and turn plan format')
    poses = schedule(spec['parameters'], plan['yaw'], plan.get('pitch'))
    active = {key for c in spec['controls'] for key in c['forms'][0]['key']}
    require(set(poses['X0Y0'])<=active, 'Use actual bound turn controls')
    for field_name, known in [('yaw',('ParamHeadYaw','ParamAngleX')), ('pitch',('ParamHeadPitch','ParamAngleY'))]:
        if active.intersection(known):
            require(plan.get(field_name) in known or text(plan.get('axisReason')),
                    'Use the bound head axes or explain the custom mapping in axisReason')
    sections, refs, targets = plan['sections'], plan.get('anchors', {}), plan['visibility']
    require(isinstance(sections,dict) and isinstance(refs,dict) and isinstance(targets,list),
            'Expected named sections, optional named anchors and a visibility list')
    require(len(sections)>=2 or text(plan.get('sectionReason')), 'Explain why a second section is not usable')
    require(targets or text(plan.get('visibilityReason')), 'Identify visible layers or explain their absence')
    parts = {l['name']:l for l in layout['layers']}
    require(set(targets)<=parts.keys() and len(set(targets))==len(targets), 'Unknown or duplicate visibility layer')
    marks = set()
    def point(p):
        require(isinstance(p,list) and len(p)==3 and p[0] in parts
                and all(type(v) in (float,int) and math.isfinite(v) for v in p[1:]), 'Invalid layer or canvas point')
        marks.add(tuple(p))
    seen = set()
    for label, pts in sections.items():
        require(text(label) and isinstance(pts,list) and len(pts)==3, 'Each section needs three points')
        for p in pts:
            point(p)
        key = tuple(map(tuple,pts))
        require(key not in seen and key[::-1] not in seen, 'Do not count a section twice')
        seen.add(key)
        require(0 < chord([p[1:] for p in pts])['fraction'] < 1, 'Middle marker must start inside the chord')
    for p in refs.values():
        point(p)
    edges = plan.get('outlines',[])
    cutoff = plan.get('alphaCut',.5)
    require(isinstance(edges,list) and len(edges)==len(set(edges)) and
            all(k in sections and len({p[0] for p in sections[k]})==1 for k in edges),
            'Sample outlines only on named single-layer sections')
    require(type(cutoff) in (int,float) and 0<cutoff<=1, 'Use a positive alphaCut up to 1')
    for group in ('details','contacts'):
        for name, keys in plan.get(group,{}).items():
            require(text(name) and isinstance(keys,list) and len(keys)==len(set(keys))
                    and set(keys)<=refs.keys(), 'Use distinct named anchors for '+group)
            if group=='contacts':
                require(len(keys)==2 and refs[keys[0]]!=refs[keys[1]], 'Identify a mount and a carrier')
            else:
                xy = [refs[key][1:] for key in keys]
                require(len(xy)>=3 and xy[0]!=xy[1], 'Identify an axis and a third point on the detail')
                shape_metrics(xy,xy)
    for name in sorted({p[0] for p in marks}):
        part = parts[name]
        r = part['rect']
        with Image.open(local_file(layers,part['image']['path'])) as tile:
            alpha = tile.convert('RGBA').getchannel('A')
        for n,x,y in marks:
            if n==name:
                i,j = math.floor(x-r['left']), math.floor(y-r['top'])
                require(0<=i<alpha.width and 0<=j<alpha.height and alpha.getpixel((i,j))>0,
                        f'Unpainted marker {n} ({x}, {y}). Use original canvas pixels.')
    return poses, sorted(marks)


def design_samples(spec, poses, marks):
    """Fallback for a host without the local Core reader. Never advertised as mesh data."""
    if not marks:
        return [{} for _ in poses]
    arrays = {p:np.asarray([row[p] for row in poses.values()]) for p in next(iter(poses.values()))}
    transform = field(spec, arrays, {m[0] for m in marks})
    scale = spec['scale']
    tracks = {p:transform(p[0],np.array([p[1:]])/scale)[:,0]*scale for p in marks}
    return [{p:a[i] for p,a in tracks.items()} for i in range(len(poses))]


def attachments(plan, rest, now):
    """Compare shape, axis and mount separately. No projected aspect ratio is universally correct."""
    details, contacts = {}, {}
    for name, keys in plan.get('details',{}).items():
        a,b = (np.array([row[k] for k in keys],dtype=float) for row in (rest,now))
        u,v = a[1]-a[0], b[1]-b[0]
        fit = shape_metrics(a,b)
        fit['axisDegrees'] = (math.degrees(math.atan2(u[0]*v[1]-u[1]*v[0],u@v))
                              if min(np.linalg.norm(u),np.linalg.norm(v))>1.e-6 else None)
        details[name] = fit
    for name,(seat,carrier) in plan.get('contacts',{}).items():
        a,b = (np.subtract(row[seat],row[carrier]) for row in (rest,now))
        contacts[name] = dict(gapPx=float(np.linalg.norm(b)), vectorChangePx=(b-a).tolist())
    return details,contacts


def measure(plan, poses, samples):
    rows, summary = {}, {}
    for name, (points, coverage, local) in zip(poses,samples,strict=True):
        sections = {key:chord([points[tuple(p)] for p in triple]) for key,triple in plan['sections'].items()}
        refs = {key:points[tuple(p)].tolist() for key,p in plan.get('anchors',{}).items()}
        detail = {}
        if local:
            for key, pts in plan['sections'].items():
                sections[key]['ink'] = [{k:v for k,v in local[tuple(p)].items() if k!='outline'} for p in pts]
                if key in plan.get('outlines',[]):
                    sections[key]['outline'] = local[tuple(pts[1])]['outline']
            detail = {key:local[tuple(p)] for key,p in plan.get('anchors',{}).items()}
        rows[name] = dict(parameters=poses[name], sections=sections, anchors=refs, anchorInk=detail, visibility=coverage)
    for name, row in rows.items():
        baseline = rows['X0Y'+name.split('Y')[1]]
        row['details'],row['contacts'] = attachments(plan,baseline['anchors'],row['anchors'])
        for key, s in row['sections'].items():
            base = baseline['sections'][key]
            s.update(deltaPP=100*(s['fraction']-base['fraction']), widthRatio=s['width']/base['width'],
                     normalDelta=s['normal']-base['normal'])
            for kind, edge in s.get('outline',{}).items():
                x0 = base['outline'][kind]['fraction']
                x1 = edge['fraction']
                edge['deltaPP'] = 100*(x1-x0) if None not in (x0,x1) else None
        for key, a in row['visibility'].items():
            for k in ('projected','shown'):
                ref = baseline['visibility'][key][k]
                a[k+'Ratio'] = a[k]/ref if ref else None
    for key in plan['sections']:
        summary[key] = {str(k):rows[f'X{k}Y0']['sections'][key]['deltaPP']
                        for k in (-100,-50,-20,20,50,100) if f'X{k}Y0' in rows}
    return dict(deltaPP=summary, samples=rows)

def binding(build, plan_file, design, diagnostic):
    require(BRIDGE and BRIDGE.is_file(), 'Set ANIMARE_RENDERER to a trusted renderer library.')
    tools = [SKILL/'scripts'/p for p in ('turn_qc.py','turn_mesh.py','flow.py')]
    tools += [RIG/'turnrig'/p for p in ('headcheck.py','player.py','runtime.py','fidelity.py')]
    if not design:
        library = configured('ANIMARE_CORE')
        require(library and library.is_file(), 'Set ANIMARE_CORE or use --design.')
        tools.extend([RIG/'turnrig/core_reader.py',library])
    return dict(format=FORMAT, version=build['version'], input=build['input'], receipt=build['receipt'],
                plan=sha(plan_file), diagnostic=diagnostic, material='design' if design else 'core',
                renderer=sha(BRIDGE), scripts={f.name:sha(f) for f in tools})


def capture_report(case, build, plan_file, out, design=False):
    from turnrig.rebuild import verify_build
    version = case/build['version']
    path = version/'input/layers'
    plan = load_unique(plan_file)
    spec, layout = read(version/'input/poses.json'), read(path/'layout.json')
    diagnostic = plan_file != (version/'source/turn-qc.json').resolve()
    signature = binding(build,plan_file,design,diagnostic)
    poses, marks = protocol(plan,spec,layout,path)
    if design:
        samples = [(points,{},{}) for points in design_samples(spec,poses,marks)]
        reader = None
    else:
        from turn_mesh import Mesh
        edges = [tuple(plan['sections'][k][1]) for k in plan.get('outlines',[])]
        mesh = Mesh(case/build['model'], layout, marks, plan['visibility'],
                    edges=edges,cutoff=plan.get('alphaCut',.5))
        reader = mesh.signature
        samples = map(mesh.sample, poses.values())
    data = measure(plan,poses,samples)
    write_new(out/'poses.json',poses)
    render(case,version.name,out/'frames',out/'poses.json',1024)
    check = verify_build(version/'input', version/'build')
    require(check['receipt']==build['receipt'] and signature==binding(build,plan_file,design,diagnostic),
            'Plan, tools or build changed during measurement')
    record = dict(binding=signature, reader=reader, frames=sha(out/'frames/frames.json'),
                  visibility='visual-only' if design or not plan['visibility'] else 'mesh-alpha-estimate',
                  intent=plan['intent'], status='review-required', **data)
    write_new(out/'report.json',record)
    write_new(out/'review.json',dict(report=sha(out/'report.json'), decision='pending',
                                     turn='', coverage='', likeness='', motion=''))
    return dict(version=version.name, status=record['status'], material=signature['material'],
                visibility=record['visibility'], diagnostic=diagnostic, deltaPP=data['deltaPP'],
                report=str(out/'report.json'))


def evidence(case, build, directory, *, fresh):
    out = directory.resolve(strict=True)
    require(out.parent==case and out.is_dir(), 'Use a direct case subfolder for turn evidence')
    plan = local_file(case,build['version']+'/source/turn-qc.json')
    report = local_file(out,'report.json')
    review = local_file(out,'review.json')
    frames = local_file(out,'frames/frames.json')
    hashes = dict(folder=out.name, plan=sha(plan), report=sha(report), review=sha(review), frames=sha(frames))
    r, notes, captures = map(load_unique,(report,review,frames))
    b = r['binding']
    require(not b['diagnostic'] and b['format']==FORMAT and b['plan']==hashes['plan']
            and all(b[k]==build[k]==captures['build'][k] for k in ('version','input','receipt'))
            and b['material'] in ('core','design') and r['frames']==hashes['frames']
            and captures['returned'] and notes['report']==hashes['report'], 'Wrong version, plan or turn recording')
    if fresh:
        require(b==binding(build,plan,b['material']=='design',False), 'Re-measure with the current tools')
        config = load_unique(plan)
        source = case/build['version']/'input'
        spec = read(source/'poses.json')
        poses, _ = protocol(config,spec,read(source/'layers/layout.json'),source/'layers')
        require(poses.keys()==r['samples'].keys()==captures['poses'].keys(), 'Missing turn poses')
        for name, row in poses.items():
            measured = r['samples'][name]
            values = captures['poses'][name]['values']
            require(measured['parameters']==row and measured['sections'].keys()==config['sections'].keys()
                    and all(measured[k].keys()==config.get(k,{}).keys() for k in ('anchors','details','contacts'))
                    and all(abs(values[k]-row.get(k,p['default']))<1.e-4 for k,p in spec['parameters'].items())
                    and (b['material']=='design' or measured['visibility'].keys()==set(config['visibility'])),
                    'Missing or mismatched turn measurement '+name)
    for name, capture in captures['poses'].items():
        require(sha(local_file(out,'frames/'+name+'.png'))==capture['png'], 'Changed native frame '+name)
    require(notes['decision']=='keep' and all(text(notes[k]) for k in ('turn','coverage','likeness','motion')),
            'Review the actual frames and original-speed playback first. No automatic aesthetic pass.')
    return dict(**hashes, material=b['material'], status='maker-reviewed')


def check_saved(case, record, build):
    name = record['folder']
    require(isinstance(name,str) and Path(name).name==name and
            evidence(case,build,case/name,fresh=False)==record, 'Selected turn evidence changed')
