"""Local ANIMARE case helper. A version contains a TurnRig input/ and build/.
Nothing writes to an installed player. A selection pins immutable receipts."""
from __future__ import annotations
import argparse
import contextlib
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
from shutil import which
import sys
import tempfile

RIG = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(RIG))


def configured(name):
    if not os.environ.get(name):
        return None
    return Path(os.environ[name]).expanduser().resolve()


BRIDGE = configured('ANIMARE_RENDERER')
EDITOR = configured('PSD2LIVE_EXE')
SKILL = Path(__file__).resolve().parents[1]
FMT = 'animare.selection/1'
PRODUCTION = 'animare.production/1'

def require(ok, why):
    if not ok:
        raise ValueError(why)

def sha(path):
    with Path(path).open('rb') as stream:
        h = hashlib.sha256()
        for block in iter(lambda: stream.read(1024 * 1024), b''):
            h.update(block)
    return h.hexdigest()

def read(path):
    return json.loads(path.read_bytes())

def write_new(path, data):
    with path.open('x', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        f.write('\n')

def doctor(editor=EDITOR):
    paths = {'engine': RIG/'turnrig/rebuild.py', 'editor': editor, 'renderer': BRIDGE}
    packages = [RIG/'node_modules']
    packages.extend(Path(k) for k in os.getenv('NODE_PATH','').split(os.pathsep) if k)
    paths['pngjs'] = next((d/'pngjs/package.json' for d in packages
                           if (d/'pngjs/package.json').is_file()), None)
    return dict(python=sys.version.split()[0], pythonOK=sys.version_info >= (3, 10),
                libraries={k:importlib.util.find_spec(k) is not None for k in ('PIL','numpy','cv2')},
                tools={k:sha(p) if p and p.is_file() else None for k,p in paths.items()},
                node=bool(which('node')), ffmpeg=bool(which('ffmpeg')),
                rig={p.name:sha(p) for p in sorted((RIG/'turnrig').glob('*')) if p.suffix in ('.py','.cjs') or p.name=='split_board.html'})

def intake(case, image, *, production=False, split_plan=None, split_base=None):
    from PIL import Image
    # Inspect before creating a case. No search for other images, no conversion.
    raw = image.read_bytes()
    from io import BytesIO
    with Image.open(BytesIO(raw)) as src:
        fmt, size, mode = src.format, src.size, src.mode
        require(fmt in ('PNG','JPEG','WEBP') and getattr(src,'n_frames',1)==1,
                'Use one still PNG, JPEG or WebP.')
        orientation = src.getexif().get(274, 1)
        src.load()
    name = 'F00.' + {'PNG':'png','JPEG':'jpg','WEBP':'webp'}[fmt]
    record = dict(format='animare.source/1', file=name, pixels=list(size), mode=mode,
                  orientation=orientation, sha256=hashlib.sha256(raw).hexdigest())
    if production:
        record['workflow'] = PRODUCTION
        record['artQC'] = True
        record['turnQC'] = True
        environment = doctor()
    require(split_base is None or split_plan is not None, '--split-base requires --split-plan')
    if split_plan is not None:
        record['splitBase'] = 'v01' if split_base is None else split_base
        require(isinstance(record['splitBase'],str) and
                re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_-]{0,63}',record['splitBase']),
                'Use a local first version name for --split-base.')
        from turnrig.split_plan import preflight, read as read_plan
        plan = read_plan(split_plan)
        require(not preflight(plan)['unspecified'], 'declare what each action uncovers; [] for a free edge')
    case.mkdir(parents=True, exist_ok=False)
    if split_plan is not None:
        write_new(case/'split-plan.json',plan)
        record['splitPlan'] = sha(case/'split-plan.json')
    with (case/name).open('xb') as out:
        out.write(raw)
    require(sha(case/name)==record['sha256'], 'Source copy changed.')
    if production:
        write_new(case/'doctor.json',environment)
    write_new(case/'source.json',record)
    return record

