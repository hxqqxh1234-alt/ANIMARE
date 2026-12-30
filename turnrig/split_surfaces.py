"""Test authored claims separately from inferred exposure. No pixel is repainted."""
from __future__ import annotations

from hashlib import sha256

import cv2 as cv
import numpy as np
from PIL import Image

from .model import require
from .sampling import permit
from .split_stack import union


def holes(alpha):
    """Areas enclosed in the independent cut, not gaps inferred from the composite."""
    n, labels, stats, _ = cv.connectedComponentsWithStats(
        np.pad((alpha < 128).astype('uint8'), 1, constant_values=1), connectivity=4)
    keep = np.ones(n, dtype=bool)
    keep[0] = keep[labels[0, 0]] = False
    # The archive counts closed islands of at least nine pixels. Smaller changes
    # remain visible in the raw movement signal and in authored opening checks.
    keep &= stats[:, cv.CC_STAT_AREA] >= 9
    return labels[1:-1, 1:-1], keep, stats


def hole_changes(current, previous):
    def summary(a, b):
        ids, keep, stats = a
        other, accepted, _ = b
        # Test both directions. One hole splitting in two still overlaps the old
        # one, so a set of overlapping pixels alone is insufficient.
        active = keep[ids] & accepted[other]
        pairs = np.unique(ids[active].astype(np.int64)*len(accepted) + other[active])
        degree = np.bincount(pairs//len(accepted), minlength=len(keep))
        fresh = keep & (degree == 0)
        def count(flag):
            return dict(count=int(flag.sum()), pixels=int(stats[flag, cv.CC_STAT_AREA].sum()))
        return dict(all=count(keep), unmatched=count(fresh), multiple=int((degree > 1).sum()))
    after, before = holes(current), holes(previous)
    return dict(current=summary(after, before), previous=summary(before, after))


def mark(bits, area):
    x, y = np.flatnonzero(bits.any(axis=0)), np.flatnonzero(bits.any(axis=1))
    box = [int(x[0])+area[0], int(y[0])+area[1], int(x[-1])+1+area[0],
           int(y[-1])+1+area[1]] if x.size else None
    return dict(pixels=int(bits.sum()), box=box)


def emit(out, name, array, area):
    result = dict(origin=area[:2], pixels=int(np.count_nonzero(array)),
                  raw=sha256(np.ascontiguousarray(array)).hexdigest())
    if out is not None:
        Image.fromarray(array).save(out/name)
    result['file'] = name
    return result


def inspect_claims(plan, sheet):
    """Resolve masks before rendering so a deleted edge cannot shrink the test area."""
    checks = {}
    for name, entry in sheet.map.get('checks', {}).items():
        require(isinstance(entry, dict) and set(entry) <=
                {'action', 'receiver', 'carry', 'open', 'support', 'air', 'scope'}, f'{name}: invalid check')
        actor = entry['action']
        require(actor in plan['actions'], f'{name}: need an independent action')
        target = entry.get('receiver')
        if 'support' in entry or 'air' in entry or 'receiver' in entry:
            require(target in plan['actions'][actor].get('over', []), f'{name}: unknown receiver')
        regions = {k: sheet.region(v) for k, v in entry.items() if k not in ('action', 'receiver')}
        require(regions and all(r.alpha.getbbox() for r in regions.values()), f'{name}: empty check')
        checks.setdefault(actor, {})[name] = (target, regions)
    return checks


def verify_claims(sheet, key, records, area, rest, off, shifts):
    """Separately verify what follows and what is left behind on withdrawal."""
    facts, errors = {}, []
    covered = np.zeros(rest.group.shape, bool)
    if not records:
        return facts, errors, covered
    core = sheet.roles[key]
    primary = (rest.group if set(core) == set(shifts)
               else sheet.draw(area, {}, core).group)
    for ref, (target, regions) in records.items():
        facts[ref] = row = {}
        backing = sheet.roles[target] if target else []
        if 'support' in regions or 'air' in regions:
            under = sheet.draw(area, dict.fromkeys(shifts), backing).group
        for kind, region in regions.items():
            expected = region.mask(area) > 0
            if kind == 'scope':
                row[kind] = dict(region=mark(expected, area), receiver=target)
                continue
            if kind == 'carry':
                ok = (primary >= 128) & np.isin(rest.top, [sheet.index[v] for v in core])
            elif kind == 'open':
                ok = primary < 128
            elif kind == 'air':
                ok = under == 0
            else:
                # The promised receiving material itself has to be present.
                # An opaque but unrelated deeper layer cannot satisfy this.
                ok = ((under >= 250) & (rest.group >= 128)
                      & np.isin(rest.top, [sheet.index[v] for v in shifts])
                      & np.isin(off.top, [sheet.index[v] for v in backing]))
                covered |= expected
            fail = mark(expected & ~ok, area)
            row[kind] = dict(expected=int(expected.sum()), failed=fail,
                             receiver=target if kind in ('support', 'air') else None)
            if fail['pixels']:
                errors.append(f'{key}/{ref}/{kind}: {fail["pixels"]} px {fail["box"]}')
    return facts, errors, covered


def ownership(sheet, frame, free, receivers, covered, revealed):
    """Do not credit material that was on top of the actor all along."""
    def visible(domain):
        counts = np.bincount(frame.top[domain], minlength=len(sheet.keys)+1)
        return {key: int(counts[i]) for i, key in enumerate(sheet.keys, 1) if counts[i]}
    exposed = visible(revealed)
    hits = {r: sum(exposed.get(v, 0) for v in sheet.roles[r]) for r in receivers}
    return dict(released=int(free.sum()), insideSupport=int(np.count_nonzero(free & covered)),
                outsideSupport=int(np.count_nonzero(free & ~covered)),
                thin=int(np.count_nonzero(free & (frame.rgba[..., 3] < 250))),
                noCore=int(np.count_nonzero(free & (frame.top == 0))), upperLayers=visible(free),
                revealed=int(revealed.sum()), exposedLayers=exposed, assigned=hits)


def relaxed(current, previous):
    """Changing a check's mask without changing its ID must not silently waive it."""
    changes = {}
    for table in ('checks', 'paint'):
        for name, old in previous.map.get(table, {}).items():
            new = current.map.get(table, {}).get(name, {})
            reasons = []
            for tag in ('receiver', 'action'):
                if new.get(tag) != old.get(tag):
                    reasons.append(tag)
            for k in set(old) | set(new):
                if k in ('receiver', 'action'):
                    continue
                if k not in new or k not in old:
                    if k in old or k in ('samples', 'repair'):
                        reasons.append(k)
                    continue
                a, b = previous.region(old[k]), current.region(new[k])
                if k in ('allowed', 'surface'):
                    a, b = b, a
                if np.any(np.asarray(a.alpha) > b.mask(a.box)):
                    reasons.append(k)
                elif k in ('samples', 'repair') and np.any(np.asarray(b.alpha) > a.mask(b.box)):
                    reasons.append(k)
            if reasons:
                changes[table+'/'+name] = dict(fields=sorted(reasons), action=old.get('action'),
                                               receiver=old.get('receiver'))
    return changes


def paint(sheet, original, checks, out, *, previous=None):
    """Issue a mask for each receiver. Recording a pool is not proof that a painter used it."""
    results, blockers = {}, []
    air = {}
    for group in checks.values():
        for target, masks in group.values():
            if 'air' in masks:
                air.setdefault(target, []).append(masks['air'])
    for number, (key, entry) in enumerate(sheet.map.get('paint', {}).items()):
        require(isinstance(entry, dict) and set(entry) <=
                {'receiver', 'allowed', 'forbidden', 'repair', 'surface', 'samples'}
                and {'allowed', 'repair', 'receiver'} <= set(entry), f'{key}: bad paint request')
        receiver = entry['receiver']
        require(len(sheet.roles.get(receiver, ())) == 1, f'{key}: require one receiver layer')
        name = sheet.roles[receiver][0]
        regs = {k: sheet.region(v) for k, v in entry.items() if k != 'receiver'}
        area = union([r.box for r in regs.values()])
        masks = {tag: r.mask(area) for tag, r in regs.items()}
        layer, above = sheet.surface(area, name)
        request = masks['repair']
        require(request.any(), f'{key}: no requested repair pixels')
        surface = masks.get('surface', np.full_like(request, 255)).copy()
        if name in sheet.clips:
            parent = sheet.draw(area, {}, [sheet.clips[name]]).group
            surface[parent == 0] = 0
        for hole in air.get(receiver, []):
            surface[hole.mask(area) != 0] = 0
        src = np.asarray(original.crop(area))
        blocked = masks.get('forbidden', np.zeros_like(request)).copy()
        old_conflict = None
        if previous is not None:
            # Opening a hole may expose foreground-coloured pixels on the
            # newly assigned backing. Require observations valid in both cuts.
            require(len(previous.roles[receiver]) == 1, f'{key}: map one previous receiver')
            old, over = previous.surface(area, previous.roles[receiver][0])
            suspect = (over > 0) | (old[..., 3] < 255) | (old[..., :3] != src[..., :3]).any(axis=2)
            candidate = ((masks['allowed'] > 0) & (blocked == 0) & (surface > 0) & (request == 0)
                         & (above == 0) & (src[..., 3] == 255) & (src == layer).all(axis=2))
            old_conflict = mark(candidate & suspect, area)
            blocked[suspect] = 255
        issued = permit(src, layer, above, masks['allowed'], blocked, request, surface=surface)
        note = dict(issued['report'], receiver=receiver, layer=name, box=area, previousVeto=old_conflict,
                    exposedRepair=mark((above < 255) & (request > 0), area),
                    declaration='not-provided', output={})
        for k in ('samples', 'pending', 'repair'):
            note['output'][k] = emit(out, f'paint-{number:03d}-{k}.png', issued[k], area)
        if 'samples' in masks:
            samples = masks['samples']
            illegal = (samples > 0) & (issued['samples'] == 0)
            note['declaration'] = dict(pixels=int(np.count_nonzero(samples)), outside=mark(illegal, area))
            if illegal.any() or not samples.any():
                blockers.append(f'{key}: empty declaration or sample outside permission')
            else:
                actual = permit(src, layer, above, samples, np.zeros_like(request), request, surface=surface)
                note['declaration']['unsupported'] = actual['report']['pending']
                if note['declaration']['unsupported']:
                    blockers.append(f'{key}: declared samples cannot reach every repair')
        if note['pending'] or note['exposedRepair']['pixels']:
            blockers.append(f'{key}: unsupported or not fully hidden repair')
        results[key] = note
    return results, blockers
