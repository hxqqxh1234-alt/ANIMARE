"""Build a portable Studio project from a frozen TurnRig input, optionally with earlier controls."""
from __future__ import annotations

import argparse
import base64
from hashlib import sha256
import json
from pathlib import Path
import sys

from turnrig.bundle import local_file, verify
from turnrig.model import read_json, require

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'.agents/skills/animare/scripts'))
from flow import private_path


def compact(value):
    return json.dumps(value, separators=(',', ':'), ensure_ascii=False, allow_nan=False).encode()


def comparable(current, baseline):
    """Keep artwork, layer order, coordinate space, axes and control membership fixed."""
    a, b = dict(baseline), dict(current)
    first, second = a.pop('controls'), b.pop('controls')
    require(a == b, 'Only the control definitions can change between source projects')
    structure = lambda items: [(c['id'], c['kind'], c['layers']) for c in items]
    require(structure(first) == structure(second), 'Keep control order, kinds and layer membership fixed')
    return first


def packet(folder, *, baseline=None, labels=('Reference', 'Current')):
    folder = Path(folder)
    verify(folder)
    recipe = read_json(folder/'recipe.json')
    layout = read_json(folder/'layers/layout.json')
    paths = ['layers/layout.json', 'poses.json']
    paths += ['layers/'+layer['image']['path'] for layer in layout['layers']]
    paths += ['extras/'+r['File'] for rows in recipe['motions'].values() for r in rows]
    payload = {n:local_file(folder,n).read_bytes() for n in paths}
    meta = dict(motions=recipe['motions'])
    if baseline is not None:
        if not isinstance(baseline, dict):
            baseline = Path(baseline)
            verify(baseline)
            for name, data in payload.items():
                if name.startswith('layers/'):
                    require(local_file(baseline,name).read_bytes() == data, 'Layer data differs: '+name)
            baseline = read_json(baseline/'poses.json')
        require(len(labels) == 2 and all(0 < len(x.strip()) <= 32 and x.isprintable() for x in labels),
                'Supply two short labels')
        controls = comparable(read_json(folder/'poses.json'), baseline)
        meta['baseline'] = dict(labels=list(labels), controls=controls)
    payload['recipe.json'] = compact(meta)
    require(len(payload) <= 512 and sum(map(len,payload.values())) <= 128*1024**2,
            'Source exceeds the Studio file budget')
    ordered = {n:payload[n] for n in sorted(payload)}
    key = sha256(compact({n:sha256(b).hexdigest() for n,b in ordered.items()})).hexdigest()
    return compact(dict(format='animare.project/1', kind='turnrig', id=key,
                        files={n:base64.b64encode(b).decode('ascii') for n,b in ordered.items()}))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('current', type=Path, help='Frozen input folder (B in comparisons)')
    parser.add_argument('out', type=Path, help='New private .animare file')
    parser.add_argument('--base', type=Path, help='Earlier frozen input (A). Both use the current motion tracks')
    parser.add_argument('--labels', nargs=2, default=('Reference','Current'), metavar=('A','B'))
    args = parser.parse_args()
    dest = private_path(args.out)
    require(dest.suffix.lower() == '.animare', 'Choose an .animare output')
    data = packet(args.current, baseline=args.base, labels=args.labels)
    dest.parent.mkdir(parents=True, exist_ok=True)
    with dest.open('xb') as stream:
        stream.write(data)
    print(dest.name, len(data), sha256(data).hexdigest())


if __name__ == '__main__':
    main()