def source(case):
    if (case/'source.json').exists():
        rec = read(case/'source.json')
        require(rec['format']=='animare.source/1' and rec['file'] in ('F00.png','F00.jpg','F00.webp')
                and sha(case/rec['file'])==rec['sha256'], 'Source changed. Use the retained original.')
        return rec['sha256']
    require(not any((case/f'F00.{ext}').exists() for ext in ('png','jpg','webp')),
            'Original present without source.json. Restore its original receipt.')
    return None

def folder(case, name):
    require(isinstance(name,str) and re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_-]{0,63}',name),
            'Use a simple local version name such as v01.')
    out = (case/name).resolve(strict=True)
    require(out.parent==case and out==case/name and out.is_dir(), 'Version must be a child of the case.')
    return out

def production_case(case):
    record = case/'source.json'
    data = read(record) if record.is_file() else {}
    mode = data.get('workflow')
    require(mode in (None,PRODUCTION), 'Unknown production workflow.')
    if data.get('artQC') or (not data and (case/'doctor.json').is_file() and any(case.glob('F00.*'))):
        require(mode == PRODUCTION, 'Missing production source record.')
    return mode == PRODUCTION

def check_parts(dest, required, parts=None, regions=None, *, frozen=True, evidence=None):
    # New productions use a fixed per-version inventory. Frozen legacy inputs
    # can still be replayed without a source tree or with an external plan.
    plan = dest/'source/parts.json'
    proof = dest/'source/proof/regions.json'
    if required:
        require(plan.is_file(), 'Missing source/parts.json. Record parts from the drawing before building.')
        require((parts is None or parts.resolve()==plan.resolve()) and
                (regions is None or regions.resolve()==proof.resolve()),
                'Use this version’s source/parts.json and source/proof/regions.json.')
    if parts is None and plan.is_file():
        parts = plan
    require(parts is not None or regions is None, '--regions requires --parts')
    if parts is None:
        return None
    if regions is None and parts.resolve()==plan.resolve() and proof.is_file():
        regions = proof
    from turnrig.layercheck import audit
    raw = parts.read_bytes()
    layout = dest/('input/layers/layout.json' if frozen else 'source/layout.json')
    poses = dest/('input/poses.json' if frozen else 'source/poses.json')
    report = audit(layout, poses, json.loads(raw), regions=regions,
                   sheets=evidence/'sheets' if evidence is not None else None)
    if evidence is not None:
        write_new(evidence/'parts.json', report)
    require(report['passed'], 'Parts check failed: '+json.dumps(report['issues'], ensure_ascii=False))
    return dict(plan=hashlib.sha256(raw).hexdigest(), regions=report['regions'], checked=len(report['roles']),
                windows=len(report['exposures']), review=report['review'])

def art_report(dest, parts, *, frozen, evidence=None):
    from art_qc import audit
    case = dest.parent
    require(source(case), 'Art QC requires source.json and the retained original.')
    original = case/read(case/'source.json')['file']
    layout = dest/('input/layers/layout.json' if frozen else 'source/layout.json')
    poses = dest/('input/poses.json' if frozen else 'source/poses.json')
    return audit(dest,original,layout,poses,parts['review'] if parts else [],evidence=evidence)

def private_path(path):
    path = path.resolve()
    require(not path.is_relative_to(RIG) or (path.is_relative_to(RIG/'private') and path != RIG/'private'),
            'Use a new case under private/ or outside this repository.')
    return path

def review_path(case, path):
    path = private_path(path)
    if path.is_relative_to(case):
        require(not any(p.casefold() in ('source','input','build') for p in path.relative_to(case).parts),
                'Write evidence outside source, input and build.')
    return path

