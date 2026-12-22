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
FMT = 'animare.selection/1'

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
                rig={p.name:sha(p) for p in sorted((RIG/'turnrig').glob('*')) if p.suffix in ('.py','.cjs')})

def intake(case, image):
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
    case.mkdir(parents=True, exist_ok=False)
    with (case/name).open('xb') as out:
        out.write(raw)
    require(sha(case/name)==record['sha256'], 'Source copy changed.')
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

def build(case, name, editor):
    from turnrig.bundle import verify
    from turnrig.rebuild import rebuild
    dest = folder(case,name)
    spec = verify(dest/'input')
    out = dest/'build'
    if not (out/'receipt.json').is_file():
        require(not out.exists(), 'Incomplete build retained. Verify input and retry in a new version.')
        require(editor and editor.is_file(), 'Editor missing. Frozen input retained. Supply --editor to retry.')
        if spec['recipe']['bleed']:
            require(which('node') and doctor(editor)['tools']['pngjs'],
                    'Bleed requested. Restore Node and pngjs before retrying.')
        rebuild(dest/'input',out,editor,cmo3=True)
    return inspect(case,name,editor)

def inspect(case,name,editor=None):
    from turnrig.rebuild import verify_build
    version = folder(case,name)
    receipt = version/'build/receipt.json'
    require(receipt.is_file(), 'No completed build. Verify the frozen input with python -m turnrig verify '
            f'"{version / "input"}" before building and selecting this version.')
    out = verify_build(version/'input',version/'build',editor=editor)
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
    return result

def current(case,version=None,editor=None):
    if version:
        source(case)
        return inspect(case,version,editor)
    record=state(case)
    require(record['entries'], 'No selection yet. Name a version first.')
    entry=record['entries'][record['index']]
    return dict(checked(case,entry,editor),note=entry['note'],index=record['index'],
                selections=len(record['entries']))

def select(case,command,version=None,note=''):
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
        for prior in seq:
            if prior['version']==entry['version']:
                require(all(prior[k]==v for k,v in entry.items()), 'Use a new name for a changed version.')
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
    for op in ('doctor','intake','build','check','select','undo','redo','render'):
        p=sub.add_parser(op)
        if op!='doctor':p.add_argument('case',type=Path)
        if op in ('doctor','build','check'):p.add_argument('--editor',type=Path,default=EDITOR)
        if op=='intake':p.add_argument('image',type=Path)
        if op in ('build','select'):p.add_argument('version')
        if op in ('check','render'):p.add_argument('--version')
        if op=='check':p.add_argument('--reopen',action='store_true')
        if op=='select':p.add_argument('--note',default='')
        if op=='render':
            p.add_argument('out',type=Path)
            p.add_argument('--poses',type=Path)
            p.add_argument('--size',type=int,default=1024)
    a=parser.parse_args()
    if a.cmd=='doctor':return doctor(a.editor)
    case=a.case.resolve()
    require(not case.is_relative_to(RIG) or (case.is_relative_to(RIG/'private') and case != RIG/'private'),
            'Use a new case under private/ or outside this repository.')
    if a.cmd=='intake':return intake(case,a.image)
    source(case)
    if a.cmd=='build' or (a.cmd=='check' and a.reopen):
        require(a.editor and a.editor.is_file(), 'Set PSD2LIVE_EXE or pass --editor.')
    if a.cmd=='build':return build(case,a.version,a.editor.resolve())
    if a.cmd=='check':return current(case,a.version,a.editor.resolve() if a.reopen else None)
    if a.cmd=='render':return render(case,a.version,a.out.resolve(),a.poses,a.size)
    if a.cmd=='select':return select(case,a.cmd,a.version,a.note)
    return select(case,a.cmd)

if __name__=='__main__':
    try:
        with contextlib.redirect_stdout(sys.stderr):
            result=run()
        print(json.dumps(result,ensure_ascii=False,indent=2))
    except (OSError,ValueError,KeyError,TypeError,RuntimeError,ImportError) as error:
        sys.exit(f'ANIMARE: {error}')
