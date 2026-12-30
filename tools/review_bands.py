"""Create a one-pair-at-a-time review set on a supplied RGB backing.

Arguments: observed crop, binary repair domain, prior backing, new folder.
No option is applied to the prior file. Pair IDs refer only to this run.
"""
import argparse
import hashlib
from pathlib import Path
import numpy as np
from PIL import Image
from turnrig.bands import bands, variant
from turnrig.model import write_json


def prepare(source, repair, backing, output, *, samples=None, stop=(.25,.75), coverage=None):
    """Optionally restrict both hypotheses to fully hidden backing.

    coverage is the actual foreground alpha in the same pose. Keeping
    mixed edge pixels fixed protects the original unmixing at rest.
    """
    output = Path(output)
    hashes = {}

    def get(p, key, mode):
        hashes[key] = hashlib.sha256(Path(p).read_bytes()).hexdigest()
        with Image.open(p) as im:
            if im.format != 'PNG' or (mode=='L' and im.mode!='L'):
                raise ValueError('expected PNG, masks must be 8-bit grayscale')
            if mode=='RGB' and im.convert('RGBA').getchannel('A').getextrema() != (255,255):
                raise ValueError('expected an opaque material crop')
            return np.array(im.convert(mode))

    src = get(source,'source','RGB')
    zone = get(repair,'repair','L')
    base = get(backing,'backing','RGB')
    visible = None if samples is None else get(samples,'samples','L')
    alpha = None if coverage is None else get(coverage,'coverage','L')
    if alpha is not None and alpha.shape!=zone.shape:
        raise ValueError('coverage must match the repair crop')
    if src.shape != base.shape or len(stop)!=2 or not 0<=stop[0]<stop[1]<=1:
        raise ValueError('need registered crops and a normalised interruption interval')
    rows = bands(src,zone,samples=visible)
    output.mkdir(parents=True,exist_ok=False)
    for row in rows:
        path = output/str(row['id'])
        path.mkdir()
        for tag,decision in [('join',None),('break',stop)]:
            art,mask = variant(base,zone,row,stop=decision)
            if alpha is not None:
                mask[alpha!=255] = 0
                art[mask==0] = base[mask==0]
            Image.fromarray(art).save(path/(tag+'.png'))
        if alpha is not None:
            row['permitted'] = int(np.count_nonzero(mask))
        Image.fromarray(mask).save(path/'area.png')
    write_json(output/'review.json',dict(inputs=hashes,stop=stop,options=rows), pretty=True)
    return rows


if __name__=='__main__':
    ap = argparse.ArgumentParser(description=__doc__)
    for k in ['source','repair','backing','output']:
        ap.add_argument(k,type=Path)
    ap.add_argument('--samples',type=Path)
    ap.add_argument('--coverage',type=Path,help='restrict changes to alpha == 255')
    ap.add_argument('--stop',nargs=2,type=float,default=[.25,.75])
    options = prepare(**vars(ap.parse_args()))
    print(len(options),'pairs to review')