def quality(case,name,out=None):
    """Independent of the editor. A frozen bundle takes precedence over loose work files."""
    from turnrig.bundle import verify
    dest = folder(case,name)
    frozen = (dest/'input').exists()
    if frozen:
        verify(dest/'input')
    if out is not None:
        out = review_path(case, Path(out))
        out.mkdir(parents=True,exist_ok=False)
    parts = None
    if frozen or (dest/'source/poses.json').is_file():
        parts = check_parts(dest,production_case(case),frozen=frozen,evidence=out)
    report = art_report(dest,parts,frozen=frozen,evidence=out)
    return dict(version=name,stack='frozen' if frozen else 'source',scope=report['scope'],
                parts=parts,artQC=report['summary'],
                blockers=report['blockers'],pending=report['pending'],
                report=str(out/'report.json') if out else None,
                **({} if out else {'alerts':report['alerts']}))

def registered_split(case):
    source_file = case/'source.json'
    return (case/'split-plan.json').exists() or (source_file.is_file() and 'splitPlan' in read(source_file))

def production_parts(dest, parts=None, regions=None):
    required = production_case(dest.parent)
    summary = check_parts(dest,required,parts,regions)
    split = registered_split(dest.parent)
    if not required and not split:
        return summary
    # Old receipts remain reproducible. A fresh build in an old case still needs current QC.
    prior = dest/'parts-check.json'
    if (not split and prior.is_file() and (dest/'build/receipt.json').is_file()
            and 'artQC' not in read(dest.parent/'source.json')
            and 'artQC' not in read(prior)['parts']):
        return summary
    report = art_report(dest,summary,frozen=True)
    if report['blockers'] or report['pending']:
        raise ValueError('Art QC stopped before acceptance. Run flow.py qc <case> '+dest.name+
                         ' --out <new-review-dir>. '+json.dumps(
                             dict(blockers=report['blockers'],pending=report['pending']),ensure_ascii=False))
    if summary is None:
        summary = {}
    summary['artQC'] = report['summary']
    return summary

def build(case, name, editor, *, parts=None, regions=None):
    from turnrig.bundle import verify
    from turnrig.rebuild import rebuild
    source(case)
    dest = folder(case,name)
    spec = verify(dest/'input')
    summary = production_parts(dest, parts, regions)
    out = dest/'build'
    if not (out/'receipt.json').is_file():
        require(not out.exists(), 'Incomplete build retained. Verify input and retry in a new version.')
        require(editor and editor.is_file(), 'Editor missing. Frozen input retained. Supply --editor to retry.')
        if spec['recipe']['bleed']:
            require(which('node') and doctor(editor)['tools']['pngjs'],
                    'Bleed requested. Restore Node and pngjs before retrying.')
        rebuild(dest/'input',out,editor,cmo3=True)
    result = inspect(case,name,editor,building=summary)
    if summary is not None:
        result['parts'] = summary
    return result

def inspect(case,name,editor=None,*,building=None):
    from turnrig.rebuild import verify_build
    source(case)
    version = folder(case,name)
    receipt = version/'build/receipt.json'
    require(receipt.is_file(), 'No completed build. Verify the frozen input with python -m turnrig verify '
            f'"{version / "input"}" before building and selecting this version.')
    out = verify_build(version/'input',version/'build',editor=editor)
    if production_case(case):
        summary = building if building is not None else production_parts(version)
        evidence = dict(workflow=PRODUCTION, source=source(case), input=out['input'],
                        receipt=out['receipt'], parts=summary)
        path = version/'parts-check.json'
        if building is not None and not path.exists():
            write_new(path,evidence)
        require(path.is_file() and read(path)==evidence,
                'Parts record missing or changed. Check the version and its source evidence.')
        out['parts'] = summary
        out['artQC'] = summary.get('artQC',{'status':'legacy-unchecked'})
        out['physicsQC'] = {'status':'not-checked-by-build'}
        if (version/'source/turn-qc.json').is_file() or (
                read(case/'source.json').get('turnQC') and any(
                    {'ParamHeadYaw','ParamAngleX'}.intersection(c['forms'][0]['key'])
                    for c in read(version/'input/poses.json')['controls'])):
            out['turnQC'] = {'status':'not-checked-by-build'}
    elif registered_split(case):
        # Opting into a shared motion plan also checks artwork on loose builds.
        # It does not add a parts inventory, physics or selection requirement.
        summary = building if building is not None else production_parts(version)
        out['splitQC'] = summary['artQC']
    model = read(receipt)['input']['name']
    base = f'{version.name}/build'
    return dict(version=version.name, **out, model=f'{base}/runtime/{model}/{model}.model3.json',
                project=f'{base}/{model}.psd2live')

