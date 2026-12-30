"""Rehearse independently planned movements on actual exported layers, before rigging.

Run python -m turnrig.split_review plan PLAN, then use check for flat PNG stacks.
A check never alters a source layer. A visual review cue is not a defect verdict.
"""
from __future__ import annotations

import argparse
from hashlib import sha256
import json
from pathlib import Path

import numpy as np
from PIL import Image

from .bundle import digest
from .model import require, write_json
from .motion_review import compare, display, proposals
from .split_plan import plan_actions, preflight, read
from .split_stack import Sheet, union
from .split_surfaces import emit, hole_changes, inspect_claims, mark, ownership, paint, relaxed, verify_claims

FORMAT = 'animare.split-review/1'
# Conservative routing hints in display pixels. These are not eye thresholds.
LIMITS = dict(peak=8, windowMass=128, area2=128)
# Split the remaining work into a normal overview and priority inspection.
# This does not certify artistic acceptability, or waive a material error.
PRIORITY = dict(peak=32, area8=8, windowMass=256, area2=128)
PLANNING = {'receivers-unspecified', 'receiver-not-exposed', 'scope-misses-motion',
            'scope-other-layer', 'scope-one-sided', 'support-misses-motion', 'receiver-misses-motion',
            'receiver-one-sided', 'receiver-changed'}


def small(info):
    return all(info['visible'][key] < limit for key, limit in LIMITS.items())


def route(changed, screen, *, critical=False, reasons=()):
    if reasons:
        return 'inspect'
    if not changed:
        return 'unchanged'
    if critical or screen is None:
        return 'inspect'
    if small(screen):
        return 'handoff'
    if any(screen['visible'][k] >= v for k, v in PRIORITY.items()):
        return 'inspect'
    return 'glance'


def boxes(windows, area):
    return {k: [v+area[i % 2] for i, v in enumerate(rect)] for k, rect in windows.items()}


def _render(out, name, frame):
    if out is not None:
        Image.fromarray(frame.rgba).save(out/(name+'.png'), compress_level=3)
        Image.fromarray(frame.group).save(out/(name+'-alpha.png'), compress_level=3)


def _frame(sheet, bounds, offsets, pose, *, owners):
    if pose == 'off':
        shifts = dict.fromkeys(offsets)
    elif pose == 'rest':
        shifts = {}
    else:
        sign = 1 if pose == 'P' else -1
        shifts = {k: None if v is None else (v[0]*sign, v[1]*sign) for k, v in offsets.items()}
    return sheet.draw(bounds, shifts, offsets, owners=owners)


def _changed_pixels(a, b):
    # Compare alpha everywhere. RGB under two fully transparent pixels is undefined.
    return ((a[..., 3] != b[..., 3]) |
            ((a[..., 3] > 0) & (a[..., :3] != b[..., :3]).any(axis=-1)))


def _visible_change(a, b):
    return bool(_changed_pixels(a, b).any())


def _neutral(stack, source, out, prefix):
    # Both versions can share a visible mistake outside every motion window.
    area = [0, 0, *stack.size]
    full = stack.draw(area, {}, ()).rgba
    changed = _changed_pixels(full, source)
    if out is not None:
        Image.fromarray(full).save(out/(prefix+'canvas.png'), compress_level=3)
        Image.fromarray(changed).save(out/(prefix+'difference.png'))
    return mark(changed, area)


def _area(test, current, previous, checks):
    margin = max([96] + [abs(d) for pair in test['move'].values() if pair for d in pair])
    areas = [s.bounds(test, margin) for s in (current, previous) if s is not None]
    areas.extend(region.box for _, records in checks.values() for region in records.values())
    return union(areas)


