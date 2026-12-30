"""Build an instrument from primitives to exercise turn, attachment and interruption checks."""
from __future__ import annotations

import argparse
from io import BytesIO
import math
from pathlib import Path
import sys

from PIL import Image, ImageDraw

from turnrig.attachment import mount
from studio.pack_source import packet
from turnrig.bundle import freeze
from turnrig.model import Plan, require, write_json
from turnrig.motion import motion

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'.agents/skills/animare/scripts'))
import body_actions
import flow

YAW, PITCH, ROLL = 'ParamHeadYaw', 'ParamHeadPitch', 'ParamHeadRoll'
LEFT, RIGHT = 'ParamPort', 'ParamStarboard'
INK, TEAL, DARK = '#152f3b', '#256c70', '#164955'
GOLD, HONEY, IVORY, RED = '#ffbb52', '#d78335', '#fff2cc', '#ec553b'


def drawing():
    """Canvas coordinates at design size. Keep moving pieces on their own layers."""
    scale = 3
    layers = {}

    def start(name):
        nonlocal pen
        layer = Image.new('RGBA', (600*scale, 600*scale))
        layers[name] = layer
        pen = ImageDraw.Draw(layer)

    def pts(values):
        return tuple(round(n*scale) for n in values)

    def ring(cx, cy, r, fill, outline=INK, width=4):
        pen.ellipse(pts((cx-r, cy-r, cx+r, cy+r)), fill, outline, width*scale)

    def bar(box, r, color, width=4):
        pen.rounded_rectangle(pts(box), r*scale, color, INK if width else None, width*scale)

    def line(xy, color, width):
        pen.line(pts(xy), color, width*scale, joint='curve')

    def shape(xy, color, width=3):
        pen.polygon(pts(xy), color, INK if width else None, width*scale)

    pen = None
    start('Foot')
    pen.ellipse(pts((132, 502, 468, 537)), '#1639443c')
    bar((265, 320, 335, 479), 12, DARK, 6)
    bar((272, 418, 282, 469), 4, TEAL, 0)
    for x in (293, 306, 319):
        line((x, 419, x, 465), INK, 4)
    bar((244, 451, 356, 486), 9, GOLD)
    bar((206, 472, 394, 513), 14, TEAL, 6)
    bar((188, 497, 412, 521), 9, DARK, 5)
    line((228, 481, 376, 481), '#80c3ac', 3)
    for name, sign in (('Port', -1), ('Starboard', 1)):
        start(name)
        def vane(u, v):
            return (300+sign*(132+.8*u-.6*v), 297+.6*u+.8*v)
        def panel(a, b, c, d, color, width=4):
            corners = (vane(a,c), vane(b,c), vane(b,d), vane(a,d))
            shape([z for p in corners for z in p], color, width)
        panel(0, 105, -11, 11, GOLD)
        panel(55, 157, -23, 23, RED, 5)
        panel(101, 124, -18, 18, IVORY, 0)
        line((*vane(65,-12), *vane(92,-12)), '#ff9e6d', 4)
    start('Housing')
    bar((238, 96, 362, 162), 18, DARK, 6)
    bar((221, 84, 379, 114), 11, GOLD, 5)
    line((236, 94, 361, 94), IVORY, 4)
    for i in range(5):
        bar((253+21*i, 117, 262+21*i, 145), 4, INK, 0)
    for x in (158, 442):
        bar((x-22, 241, x+22, 334), 18, DARK, 5)
        ring(x, 298, 22, GOLD)
        ring(x, 298, 10, HONEY, INK, 3)
    bar((147, 133, 453, 406), 80, TEAL, 7)
    bar((158, 143, 442, 395), 70, DARK, 3)
    ring(300, 268, 140, GOLD, INK, 6)
    ring(300, 268, 128, HONEY, INK, 3)
    ring(300, 268, 120, IVORY, INK, 6)
    for x in (190,410):
        for y in (175,359):
            ring(x, y, 8, GOLD, INK, 2)
            line((x-3,y+3,x+3,y-3), INK, 2)
    for i in range(-17,18):
        a = math.radians(i*7)
        u, v = math.sin(a), -math.cos(a)
        r = 86 if i%4==0 else 96
        line((300+r*u,268+r*v,300+108*u,268+108*v), RED if i>=12 else INK, 5 if i%4==0 else 2)
    pen.arc(pts((220,188,380,348)), 154, 329, TEAL, 6*scale)
    pen.arc(pts((220,188,380,348)), 332, 386, RED, 6*scale)
    bar((253, 317, 347, 346), 7, INK, 0)
    for x in range(264,344,16):
        bar((x,324,x+8,339),2,GOLD if x<320 else TEAL,0)
    shape([300,199,306,211,300,216,294,211], TEAL, 0)
    start('Needle')
    shape([300,174,312,269,300,302,288,269], RED, 3)
    line((300,199,303,252), '#ffa063', 3)
    start('Hub')
    ring(300,268,21,GOLD,INK,5)
    ring(300,268,10,HONEY,INK,2)
    line((295,273,305,263), INK, 3)
    start('Cord')
    line((398,373,398,443), INK, 9)
    line((398,373,398,443), GOLD, 3)
    bar((386,430,410,451),6,HONEY)
    shape([388,444,408,444,420,487,376,487], RED,4)
    line((384,477,412,477),IVORY,4)
    start('Eyelet')
    ring(398,373,13,GOLD)
    ring(398,373,5,INK,INK,1)
    return {k:im.resize((600,600),Image.Resampling.LANCZOS) for k,im in layers.items()}