def state(case):
    file = case/'selection.json'
    key = source(case)
    data = read(file) if file.exists() else dict(format=FMT,source=key,entries=[],index=-1)
    require(data['format']==FMT and data['source']==key and isinstance(data['entries'],list)
            and type(data['index']) is int and (0<=data['index']<len(data['entries'])
            or data['entries']==[] and data['index']==-1), 'Invalid selection or source mismatch.')
    return data

def checked(case,entry,editor=None):
    result=inspect(case,entry['version'],editor)
    require(all(result[k]==entry[k] for k in ('input','receipt')), 'Selected version changed on disk.')
    if 'splitQC' in entry:
        require(result.get('splitQC')==entry['splitQC'], 'Selected motion evidence changed on disk.')
    if 'artQC' in entry:
        require(result.get('artQC')==entry['artQC'], 'Selected artwork or review changed on disk.')
    if 'physicsQC' in entry:
        from physics_qc import check_saved
        check_saved(case,entry['version'],entry['physicsQC'],result)
        result['physicsQC'] = entry['physicsQC']
    elif 'physicsQC' in result:
        result['physicsQC'] = {'status':'legacy-unchecked'}
    if 'turnQC' in entry:
        from turn_qc import check_saved
        check_saved(case,entry['turnQC'],result)
        result['turnQC'] = entry['turnQC']
    elif 'turnQC' in result:
        result['turnQC'] = {'status':'legacy-unchecked'}
    return result

def current(case,version=None,editor=None):
    if version:
        return inspect(case,version,editor)
    record=state(case)
    require(record['entries'], 'No selection yet. Name a version first.')
    entry=record['entries'][record['index']]
    return dict(checked(case,entry,editor),note=entry['note'],index=record['index'],
                selections=len(record['entries']))

def motion_quality(case,name,out,plan=None,*,turn=False,design=False):
    version = folder(case,name)
    out = review_path(case, out)
    out.mkdir(parents=True,exist_ok=False)
    try:
        if turn:
            from turn_qc import capture_report
        else:
            from physics_qc import capture_report
        file = 'turn-qc.json' if turn else 'physics-qc.json'
        plan = (plan if plan is not None else version/'source'/file).resolve(strict=True)
        require(plan.is_file(), 'Use a local measurement plan.')
        options = dict(design=design) if turn else {}
        return capture_report(case,inspect(case,name),plan,out,**options)
    except (OSError,ValueError,KeyError,TypeError,RuntimeError,ImportError,IndexError,AttributeError,OverflowError) as error:
        record = dict(version=name,status='incomplete',blockers=[],pending=[str(error)])
        write_new(out/'incomplete.json',record)
        return record

def physics_quality(case,name,out,plan=None):
    return motion_quality(case,name,out,plan)