def rehearse(plan, key, test, sheet, before, checks, out, sizes):
    """One independent switch or one explicit combination. Shared grid, no realignment."""
    area = _area(test, sheet, before, checks)
    width, height = area[2]-area[0], area[3]-area[1]
    widths = sorted(set(min(d, width, height) for d in sizes))
    offsets = sheet.positions(test)
    rest = _frame(sheet, area, offsets, 'rest', owners=True)
    off = _frame(sheet, area, offsets, 'off', owners=True)
    _render(out, 'rest', rest)
    check, errors, support = verify_claims(sheet, key, checks, area, rest, off, offsets)
    scopes = {name: regions['scope'].mask(area) > 0
              for name, (_, regions) in checks.items() if 'scope' in regions}
    promises = {name: regions['support'].mask(area) > 0
                for name, (_, regions) in checks.items() if 'support' in regions}
    watch = None
    if scopes or promises:
        watch = support.copy()
        for scope in scopes.values():
            watch |= scope
    issues = []
    actions = [plan['actions'][k] for k in test['units']]
    if len(actions) == 1 and 'over' not in actions[0]:
        issues.append('receivers-unspecified')
    backing = sorted({role for item in actions for role in item.get('over', [])} - set(test['members']))
    if not rest.group.any():
        errors.append(f'{key}: no effective group alpha')
    if not _visible_change(rest.rgba, off.rgba):
        issues.append('withdrawal-invisible')
    for child, parent in sheet.clips.items():
        if parent in offsets and child not in offsets:
            issues.append('clip-dependent/'+child)
    # A follower alone must not stand in for an absent or hidden independent item.
    for role in test['members']:
        absent = set(sheet.roles[role])-rest.present
        if absent:
            errors.append(f'{key}/{role}: empty or fully clipped members {sorted(absent)}')
    primary = [sheet.index[k] for unit in test['units'] for k in sheet.roles[unit]]
    visible = np.isin(rest.top, primary)
    if not visible.any():
        issues.append('primary-not-visible')
    rec = dict(bounds=area, controls=test, layers=list(offsets), checks=check, poses={},
               reasons=issues, blockers=errors, supports=int(support.sum()))
    if out is not None:
        outpath = 'off-owners.png'
        require(len(sheet.keys) < 65536, 'too many layers for owner PNG')
        Image.fromarray(off.top.astype(np.uint16)).save(out/outpath)
        if support.any():
            emit(out, 'support.png', support.astype('uint8')*255, area)
    if before is not None:
        old_offsets = before.positions(test)
        initial = _frame(before, area, old_offsets, 'rest', owners=True)
        old_core = [before.index[k] for unit in test['units'] for k in before.roles[unit]]
        old_visible = np.isin(initial.top, old_core)
        if set(old_offsets)-initial.present or not old_visible.any():
            issues.append('previous-not-visible')
        initial.top = None
        rec['coverageChanged'] = int(np.count_nonzero(initial.group != rest.group))
        if rec['coverageChanged'] and (test['critical'] or 'view' not in plan):
            issues.append('independent-shape-change')
        rec['previousLayers'] = list(old_offsets)
        _render(out, 'old-rest', initial)
        changed_holes = rec['holes'] = hole_changes(rest.group, initial.group)
        if any(x['unmatched']['count'] or x['multiple'] for x in changed_holes.values()):
            issues.append('opening-changed')
        lost = (initial.group >= 128) & (rest.group < 128)
        rec['lost'] = mark(lost, area)
        if out is not None:
            emit(out, 'lost.png', lost.astype('uint8')*255, area)
        if _visible_change(initial.rgba, rest.rgba):
            # Persistent rest changes cancel in the signed motion difference.
            rec['restChanged'] = True
            if 'view' in plan:
                rec['restDisplay'] = display([initial.rgba, rest.rgba], canvas=sheet.size,
                                             view=plan['view'], origin=area[:2])
            if test['critical'] or 'view' not in plan or not small(rec['restDisplay']):
                issues.append('visible-rest-change')
        if len(test['units']) == 1 and len(test['members']) > 1:
            # Followers can completely conceal an opening or a loss of alpha.
            actor = sheet.draw(area, {}, sheet.roles[key]).group
            old_actor = before.draw(area, {}, before.roles[key]).group
            rec['primaryChanged'] = int(np.count_nonzero(actor != old_actor))
            inner = rec['primaryHoles'] = hole_changes(actor, old_actor)
            if any(x['unmatched']['count'] or x['multiple'] for x in inner.values()):
                issues.append('primary-opening-changed')
            if rec['primaryChanged'] and (test['critical'] or 'view' not in plan):
                issues.append('primary-shape-change')
    has_motion = False
    for pose in test['poses']:
        shifted = off if pose == 'off' else _frame(sheet, area, offsets, pose, owners=True)
        _render(out, pose, shifted)
        free = shifted.group < rest.group
        clear = (rest.group >= 128) & (shifted.group < 128)
        revealed = visible & clear
        observation = ownership(sheet, shifted, free, backing, support, revealed)
        full = free & (shifted.group == 0)
        observation['fullyReleased'] = int(full.sum())
        observation['scopes'] = {}
        for ref, region in scopes.items():
            candidates = free & region
            receiver = checks[ref][0]
            hits = None
            if receiver:
                codes = [sheet.index[m] for m in sheet.roles[receiver]]
                hits = int(np.count_nonzero(np.isin(shifted.top[revealed & region], codes)))
            observation['scopes'][ref] = dict(inside=int(candidates.sum()),
                                               outside=int(free.sum()-candidates.sum()), onReceiver=hits,
                                               fullyInside=int(np.count_nonzero(full & region)),
                                               fullyOutside=int(np.count_nonzero(full & ~region)))
        observation['supports'] = {}
        for ref, region in promises.items():
            codes = [sheet.index[m] for m in sheet.roles[checks[ref][0]]]
            observation['supports'][ref] = int(np.count_nonzero(np.isin(shifted.top[revealed & region], codes)))
        row = rec['poses'][pose] = dict(ownership=observation, clear=int(clear.sum()),
                                         changesPicture=_visible_change(rest.rgba, shifted.rgba))
        if pose != 'off':
            has_motion |= row['changesPicture']
            for unit in test['units']:
                if test['move'][unit] is None:
                    continue
                if not shifted.present.intersection(sheet.roles[unit]):
                    issues.append('disappeared/'+unit+'/'+pose)
                elif not np.isin(shifted.top, [sheet.index[k] for k in sheet.roles[unit]]).any():
                    issues.append('occluded/'+unit+'/'+pose)
        cues = proposals(off.rgba, rest.group, shifted.group, widths)
        row['gradient'] = boxes(cues.get('gradient', {}), area)
        if out is not None:
            emit(out, pose+'-released.png', free.astype('uint8')*255, area)
        frames = [rest.rgba, shifted.rgba]
        observed = free
        if before is not None:
            prior = _frame(before, area, old_offsets, pose, owners=bool(backing))
            _render(out, 'old-'+pose, prior)
            frames = [initial.rgba, prior.rgba, *frames]
            masks = [initial.group, prior.group, rest.group, shifted.group]
            signal = compare(frames, masks, widths)
            for kind in ('restricted', 'raw'):
                signal[kind] = boxes(signal[kind], area)
            row['delta'] = signal
            # Compare semantic roles on common newly uncovered material. Layer
            # numbers are private to each export, and identical RGB can mask a swap.
            if backing:
                shared = revealed & old_visible & (initial.group >= 128) & (prior.group < 128)
                for role in backing:
                    then = [before.index[m] for m in before.roles[role]]
                    now = [sheet.index[m] for m in sheet.roles[role]]
                    changed = np.isin(prior.top[shared], then) != np.isin(shifted.top[shared], now)
                    if changed.any():
                        field = np.zeros_like(shared)
                        field[shared] = changed
                        row.setdefault('receiverChanged', {})[role] = mark(field, area)
                        issues.append('receiver-changed/'+role+'/'+pose)
            oldfree = prior.group < initial.group
            row['lostAtReveal'] = mark(lost & oldfree, area)
            # New release can be the only evidence of a gap when a formerly
            # stationary opaque pixel was transferred to the moving layer.
            gap = ((oldfree | free) & (prior.rgba[..., 3] >= 250) & (shifted.rgba[..., 3] < 128))
            row['newGap'] = mark(gap, area)
            if pose != 'off':
                for unit in test['units']:
                    if test['move'][unit] is not None and not prior.present.intersection(before.roles[unit]):
                        issues.append('previous-disappeared/'+unit+'/'+pose)
            if gap.any():
                issues.append('new-gap/'+pose)
            observed = free | oldfree
            if out is not None:
                emit(out, pose+'-both-released.png', observed.astype('uint8')*255, area)
        if watch is not None:
            # Authored context (e.g. a guard band) can include material never
            # released. Preserve it separately from the measured motion masks.
            row['contextOnly'] = int(np.count_nonzero(watch & ~observed))
            row['reviewMask'] = emit(out, pose+'-review.png', (watch | observed).astype('uint8')*255, area)
        screen = None
        if 'view' in plan:
            row['display'] = screen = display(frames, canvas=sheet.size, view=plan['view'], origin=area[:2])
        if before is not None:
            # The raw field includes newly covered edges. Empty restricted windows
            # never imply success. Consider unrounded changes at screen size too.
            changed = signal['changed'] or (screen is not None and screen['visible']['peak'] > 0)
            row['route'] = route(changed, screen, critical=test['critical'])
        else:
            row['route'] = 'first'
        if before is not None:
            del prior, masks
        del shifted, frames
    if 'P' in test['poses'] and not has_motion:
        issues.append('motion-unobservable')
    if len(actions) == 1:
        active = ['P', 'N'] if 'P' in test['poses'] else ['off']
        for role, n in rec['poses']['off']['ownership']['assigned'].items():
            seen = [rec['poses'][d]['ownership']['assigned'][role] for d in active]
            if not n:
                issues.append('receiver-not-exposed/'+role)
            elif not any(seen):
                issues.append('receiver-misses-motion/'+role)
            elif not all(seen):
                issues.append('receiver-one-sided/'+role)
        for ref in promises:
            if not any(rec['poses'][d]['ownership']['supports'][ref] for d in active):
                issues.append('support-misses-motion/'+ref)
        for ref in scopes:
            matches = [rec['poses'][d]['ownership']['scopes'][ref] for d in active]
            if not any(m['inside'] for m in matches):
                issues.append('scope-misses-motion/'+ref)
            elif all(m['onReceiver'] == 0 for m in matches):
                issues.append('scope-other-layer/'+ref)
            elif any(m['inside'] == 0 or m['onReceiver'] == 0 for m in matches):
                issues.append('scope-one-sided/'+ref)
    # Absolute positions, not successively translating a resampled intermediate.
    returned = _frame(sheet, area, offsets, 'rest', owners=False)
    require(np.array_equal(returned.rgba, rest.rgba) and np.array_equal(returned.group, rest.group),
            f'{key}: neutral replay changed')
    rec['returnExact'] = True
    modes = {pose['route'] for pose in rec['poses'].values()}
    tiny = any(rec.get(k) for k in ('restChanged', 'coverageChanged', 'primaryChanged'))
    visual = next((k for k in ('inspect', 'glance', 'first', 'handoff') if k in modes),
                  'handoff' if tiny else 'unchanged')
    rec['visual'] = visual
    rec['planning'] = [k for k in issues if k.split('/')[0] in PLANNING]
    rec['route'] = ('blocked' if errors else 'inspect' if visual == 'inspect'
                    or len(issues) > len(rec['planning']) else 'plan' if issues else visual)
    return rec


