"""Stable motion intent, independent of either version's PNG identifiers."""
from __future__ import annotations

import json
from pathlib import Path

from .model import require

PLAN = 'animare.split/1'


def read(path):
    def unique(items):
        result = {}
        for k, v in items:
            require(k not in result, f'{path}: duplicate key {k}')
            result[k] = v
        return result
    return json.loads(Path(path).read_bytes(), object_pairs_hook=unique)


def names(items, what, *, empty=False):
    require(isinstance(items, list) and (items or empty)
            and all(isinstance(s, str) and s.strip() == s and s and
                    not any(ord(c) < 32 for c in s) for s in items)
            and len(set(items)) == len(items), f'expected distinct {what}')
    return items


def pair(value, what):
    require(isinstance(value, list) and len(value) == 2
            and all(type(n) is int for n in value), f'expected integer pair for {what}')
    return value


def plan_actions(plan):
    """Return each switch independently, then only the requested joint tests."""
    require(isinstance(plan, dict) and plan.get('format') == PLAN
            and set(plan) <= {'format', 'canvas', 'view', 'actions', 'together'}, 'invalid split plan')
    w, h = pair(plan['canvas'], 'canvas')
    require(min(w, h) > 0, 'invalid canvas')
    if 'view' in plan:
        x, y = pair(plan['view'], 'view')
        require(0 < x <= w and 0 < y <= h and abs(w*y - h*x) <= max(w, h),
                'view must fit the full canvas at one scale')
    alone, joint = plan['actions'], plan.get('together', {})
    require(isinstance(alone, dict) and alone and isinstance(joint, dict), 'expected independent actions')
    labels = names([*alone, *joint], 'action names')
    require(all('/' not in k for k in labels), 'action names must not contain /')
    tests, assigned = {}, set(alone)
    for key, item in alone.items():
        require(isinstance(item, dict) and set(item) <= {'shift', 'followers', 'over', 'critical', 'label'}
                and type(item.get('critical', False)) is bool, f'{key}: unexpected action option')
        if 'label' in item:
            names([item['label']], f'{key} label')
        shift = item['shift']
        if shift is not None:
            dx, dy = pair(shift, key)
            require((dx or dy) and abs(dx) < w and abs(dy) < h,
                    f'{key}: choose a nonzero in-canvas displacement, or null for withdrawal only')
        extra = names(item.get('followers', []), f'{key} followers', empty=True)
        require(not assigned.intersection(extra), f'{key}: shared follower or merged switch')
        assigned.update(extra)
        members = [key, *extra]
        if 'over' in item:
            below = names(item['over'], f'{key} receivers', empty=True)
            require(not set(members).intersection(below), f'{key}: group cannot receive itself')
        tests[key] = dict(members=members, units=[key], move={n: shift for n in members},
                          critical=item.get('critical', False))
    for key, ids in joint.items():
        names(ids, f'{key} switches')
        require(len(ids) >= 2 and set(ids) <= set(alone), f'{key}: invalid joint action')
        moves = {r: d for a in ids for r, d in tests[a]['move'].items()}
        tests[key] = dict(members=list(moves), units=ids, move=moves,
                          critical=any(tests[a]['critical'] for a in ids))
    for data in tests.values():
        data['poses'] = (['P', 'N'] if any(v is not None for v in data['move'].values()) else []) + ['off']
    return tests


def preflight(plan):
    tests = plan_actions(plan)
    return dict(canvas=plan['canvas'], view=plan.get('view'), independent=list(plan['actions']),
                unspecified=[k for k, a in plan['actions'].items() if 'over' not in a],
                tests=tests)


def resolve_roles(plan, bindings, available):
    """Changing an identifier is fine. A layer driving two distinct roles is not."""
    required = set()
    for role, action in plan['actions'].items():
        required.update((role, *action.get('followers', []), *action.get('over', [])))
    require(isinstance(bindings, dict) and set(bindings) <= {'roles', 'checks', 'paint', 'previous'},
            'unexpected split-map option')
    for k in ('roles', 'checks', 'paint'):
        table = bindings.get(k, {})
        require(isinstance(table, dict), f'invalid {k}')
        names(list(table), k, empty=True)
    mapping = bindings.get('roles', {})
    require(set(mapping) <= required, f'unknown roles: {sorted(set(mapping)-required)}')
    claimed, result = {}, {}
    for role in sorted(required):
        layers = names(mapping.get(role, [role]), f'layers for {role}')
        for layer in layers:
            require(layer in available, f'{role}: missing layer {layer}')
            require(layer not in claimed,
                    f'{layer}: cannot share an independent layer between {claimed.get(layer)} and {role}')
            claimed[layer] = role
        result[role] = layers
    return result
