"""Fixed motion probes for a verified TurnRig build. No VTS, camera or character-specific defaults."""
from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np

from flow import BRIDGE, RIG, SKILL, read, require, sha, write_new
from physics_pairs import channels
from turnrig.bundle import local_file
from turnrig.layercheck import drivers

FORMAT = 'animare.physics-qc/1'
FPS, SIZE, PRE, START, COUNT = 60, 1000, 420, 30, 360
FACE = ('blinkL', 'blinkR', 'gazeX', 'gazeY', 'smile')
WINDOW = 58  # stop+3 through stop+60, inclusive
HOLD_END = 174
REST = 24


def valid_number(n):
    return type(n) in (float, int) and math.isfinite(n)


def nonempty(value):
    return isinstance(value, str) and bool(value.strip())


def check_box(rect):
    require(isinstance(rect, list) and len(rect) == 4 and all(type(v) is int for v in rect),
            'Expected a pixel box [x0,y0,x1,y1]')
    x, y, r, b = rect
    require(0 <= x < r <= SIZE and 0 <= y < b <= SIZE and min(r-x, b-y) >= 4,
            'Use a visible box at least 4x4 inside the 1000 square viewport')


def routes(spec, model):
    """Trace effective inputs in solver order. Geometry and opacity both count for regional targets."""
    refs = read(model)['FileReferences']
    if not refs.get('Physics'):
        return {}, []
    physics = read(local_file(model.parent, refs['Physics']))
    groups = physics['PhysicsSettings']
    outputs = channels(spec, groups)
    origins, conflicts = {}, []
    for group in groups:
        inputs = set()
        for item in group['Input']:
            pid = item['Source']['Id']
            require(pid in spec['parameters'], 'Unknown runtime physics input '+pid)
            if not item['Weight']:
                continue
            require(pid not in outputs or pid in origins, 'Unresolved physics dependency '+pid)
            inputs.update(origins.get(pid, {pid}))
        for item in group['Output']:
            pid = item['Destination']['Id']
            origins[pid] = inputs.copy() if item['Weight'] and item['Scale'] else set()

    def writers(file, names):
        for key in sorted(origins.keys() & set(names)):
            conflicts.append(dict(file=file, output=key))
    for group in refs.get('Motions', {}).values():
        for item in group:
            clip = read(local_file(model.parent, item['File']))
            writers(item['File'], (c['Id'] for c in clip['Curves'] if c['Target'] == 'Parameter'))
    for item in refs.get('Expressions', []):
        exp = read(local_file(model.parent, item['File']))
        writers(item['File'], (p['Id'] for p in exp['Parameters']))
    profile = spec['name']+'.vtube.json'
    settings = read(local_file(model.parent, profile))
    writers(profile, (p.get('OutputLive2D') for p in settings.get('ParameterSettings', [])))
    return origins, conflicts


