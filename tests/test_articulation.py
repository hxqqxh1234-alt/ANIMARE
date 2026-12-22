"""No original character resources or editor needed."""
import copy
import math
import unittest
from turnrig.articulation import Ears, Frame

def specimen(scale=1., tx=0., ty=0.):
    def point(x,y):
        return [tx+scale*x,ty+scale*y]
    def rect(name,x,y,w,h):
        return dict(name=name,rect=dict(left=tx+x*scale,top=ty+y*scale,width=w*scale,height=h*scale))
    layout={'layers':[rect('face_base',150,110,300,340),rect('neck',245,378,110,135),
                      rect('ear_R',125,257,66,91),rect('ear_L',409,256,69,93)]}
    front={'eyeL_outer':point(185,266),'eyeR_outer':point(415,265),'chin':point(300,440)}
    data={'F00':front}
    for side,sign in [('L',1),('R',-1)]:
        for k,dist,y in [('top',163,262),('edge',170,288),('lobe',121,341)]:
            front['ear'+side+'_'+k]=point(300-sign*dist,y)
    for label,yaw in [('L30',-30),('L15',-15),('R15',15),('R30',30)]:
        target=data[label]={}
        t=math.radians(yaw)
        for key,(x,y) in front.items():
            if key.startswith('ear'):
                z=scale*(90 if key[3]=='L' else 51)
                target[key]=[x+(scale*300+tx-x)*(1-math.cos(t))+z*math.sin(t),y+scale*5*math.sin(t)]
    return data,layout