def controls(elastic, flat=False):
    plan = Plan('Signal')
    plan.spec['settings']['atlasSize'] = 1024
    for k, span, label in [(YAW,30,'Yaw'),(PITCH,20,'Pitch'),(ROLL,12,'Roll'),
                           (LEFT,1,'Port'),(RIGHT,1,'Starboard'),('ParamDial',1,'Needle'),
                           ('ParamCord',1,'Cord')]:
        plan.param(k,0 if k in (LEFT,RIGHT) else -span,span,label=label)
    names = ['Housing','Needle','Hub','Cord','Eyelet']
    # Keep parent and child pivots in the same design space. Small angular
    # steps limit the length loss between linearly interpolated keys.
    def rotate(label, members, rect, centre, key, extent, degrees, steps):
        cx, cy = centre
        low = 0 if plan.spec['parameters'][key]['min'] == 0 else -steps
        keys = [round(i*extent/steps, 7) for i in range(low, steps+1)]
        def pose(x,y,**row):
            a = math.radians(degrees*row[key]/extent)
            c,s = math.cos(a), math.sin(a)
            return cx+c*(x-cx)-s*(y-cy), cy+s*(x-cx)+c*(y-cy)
        plan.warp(label,members,rect,(2,2),{key:keys},pose)

    rotate('Bank',names,[90,38,420,484],(300,268),ROLL,12,12,1)

    def swivel(x, y, **key):
        # The rim travels less than the centre mark. Shifting the whole layer
        # rigidly instead would move the mark but leave its chord fraction fixed.
        u, v = (x-300)/178, (y-258)/188
        if flat:
            return x+key[YAW]*1.5, y-key[PITCH]*1.32
        return (x+key[YAW]*(1.5-u*u), y-key[PITCH]*(1.32-.72*v*v))

    plan.warp('Drum',['Housing'],[122,70,356,376],(8,6),
              {YAW:[-30,0,30],PITCH:[-20,0,20]},swivel)
    mount(plan,'Spindle',['Needle','Hub'],'Drum',[266,160,68,156],[300,268])
    rotate('Readout',['Needle'],[280,167,40,143],(300,268),'ParamDial',1,108,8)
    mount(plan,'Fastener',['Eyelet','Cord'],'Drum',[355,350,86,150],[398,373])
    if elastic:
        plan.param('ParamLink',-1,1,label='Link')
        plan.warp('Link',['Cord'],[362,362,72,140],(2,8),{'ParamLink':[-1,0,1]},
                  lambda x,y,ParamLink:(x+19*ParamLink*min(1.,max(0.,(y-375)/51)),y))
    start = 426 if elastic else 375
    plan.warp('Swing',['Cord'],[362,362,72,140],(2,8),{'ParamCord':[-1,0,1]},
              lambda x,y,ParamCord:(x+38*ParamCord*max(0.,(y-start)/(487-start)),y))
    for name, key, sign in [('Port',LEFT,1),('Starboard',RIGHT,-1)]:
        rotate(name+'Pivot',[name],[12 if sign>0 else 411,270,177,154],
               (300-sign*132,297),key,1,85*sign,6)
    if elastic:
        normal = dict(min=-10,default=0,max=10)
        plan.spec['physics'] = [dict(id='Pendulum',name='Pendulum',enabled=True,
            segments=[dict(length=5.,mobility=.85,delay=.55,acceleration=5.),
                      dict(length=7.,mobility=.86,delay=.55,acceleration=4.)],
            normalization=dict(position=normal,angle=dict(min=-30,default=0,max=30)),
            inputs=[dict(parameter=YAW,type='angle',weight=100,reflect=False)],
            outputs=[dict(parameter='ParamLink',vertex=1,scale=1.6,weight=100,reflect=False),
                     dict(parameter='ParamCord',vertex=2,scale=2.0,weight=100,reflect=False)])]
    plan.spec['expressions'] = [dict(id='ReadHigh',name='High',fade_in=.12,fade_out=.12,
        entries=[dict(parameter='ParamDial',value=.62,blend='OVERWRITE')])]
    return plan.spec


