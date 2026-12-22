"""Generation regressions on unnamed layered drawings at several scales."""
from copy import deepcopy
import unittest

import numpy as np

from test_articulation import specimen
from turnrig.articulation import Ears, SIDES
from turnrig.headcheck import field
from turnrig.model import Plan, validate
from turnrig.occlusion import bind


def make(scale=1., *, late=False, common=0., separate=False, locks=(), rear='nape', tagged=False,
         density=1):
    data, layout = specimen(scale, -12, 73)
    x, y = -12, 73
    rect = (x, y, 600*scale, 580*scale)
    layout.update(format='psd2live-layout', version=1)
    layout['layers'].insert(0,dict(name=rear,tags=['rear_hair'] if tagged else [],
        rect=dict(left=x,top=y,width=rect[2],height=rect[3])))
    for name in locks:
        layout['layers'].append(dict(name=name))
    for layer in layout['layers']:
        for k in layer.get('rect', {}):
            layer['rect'][k] *= density
    for xy in data['F00'].values():
        xy[:] = [v*density for v in xy]
    ears = Ears.fit({'F00':data['F00']},layout,yaw_limit=1.)
    p = Plan('Test',density)
    for k in ('Pan','Tilt','Swing'):
        p.param(k,-1,1)
    axes = {'Pan':[-1,0,1],'Tilt':[-1,0,1]}
    if common or separate:
        p.warp('Common',[rear] if separate else [rear,*SIDES],rect,(2,2),{'Pan':[-1,0,1]},
               lambda a,b,Pan:(a+common*scale*Pan,b))
    if not late:
        bind(p,ears,layout,'Pan')
    p.warp('Rear',[rear],rect,(6,6),axes,lambda a,b,Pan,Tilt:(a+3*scale*Pan,b-2*scale*Tilt))
    for n in SIDES:
        def orbit(a,b,Pan,Tilt):
            x,y=ears.ear(n).project(a*density,b*density,Pan,Tilt)
            return x/density,y/density
        p.warp('Orbit'+n,[n],rect,(8,8),axes,orbit)
    if late:
        bind(p,ears,layout,'Pan')
    before = deepcopy(p.spec['controls'])
    p.warp('HairPhysics',[rear],rect,(2,2),{'Swing':[-1,0,1]},
           lambda a,b,Swing:(a+scale*Swing,b))
    assert p.spec['controls'][:-1] == before
    validate(p.spec,layout)
    return p,ears


class ScalpTest(unittest.TestCase):
    def test_mirrored_local_follow_and_tip(self):
        for scale in (.4,1.,2.75):
            for locks in ((),('one',),('one','two')):
                p,ears=make(scale,locks=locks)
                self.assertFalse(p.spec['clips'])
                self.assertGreater(p.scalp.bound['Rear'],0)
                for layer,side in SIDES.items():
                    e=ears.ear(layer)
                    anchor=[e.frame.cx-side*e.radius,e.anchors[1][1]]
                    motion=field(p.spec,{'Pan':np.array([0,.5*side,side]),'Tilt':np.array([0.,.3,1.])},
                                 [layer,'nape'])
                    tip=[anchor[0],73+550*scale]
                    base=motion('nape',[anchor,tip])
                    ear=motion(layer,[anchor])
                    np.testing.assert_allclose(base[0],[anchor,tip],atol=1e-5)
                    np.testing.assert_allclose(base[-1,1]-tip,[3*scale*side,-2*scale],atol=1e-5)
                    self.assertLess(np.linalg.norm(ear[-1,0]-base[-1,0]),scale*6)

    def test_order_common_parent_and_tagged_layer(self):
        early,_=make()
        late,_=make(late=True)
        self.assertEqual(early.spec,late.spec)
        dense,_=make(density=2)
        self.assertEqual(early.spec['controls'],dense.spec['controls'])
        moved,_=make(common=8)
        self.assertEqual(early.spec['controls'][0],moved.spec['controls'][1])
        tagged,_=make(rear='Strands',tagged=True)
        self.assertEqual(early.spec['controls'][0]['forms'],tagged.spec['controls'][0]['forms'])

    def test_no_guessing_an_incompatible_or_unrelated_layer(self):
        p,_=make(separate=True,common=4)
        self.assertIn('Rear',p.scalp.skipped)
        self.assertFalse(p.scalp.bound)
        q,_=make(rear='Shoulders')
        self.assertFalse(q.scalp.bound)
        self.assertEqual(q.spec['controls'][0]['cols'],6)