class ArticulationTest(unittest.TestCase):
    def test_visible_both_directions(self):
        data,layout=specimen()
        origin=copy.deepcopy(data)
        fit=Ears.fit(data,layout)
        self.assertEqual((fit.right.count,fit.left.count),(12,12))
        self.assertGreater(fit.right.depth,fit.left.depth+25)
        self.assertEqual(origin,data)
        for k in ['ear_R','ear_L']:
            for y in range(260,350,5):
                self.assertEqual(fit.seat(k,156,y,0,(89,-50)),(0.,0.))

    def test_one_and_both_missing(self):
        data,layout=specimen()
        for name,frame in data.items():
            if name!='F00':
                for key in frame:
                    if key.startswith('earR'):
                        frame[key]=None
        one=Ears.fit(data,layout)
        self.assertEqual(one.left.count,0)
        self.assertGreater(one.right.count,0)
        zero=Ears.fit({'F00':data['F00']},layout)
        self.assertEqual(zero.left,one.left)
        for ear in [zero.left,zero.right,one.left,one.right]:
            self.assertGreater(ear.anchor(7.5)[0],0)
            self.assertLess(ear.anchor(-7.5)[0],0)
            self.assertTrue(math.isfinite(ear.anchor(30)[0]))
        no_markers=Ears.fit({'F00':{}},layout)
        self.assertGreater(no_markers.left.depth,0)
        self.assertTrue(no_markers.right.anchors[1][0]<no_markers.left.anchors[1][0])

    def test_absent_edge_does_not_drop_the_other_two(self):
        data,layout=specimen()
        data['R30']['earL_edge']=None
        del data['L15']['earR_edge']
        ears=Ears.fit(data,layout)
        self.assertEqual(ears.left.count,11)
        self.assertEqual(ears.right.count,11)

    def test_supplied_confidence_rejects_outlier(self):
        data,layout=specimen()
        initial=Ears.fit(data,layout)
        data['R30']['earL_edge']=[-500.,-20.,.001]
        low=Ears.fit(data,layout)
        data['R30']['earL_edge']=[-500.,-20.,1.]
        full=Ears.fit(data,layout)
        self.assertLess(abs(low.right.depth-initial.right.depth),abs(full.right.depth-initial.right.depth))
        self.assertLess(abs(full.right.depth-initial.right.depth)/initial.frame.width,.035)
        self.assertEqual(initial.left,full.left)

    def test_scale_translation_and_angle_units(self):
        base=Ears.fit(*specimen())
        for scale in [.25,.7,1.5,3.5,6.]:
            d,l=specimen(scale,-52,81)
            fit=Ears.fit(d,l)
            for key in ['ear_R','ear_L']:
                for theta in [-30,-10,0,7.5,23,30]:
                    for y in (267,311,345):
                        a=base.seat(key,150,y,theta,None)
                        b=fit.seat(key,150*scale-52,y*scale+81,theta,(-608,90))
                        for value,other in zip(a,b):
                            self.assertAlmostEqual(value,other/scale,places=8)
        d,l=specimen()
        a=Ears.fit({'F00':d['F00']},l)
        b=Ears.fit({'F00':d['F00']},l,yaw_limit=1.)
        self.assertEqual(a.right.anchor(15),b.right.anchor(.5))

    def test_medial_contact_and_free_helix(self):
        for w in (.4,1.,2.5):
            ears=Ears.fit(*specimen(w,12,40))
            for ear in [ears.right,ears.left]:
                y=ear.anchors[1][1]
                contact=ear.frame.cx-ear.side*ear.radius
                a=ear.side*ear.frame.yaw_limit
                centre=ear.anchor(a)
                local=ear.residuals[int(a>0)]
                self.assertGreater(math.hypot(*local[1]),.01*w)
                self.assertEqual(ear.offset(contact+ear.side*.18*ear.width,y,a),centre)
                self.assertEqual(ear.offset(contact,y,a),centre)
                for index in (1,2):
                    x,z=ear.anchors[index]
                    v=ear.offset(x,z,a)
                    for j in (0,1):
                        self.assertAlmostEqual(v[j],centre[j]+local[index][j])

    def test_registered_pair_at_pitch_and_yaw(self):
        reference=Ears.fit(*specimen())
        for w,tx,ty in ((.33,-14,66),(1.9,270,-24),(3.4,-6,-210)):
            fit=Ears.fit(*specimen(w,tx,ty))
            for side in ['ear_L','ear_R']:
                e=reference.ear(side)
                x,y=e.anchors[1]
                for a in (-30,-7.5,0,7.5,30):
                    dx,dy=e.offset(x,y,a)
                    self.assertEqual(e.project(x,y,a,0),(x+dx,y+dy))
                    for b in (-30,-15,0,15,30):
                        u,v=e.project(x,y,a,b)
                        p,q=fit.ear(side).project(w*x+tx,w*y+ty,a,b)
                        self.assertAlmostEqual(p,tx+w*u)
                        self.assertAlmostEqual(q,ty+w*v)
                        if b:self.assertNotEqual(v,y+dy)

    def test_legacy_far_ear_pose_is_ignored(self):
        d,l=specimen()
        fit=Ears.fit(d,l)
        for key,sign in [('ear_R',1),('ear_L',-1)]:
            dx=[]
            for yaw in [-30,-15,-7.5,-.01,0,.01,7.5,15,30]:
                answer=fit.seat(key,170,298,yaw,(0,0))
                self.assertEqual(answer,fit.seat(key,170,298,yaw,(sign*90000,-1653)))
                dx.append(answer[0])
            self.assertLess(abs(dx[3]+dx[5])/fit.frame.width,1e-6)
            self.assertLess(dx[2],0)
            self.assertGreater(dx[6],0)
            # Foreshortening can reverse a projected peripheral point at large yaw.
            # This test is deliberately local to the crossing.

    def test_not_using_holdouts_or_filename(self):
        data,layout=specimen()
        fit=Ears.fit(data,layout)
        layout['name']='anything'
        for v in data.values():
            v['hold_pin_elbow']=[321,654]
            v['hold_lobe']=[52,33]
        self.assertEqual(Ears.fit(data,layout),fit)
        with self.assertRaises(ValueError):
            Frame.fit({},{})

if __name__=='__main__':unittest.main()
