"""Build the local, self-contained comparison from procedural observations."""
import json
from math import cos, dist, exp, pi, sin, sqrt
from pathlib import Path

from turnlab import Grid, Mark, fit, middle_weight, move, projected_support, sample, weakest

GRID = Grid(4, 4)
REST = GRID.nodes()
TRAIN = tuple((x, y) for x in (.07, .36, .63, .93) for y in (.08, .39, .65, .9))
PROBE = tuple((x, y) for x in (.19, .49, .81) for y in (.22, .54, .78))
OUT = Path(__file__).resolve().parent / 'docs'


def baseline(t):
    return tuple((x + t*(.10 - .24*(x-.5)**2 - .10*(y-.5)**2),
                  y + t*.09*(.5-y)*(x-.5)) for x, y in REST)


def field(p):
    x, y = p
    bulge = exp(-4*(x-.36)**2 - 5*(y-.51)**2)
    return (.105*bulge - .036*x*y, .067*(x-.36)*sin(pi*y) - .014*bulge)


def reference(t, p):
    x, y = sample(baseline(t), GRID.stencil(p))
    dx, dy = field(p)
    # The synthetic motion is slightly asymmetric in time. Only t=.5 is fitted.
    u = max(0., t)
    amount = 16*u*u*(1-u)**2 * (1 + .38*(.5-u))
    return x + dx*amount, y + dy*amount


def solve():
    initial = baseline(.5)
    marks = []
    for p in TRAIN:
        row = GRID.stencil(p)
        x, y = sample(initial, row)
        a, b = reference(.5, p)
        marks.append(Mark(row, (a-x, b-y)))
    return fit(GRID, marks)


def rms(nodes, t, points):
    return sqrt(sum(dist(sample(nodes, GRID.stencil(p)), reference(t, p))**2
                    for p in points) / len(points))


def scaled(p):
    return [round(35 + 330*p[0], 3), round(31 + 330*p[1], 3)]


def cross_section():
    points = [(cos(i*pi/12), .76*sin(i*pi/12)) for i in range(24)]
    samples = []
    for degrees in range(91):
        a, b, i = projected_support(points, degrees*pi/180, 0)
        samples.append(dict(fixed=round(a, 5), outer=round(b, 5), index=i))
    return dict(points=[[round(x, 7), round(z, 7)] for x, z in points], samples=samples)


def build():
    solution = solve()
    frames = []
    worst = None
    previous = None
    for k in range(-20, 21):
        t = k/20
        before = baseline(t)
        after = move(before, solution, middle_weight(t, 0, 1))
        if previous is not None:
            check = weakest(GRID, previous, after)
            if check.ratio < .05:
                raise ValueError(f'unsafe interval ending at {t}: {check}')
            if worst is None or check.ratio < worst.ratio:
                worst = check
        previous = after
        item = dict(t=t, base=[scaled(p) for p in before], fit=[scaled(p) for p in after],
                    target=[scaled(reference(t, p)) for p in PROBE])
        for key, nodes in [('base',before), ('fit',after)]:
            item[key+'Probes'] = [scaled(sample(nodes, GRID.stencil(p))) for p in PROBE]
            item[key+'Error'] = round(100*rms(nodes,t,PROBE), 6)
            item[key+'Train'] = round(100*rms(nodes,t,TRAIN), 6)
        frames.append(item)
    return dict(frames=frames, weakest=round(worst.ratio, 6), section=cross_section())


def preview(info):
    snap = info['frames'][30]
    parts = ['<svg xmlns="http://www.w3.org/2000/svg" width="960" height="495" viewBox="0 0 960 495" role="img" aria-labelledby="title desc">',
             '<title id="title">Held-out grid samples at t = 0.50</title>',
             '<desc id="desc">Orange rings are target samples, navy dots are estimates. The right grid uses a fitted correction.</desc>',
             '<rect width="960" height="495" rx="12" fill="#f1f5f4"/>',
             '<g font-family="sans-serif" font-size="18" fill="#173651">']
    for (key, title), x in zip([('base','BASELINE'), ('fit','CORRECTED')], [22,497]):
        parts.append(f'<g transform="translate({x} 39)">')
        parts.append(f'<text x="35" font-weight="bold">{title}</text>')
        parts.append(f'<text x="35" y="423">Probe RMS · {snap[key+"Error"]:.3f}% of width</text>')
        for line in GRID.lines():
            points = ' '.join(f'{snap[key][i][0]},{snap[key][i][1]}' for i in line)
            parts.append(f'<polyline points="{points}" fill="none" stroke="#7c9fad" stroke-width="1.7"/>')
        for (x1,y1),(x2,y2) in zip(snap[key+'Probes'],snap['target']):
            parts.append(f'<path d="M{x1},{y1} L{x2},{y2}" stroke="#b95320" stroke-width="2"/>')
            parts.append(f'<circle cx="{x2}" cy="{y2}" r="7" stroke="#bb5922" stroke-width="2" fill="none"/>')
            parts.append(f'<circle cx="{x1}" cy="{y1}" r="3.6" fill="#13445e"/>')
        parts.append('</g>')
    return '\n'.join(parts+['</g></svg>', ''])


def write(dest=OUT):
    info = build()
    template = (Path(__file__).with_name('viewer.html.in')).read_text(encoding='utf-8')
    if template.count('@@DATA@@') != 1:
        raise ValueError("expected exactly one data placeholder")
    payload = json.dumps(info, separators=(',', ':'), sort_keys=True, allow_nan=False)
    dest.mkdir(parents=True, exist_ok=True)
    (dest / 'index.html').write_bytes(template.replace('@@DATA@@', payload).encode())
    (dest / 'comparison.svg').write_bytes(preview(info).encode())
    return info


if __name__ == '__main__':
    data = write()
    for row in data['frames'][25:36:5]:
        print(f"t={row['t']:.2f}   probe RMS (% width) {row['baseError']:.4f} -> {row['fitError']:.4f}")
    print("minimum oriented area ratio", data['weakest'])
    print("rotating section at 60 degrees", data['section']['samples'][60])