def protocol(plan, spec, layout, origins):
    """Resolve a closed list of tests from declarations. Missing roles are never auto-skipped."""
    require(isinstance(plan, dict) and plan.get('format') == FORMAT, 'Expected '+FORMAT)
    if 'notDynamic' in plan:
        require(set(plan) == {'format', 'notDynamic'} and nonempty(plan['notDynamic']) and
                not spec['physics'] and not origins, 'notDynamic only applies to an intentionally non-physics build')
        return {}, {'notDynamic': plan['notDynamic']}
    require(set(plan) == {'format', 'yaw', 'body', 'chains', 'secondary', *FACE},
            'Declare yaw, body, chains, secondary, blinkL, blinkR, gazeX, gazeY and smile')
    layers = {p['name']: p for p in layout['layers']}
    geom, all_axes = drivers(spec, include_opacity=False), drivers(spec)
    params = spec['parameters']
    skipped, axes, inverted = {}, {}, set()

    def slot(key):
        obj = plan[key]
        if isinstance(obj, dict) and set(obj) == {'omit'}:
            require(nonempty(obj['omit']), 'Explain omission of '+key)
            skipped[key] = obj['omit']
            return None
        require(obj, 'Empty role '+key)
        return obj

    def axis(key, pid):
        require(nonempty(pid) and pid in params and pid not in origins and pid not in axes.values(),
                'Expected a separate main input for '+key)
        axes[key] = pid

    for key in ('yaw', 'body'):
        pid = slot(key)
        if pid:
            if isinstance(pid, dict):
                require(set(pid) == {'axis','invert'} and pid['invert'] is True, 'Expected an inverted axis for '+key)
                inverted.add(key)
                pid = pid['axis']
            axis(key, pid)

    def mark(point):
        require(isinstance(point, list) and len(point) == 3 and point[0] in layers and
                all(valid_number(v) for v in point[1:]), 'Expected [layer,canvasX,canvasY] for a material point')
        name, x, y = point
        rect = layers[name]['rect']
        require(rect['left'] <= x < rect['left']+rect['width'] and
                rect['top'] <= y < rect['top']+rect['height'], 'Point outside layer '+name)

    chains = slot('chains') or []
    require(isinstance(chains, list) and (not chains or 'yaw' in axes), 'Elastic chains need yaw')
    unique = set()
    for item in chains:
        keys = {'name', 'root', 'mid', 'tip'}
        require(keys <= item.keys() and set(item)-keys in ({'edge'}, {'box'}) and
                nonempty(item['name']) and item['name'] not in unique, 'Expected a unique chain and one edge or box')
        unique.add(item['name'])
        for k in ('root', 'mid', 'tip'):
            mark(item[k])
        require(len({tuple(item[k]) for k in ('root', 'mid', 'tip')}) == 3, 'Use three distinct landmarks')
        if 'edge' in item:
            side, low, high = item['edge']
            require(side in ('left', 'right') and type(low) is type(high) is int and 0 <= low < high <= SIZE
                    and high-low >= 8, 'Expected edge [left/right,firstRow,endExclusive]')
        else:
            check_box(item['box'])

    regions = {}
    def add_targets(key, targets):
        require(isinstance(targets, list) and targets, 'Specify visible layer boxes for '+key)
        for target in targets:
            require(isinstance(target, list) and len(target) == 5 and target[0] in layers,
                    'Expected [layer,x0,y0,x1,y1] for '+key)
            check_box(target[1:])
            bucket = regions.setdefault(key, [])
            require(target not in bucket, 'Duplicate region for '+key)
            bucket.append(target)

    for key in FACE:
        row = slot(key)
        if row:
            require(set(row) in ({'axis', 'targets'}, {'axis', 'targets', 'invert'})
                    and type(row.get('invert', False)) is bool, 'Declare axis and targets for '+key)
            if row.get('invert'):
                inverted.add(key)
            axis(key, row['axis'])
            add_targets(key, row['targets'])
    secondary = slot('secondary') or {}
    require(isinstance(secondary, dict) and secondary.keys() <= {'turn', 'body', 'together'},
            'Use turn, body or together for secondary motion')
    for key, targets in secondary.items():
        add_targets(key, targets)

    def output_ids(names, inputs, table):
        active = set().union(*(table[n] for n in names))
        return sorted(p for p in active & origins.keys() if origins[p] & inputs.keys())

    tests = {}
    def create(label, source, amount, signs, *, check_chain=False, drive=None):
        targets = regions.get(label, [])
        if not (targets or check_chain):
            return
        drive = drive or [source]
        require(set(drive) <= axes.keys(), 'Missing axis for '+label)
        for sign in signs:
            inputs = {}
            for key in drive:
                pid = axes[key]
                p = params[pid]
                limit = p['max' if (sign > 0) != (key in inverted) else 'min']
                require(limit != p['default'], 'No usable range for '+key)
                inputs[pid] = p['default'] + amount*(limit-p['default'])
            probes = []
            if check_chain:
                for chain in chains:
                    names = [chain[k][0] for k in ('mid', 'tip')]
                    outputs = [output_ids([name], inputs, geom) for name in names]
                    probes.append(dict(chain, outputs=sorted(set().union(*outputs)) if all(outputs) else []))
            boxes = [dict(layer=t[0], box=t[1:], outputs=output_ids([t[0]], inputs, all_axes)) for t in targets]
            kind = 'blink' if label.startswith('blink') else 'gaze' if label.startswith('gaze') else label
            stop = START + {'blink': 17, 'gaze': 9}.get(kind, 24)
            tests[label+('+' if sign > 0 else '-')] = dict(kind=kind, inputs=inputs, stop=stop,
                                                          chains=probes, boxes=boxes)

    both = (1, -1)
    create('tiny', 'yaw', .10, both, check_chain=bool(chains))
    create('turn', 'yaw', .20, both, check_chain=bool(chains))
    create('wide', 'yaw', .60, both, check_chain=bool(chains))
    create('together', 'yaw', .20, both, check_chain=bool(chains and 'body' in axes), drive=['yaw','body'])
    create('body', 'body', .20, both)
    for key in FACE:
        create(key, key, 1 if key.startswith('blink') else .75,
               (-1,) if key.startswith('blink') else (1,) if key == 'smile' else both)
    # A unilateral blink may reach a shared chain. Also inspect the opposite visible area on that exact replay.
    if 'blinkL' in regions and 'blinkR' in regions:
        for side, other in (('blinkL','blinkR'), ('blinkR','blinkL')):
            job = tests[side+'-']
            for target in regions[other]:
                require(all(target[1:] != own[1:] for own in regions[side]), 'Use distinct left and right blink windows')
                outs = output_ids([target[0]], job['inputs'], all_axes)
                if outs:
                    job['boxes'].append(dict(layer=target[0], box=target[1:], outputs=outs, guard=True))
    require(tests, 'No applicable probes. Identify the actual secondary motion before selecting.')
    return tests, skipped


