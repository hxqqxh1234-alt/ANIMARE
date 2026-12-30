"""Small offline movement trial with one visible seam and one low-cost correction."""
import argparse
from base64 import b64encode
import json
from itertools import groupby
from pathlib import Path

from PIL import Image, ImageDraw

from turnrig.bundle import digest
from turnrig.model import require, write_json
from turnrig.split_review import flat


def canvas():
    return Image.new('RGBA', (640, 400))


def make(root):
    root = Path(root)
    root.mkdir(parents=True)
    # The motion is chosen before cutting. No model or character materials.
    plan = {'format': 'animare.split/1', 'canvas': [640, 400], 'view': [320, 200],
            'actions': {'Buckle': {'shift': [14, 8], 'over': ['Cloth'], 'followers': ['Shadow']},
                        'Stud': {'shift': [-8, 4], 'over': ['Cloth']}},
            'together': {'Together': ['Buckle','Stud']}}
    write_json(root/'plan.json', plan, pretty=True)
    mapping = dict(roles={'Buckle':['buckle'], 'Stud':['stud'], 'Shadow':['shade'], 'Cloth':['cloth']},
                   checks={'frame':dict(action='Buckle',receiver='Cloth',carry=[230,192,238,204],
                                     open=[270,177,340,221],support=[230,192,238,204]),
                           'stud-seat':dict(action='Stud',receiver='Cloth',support=[486,190,498,210])},
                   paint={'upper-rim':dict(receiver='Cloth',allowed=[260,70,313,143],
                                        forbidden=[273,70,280,140],repair=[260,116,313,143],
                                        surface=[253,60,320,146],samples=[287,82,313,116])})
    write_json(root/'map.json',mapping,pretty=True)
    cloth, shade, buckle, stud = [canvas() for _ in range(4)]
    d = ImageDraw.Draw(cloth)
    d.rounded_rectangle((38,26,602,374),radius=52,fill='#1b3a44')
    d.rounded_rectangle((44,30,596,366),radius=50,fill='#23605d',outline='#568780',width=3)
    for i in range(80,555,16):
        for y in (52,342):
            d.line((i,y,i+7,y),fill='#95baa5',width=3)
    d.rectangle((44,182,596,218),fill='#12353a')
    d.rectangle((44,187,596,213),fill='#357870')
    d.rectangle((44,196,596,201),fill='#f5db9c')
    d = ImageDraw.Draw(shade)
    d.rounded_rectangle((225,123,395,291),radius=36,outline=(7,31,34,120),width=36)
    d = ImageDraw.Draw(buckle)
    for depth, colour in [(0,'#362f29'),(4,'#aa572a'),(9,'#f1b454'),(14,'#ffe4a2'),(18,'#e1913d')]:
        d.rounded_rectangle((220+depth,116+depth,390-depth,284-depth),radius=32-depth,
                            fill=colour)
    d.rounded_rectangle((254,150,356,250),radius=10,fill=(0,0,0,0),outline='#482f21',width=4)
    d = ImageDraw.Draw(stud)
    for z,c in [(0,'#17272b'),(4,'#a96033'),(9,'#fec478')]:
        d.ellipse((476+z,180+z,516-z,220-z),fill=c)
    d.ellipse((490,191,496,197),fill='#fff1bf')
    layers = dict(cloth=cloth, shade=shade, buckle=buckle, stud=stud)
    on_disk = root/'source.png'
    for tag in ('v01','v02'):
        src = root/tag
        src.mkdir()
        flat_image = canvas()
        items = []
        for name, tile in layers.items():
            exposed = tile.copy()
            if name == 'cloth' and tag == 'v02':
                # Both changes are strictly occluded in the resting composite.
                ImageDraw.Draw(exposed).rectangle((224,196,249,201),fill='#357870')
                exposed.putpixel((478,198),(243,219,156,255))
            box = exposed.getchannel('A').getbbox()
            path = src/(name+'.png')
            exposed.crop(box).save(path)
            flat_image.alpha_composite(exposed)
            x,y,r,b = box
            items.append(dict(id=name,name=name,group='demo',path=path.name,hash=digest(path),
                              x=x,y=y,w=r-x,h=b-y))
        flat_image.save(src/'Composite.png')
        if tag == 'v01':
            flat_image.save(on_disk)
        require(digest(on_disk)==digest(src/'Composite.png'),'example must preserve the neutral artwork')
        write_json(src/'layout.json',dict(width=640,height=400,source=digest(on_disk),order='bottom-to-top',
                                        origin='top-left',layers=items),pretty=True)


