"""A standalone, character-free example. Run inside TurnRig with -m tools.part_example."""
import argparse
from pathlib import Path

import numpy as np
from PIL import Image

from turnrig.attachment import mount
from turnrig.layercheck import audit, save_regions
from turnrig.model import Plan, require, write_json
from turnrig.underpaint import split_batch, continue_line


def make(folder):
    folder = Path(folder)
    folder.mkdir(parents=True)
    # Work in a source crop. The rig canvas adds 40 px left and 48 px top.
    dx, dy = 40, 48
    y, x = np.indices((176, 320))
    full = np.full(x.shape, 255, np.uint8)
    line = dict(controls=[[0, 82], [100, 82], [220, 82], [319, 82]], colour=[64, 89, 103], width=1.3)
    pigment = np.rint([226, 220, 207]+(.04*x-.05*y)[:, :, None]).astype(np.uint8)
    truth = continue_line(pigment, full, **line)
    source = Image.fromarray(truth).convert('RGBA')
    # Ground truth exists only to manufacture and score this control.
    distance = dict(Pin=np.hypot(x-94, y-82)-39,
                    Tab=np.maximum(abs(x-230)-31, abs(y-82)-21))
    jobs, evidence = {}, {'Backing': {}}
    for key, d in distance.items():
        alpha = np.uint8(np.rint(np.clip(.5-d, 0, 1)*255))
        rgba = np.empty((*x.shape, 4), np.uint8)
        rgba[:, :, :3] = [31, 130, 126] if key == 'Pin' else [194, 101, 65]
        rgba[:, :, 3] = alpha
        rgba[(d < -4) & (d > -7), :3] = [248, 236, 201]
        source.alpha_composite(Image.fromarray(rgba))
        evidence[key] = {'ink': (alpha, (dx, dy))}
        jobs[key] = dict(box=[0, 0, 320, 176], coverage=alpha, repair=np.uint8(alpha>0)*255,
                         material=full, lines=[line])
    repair = np.maximum(jobs['Pin']['repair'], jobs['Tab']['repair'])
    clean = np.uint8((repair==0) & (abs(y-82)>3))*255
    for job in jobs.values():
        job['samples'] = clean
    # No hidden RGB is passed to the estimator. The stroke endpoints are known.
    flat = np.asarray(source.convert('RGB'))
    base, tiles, metrics = split_batch(flat, jobs)
    evidence['Backing'] = {'restored':(repair, (dx, dy)), 'samples':(clean, (dx, dy)),
                           'visible':(255-repair, (dx, dy))}
    masks = save_regions(folder/'proof', evidence)
    composite = Image.fromarray(base).convert('RGBA')
    for im in tiles.values():
        composite.alpha_composite(Image.fromarray(im))
    rejoined = composite.convert('RGB')
    metrics['maxHiddenError'] = int(abs(base.astype(int)-truth).max())
    metrics['maxJoinedError'] = int(abs(np.asarray(rejoined).astype(int)-flat).max())
    require(metrics['maxHiddenError'] <= 1 and metrics['maxJoinedError'] <= 1, 'lost registered detail')
    source.save(folder/'source.png')
    rejoined.save(folder/'assembled.png')
    write_json(folder/'errors.json', metrics, pretty=True)

    layout = dict(name='Fastener', format='psd2live-layout', version=1,
                  canvas=dict(width=400, height=272), layers=[])
    images = {'Backing': Image.fromarray(base).convert('RGBA')}
    images.update({k: Image.fromarray(a) for k, a in tiles.items()})
    for key, image in images.items():
        left, top, right, bottom = image.getbbox()
        tile = image.crop((left, top, right, bottom))
        tile.save(folder/(key+'.png'))
        layout['layers'].append(dict(name=key, id=key, tags=['objects'],
            rect=dict(left=left+dx, top=top+dy, width=tile.width, height=tile.height),
            image=dict(path=key+'.png', width=tile.width, height=tile.height)))
    rig = Plan('Fastener')
    yaw, wave = 'ParamAngleX', 'ParamWave'
    rig.param(yaw, -30, 30)
    rig.param(wave, -1, 1)
    rig.warp('Fabric', ['Backing'], (30, 32, 340, 208), (6, 4), {yaw:[-30, 0, 30], wave:[-1, 0, 1]},
             lambda x, y, ParamAngleX, ParamWave:
             (x+(12+.09*(x-200))*ParamAngleX/30, y+12*ParamWave))
    mount(rig, 'Seat', ['Pin'], 'Fabric', (67, 60, 134, 140), (134, 130), follow=[yaw])
    mount(rig, 'Loop', ['Tab'], 'Fabric', (209, 74, 120, 112), (270, 130))
    rig.spec['settings'] = dict(atlasSize=1024)
    plan = dict(schema=1, canvas=[400,272], roles={
        'cloth':dict(layer='Backing', masks=['visible','restored','samples']),
        'stud':dict(layer='Pin', mustMove=[yaw], mustIgnore=[wave], above=['Backing'], masks=['ink'],
                    probes=[[134,130,250,255],[270,130,0,0]],
                    shape=dict(axes=[yaw,wave], reviewStretch=1.01, reviewBend=.01)),
        'tab':dict(layer='Tab', mustMove=[yaw,wave], above=['Backing'], masks=['ink'],
                   probes=[[270,130,250,255],[134,130,0,0]])},
        exposures={'underStud':dict(target='cloth', box=[80,75,190,186],
                                    covers={'stud':[-7,7,-14,14]}, guard=2, seam=1,
                                    proof=['restored','visible'])})
    trace = dict(stages=[['source','source.png'],['assembled','assembled.png']],
                 paper=[255,255,255], regions={'pin':[47,37,141,129], 'line':[140,76,185,90]},
                 limits=dict(min_aligned=.9,max_weak=.16))
    for filename, data in [('layout',layout), ('poses',rig.spec), ('parts',plan), ('strokes',trace)]:
        write_json(folder/(filename+'.json'), data, pretty=True)
    checked = audit(folder/'layout.json',folder/'poses.json',plan,regions=masks)
    require(checked['passed'] and not checked['review'], 'unexpected split findings')
    return metrics


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder', type=Path)
    args = parser.parse_args()
    make(args.folder)
