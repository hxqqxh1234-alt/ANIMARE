"""Attach a static motion rehearsal to the existing artwork review and receipt."""
import re

from turnrig.bundle import digest, local_file, verify
from turnrig.model import require
from turnrig.split_plan import plan_actions, read
from turnrig.split_stack import Sheet
from turnrig.split_review import review


def _optional(source, name):
    return local_file(source, name) if (source/name).exists() else None


def _prior(version, plan, old, source_hash, rect):
    from art_qc import default_state
    require(isinstance(old, str) and re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_-]{0,63}', old),
            'expected a previous version name under this case')
    parent = version.parent
    path = (parent/old).resolve(strict=True)
    require(path.is_dir() and path.parent == parent and path != version and path == parent/old,
            'previous version must be a distinct local sibling')
    src = path/'source'
    previous = _optional(src, 'split-plan.json')
    if previous:
        require(read(previous) == plan, 'motion plan changed; compare the exports under one fixed plan')
    config = _optional(src, 'art-qc.json')
    options = read(config) if config else {}
    original_size = read(parent/'source.json')['pixels']
    require(options.get('sourceRect', [0, 0, *original_size]) == rect,
            'previous and current registration differ')
    receipt = _optional(path, 'build/receipt.json')
    saved = _optional(path, 'parts-check.json')
    if (path/'input').exists():
        summary = verify(path/'input')['summary']
        if receipt:
            require(read(receipt)['input'] == summary, 'previous build belongs to a different input')
        if saved:
            material = read(saved)
            require(material['source'] == source_hash and material['input'] == summary['sha256']
                    and receipt and material['receipt'] == digest(receipt),
                    'previous parts receipt does not match the input or source')
        layout, poses = path/'input/layers/layout.json', path/'input/poses.json'
    else:
        require(not receipt and not saved, 'previous frozen input missing for recorded build')
        layout, poses = local_file(src, 'layout.json'), _optional(src, 'poses.json')
    opacity, clips = default_state(read(poses) if poses else None, options)
    return Sheet(layout, plan, source_hash, _optional(src, 'split-map.json'), opacity=opacity, clips=clips)


def attach(version, layout, state, registered, rect, original_size, files, alerts, blockers, evidence):
    """Old unplanned cases retain their original artwork fingerprint and workflow."""
    src, case = version/'source', version.parent
    registry = read(case/'source.json') if (case/'source.json').is_file() else {}
    mapping = _optional(src, 'split-map.json')
    path = _optional(src, 'split-plan.json')
    if 'splitPlan' in registry:
        require(not path, 'use the shared intake plan, not a second version plan')
        path = local_file(case, 'split-plan.json')
        require(digest(path) == registry['splitPlan'], 'intake split plan changed')
    elif (case/'split-plan.json').exists():
        raise ValueError('unregistered case plan; use intake --split-plan or a version source/split-plan.json')
    if path is None:
        require(mapping is None, 'split-map.json requires a registered or version split-plan.json')
        return None
    plan = read(path)
    plan_actions(plan)
    files['split-plan.json'] = digest(path)
    opacity, clips = state
    current = Sheet(layout, plan, files['original'], mapping, opacity=opacity, clips=clips)
    require(current.files['tiles'] == files['tiles'] and current.files['layout'] == files['layout'],
            'artwork changed during motion check')
    if current.map.get('paint'):
        require(tuple(rect[2:]) == original_size, 'strict sampling requires the original pixel grid; avoid resizing')
    prior = None
    if 'splitPlan' in registry:
        require(version.name == registry.get('splitBase', 'v01') or 'previous' in current.map,
                'record previous in split-map.json for revisions to the shared plan')
    if 'previous' in current.map:
        prior = _prior(version, plan, current.map['previous'], files['original'], rect)
    report = review(plan, registered, current, prior, out=evidence/'split' if evidence else None)
    files['split'] = report['fingerprint']
    blockers.extend('split/'+msg for msg in report['blockers'])
    alerts.update({'split/'+k: dict(kind='split', **v) for k, v in report['alerts'].items()})
    return dict(fingerprint=files['split'], independent=len(plan['actions']), actions=len(report['actions']),
                compared=current.map.get('previous'), view=plan.get('view'), checks=len(current.map.get('checks', {})),
                paint=len(report['paint']), handoff=report['handoff'],
                first=[k for k,v in report['actions'].items() if v['route']=='first'],
                glance=[k for k,v in report['actions'].items() if v['route']=='glance'],
                planning={k:v['planning'] for k,v in report['actions'].items() if v['planning']})