def series(values, shape):
    a = np.asarray(values, dtype=float)
    require(a.shape == shape and np.isfinite(a).all(), 'Missing, truncated or non-finite motion evidence')
    return a


def span(a):
    return float(np.ptp(a))


def first_peak(x, stop):
    """First appreciable departure that actually turns back, never the start of a flat hold."""
    section = x[START:stop+61] - x[START]
    peak = float(np.max(np.abs(section)))
    if peak < .05:
        return None
    for i in range(1, len(section)-1):
        sign = np.sign(section[i])
        if abs(section[i]) < .25*peak or sign*(section[i]-section[i+1]) <= 0:
            continue
        if sign*(section[i]-section[i-1]) >= 0 and np.max(sign*(section[i]-section[i+1:])) >= .08*peak:
            return START+i
    return None


def sustained(a):
    """Peak present in at least two consecutive samples."""
    return float(np.max(np.minimum(a[1:], a[:-1])))


def chain_metrics(job, probe, raw, failures, pending):
    name = probe['name']
    out = dict(name=name, outputs=probe['outputs'])
    if not probe['outputs']:
        failures.append(name+'/no-route')
        return out
    if 'unsupported' in raw:
        pending.append(name+'/geometry: '+raw['unsupported'])
    else:
        stop = job['stop']
        root, mid, tip = series(raw['addedX'], (COUNT, 3)).T
        mid, tip = mid-root, tip-root
        hold = slice(stop+3, stop+61)
        curve = tip[hold]
        up = np.max(curve-np.minimum.accumulate(curve))
        down = np.max(np.maximum.accumulate(curve)-curve)
        mid_peak, tip_peak = (first_peak(v, stop) for v in (mid, tip))
        lag = None if mid_peak is None or tip_peak is None else tip_peak-mid_peak
        peak = float(np.max(np.abs(tip)))
        out.update(rootPeak=float(np.max(np.abs(root))), midSpan=span(mid[hold]), tipSpan=span(curve),
                   reversal=float(min(up, down)), midPeakFrame=mid_peak, tipPeakFrame=tip_peak,
                   lagFrames=lag, lateSpan=span(tip[HOLD_END-REST:HOLD_END]),
                   returnPeak=float(np.max(np.abs(tip[-REST:]))))
        if out['tipSpan'] < (.15 if job['kind'] == 'tiny' else 1.):
            failures.append(name+'/no-follow-through')
        if job['kind'] in ('turn', 'together'):
            if out['midSpan'] < .1 or lag is None or lag < 2:
                failures.append(name+'/no-ordered-peaks')
            if out['reversal'] < max(.10, .05*out['tipSpan']):
                failures.append(name+'/no-reversal')
        if out['rootPeak'] > max(1., .25*peak):
            pending.append(name+'/moving-anchor')
        if out['lateSpan'] > max(.25, .5*out['tipSpan']) or out['returnPeak'] > max(.25, .1*peak):
            failures.append(name+'/not-settled')
    if job['kind'] == 'tiny':
        return out
    visible = raw['visible']
    if 'edge' in probe and any(v is None for row in visible for v in row):
        pending.append(name+'/edge-not-in-view')
        return out
    actual, counter = series(visible, (WINDOW, 2)).T
    if 'edge' in probe:
        # Reject a stationary silhouette, a single jittering frame, and motion due solely to another group.
        total = np.percentile(actual, [5, 95])
        extra = np.percentile(actual-counter, [5, 95])
        out.update(visibleSpan=span(actual), visible90=total.tolist(), attributed90=extra.tolist())
        if min(span(total), span(extra)) < 1.5:
            failures.append(name+'/insufficient-visible-swing')
    else:
        out['changedPixels'] = sustained(np.minimum(actual, counter))
        if out['changedPixels'] < 8:
            failures.append(name+'/no-visible-change')
    return out