def _panel(frame, rect, left, width):
    """Encode equal runs in the measured sample as flat SVG paths, without linked assets."""
    with Image.open(frame) as image:
        sample = Image.new('RGB', (rect[2]-rect[0], rect[3]-rect[1]), '#e3ebe8')
        tile = image.crop(rect)
        sample.paste(tile, mask=tile.getchannel('A'))
    rows = (sample.crop((0, y, sample.width, y+1)).tobytes() for y in range(sample.height))
    paths, y = {}, 0
    for row, lines in groupby(rows):
        h = sum(1 for _ in lines)
        x = 0
        for rgb, pixels in groupby(row[i:i+3] for i in range(0, len(row), 3)):
            w = sum(1 for _ in pixels)
            paths.setdefault(rgb.hex(), []).append(f'M{x} {y}h{w}v{h}h-{w}z')
            x += w
        y += h
    content = [f'<g transform="translate({left} 58) scale({width/sample.width:g})" shape-rendering="crispEdges">']
    for colour, regions in paths.items():
        content.append(f'<path fill="#{colour}" d="{"".join(regions)}"/>')
    return '\n'.join([*content, '</g>'])


def _figure(root, report):
    group = report['actions']['Buckle']
    folder = root/'review'/group['folder']
    x, y = group['bounds'][:2]
    crop = (180-x, 165-y, 288-x, 233-y)
    change = group['poses']['P']['delta']['changed']
    require(change == 60 and not any(v['pixels'] for v in report['neutral'].values()),
            'unexpected stripe comparison')
    # All panel contents come from the generated report. The last two use identical crops.
    svg = f"""<svg xmlns="http://www.w3.org/2000/svg" width="1060" height="282" viewBox="0 0 1060 282" role="img" aria-labelledby="title desc">
<title id="title">A and B match at rest. Shift the buckle and the stripe breaks in B.</title>
<desc id="desc">Both versions move 14 pixels right and 8 down. The two magnified areas differ at {change} pixels.</desc>
<rect width="1060" height="282" rx="14" fill="#f1f5f4"/>
<g font-family="Arial, sans-serif" font-size="22" font-weight="bold" fill="#123645">
<text x="24" y="38">A = B</text><text x="370" y="38">A　(+14, +8)</text><text x="714" y="38">B　(+14, +8)</text>
<text x="344" y="38" text-anchor="end" fill="#006554">Δ 0 px</text>
<text x="1038" y="38" text-anchor="end" fill="#a7441a">Δ {change} px</text>
</g>
{_panel(root/'review/canvas.png', (0,0,640,400), 24, 320)}
{_panel(folder/'old-P.png', crop, 370, 324)}
{_panel(folder/'P.png', crop, 714, 324)}
<rect x="114" y="140.5" width="54" height="34" fill="none" stroke="white" stroke-width="2" stroke-dasharray="5 3"/>
<path fill="#fff" d="M859 84h4v36h8l-10 15-10-15h8z"/>
</svg>
"""
    (root/'comparison.svg').write_text(svg, encoding='utf8', newline='\n')


def example(root, *, standalone=False):
    make(root)
    report = flat(root/'plan.json',root/'source.png',root/'v02/layout.json',mapping=root/'map.json',
                  before=root/'v01/layout.json',before_map=root/'map.json',out=root/'review')
    require(not report['blockers'] and report['handoff']==['Stud']
            and report['actions']['Buckle']['route']=='inspect', 'unexpected example result')
    print(root/'review/index.html')
    if standalone:
        # Only the synthetic report generated above is eligible for the single-file demo.
        folder = root/'review'
        assets = {p.relative_to(folder).as_posix(): 'data:image/png;base64,'+b64encode(p.read_bytes()).decode('ascii')
                  for p in sorted(folder.rglob('*.png'))}
        board = (folder/'index.html').read_text('utf8')
        tag = '<script type="application/json" id="assets">'
        require(board.count(tag+'{}') == 1, 'expected a single empty asset map')
        data = json.dumps(assets, sort_keys=True, separators=(',', ':'))
        (root/'preview.html').write_text(board.replace(tag+'{}', tag+data), encoding='utf8', newline='\n')
        _figure(root, report)
        print(root/'preview.html')
        print(root/'comparison.svg')


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('output',type=Path)
    p.add_argument('--standalone', action='store_true', help='also create preview.html and comparison.svg')
    args = p.parse_args()
    example(args.output, standalone=args.standalone)
