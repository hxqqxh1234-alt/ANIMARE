"""Small reproducible inputs for turnrig.cutout, without external imagery."""
import argparse
from pathlib import Path
import numpy as np
from PIL import Image
from turnrig.model import write_json
from turnrig.cutout import run


def byte(x):
    return np.rint(x).clip(0,255).astype(np.uint8)


def make(folder):
    folder = Path(folder)
    folder.mkdir(parents=True)
    y,x = np.indices((180,336))
    paper = byte(np.array([185,218,206]) + x[:,:,None]*[-.22,.07,-.15] + y[:,:,None]*[.14,-.22,.12])
    for key in ['buckle','dash','bar']:
        root = folder/key
        root.mkdir()
        if key=='buckle':
            distance = np.maximum(abs(x-167)-74,abs(y-87)-41)
            fill = byte(255*(.5-distance))
            window = np.hypot(x-166,y-87)
            true = np.minimum(fill,byte(255*(window-26.5)))
            base = paper.copy()
            travel = 64
        else:
            width = 7 if key=='dash' else 16
            distance = np.maximum(abs(x-167)-width,abs(y-87)-62)
            fill = byte(255*(.5-distance))
            true = fill.copy()
            # Opaque line. Only its exposed ends are visible to the solver.
            brush = abs(y-87) <= 3
            if key=='dash':
                brush &= abs((x-167+16)%32-16)>4
            base = paper.copy()
            base[brush] = (29,55,70)
            travel = 45
        metal = np.full_like(paper,[202,79,66])
        metal[distance>-4]=[81,46,64]
        if key=='buckle':
            metal[window<30]=[81,46,64]
        u = true[:,:,None]/255.
        source = byte(base*(1-u)+metal*u)
        for tag,img in [('source',source),('front',fill),('samples',byte(255*(fill==0)))]:
            Image.fromarray(img).save(root/(tag+'.png'))
        states = {name:[[1,0,travel*value],[0,1,6*value]]
                  for name,value in [('neutral',0),('left',-1),('right',1),('return',0)]}
        states['off']=None
        spec = dict(source='source.png',front='front.png',samples='samples.png',release='field',
                    states=states,withdraw=['off'])
        write_json(root/'job.json',spec,pretty=True)
        report = run(root/'job.json',root/'result')
        # Answers are written separately and only after rendering.
        dest = folder/'reference'/key
        dest.mkdir(parents=True)
        Image.fromarray(base).save(dest/'backing.png')
        Image.fromarray(true).save(dest/'coverage.png')
        answer = np.array(Image.open(root/'result/receiver.png'))
        picked = np.array(Image.open(root/'result/selected.png'))
        def gap(a,b):
            return abs(a.astype(np.int16)-b)
        error = float(gap(answer,base).max(2)[true>0].mean())
        mismatch = int(np.count_nonzero((true>=128)!=(picked>=128)))
        if report['unreached'] or report['recomposition']['max']>1 or mismatch or error>6:
            raise ValueError(f'{key}: inspect receiver ({error:.3f}) and mask ({mismatch})')
        print(key,round(error,3),mismatch,report['released'],report['strokes']['decisions'])


if __name__=='__main__':
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('folder',type=Path)
    make(ap.parse_args().folder)
