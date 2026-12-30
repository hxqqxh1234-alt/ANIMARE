"""Relate a visible ownership map to the motion plan before adding hidden paint."""
import argparse
import hashlib
from pathlib import Path
import cv2 as cv
import numpy as np
from PIL import Image
from .junctions import infer_order, infer_support
from .model import read_json, write_json
from .underpaint import _alpha
from .visibility import _affine, sweep


def _priority(visible, covered, review, reach):
    """Rank *existing* one-sided suggestions, without extending their domain.

    At least twice as far to other visible material, air or the crop edge
    as to this receiver. Limit the extrapolation to half the search reach.
    The mask remains a hypothesis even for a broad contact.
    """
    if not review.any() or not visible.any():
        return np.zeros_like(review)
    distance = cv.distanceTransform((~visible).astype('uint8'), cv.DIST_L2, 5)
    inside = np.pad((visible | covered).astype('uint8'), 1)
    clearance = cv.distanceTransform(inside, cv.DIST_L2, 5)[1:-1, 1:-1]
    return review & (2 * distance <= np.minimum(clearance, reach))


def relative_poses(states, names):
    """Convert absolute receiver and occluder poses to receiver coordinates."""
    if not isinstance(states,dict):
        raise ValueError('expected a mapping of named poses')
    poses = {}
    for key, record in states.items():
        if (not isinstance(record,dict) or set(record)-{'receiver','covers'} or
                not isinstance(record.get('covers'),dict) or set(record['covers'])!=set(names)):
            raise ValueError('supply exactly one transform per cover, or null to withdraw')
        inv = np.linalg.inv(_affine(record.get('receiver',np.eye(3))))
        poses[key] = {}
        for name, m in record['covers'].items():
            if m is None:
                poses[key][name] = None
            else:
                # Affine maps are defined on pixel centres. Reset the bottom
                # row explicitly after floating-point matrix multiplication.
                poses[key][name] = (inv@_affine(m))[:2]
    return poses


def inspect(owners, receiver, covers, states, *, reach, radius=7, backing=None, footprint=None,
            stop=None, guard=0, withdraw=()):
    """Assess a proposed relation, including when image evidence is weak.

    owners is one visible ID per pixel, zero is air. covers maps integer
    IDs to registered uint8 alphas or None (only the visible silhouette).
    The tested assignment is a plan, not a claim that the image proves it.
    supply footprint to check an intended material surface, including
    regions that have no visible endpoint. Otherwise the domain consists
    of strictly bracketed material plus uncertain one-ended continuations.
    """
    lab = np.asarray(owners)
    obs = infer_order(lab, radius=radius)
    if (type(receiver) is not int or receiver<=0 or not (lab==receiver).any() or
            not isinstance(covers,dict) or not covers or receiver in covers or
            any(type(k) is not int or k<=0 for k in covers)):
        raise ValueError('expected a visible receiver and distinct positive cover IDs')
    veto = np.zeros(lab.shape,bool) if stop is None else _alpha(stop,lab.shape)>0
    host = lab==receiver
    actual = host.astype('uint8')*255 if backing is None else _alpha(backing,lab.shape)
    blocked = np.isin(lab,list(covers))
    support = infer_support(host,blocked,reach=reach,stop=veto)
    priority = _priority(host & ~veto, blocked & ~veto, support['review'], reach)
    zone = (support['bridge'] | support['review']).astype('uint8')*255
    if footprint is not None:
        zone = _alpha(footprint,lab.shape).copy()
    zone[veto] = 0
    planes, evidence = {}, []
    links = {(r['front'],r['behind']):r for r in obs['edges']}
    for k,a in covers.items():
        plane = (lab==k).astype('uint8')*255 if a is None else _alpha(a,lab.shape)
        if not plane.any():
            raise ValueError('fully hidden cover needs its own registered alpha')
        planes[k] = plane
        pair = links.get((k,receiver))
        conflict = any({e['front'],e['behind']}=={k,receiver} for e in obs['conflicts'])
        status = ('conflict' if conflict else 'opposite' if (receiver,k) in links else
                  'multiple' if pair and pair['repeated'] else 'local' if pair else 'unknown')
        evidence.append(dict(cover=k,receiver=receiver,observed=status,visibleOnly=a is None))
    result = sweep(zone,actual,planes,relative_poses(states,planes),
                   withdraw=withdraw,guard=guard)
    masks = {k:result[k].astype('uint8')*255 for k in ('motion','required','missing','inspectMissing')}
    masks.update(gain=result['gain'],inspection=result['inspectGain'],tested=zone,
                 bridge=support['bridge'].astype('uint8')*255,
                 review=support['review'].astype('uint8')*255,
                 priority=priority.astype('uint8')*255,
                 priorityMissing=(priority & result['missing'] & (result['gain'] > 0)).astype('uint8')*255)
    # A one-ended suggestion and a known intended surface differ in meaning.
    report = dict(order=obs,relations=evidence,poses=result['poses'],
                  domain='supplied' if footprint is not None else 'proposal',
                  coverage='supplied' if backing is not None else 'visible-only',
                  guard=guard,counts={k:int(np.count_nonzero(v)) for k,v in masks.items()})
    return masks, report


def run(job, output):
    job = Path(job).resolve(strict=True)
    output = Path(output)
    p = read_json(job)
    keys = {'owners','receiver','covers','states','reach','radius','backing','footprint','stop','guard','withdraw'}
    if set(p)-keys or not {'owners','receiver','covers','states','reach'} <= set(p):
        raise ValueError('incomplete or unknown exposure job settings')
    hashes = {'job':hashlib.sha256(job.read_bytes()).hexdigest()}

    def get(name, ids=False):
        if name is None:
            return None
        f = (job.parent/name).resolve(strict=True)
        if not f.is_relative_to(job.parent):
            raise ValueError('use local job inputs')
        hashes[name] = hashlib.sha256(f.read_bytes()).hexdigest()
        with Image.open(f) as im:
            if im.format!='PNG' or im.mode not in (('L','I;16','I') if ids else ('L',)):
                raise ValueError('use grayscale PNG masks')
            return np.array(im)

    def unpack(data):
        if not isinstance(data,dict) or any(str(int(k))!=k for k in data):
            raise ValueError('cover keys must be decimal IDs')
        return {int(k):v for k,v in data.items()}

    lab = get(p.pop('owners'),True)
    covers = {k:get(a) for k,a in unpack(p.pop('covers')).items()}
    for entry in p['states'].values():
        entry['covers'] = unpack(entry['covers'])
    for k in ('footprint','backing','stop'):
        if k in p:
            p[k] = get(p[k])
    images, report = inspect(lab,covers=covers,**p)
    report['inputs'] = hashes
    output.mkdir(parents=True,exist_ok=False)
    for k,a in images.items():
        Image.fromarray(a).save(output/(k+'.png'))
    write_json(output/'report.json',report,pretty=True)
    return report


if __name__=='__main__':
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('job')
    ap.add_argument('output')
    args = ap.parse_args()
    result = run(args.job,args.output)
    print(result['domain'],result['coverage'],result['relations'],result['counts'])