def judge(spec, jobs, skipped, conflicts, data):
    """Re-evaluate the recorded time series, including expected coverage, before accepting a report."""
    if not jobs:
        require('notDynamic' in skipped and data == {}, 'No dynamic evidence')
        return dict(status='out-of-scope', omitted=skipped, blockers=[], pending=[], trials={})
    from physics_capture import commands
    params = spec['parameters']
    require(data['tests'].keys() == jobs.keys(), 'Incomplete or unexpected set of stimuli')
    bad, pending, trials = [], [], {}
    idle = {p: series(v, (COUNT,)) for p, v in data['idle'].items()}
    rest = {p: v['default'] for p, v in params.items() if p not in idle}
    def main_error(errors):
        require(errors.keys() == rest.keys() and all(valid_number(v) and v >= 0 for v in errors.values()),
                'Missing main-input readback')
        return max(errors.values())
    if main_error(data['idleError']) > .002:
        return dict(status='incomplete', omitted=skipped, blockers=[],
                    pending=['neutral/input-drift'], trials={})
    for item in conflicts:
        pending.append('other-writer/'+item['output']+'/'+item['file'])
    for label, job in jobs.items():
        raw = data['tests'][label]
        fail, wait = [], []
        probes = job['chains'] + job['boxes']
        used = {p for probe in probes for p in probe['outputs']}
        require(raw['rows'].keys() == used | job['inputs'].keys() and used <= idle.keys(),
                'Missing or unexpected channel in '+label)
        values = {p: series(v, (COUNT,)) for p, v in raw['rows'].items()}
        require(type(raw['imageError']) is int and raw['imageError'] >= 0, 'Missing image pair')
        metrics = trials[label] = dict(inputError=main_error(raw['errors']), imageError=raw['imageError'],
                                       inputs={}, chains=[], regions=[], blockers=fail, pending=wait)
        expected = commands(job, rest)[:-1]
        stop = job['stop']
        for pid, target in job['inputs'].items():
            v = values[pid]
            scale = abs(target-rest[pid])
            error = float(np.max(np.abs(v-[r[pid] for r in expected]))/scale)
            hold = span(v[stop+3:stop+61])/scale
            metrics['inputs'][pid] = dict(target=target, low=float(v.min()), high=float(v.max()),
                                          relativeError=error, holdDrift=hold)
            if error > .02 or hold > .001:
                wait.append('input-not-isolated/'+pid)
        if metrics['inputError'] > .002:
            wait.append('main-input-drift')
        if raw['imageError'] > 2:
            wait.append('pose-does-not-reproduce-frame')
        if wait:
            pending.extend(label+'/'+s for s in wait)
            continue  # A bad excitation cannot establish that a chain is stiff.
        signals = {}
        for p in sorted(used):
            cfg = params[p]
            lo, hi = cfg['min'], cfg['max']
            v = values[p]
            require(lo-1.e-5 <= v.min() <= v.max() <= hi+1.e-5, 'Invalid output '+p)
            signals[p] = (v-idle[p])/(hi-lo)
            active = np.abs(signals[p]) > .001
            limited = (np.minimum(v-lo, hi-v) <= (hi-lo)*.0005) & active
            if np.convolve(limited.astype(int), np.ones(6, dtype=int), 'valid').max() >= 6:
                wait.append('sustained-limit/'+p)
            if np.max(np.abs(signals[p][-REST:])) > max(.003, .1*np.max(np.abs(signals[p]))):
                fail.append('residual/'+p)
        for probe, sample in zip(job['chains'], raw['chains'], strict=True):
            metrics['chains'].append(chain_metrics(job, probe, sample, fail, wait))
        for probe, sample in zip(job['boxes'], raw['boxes'], strict=True):
            item = dict(layer=probe['layer'], outputs=probe['outputs'], box=probe['box'])
            metrics['regions'].append(item)
            if not probe['outputs']:
                fail.append(probe['layer']+'/no-route')
                continue
            pixels = series(sample, (25,))
            # The first post-blink sample is already open. A retained smile can be a static secondary pose.
            window = slice(stop+1, stop+25)
            sampled = [signals[p][window] for p in probe['outputs']]
            change = max(float(np.max(np.abs(v))) if job['kind'] == 'smile' else span(v) for v in sampled)
            item.update(response=change, changedPixels=sustained(pixels[1:]))
            if probe.get('guard'):
                item['guard'] = True
                if change >= .0001 and item['changedPixels'] >= 4:
                    wait.append(probe['layer']+'/opposite-blink')
                continue
            if change < .0001:
                fail.append(probe['layer']+'/no-secondary-response')
            if item['changedPixels'] < 4:
                fail.append(probe['layer']+'/no-visible-response')
        bad.extend(label+'/'+s for s in fail)
        pending.extend(label+'/'+s for s in wait)
    status = 'fail' if bad else 'incomplete' if pending else 'limited' if skipped else 'pass'
    return dict(status=status, omitted=skipped, blockers=bad, pending=pending, trials=trials)