def actions(spec):
    keys = [(0,0),(6,0),(21,1),(31,.8),(42,1),(69,1),(87,0),(96,0)]
    moves = dict(Port=('Port',None,{LEFT:keys}), Starboard=('Starboard',None,{RIGHT:keys}),
                 Both=('Both',None,{LEFT:keys,RIGHT:keys}))
    groups, clips, _ = body_actions.presets(spec,{},moves,channels={LEFT,RIGHT},fps=30)
    rows = []
    for i in range(145):
        a = math.tau*i/144
        row = {YAW:29*math.sin(a),PITCH:16*math.sin(2*a),ROLL:8*math.sin(3*a),
               'ParamDial':.8*math.sin(2*a)}
        rows.append({k:round(v,5) for k,v in row.items()})
    clips['Sweep.motion3.json'] = motion(rows,30,spec['parameters'])
    return {'Sweep':[dict(File='Sweep.motion3.json',FadeInTime=0,FadeOutTime=0)],**groups}, clips


def plans(src, elastic):
    roles = dict(housing=dict(layer='Housing',mustMove=[YAW,PITCH,ROLL],mustIgnore=[LEFT,RIGHT]),
                 hub=dict(layer='Hub',mustMove=[YAW,PITCH],mustIgnore=['ParamDial'],above=['Needle']),
                 needle=dict(layer='Needle',mustMove=['ParamDial'],above=['Housing']),
                 left=dict(layer='Port',mustMove=[LEFT],mustIgnore=[RIGHT]),
                 right=dict(layer='Starboard',mustMove=[RIGHT],mustIgnore=[LEFT]),
                 cord=dict(layer='Cord',mustMove=['ParamCord']),
                 hook=dict(layer='Eyelet',mustIgnore=['ParamCord'],above=['Cord']),
                 foot=dict(layer='Foot',mustIgnore=[YAW,PITCH,ROLL,LEFT,RIGHT]))
    write_json(src/'parts.json',dict(schema=1,canvas=[600,600],roles=roles),pretty=True)
    write_json(src/'art-qc.json',dict(contacts=[
        dict(id='cord',front='Eyelet',behind='Cord',points=[[398,373]]),
        dict(id='bearing',front='Hub',behind='Needle',points=[[300,268]])]),pretty=True)
    write_json(src/'strokes.json',dict(paper=[255]*3,regions={'ticks':[210,150,390,221]},
        limits=dict(min_aligned=.95,max_weak=.05)),pretty=True)
    sections = {name:[['Housing',x,y] for x in (184,300,416)]
                for name,y in [('band',218),('lower',309)]}
    write_json(src/'turn-qc.json',dict(format='animare.turn-qc/1',yaw=YAW,pitch=PITCH,
        intent='Move dial marks across the housing, keep the brass hub round and the cord attached.',
        sections=sections,visibility=['Housing','Hub','Needle','Cord'],outlines=['band'],
        anchors=dict(left=['Hub',287,268],right=['Hub',313,268],top=['Hub',300,255],
                     anchor=['Eyelet',398,374],knot=['Cord',398,378]),
        contacts={'hanging':['anchor','knot']},details={'rim':['left','right','top']}),pretty=True)
    skip = dict(omit='Instrument without facial controls or body tracking')
    plan = dict(format='animare.physics-qc/1')
    if elastic:
        plan.update(yaw=YAW,body=skip,chains=[dict(name='Cord',root=['Cord',398,378],
                    mid=['Cord',398,428],tip=['Cord',398,477],box=[570,717,762,835])],
                    secondary=skip,**dict.fromkeys(['blinkL','blinkR','gazeX','gazeY','smile'],skip))
    else:
        plan['notDynamic'] = 'Rigid slow sweep with a manually positioned cord. No pendulum solver.'
    write_json(src/'physics-qc.json',plan,pretty=True)


