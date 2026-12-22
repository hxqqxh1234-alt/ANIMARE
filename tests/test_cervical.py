"""Dimensionless production regressions with synthetic contour pairs."""
import unittest
from PIL import Image,ImageDraw
from turnrig.articulation import Ears
from turnrig.cervical import Neck
from turnrig.model import Plan,validate
from test_articulation import specimen

class CervicalTest(unittest.TestCase):
    def test_uniform_scale_and_pitch(self):
        data,l=specimen()
        n=Neck.fit(Ears.fit(data,l),data,l)
        for scale,tx,ty in ((.5,11,-34),(1.8,120,63),(3.25,0,0)):
            d,l=specimen(scale,tx,ty)
            joint=Neck.fit(Ears.fit(d,l),d,l)
            for x in (248,275,300,344):
                for y in (378,392,433,470,495):
                    for a in (-30,-7,0,13,30):
                        u,v=n.point(x,y,a,-a)
                        p,q=joint.point(tx+scale*x,ty+scale*y,a,-a)
                        self.assertAlmostEqual(p,tx+scale*u)
                        self.assertAlmostEqual(q,ty+scale*v)

    def test_registered_directory_and_missing_views(self):
        from turnrig.cervical import calibrate
        from pathlib import Path
        from tempfile import TemporaryDirectory
        data,l=specimen()
        l['canvas']=dict(width=600,height=600)
        with TemporaryDirectory() as t:
            folder=Path(t)
            mask=folder/'neutral.png'
            ears,joint=calibrate(data,l,mask,folder)
            self.assertEqual(ears,Ears.fit(data,l))
            self.assertFalse(joint.samples)
            Image.new('L',(110,135),255).save(mask)
            im=Image.new('RGB',(600,600),'navy')
            ImageDraw.Draw(im).polygon([(239,378),(339,378),(346,484),(254,484)],fill='ivory')
            im.save(folder/'R15.png')
            im.resize((150,150)).save(folder/'L15.png')
            _,joint=calibrate(data,l,mask,folder)
            self.assertEqual([obs.yaw for obs in joint.samples],[15.])

    def test_collar_and_no_paint(self):
        data,l=specimen()
        eyes=Ears.fit(data,l)
        img=Image.new('RGB',(600,600),'gray')
        joint=Neck.fit(eyes,data,l,None,{-30:img,30:img})
        self.assertEqual(joint.samples,())
        for a in (-30,0,30):
            for y in (joint.base,joint.base+12):
                self.assertEqual(joint.point(280,y,a,a),(280,y))
                self.assertEqual(joint.roll(290,y,a),(290,y))
        self.assertLess(joint.point(joint.cx,joint.top,-30,0)[0],joint.cx)
        self.assertLess(joint.point(joint.cx,joint.top,0,30)[1],joint.top)

    def test_asymmetric_soft_edges(self):
        data,l=specimen()
        ears=Ears.fit(data,l)
        m=Image.new('L',(110,135))
        ImageDraw.Draw(m).rectangle((5,1,104,130),fill=255)
        for colour,back in [('navy','ivory'),('lavender','black')]:
            im=Image.new('RGB',(600,600),back)
            ImageDraw.Draw(im).polygon([(239,378),(339,378),(346,484),(254,484)],fill=colour)
            for y in (427,443,457):
                ImageDraw.Draw(im).line((130,y,400,y),fill=back)
            joint=Neck.fit(ears,data,l,m,{-30:im,30:im})
            self.assertEqual(len(joint.samples),2)
            self.assertGreater(joint.samples[1].slope,joint.samples[0].slope)
            self.assertLess(joint.point(250,430,30,0)[0],250)
            self.assertLess(joint.point(349,430,-30,0)[0],349)

    def test_warp_jacobians(self):
        data,l=specimen()
        n=Neck.fit(Ears.fit(data,l),data,l)
        plan=Plan('Test')
        for k in ('X','Y','Z'):
            plan.param(k,-30,30)
        n.bind(plan,['neck'],'X','Y','Z')
        l.update(format='psd2live-layout',version=1)
        self.assertGreater(min(validate(plan.spec,l)['minimum_area_ratio'].values()),.25)

    def test_unobserved_and_confirmed_far(self):
        data,l=specimen()
        for layer in ['ear_R','ear_L']:
            self.assertTrue(all(a==1. for _,a in Ears.fit(data,l).visibility(layer)))
        sparse=Ears.fit({'F00':data['F00']},l)
        for layer,d in [('ear_R',1),('ear_L',-1)]:
            track=sparse.visibility(layer)
            self.assertTrue(all(a==1. for k,a in track if k*d>=0))
            self.assertGreater(len([k for k,a in track if 0<a<1]),2)
            self.assertTrue(all(a==0. for k,a in track if k*d==-30))

    def test_yaw_and_pullback_prior(self):
        data,l=specimen()
        data={'F00':data['F00']}
        n=Neck.fit(Ears.fit(data,l),data,l)
        for a in (-30,-15,15,30):
            self.assertNotEqual(n.point(n.cx,n.top,a,0)[0],n.cx)
            x0=n.point(n.cx,n.top,a,0)[0]
            x1=n.point(n.cx,n.top,a,20)[0]
            self.assertLess(abs(x1-x0)/n.width,.012)

if __name__=='__main__':unittest.main()