def load_unique(path):
    def unique(pairs):
        result = {}
        for key, value in pairs:
            require(key not in result, 'Duplicate JSON key '+key)
            result[key] = value
        return result
    return json.loads(path.read_bytes(), object_pairs_hook=unique)


def point_issues(version, layout, plan):
    """Do not certify motion sampled from empty padding inside a valid layer rectangle."""
    from PIL import Image
    chains = plan.get('chains')
    issues = []
    if isinstance(chains, list):
        marks = {}
        for chain in chains:
            for role in ('root', 'mid', 'tip'):
                layer, x, y = chain[role]
                marks.setdefault(layer, []).append((chain['name'], role, x, y))
        for item in layout['layers']:
            if item['name'] not in marks:
                continue
            rect = item['rect']
            with Image.open(local_file(version/'input/layers', item['image']['path'])) as tile:
                alpha = tile.convert('RGBA').getchannel('A')
            for name, role, x, y in marks[item['name']]:
                u, v = int(x-rect['left']), int(y-rect['top'])
                if alpha.crop((u-1, v-1, u+2, v+2)).getbbox() is None:
                    issues.append(name+'/empty-landmark/'+role)
    return issues


def inputs(case, build, plan_file):
    version = case / build['version']
    model = case / build['model']
    spec = read(version/'input/poses.json')
    layout = read(version/'input/layers/layout.json')
    plan_hash = sha(plan_file)
    plan = load_unique(plan_file)
    origins, conflicts = routes(spec, model)
    jobs, skipped = protocol(plan, spec, layout, origins)
    marks = point_issues(version, layout, plan)
    require(bool(origins) == bool(spec['physics']), 'Physics missing or inconsistent with frozen input')
    if jobs:
        require(BRIDGE and BRIDGE.is_file(), 'Set ANIMARE_RENDERER to a trusted renderer library.')
    signature = dict(format=FORMAT, version=build['version'], input=build['input'], receipt=build['receipt'],
                     plan=plan_hash, diagnostic=plan_file != (version/'source/physics-qc.json').resolve(),
                     fps=FPS, size=SIZE, pre=PRE, frames=COUNT, renderer=sha(BRIDGE) if jobs else None,
                     physicsFps=None, scripts={}, pointIssues=marks)
    if origins:
        file = read(model)['FileReferences']['Physics']
        signature['physicsFps'] = read(local_file(model.parent, file)).get('Meta', {}).get('Fps')
    for name in ('physics_qc.py', 'physics_capture.py', 'physics_pairs.py', 'flow.py'):
        signature['scripts'][name] = sha(SKILL/'scripts'/name)
    for name in ('player.py', 'runtime.py', 'motion.py', 'headcheck.py', 'jointcheck.py', 'layercheck.py'):
        signature['scripts']['turnrig/'+name] = sha(RIG/'turnrig'/name)
    return signature, spec, layout, origins, jobs, skipped, conflicts