def fingerprint(data):
    payload = json.dumps(data, sort_keys=True, ensure_ascii=False, allow_nan=False, separators=(',', ':'))
    return sha256(payload.encode('utf-8')).hexdigest()


def review(plan, original, sheet, previous=None, *, out=None, sizes=(64,)):
    """original is the registered PIL RGBA on the declared canvas. Output must be new."""
    tests = plan_actions(plan)
    require(original.mode == 'RGBA' and list(original.size) == sheet.size == plan['canvas']
            and (previous is None or previous.size == sheet.size), 'mismatched source registration')
    require(sizes and all(type(d) is int and d > 0 for d in sizes), 'invalid focus width')
    require(previous is None or sheet.files['source'] == previous.files['source'], 'source changed across versions')
    require('previous' not in sheet.map or previous is not None, 'declared previous stack is missing')
    checks = inspect_claims(plan, sheet)
    if out is not None:
        out = Path(out)
        out.mkdir(parents=True, exist_ok=False)
    source = np.asarray(original)
    neutral = {'current': _neutral(sheet, source, out, '')}
    if previous is not None:
        neutral['previous'] = _neutral(previous, source, out, 'old-')
    del source
    paint_jobs, blockers = paint(sheet, original, checks, out, previous=previous)
    results, alerts, handoff = {}, {}, []
    if neutral['current']['pixels']:
        alerts['neutral/current'] = neutral['current']
    changes = relaxed(sheet, previous) if previous is not None else {}
    for name, details in changes.items():
        alerts['commitment/'+name] = details
    for i, (key, test) in enumerate(tests.items()):
        folder = None
        if out is not None:
            folder = out/f'{i:03d}'
            folder.mkdir()
        record = rehearse(plan, key, test, sheet, previous, checks.get(key, {}), folder, sizes)
        if record['route'] not in ('blocked', 'inspect') and any(
                c['action'] in test['units'] or any(c['receiver'] in plan['actions'][u].get('over', [])
                                                    for u in test['units']) for c in changes.values()):
            record['route'] = 'inspect'
            record['reasons'].append('commitment-changed')
        blockers.extend(record['blockers'])
        if record['route'] in ('inspect', 'plan'):
            alerts['action/'+key] = dict(reasons=record['reasons'],
                                         poses=[p for p, row in record['poses'].items() if row['route'] == 'inspect'])
        if record['route'] == 'handoff':
            handoff.append(key)
        record['folder'] = f'{i:03d}'
        results[key] = record
    report = dict(format=FORMAT, plan=plan, neutral=neutral, thresholds=LIMITS, priority=PRIORITY,
                  inputs=dict(current=sheet.files, previous=previous.files if previous else None),
                  layers=sheet.keys, roles=sheet.roles, actions=results, paint=paint_jobs,
                  blockers=blockers, alerts=alerts, handoff=handoff,
                  status='blocked' if blockers else 'review' if alerts else 'checked')
    report['fingerprint'] = fingerprint(report)
    if out is not None:
        from .split_board import write_board
        write_board(out, report)
        write_json(out/'report.json', report, pretty=True)
    return report


