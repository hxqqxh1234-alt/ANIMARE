"""Native solves and matched readback poses. All temporary motions live outside the build."""
from __future__ import annotations

import os
from pathlib import Path
from shutil import copyfile
from tempfile import TemporaryDirectory

import numpy as np

from flow import BRIDGE, read, require, sha, write_new
from physics_qc import COUNT, FPS, HOLD_END, PRE, SIZE, START
from turnrig.bundle import local_file
from turnrig.headcheck import field
from turnrig.motion import motion
from turnrig.player import opened
from turnrig.runtime import inventory
from turnrig.model import write_json


def commands(job, rest):
    """Frame 0 follows warm-up. A blink has already reopened at stop."""
    def ease(value):
        u = min(1., max(0., value))
        return u*u*(3-2*u)

    def amplitude(i):
        if job is None:
            return 0.
        if job['kind'] == 'blink':
            return ease((i-START)/5) - ease((i-START-8)/9)
        return ease((i-START)/(job['stop']-START)) - ease((i-HOLD_END)/24)

    targets = job['inputs'] if job else {}
    return [rest | {p: rest[p]+amplitude(i)*(value-rest[p]) for p, value in targets.items()}
            for i in range(COUNT+1)]


def solve(folder, model, params, rest, index, job):
    script = commands(job, rest)
    clip = folder / f'AnimareQc{index}.motion3.json'
    require(not clip.exists(), 'Temporary motion name already in use')
    write_json(clip, motion([rest]*PRE + script, FPS, params, fade=0))
    cfg = read(model)
    cfg['FileReferences']['Motions'] = {'Probe': [dict(File=clip.name, FadeInTime=0, FadeOutTime=0)]}
    path = folder / f'AnimareQc{index}.model3.json'
    write_new(path, cfg)
    rows, reference = [], None
    with opened(BRIDGE, path) as d:
        d.play('Probe')
        for _ in range(PRE):
            d.advance(1/FPS)
        for i in range(COUNT):
            d.advance(1/FPS)
            rows.append(d.sample(params))
            if job and i == job['stop']+3:
                reference = np.asarray(d.frame(SIZE, SIZE).convert('RGBa'))
    actual = {p: np.array([r[p] for r in rows]) for p in params}
    errors = {}
    for p, values in actual.items():
        cfg = params[p]
        width = cfg['max'] - cfg['min']
        require(width > 0 and np.isfinite(values).all() and values.min() >= cfg['min']-1.e-5
                and values.max() <= cfg['max']+1.e-5, 'Invalid native values for '+p)
        if p in rest:
            errors[p] = float(np.max(np.abs(values-[r[p] for r in script[:-1]]))/width)
    return actual, errors, reference


def materials(spec, layout, live, idle, probes):
    """Map measured parameters through the authored fields. The image check is separate."""
    canvas = layout['canvas']
    units = spec['scale']
    factor = units * SIZE / max(canvas['width'], canvas['height'])
    result = [{} for _ in probes]
    groups = {}
    for index, probe in enumerate(probes):
        if probe['outputs']:
            groups.setdefault(tuple(probe['outputs']), []).append(index)
    for outputs, indices in groups.items():
        marks = {i: [probes[i][k] for k in ('root', 'mid', 'tip')] for i in indices}
        layers = {p[0] for row in marks.values() for p in row}
        # Keep the primary pose and unrelated outputs fixed, including their actual warm-up history.
        inputs = {p: np.concatenate((v, idle[p] if p in outputs else v)) for p, v in live.items()}
        try:
            project = field(spec, inputs, layers)
            for i in indices:
                coords = np.column_stack([project(layer, np.array([[x,y]])/units)[:,0,0]
                                          for layer, x, y in marks[i]])
                delta = (coords[:COUNT] - coords[COUNT:])*factor
                result[i]['addedX'] = delta.tolist()
        except ValueError as e:
            for i in indices:
                result[i] = dict(unsupported=str(e))
    return result


def edge(frame, region):
    side, low, high = region
    mask = frame[low:high, :, 3] >= 128
    if side == 'right':
        mask = mask[:, ::-1]
    ok = mask.any(axis=1) & ~mask[:, 0]
    if ok.mean() < .9:
        return None
    value = float(np.median(mask[ok].argmax(axis=1)))
    return value if side == 'left' else SIZE-1-value


def count_pixels(a):
    return int(np.count_nonzero(np.abs(a).max(axis=2) >= 4))


