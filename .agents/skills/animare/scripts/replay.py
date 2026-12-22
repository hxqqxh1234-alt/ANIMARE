"""Capture one real model3 motion with parameter readback in the local native player."""
from pathlib import Path
import argparse
import os
import shutil
import subprocess
import sys
import math
import json

from flow import BRIDGE, current, read, require, sha, write_new

def replay(case, dest, group, version=None, *, index=0, frames=None, fps=None, size=800):
    from turnrig.player import opened
    from turnrig.bundle import local_file
    from PIL import Image
    case, dest=case.resolve(),dest.resolve()
    selected=current(case,version)
    model=case/selected['model']
    tracks=read(model)['FileReferences'].get('Motions',{}).get(group,[])
    require(0<=index<len(tracks), 'Motion group/index missing in selected model.')
    clip=local_file(model.parent,tracks[index]['File'])
    meta=read(clip)['Meta']
    if fps is None:fps=float(meta['Fps'])
    require(math.isfinite(fps) and 1<=fps<=240,'Invalid frame rate.')
    if frames is None:frames=round(meta['Duration']*fps)
    require(frames>1 and 32<=size<=4096 and size%2==0,'Use two or more frames and even resolution.')
    keys=read(case/selected['version']/'input/poses.json')['parameters']
    require(shutil.which('ffmpeg'), 'No ffmpeg. Use flow.py render for stills.')
    require(BRIDGE and BRIDGE.is_file(), 'Set ANIMARE_RENDERER to a trusted renderer library.')
    video=dest/'motion.mp4'
    dest.mkdir(parents=True,exist_ok=False)
    args=['ffmpeg','-hide_banner','-loglevel','error','-nostdin','-n','-f','rawvideo','-pix_fmt','rgb24',
          '-s',f'{size}x{size}','-r',str(fps),'-i','pipe:0','-an','-c:v','libx264','-pix_fmt','yuv420p',
          '-threads','3','-crf','15','-preset','veryfast','-movflags','+faststart',str(video)]
    rows=[]
    old=Path.cwd()
    try:
        os.chdir(BRIDGE.parent)
        with opened(BRIDGE,model) as dev:
            dev.play(group,index)
            with subprocess.Popen(args,stdin=subprocess.PIPE,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0)) as proc:
                for _ in range(frames):
                    dev.advance(1/fps)
                    row=dev.sample(keys)
                    require(all(math.isfinite(v) for v in row.values()),'Non-finite model output.')
                    rows.append(row)
                    image=dev.frame(size,size)
                    rgb=Image.new('RGB',image.size,(234,239,242))
                    rgb.paste(image,mask=image.getchannel('A'))
                    proc.stdin.write(rgb.tobytes())
            require(proc.returncode==0,'Encoding failed.')
    finally:
        os.chdir(old)
    stats=subprocess.run(['ffmpeg','-v','error','-xerror','-i',str(video),'-map','0:v:0','-f','null','-',
                          '-progress','pipe:1'],stdout=subprocess.PIPE,encoding='utf-8',check=True)
    counts=[int(x[6:]) for x in stats.stdout.splitlines() if x.startswith('frame=')]
    require(counts and counts[-1]==frames,'Check decoded duration before delivery.')
    spans={k:[min(r[k] for r in rows),max(r[k] for r in rows)] for k in keys}
    write_new(dest/'playback.json',dict(selected=selected,renderer=sha(BRIDGE),motion=sha(clip),group=group,index=index,
                size=size,fps=fps,advanceFirst=True,decoded=counts[-1],video=sha(video),spans=spans,rows=rows))
    return dict(file=str(video),frames=frames,fps=fps,spans=spans)

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('case',type=Path)
    p.add_argument('dest',type=Path)
    p.add_argument('group')
    p.add_argument('--version')
    for k in ('index','frames','size','fps'):
        p.add_argument('--'+k,type=float if k=='fps' else int,default=argparse.SUPPRESS)
    try:
        print(json.dumps(replay(**vars(p.parse_args())),ensure_ascii=False))
    except (ValueError,OSError,KeyError,RuntimeError,ImportError) as e:
        sys.exit(f'ANIMARE: {e}')