def flat(plan_path, source, layout, *, mapping=None, before=None, before_map=None, out=None, sizes=(64,)):
    """Run a same-source review of ordinary RGBA layers with no implicit rig state."""
    require(not before_map or before, 'previous bindings require a previous stack')
    plan = read(plan_path)
    plan_actions(plan)
    key = digest(source)
    current = Sheet(layout, plan, key, mapping, flat_only=True)
    previous = Sheet(before, plan, key, before_map, flat_only=True) if before else None
    require('previous' not in current.map, 'use --before instead of a named previous version')
    with Image.open(source) as raw:
        require(getattr(raw, 'n_frames', 1) == 1, 'expected one retained source image')
        original = raw.convert('RGBA')
    return review(plan, original, current, previous, out=out, sizes=sizes)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='command', required=True)
    sub.add_parser('plan', help='validate pre-cut intent, no artwork required').add_argument('plan')
    check = sub.add_parser('check', help='review registered flat layouts; output must be new')
    for arg in ('plan', 'source', 'layout', 'out'):
        check.add_argument(arg, type=Path)
    check.add_argument('--map', dest='mapping', type=Path)
    check.add_argument('--before', type=Path)
    check.add_argument('--before-map', type=Path)
    opts = parser.parse_args()
    try:
        if opts.command == 'plan':
            result = preflight(read(opts.plan))
            print(json.dumps(result, ensure_ascii=False, indent=2))
            return int(bool(result['unspecified']))
        report = flat(opts.plan, opts.source, opts.layout, mapping=opts.mapping,
                      before=opts.before, before_map=opts.before_map, out=opts.out)
        print(json.dumps({k: report[k] for k in ('status', 'neutral', 'blockers', 'alerts', 'handoff', 'fingerprint')},
                         ensure_ascii=False, indent=2))
        return int(report['status'] != 'checked')
    except (OSError, ValueError, KeyError, TypeError, AttributeError, OverflowError, IndexError) as error:
        parser.error(str(error))


if __name__ == '__main__':
    raise SystemExit(main())