def visible(dev, job, live, idle, reference, chains):
    """Evaluate actual premultiplied pixels, not a recording, mask estimate or a change in parameter units."""
    stop = job['stop']
    boxes = [[] for _ in job['boxes']]
    baseline = {}
    for row in chains:
        row['visible'] = []
    # One live render per instant. Reuse the matched comparison across targets of the same outputs.
    for offset in range(0, 61):
        bands = job['kind'] != 'tiny' and offset >= 3 and bool(chains)
        eyes = offset <= 24 and bool(boxes)
        if not (bands or eyes or offset == 3):
            continue
        i = stop+offset
        pose = {p: float(v[i]) for p, v in live.items()}
        image = np.asarray(dev.draw(pose, SIZE, SIZE).convert('RGBa'))
        if offset == 3:
            # Static setting must reproduce the same actual motion frame before muting outputs.
            overlap = int(np.abs(image.astype(np.int16)-reference).max())
        muted = {}
        def control(outputs):
            key = tuple(outputs)
            if key not in muted:
                reset = pose | {p: float(idle[p][i]) for p in key}
                muted[key] = np.asarray(dev.draw(reset, SIZE, SIZE).convert('RGBa'))
            return muted[key]

        if bands:
            for j, probe in enumerate(job['chains']):
                if not probe['outputs']:
                    continue
                other = control(probe['outputs'])
                if 'edge' in probe:
                    row = [edge(frame, probe['edge']) for frame in (image, other)]
                else:
                    x, y, r, b = probe['box']
                    part = image[y:b, x:r].astype(np.int16)
                    delta = part-other[y:b, x:r]
                    if j not in baseline:
                        baseline[j] = part, delta
                    first, first_delta = baseline[j]
                    row = [count_pixels(part-first), count_pixels(delta-first_delta)]
                chains[j]['visible'].append(row)
        if eyes:
            for j, target in enumerate(job['boxes']):
                if target['outputs']:
                    x, y, r, b = target['box']
                    other = control(target['outputs'])
                    diff = image[y:b, x:r].astype(np.int16)-other[y:b, x:r]
                    boxes[j].append(count_pixels(diff))
    return boxes, overlap


def mark_regions(out, label, frame, job):
    """A visual check on the declared viewport, kept separate from the measured pixels."""
    from PIL import Image, ImageDraw
    image = Image.new('RGB', (SIZE, SIZE), (239, 238, 237))
    src = Image.frombytes('RGBa', image.size, frame.tobytes()).convert('RGBA')
    image.paste(src, mask=src.getchannel('A'))
    draw = ImageDraw.Draw(image)
    for prefix, items in [('C', job['chains']), ('R', job['boxes'])]:
        for j, probe in enumerate(items, 1):
            if 'edge' in probe:
                side, y, b = probe['edge']
                x, r = (0, SIZE//2) if side == 'left' else (SIZE//2, SIZE)
            else:
                x, y, r, b = probe['box']
            color = '#b24020' if probe.get('guard') else '#08665c' if prefix == 'C' else '#343e91'
            draw.rectangle((x, y, r-1, b-1), outline=color, width=2)
            top = max(0, y-15)
            draw.rectangle((x, top, x+28, top+14), fill=color)
            draw.text((x+2, top), prefix+str(j), fill='white')
    with (out/(label+'.png')).open('xb') as f:
        image.save(f, format='PNG')


def capture(model, spec, layout, jobs, origins, out):
    params = spec['parameters']
    rest = {p: c['default'] for p, c in params.items() if p not in origins}
    results = {}
    old = Path.cwd()
    views = out/'regions'
    views.mkdir()
    with TemporaryDirectory(prefix='AnimarePhysics-') as tmp:
        folder = Path(tmp).resolve()
        # Only verified model references are copied. The original model, motions and profile stay untouched.
        for name, expected in inventory(model).items():
            src = local_file(model.parent, name)
            target = folder / name
            target.parent.mkdir(parents=True, exist_ok=True)
            require(not target.exists(), 'Reference collision '+name)
            copyfile(src, target)
            require(sha(target) == expected, 'Temporary copy changed '+name)
        try:
            os.chdir(BRIDGE.parent)
            idle, idle_error, _ = solve(folder, model, params, rest, 0, None)
            for index, (label, job) in enumerate(jobs.items(), 1):
                live, errors, ref = solve(folder, model, params, rest, index, job)
                mark_regions(views, label, ref, job)
                chains = materials(spec, layout, live, idle, job['chains'])
                with opened(BRIDGE, folder / model.name) as drawing:
                    boxes, pixel_error = visible(drawing, job, live, idle, ref, chains)
                used = sorted({p for probe in job['chains']+job['boxes'] for p in probe['outputs']})
                rows = {p: live[p].tolist() for p in list(job['inputs'])+used}
                results[label] = dict(errors=errors, rows=rows, imageError=pixel_error,
                                      chains=chains, boxes=boxes)
        finally:
            os.chdir(old)
    return dict(idleError=idle_error, idle={p: idle[p].tolist() for p in origins}, tests=results)