def select(case,command,version=None,note='',*,physics_qc=None,turn_qc=None):
    # Only replace our own small pointer, after the target has passed verification.
    dest=case/'selection.json'
    old=dest.read_bytes() if dest.exists() else None
    data=state(case)
    seq,idx=data['entries'],data['index']
    if command=='select':
        result=inspect(case,version)
        entry={key:result[key] for key in ('version','input','receipt')}
        if seq and seq[idx]['version']==entry['version']:
            return current(case)
        if 'splitQC' in result:
            entry['splitQC'] = result['splitQC']
        if result.get('artQC',{}).get('status')=='legacy-unchecked':
            require(any(prior['version']==version for prior in seq),
                    'Unreviewed legacy build. Keep historical selections or build a new reviewed version.')
        elif 'artQC' in result:
            entry['artQC'] = result['artQC']
        for prior in seq:
            if prior['version']==entry['version']:
                require(all(prior.get(k)==entry.get(k) for k in ('input','receipt','artQC','splitQC')),
                        'Use a new name for a changed version.')
        # Existing history can be restored with its original proof, including pre-QC selections.
        previous = next((p for p in seq if p['version']==version), None)
        if previous is not None:
            checked(case,previous)
            if 'physicsQC' in previous:
                entry['physicsQC'] = previous['physicsQC']
            if 'turnQC' in previous:
                entry['turnQC'] = previous['turnQC']
        elif 'artQC' in result or physics_qc is not None:
            require(physics_qc is not None, 'Run flow.py physics-qc on this version before selecting it. '
                    'Pass the new case evidence directory with select --physics-qc.')
            from physics_qc import approve
            entry['physicsQC'] = approve(case,result,physics_qc)
        if previous is None and ('turnQC' in result or turn_qc is not None):
            require(turn_qc is not None, 'Run flow.py turn-qc, review the turn and use select --turn-qc.')
            from turn_qc import evidence
            entry['turnQC'] = evidence(case,result,turn_qc,fresh=True)
        data['entries']=seq[:idx+1]+[dict(entry,note=note)]
        data['index']=idx+1
    elif command in ('undo','redo'):
        target=idx+(-1 if command=='undo' else 1)
        require(0<=target<len(seq), 'No earlier/later selection. No change.')
        checked(case,seq[target])
        data['index']=target
    else:
        raise ValueError('Unknown selection command.')
    with tempfile.NamedTemporaryFile('w',encoding='utf-8',dir=case,prefix='.selection-',suffix='.tmp',delete=False) as f:
        temp=Path(f.name)
        json.dump(data,f,ensure_ascii=False,indent=2)
        f.write('\n')
    try:
        require((dest.read_bytes() if dest.exists() else None)==old,'Another writer updated the case.')
        os.replace(temp,dest)
    finally:
        temp.unlink(missing_ok=True)
    return current(case)

def render(case,version,out,poses,size):
    from turnrig.player import opened
    chosen=current(case,version)
    spec=read(case/chosen['version']/'input/poses.json')['parameters']
    rest={k:v['default'] for k,v in spec.items()}
    requests=read(poses) if poses else {'F00':{}}
    require(isinstance(requests,dict) and requests and 16<=size<=4096,'Invalid captures or resolution.')
    for key,row in requests.items():
        require(re.fullmatch(r'[A-Za-z0-9_-]+',key) and isinstance(row,dict),'Bad pose record.')
        for k,v in row.items():
            require(k in spec and type(v) in (int,float) and spec[k]['min']<=v<=spec[k]['max'],
                    f'Parameter out of range or unknown: {k}')
    require(len({s.casefold() for s in requests})==len(requests), 'Duplicate pose filename.')
    require(BRIDGE and BRIDGE.is_file(),'Set ANIMARE_RENDERER to a trusted renderer library.')
    model=case/chosen['model']
    out.mkdir(parents=True,exist_ok=False)
    result=dict(build=chosen,size=size,poses={})
    # The Windows bridge resolves its shaders from the native directory.
    before=Path.cwd()
    try:
        os.chdir(BRIDGE.parent)
        with opened(BRIDGE,model) as dev:
            neutral=dev.draw(rest,size,size).tobytes()
            for key,row in requests.items():
                frame=dev.draw(rest|row,size,size)
                path=out/(key+'.png')
                with path.open('xb') as f:frame.save(f,format='PNG')
                result['poses'][key]=dict(values=dev.sample(rest),rgba=hashlib.sha256(frame.tobytes()).hexdigest(),
                                          png=sha(path))
            result['returned']=dev.draw(rest,size,size).tobytes()==neutral
    finally:
        os.chdir(before)
    write_new(out/'frames.json',result)
    require(result['returned'],'Neutral frame did not return. Inspect the captured frames.')
    return dict(case=case.name, version=chosen['version'], count=len(requests), returned=True)

