"""Two independently moving pieces can conceal the same gap at rest."""
import argparse
from pathlib import Path
import numpy as np
from PIL import Image
from turnrig.model import write_json
from turnrig.exposure import run


def make(path):
    path = Path(path)
    path.mkdir(parents=True)
    y,x = np.indices((168,300))
    cloth = (abs(y-86)<=33)&(abs(x-149)<136)
    first = (abs(x-134)<=22)&(abs(y-84)<=65)
    second = (abs(x-167)<=22)&(abs(y-84)<=65)
    supplied = cloth & (abs(x-151)>17)
    labels = np.where(second,91,np.where(first,23,np.where(cloth,702,0))).astype('uint16')
    Image.fromarray(labels).save(path/'owners.png')
    for tag,plane in [('left',first),('right',second),('wanted',cloth),('back',supplied)]:
        Image.fromarray(plane.astype('uint8')*255).save(path/(tag+'.png'))

    def move(dx):
        return [[1,0,dx],[0,1,0]] if dx is not None else None

    def trial(a,b,c):
        return dict(receiver=move(a),covers={'23':move(b),'91':move(c)})
    spec = dict(owners='owners.png',receiver=702,reach=50,radius=8,
                covers={'23':'left.png','91':'right.png'},
                states={'together':trial(17,17,17),'outward':trial(0,-13,13),
                        'back-shift':trial(35,0,0),'restored':trial(0,0,0),
                        'hide-left':trial(0,None,0),'hide-right':trial(0,0,None),
                        'hide-both':trial(0,None,None)},withdraw=['hide-left','hide-right','hide-both'])
    write_json(path/'rough.json',spec,pretty=True)
    run(path/'rough.json',path/'before')
    spec.update(footprint='wanted.png',backing='back.png')
    write_json(path/'job.json',spec,pretty=True)
    report = run(path/'job.json',path/'result')
    rows = {r['name']:r['missing'] for r in report['poses']}
    assert rows['restored']==rows['together']==0
    assert rows['hide-both']==int((cloth&~supplied).sum())
    assert rows['hide-both']>max(rows['hide-left'],rows['hide-right'])
    assert 0<rows['outward']<rows['hide-both']
    print(rows)
    return report


if __name__=='__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('folder')
    make(p.parse_args().folder)