def report(context, data, trace):
    signature, spec, _, origins, jobs, skipped, conflicts = context
    if jobs:
        require(data['idle'].keys() == origins.keys(), 'Unexpected idle output set')
    decision = judge(spec, jobs, skipped, conflicts, data)
    if signature.get('pointIssues'):
        decision['pending'].extend(signature['pointIssues'])
        if not decision['blockers']:
            decision['status'] = 'incomplete'
    return dict(binding=signature, trace=trace, **decision)


def capture_report(case, build, plan_file, out):
    """Write a new record only. An interrupted solve never creates a usable success report."""
    from physics_capture import capture
    from turnrig.rebuild import verify_build
    version = case / build['version']
    context = inputs(case, build, plan_file)
    signature, spec, layout, origins, jobs, _, _ = context
    data = capture(case/build['model'], spec, layout, jobs, origins, out) if jobs else {}
    check = verify_build(version/'input', version/'build')
    require(check['receipt'] == signature['receipt'] and inputs(case, build, plan_file)[0] == signature,
            'Build, toolchain or plan changed during capture')
    trace = out/'measurements.json'
    write_new(trace, dict(binding=signature, data=data))
    result = report(context, data, sha(trace))
    write_new(out/'report.json', result)
    return {k: v for k, v in result.items() if k != 'trials'} | dict(report=str(out/'report.json'))


def approve(case, build, out):
    """Recompute every verdict from a bound recording, never accept a hand-edited status flag."""
    directory = out.resolve(strict=True)
    require(directory.parent == case and directory.is_dir(), 'Use a direct case subfolder for selection evidence')
    plan = local_file(case, build['version']+'/source/physics-qc.json')
    context = inputs(case, build, plan)
    trace = local_file(case, directory.name+'/measurements.json')
    file = local_file(case, directory.name+'/report.json')
    trace_hash, report_hash = sha(trace), sha(file)
    payload = load_unique(trace)
    require(payload['binding'] == context[0] and not context[0]['diagnostic'],
            'Diagnostic or stale evidence. Run physics-qc on this build and its own plan.')
    expected = report(context, payload['data'], trace_hash)
    require(expected == load_unique(file) and sha(trace) == trace_hash and sha(file) == report_hash
            and sha(plan) == context[0]['plan'], 'Physics report, measurements or plan changed')
    require(expected['status'] in ('pass', 'limited', 'out-of-scope'),
            'Physics QC did not clear. Inspect '+str(file))
    return dict(folder=directory.name, plan=context[0]['plan'], report=report_hash, trace=trace_hash,
                status=expected['status'], omitted=expected['omitted'])


def check_saved(case, version, record, build):
    """Old selections check their original evidence without imposing a new solver or policy."""
    name = record['folder']
    require(isinstance(name, str) and Path(name).name == name, 'Invalid physics evidence directory')
    for key, path in [('plan', version+'/source/physics-qc.json'), ('report', name+'/report.json'),
                      ('trace', name+'/measurements.json')]:
        require(sha(local_file(case, path)) == record[key], 'Selected physics evidence changed: '+key)
    saved = read(case/name/'report.json')
    require(saved['status'] == record['status'] and saved['omitted'] == record['omitted']
            and saved['binding']['version'] == version and saved['binding']['plan'] == record['plan']
            and saved['binding']['receipt'] == build['receipt'] and saved['binding']['input'] == build['input']
            and saved['trace'] == record['trace'], 'Physics selection and saved report disagree')