def run():
    parser=argparse.ArgumentParser(description=__doc__)
    sub=parser.add_subparsers(dest='cmd',required=True)
    for op in ('doctor','intake','qc','physics-qc','turn-qc','build','check','select','undo','redo','render'):
        p=sub.add_parser(op)
        if op!='doctor':p.add_argument('case',type=Path)
        if op in ('doctor','build','check'):p.add_argument('--editor',type=Path,default=EDITOR)
        if op=='intake':
            p.add_argument('image',type=Path)
            p.add_argument('--split-plan',type=Path,help='Pin independent actions and viewing size across versions.')
            p.add_argument('--split-base',help='First version allowed without previous when using --split-plan (v01).')
            p.add_argument('--production',action='store_true',
                           help='Record the toolchain and enforce parts and artwork checks for new builds.')
        if op in ('build','select','qc','physics-qc','turn-qc'):p.add_argument('version')
        if op in ('turn-qc','physics-qc'):
            p.add_argument('--plan',type=Path,help=f'Alternate plan for diagnosis only. Default: version/source/{op}.json.')
            p.add_argument('--out',type=Path,required=True,help='New evidence folder. For selection, use a direct case subfolder.')
        if op=='turn-qc':
            p.add_argument('--design',action='store_true',help='Use the authored field plus native frames. Review visibility visually.')
        if op=='qc':
            p.add_argument('--out',type=Path,help='Write comparison sheets and a review template to a new folder.')
        if op=='build':
            p.add_argument('--parts',type=Path,help='Check a part inventory against frozen input before building.')
            p.add_argument('--regions',type=Path,help='Evidence masks for the supplied inventory.')
        if op in ('check','render'):p.add_argument('--version')
        if op=='check':p.add_argument('--reopen',action='store_true')
        if op=='select':
            p.add_argument('--note',default='')
            p.add_argument('--physics-qc',type=Path,help='Evidence from physics-qc for a new production selection.')
            p.add_argument('--turn-qc',type=Path,help='Reviewed turn evidence for a new head turn.')
        if op=='render':
            p.add_argument('out',type=Path)
            p.add_argument('--poses',type=Path)
            p.add_argument('--size',type=int,default=1024)
    a=parser.parse_args()
    if a.cmd=='doctor':return doctor(a.editor)
    case=private_path(a.case)
    if a.cmd=='intake':return intake(case,a.image,production=a.production,split_plan=a.split_plan,split_base=a.split_base)
    source(case)
    if a.cmd=='qc':return quality(case,a.version,a.out)
    if a.cmd=='physics-qc':return physics_quality(case,a.version,a.out,a.plan)
    if a.cmd=='turn-qc':return motion_quality(case,a.version,a.out,a.plan,turn=True,design=a.design)
    if a.cmd=='build' or (a.cmd=='check' and a.reopen):
        require(a.editor and a.editor.is_file(), 'Set PSD2LIVE_EXE or pass --editor.')
    if a.cmd=='build':return build(case,a.version,a.editor.resolve(),parts=a.parts,regions=a.regions)
    if a.cmd=='check':return current(case,a.version,a.editor.resolve() if a.reopen else None)
    if a.cmd=='render':return render(case,a.version,review_path(case,a.out),a.poses,a.size)
    if a.cmd=='select':return select(case,a.cmd,a.version,a.note,physics_qc=a.physics_qc,turn_qc=a.turn_qc)
    return select(case,a.cmd)

if __name__=='__main__':
    try:
        with contextlib.redirect_stdout(sys.stderr):
            result=run()
        print(json.dumps(result,ensure_ascii=False,indent=2))
        if 'pending' in result and (result['pending'] or result['blockers']):
            sys.exit(1)
    except (OSError,ValueError,KeyError,TypeError,RuntimeError,ImportError,IndexError,AttributeError,OverflowError) as error:
        sys.exit(f'ANIMARE: {error}')