def make(path, elastic=False, flat=False):
    root = flow.private_path(Path(path))
    full = Image.new('RGBA',(600,600))
    layers = drawing()
    for im in layers.values():
        full.alpha_composite(im)
    raw = BytesIO()
    full.save(raw,format='PNG')
    root.mkdir(parents=True,exist_ok=False)
    original = root/'source.png'
    original.write_bytes(raw.getvalue())
    case = root/'case'
    flow.intake(case,original,production=True)
    version = case/'v01'
    src = version/'source'
    src.mkdir(parents=True)
    layout = dict(format='psd2live-layout',version=1,name='Signal',
                  canvas=dict(width=600,height=600),layers=[])
    for name,im in layers.items():
        x,y,r,b = im.getbbox()
        im.crop((x,y,r,b)).save(src/(name+'.png'))
        layout['layers'].append(dict(name=name,id=name,tags=[],
            rect=dict(left=x,top=y,width=r-x,height=b-y),
            image=dict(path=name+'.png',width=r-x,height=b-y)))
    spec = controls(elastic,flat)
    groups, clips = actions(spec)
    for n,v in [('layout',layout),('poses',spec),('motions',groups)]:
        write_json(src/(n+'.json'),v,pretty=True)
    for name,data in clips.items():
        write_json(src/name,data)
    plans(src,elastic)
    freeze(src/'layout.json',src/'poses.json',version/'input',motions=src/'motions.json')
    review = flow.quality(case,'v01',case/'art-review')
    require(not review['blockers'] and not review['pending'], str(review))
    output = root/'Signal.animare'
    output.write_bytes(packet(version/'input'))
    if not flat:
        baseline = controls(elastic, flat=True)
        pair = packet(version/'input', baseline=baseline, labels=('Flat','Turn'))
        (root/'Signal-AB.animare').write_bytes(pair)
    return output


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output',type=Path)
    parser.add_argument('--elastic',action='store_true',help='Add a test pendulum for native experiments')
    parser.add_argument('--flat',action='store_true',help='Make a translation-only comparison with the same art')
    args = parser.parse_args()
    print(make(args.output,args.elastic,args.flat))
