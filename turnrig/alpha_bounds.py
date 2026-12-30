"""Bounds for *effective* coverage in an aligned, normal-over composite.

The alpha of a merged pixel alone supplies an upper bound, never a
material ID. A second, independent, registered backplate is optional.
Use on a visible pose, not to cut a hidden design or a pre-masked asset.
"""
import argparse
import hashlib
from pathlib import Path
import numpy as np
from PIL import Image
from .model import write_json
from .underpaint import _alpha


def bounds(merged, *, plate=None):
    """Inclusive integer bounds. Invalid pairs retain the full range.

    For an independent bottom plate B and a single effective top layer F,
    the observed 8-bit value A is round(B + (255-B)*F/255). Rounding
    permits residuals of at most 127 after multiplying by 255. Work in
    signed 32 bits, including when A < B. Do not divide by an opaque B.
    """
    a = _alpha(merged, np.shape(merged))
    if plate is None:
        return np.zeros_like(a), a.copy(), np.ones(a.shape, bool)
    b = _alpha(plate, a.shape).astype(np.int32)
    valid = a >= b
    known = valid & (b < 255)
    denom = np.maximum(1, 255-b)
    delta = 255*(a.astype(np.int32)-b)
    lo = np.where(known, np.maximum(0, (delta - 127 + denom - 1)//denom), 0)
    hi = np.where(known, np.minimum(255, (delta + 127)//denom), 255)
    return lo.astype('uint8'), hi.astype('uint8'), valid


def constrain(merged, rough, *, plate=None, protect=None):
    """Conservatively limit an existing visible mask. Never fill or infer RGB.

    The putative layer and plate must not depend on each other's alpha.
    In particular, disabling a clipping parent may change several layers.
    Where the plate is incompatible, a pixel is protected, or raising the
    mask would be required, retain the old value and report the conflict.
    """
    low, high, valid = bounds(merged, plate=plate)
    old = _alpha(rough, high.shape)
    lock = np.zeros(old.shape,bool) if protect is None else _alpha(protect,old.shape)!=0
    over = valid & (high < old)
    new = np.where(over & ~lock, high, old)
    maps = dict(original=old.copy(), lower=low, upper=high, candidate=new)
    for k,v in dict(invalid=~valid, insufficient=valid & (old < low), excess=over,
                    blocked=over & lock, cleared=(old>0)&(new==0),
                    opened=(old>=128)&(new<128)).items():
        maps[k] = v.astype('uint8')*255
    return maps


def run(source, rough, output, *, plate=None, protect=None):
    """Read the alpha of a PNG with explicit transparency. Write a new folder."""
    hashes = {}

    def read(key,path,rgba=False):
        if path is None:
            return None
        with Path(path).open('rb') as f:
            # Pillow may present a 16-bit colour PNG as 8-bit RGBA.
            header = f.read(26)
            if header[12:16] != b'IHDR' or header[24:26] != (b'\x08\x06' if rgba else b'\x08\x00'):
                raise ValueError('expected 8-bit true-colour RGBA or 8-bit grayscale')
            f.seek(0)
            with Image.open(f) as im:
                if (im.format!='PNG' or im.mode!=('RGBA' if rgba else 'L') or
                        getattr(im,'n_frames',1)!=1 or 'transparency' in im.info):
                    raise ValueError('need a single RGBA PNG composite and 8-bit grayscale masks')
                arr = np.array(im.getchannel('A') if rgba else im)
        hashes[key] = hashlib.sha256(Path(path).read_bytes()).hexdigest()
        return arr

    a = read('source',source,True)
    m = constrain(a,read('rough',rough),plate=read('plate',plate),protect=read('protect',protect))
    folder = Path(output)
    folder.mkdir(parents=True,exist_ok=False)
    for name,plane in m.items():
        Image.fromarray(plane).save(folder/(name+'.png'))
    report = dict(inputs=hashes, model='single-over' if plate is not None else 'merged-only',
                  size=list(a.shape[::-1]), altered=int((m['candidate']!=m['original']).sum()),
                  counts={k:int(np.count_nonzero(m[k])) for k in
                          ('excess','insufficient','blocked','invalid','cleared','opened')})
    write_json(folder/'report.json',report,pretty=True)
    return report


if __name__=='__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('source',help='registered RGBA PNG composite')
    p.add_argument('rough',help='visible layer mask, grayscale PNG')
    p.add_argument('output')
    p.add_argument('--plate',help='optional independently known backplate alpha, grayscale PNG')
    p.add_argument('--protect',help='optional no-change mask, grayscale PNG')
    spec = p.parse_args()
    print(run(**vars(spec))['counts'])
