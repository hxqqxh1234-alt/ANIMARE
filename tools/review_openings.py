"""Inspect sealed negative space and optionally lift using explicit seed points."""
import argparse
import hashlib
from pathlib import Path
import numpy as np
from PIL import Image
from turnrig.cutout import SAMPLING_KEYS, crop_permit, read_crop_png, run
from turnrig.model import read_json, write_json
from turnrig.ownership import ownership
from turnrig.sampling import assert_samples
from turnrig.underpaint import _alpha


def prepare(job, output, points=(), *, lift=False, gradient=False):
    """Create a new local cutout job. Keep the old masks and file hashes."""
    job = Path(job).resolve(strict=True)
    output = Path(output)
    spec = read_json(job)
    checked = any(k in spec for k in SAMPLING_KEYS)
    if checked and 'fallback' in spec:
        raise ValueError('cannot verify external fallback colours against sample permissions')
    inputs, hashes = {}, {'job': hashlib.sha256(job.read_bytes()).hexdigest()}
    for key in ('source','front','samples','protect','ink','owners','fallback',*SAMPLING_KEYS):
        if key in spec:
            if not isinstance(spec[key],str) or not spec[key]:
                raise ValueError('expected PNG path for '+key)
            f = (job.parent / spec[key]).resolve(strict=True)
            if not f.is_relative_to(job.parent):
                raise ValueError('use local job inputs')
            inputs[key] = f.read_bytes()
            hashes[key] = hashlib.sha256(inputs[key]).hexdigest()

    def image(key):
        if key not in inputs:
            return None
        mode = {'source':'RGB','layer':'RGBA'}.get(key,'L')
        return read_crop_png(inputs[key],mode,checked=checked)

    source,front,samples,protect = map(image,('source','front','samples','protect'))
    visible,observed = source,samples
    if checked:
        rules = {k:image(k) for k in SAMPLING_KEYS}
        initial = crop_permit(source,front,samples,**rules)
        observed = initial['samples']
        if not observed.any():
            raise ValueError('no permitted observations for opening review, manual repair required')
        blocked = initial['pending']
        protect = blocked if protect is None else np.maximum(_alpha(protect,front.shape),blocked)
        visible = np.where((((observed|front)>0)&(blocked==0))[:,:,None],source,0)
    data = ownership(visible,front,observed,points=points,protect=protect,gradient=gradient)
    if checked:
        # Legacy ownership adds the freshly exposed pixels to samples.
        # A checked job must carry forward only the remaining permissions.
        current = crop_permit(source,front,samples,selected=data['selected'],**rules)
        data['samples'] = current['samples']
        assert_samples(initial,data['samples'])
        if 'ink' in inputs:
            assert_samples(current,(image('ink')>0).astype('uint8')*255)
    output.mkdir(parents=True, exist_ok=False)
    for key,raw in inputs.items():
        old = 'original-' if key in ('front','samples') else ''
        spec[key] = key+'.png'
        (output/(old+spec[key])).write_bytes(raw)
    for name,key in [('front','selected'),('samples','samples'),('proposal','proposal')]:
        Image.fromarray(data[key]).save(output/(name+'.png'))
    # Release IDs are local to the old mask. No unselected suggestion may leak through.
    report = dict(inputs=hashes, gradient=gradient, previousRelease=spec.get('release', []),
                  selected=data['points'], suggestions=data['suggestions'])
    if checked:
        Image.fromarray(observed).save(output/'openingObserved.png')
        report.update(openingSampling=initial['report'],sampling=current['report'])
    spec['release'] = []
    write_json(output/'review.json', report, pretty=True)
    write_json(output/'job.json', spec, pretty=True)
    if lift:
        run(output/'job.json', output/'result')
    return report


if __name__ == '__main__':
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('job')
    ap.add_argument('output')
    ap.add_argument('--point', type=int, nargs=2, action='append', metavar=('X','Y'), default=[])
    ap.add_argument('--lift', action='store_true')
    ap.add_argument('--gradient', action='store_true')
    args = ap.parse_args()
    result = prepare(args.job, args.output, args.point, lift=args.lift, gradient=args.gradient)
    print('suggestions', [r['xy'] for r in result['suggestions']])
    print('selected', result['selected'])
    if result.get('sampling',{}).get('status')=='manual':
        print('Manual repair required. See review.json.')
