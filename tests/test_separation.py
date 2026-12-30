"""Local tests without using an illustration or any previous experiment."""
import unittest
from tempfile import TemporaryDirectory
from pathlib import Path
from PIL import Image
from turnrig.cutout import lift, run
from turnrig.material import transfer
from turnrig.underpaint import crossed_surface
import cv2 as cv
import numpy as np
from turnrig.junctions import infer_order, infer_support
from turnrig.visibility import clip_stack, single_clips, place, pose_rgba, sweep
from turnrig.continuation import reconnect
from turnrig.aperture import openings


class Edges(unittest.TestCase):
    def setUp(self):
        self.lab = a = np.zeros((80,120),np.int32)
        a[20:61,10:110] = 71
        a[10:72,46:70] = 4

    def test_scale_and_vote(self):
        for lab, radius in ((self.lab,6), (self.lab[::-1].T,7),
                            (np.repeat(np.repeat(self.lab,2,0),2,1),14)):
            d = infer_order(lab,radius=radius)
            self.assertEqual(d['edges'],[dict(front=4,behind=71,sites=list(range(4)),repeated=True)])
            self.assertFalse(d['conflicts'])

    def test_woven(self):
        other = self.lab.copy()
        other[20:61,10:110] = 71
        r = infer_order(np.vstack([self.lab,other]))
        self.assertFalse(r['edges'])
        self.assertEqual(len(r['conflicts']),2)

    def test_cycle_and_crop(self):
        map2 = lambda a,b: np.where(self.lab==71,b,np.where(self.lab==4,a,0))
        r = infer_order(np.vstack([map2(3,2),map2(2,8),map2(8,3)]))
        self.assertEqual(len(r['conflicts']),3)
        self.assertFalse(r['edges'])
        self.assertFalse(infer_order(self.lab[19:63])['edges'])

    def test_support(self):
        lab = self.lab
        s = infer_support(lab==71,lab==4,reach=15)
        self.assertEqual(s['bridge'].sum(),41*24)
        self.assertFalse(s['bridge'][:20].any())
        self.assertFalse((s['bridge'] & s['review']).any())
        self.assertTrue(infer_support(lab==71,lab==4,reach=10)['review'].any())
        self.assertFalse(infer_support(lab==71,lab==4,reach=10)['bridge'].any())
        stop = np.zeros_like(lab,bool)
        stop[:,59] = True
        self.assertFalse(infer_support(lab==71,lab==4,reach=15,stop=stop)['bridge'].any())

    def test_input(self):
        self.assertRaises(ValueError,infer_order,self.lab.astype(float))
        self.assertRaises(ValueError,infer_order,self.lab[:1])
        self.assertRaises(ValueError,infer_support,self.lab==4,self.lab>0,reach=10)


class Aperture(unittest.TestCase):
    def setUp(self):
        self.m = m = np.zeros((112,150),'uint8')
        m[13:99,29:121] = 255
        self.disk = m.copy()
        cv.circle(self.disk,(72,53),19,0,-1,cv.LINE_AA)

    def case(self, gradient):
        y,x = np.indices(self.m.shape)
        base = np.stack([70+x*gradient,190-y*gradient,100+0*x],2)
        return np.rint(base+(np.array([232,227,238])-base)*self.disk[:,:,None]/255).astype('uint8')

    def test_varying(self):
        d = openings(self.case(1),self.m,255-self.m)
        self.assertEqual(d['islands'][0]['status'],'open')
        self.assertLess(np.abs(d['coverage'].astype(float)-self.disk).sum()/255,4)
        np.testing.assert_array_equal(d['coverage'][self.m==0],0)

    def test_unidentifiable(self):
        img = self.case(0)
        d = openings(img,self.m,255-self.m)
        self.assertEqual(d['islands'][0]['status'],'review')
        np.testing.assert_array_equal(d['coverage'],self.m)
        self.assertEqual(d['proposal'][53,72],0)
        lock = np.zeros_like(self.m)
        lock[53,72] = 1
        veto = openings(img,self.m,255-self.m,protect=lock)
        np.testing.assert_array_equal(veto['proposal'],self.m)

    def test_donor_boundaries(self):
        m = self.m
        img = self.case(1)
        self.assertRaises(ValueError,openings,img,m,m)
        outside = 255-m
        outside[10:] = 0
        d = openings(img,m,outside)
        np.testing.assert_array_equal(d['coverage'],m)
        already = openings(img,self.disk,255-m)
        np.testing.assert_array_equal(already['proposal'],self.disk)


class Lines(unittest.TestCase):
    def setUp(self):
        self.g = g = np.zeros((104,144),'uint8')
        g[18:86,54:85] = 255
        self.bg = np.full((*g.shape,3),203,'uint8')

    def test_both_ends_no_oracle(self):
        rgb,g = self.bg,self.g
        cv.line(rgb,(6,38),(139,64),(35,33,34),4,cv.LINE_AA)
        flat = rgb.copy()
        flat[g>0] = 0
        r = reconnect(flat,g)
        self.assertEqual(len(r['pairs']),1)
        self.assertEqual(r['pairs'][0]['status'],'join')
        self.assertLess(np.abs(r['rgb'].astype('i2')-rgb)[g>0].mean(),5)
        np.testing.assert_array_equal(r['rgb'][g==0],rgb[g==0])
        noisy = flat.copy()
        noisy[g>0] = np.random.default_rng(4).integers(0,256,noisy[g>0].shape)
        repeat = reconnect(noisy,g)
        for key in ('rgb','ink','applied'):
            np.testing.assert_array_equal(r[key],repeat[key])
        self.assertEqual(r['pairs'],repeat['pairs'])

    def test_stop_and_counterexample(self):
        a,g = self.bg,self.g
        a[48:54] = (35,33,34)
        b = a.copy()
        b[48:54,61:68] = 203
        # A visible pair can hide either a stroke or a deliberate break.
        np.testing.assert_array_equal(reconnect(a,g)['rgb'],reconnect(b,g)['rgb'])
        b[48:54,85:] = (195,35,84)
        self.assertEqual(reconnect(b,g)['pairs'][0]['status'],'separate')
        self.assertFalse(reconnect(b,g)['applied'].any())

    def test_no_through_protected_and_parallel(self):
        a,g = self.bg,self.g
        a[32:37] = (15,32,87)
        a[63:67] = (43,71,22)
        r = reconnect(a,g)
        self.assertEqual([p['status'] for p in r['pairs']].count('join'),2)
        g[28:42,69:72] = 0
        a[28:42,69:72] = 200
        keep = reconnect(a,g)
        np.testing.assert_array_equal(keep['rgb'][g==0],a[g==0])
        self.assertFalse(keep['applied'][33].any())

    def test_no_invalid_observations(self):
        self.assertRaises(ValueError,reconnect,self.bg,self.g,ink=self.g)
        self.assertRaises(ValueError,reconnect,self.bg,self.g,samples=self.g)
        self.assertRaises(ValueError,reconnect,self.bg,self.g//2)


class Motion(unittest.TestCase):
    def setUp(self):
        self.a = np.full((25,45),255,'uint8')
        self.v = np.zeros_like(self.a)
        self.v[:,8:18] = 255

    def test_covariance(self):
        v,a = self.v,self.a
        d = sweep(a,255-v,dict(v=v),dict(restored=dict(v=np.eye(3)),
                  plus=dict(v=[[1,0,3],[0,1,0]]),removed=dict(v=None)),withdraw=['removed'])
        self.assertEqual([s['missing'] for s in d['poses']],[0,75,250])
        self.assertEqual(d['missing'].sum(),75)
        self.assertEqual(d['inspectMissing'].sum(),250)
        self.assertTrue(np.all(d['first'][:,8:11]==2))
        self.assertRaises(ValueError,sweep,a,a,dict(v=v),{'s':{}})

    def test_multi_cover(self):
        a,v = self.a,self.v
        r = sweep(a,a,dict(one=v,two=v),{'k':dict(one=None,two=v),'both':dict(one=None,two=None)})
        self.assertEqual([p['exposed'] for p in r['poses']],[0,250])
        self.assertFalse(r['missing'].any())
        soft = np.full_like(v,128)
        posed = clip_stack(dict(a=soft,b=soft,c=a),dict(c=['a','b']))
        np.testing.assert_array_equal(posed['c'],192)

    def test_partial_clip_and_colour(self):
        # Only the blue tap is a shadow. A half-texel shift must leave pure red.
        a = np.array([[[255,0,0,255],[0,0,255,255]]],dtype='uint8')
        t = [[1,0,.5],[0,1,0]]
        m = np.array([[0,255]],dtype='uint8')
        result = pose_rgba(a,t,m.shape,receivers=[m*0],scope=m)
        self.assertEqual(result[0,1].tolist(),[255,0,0,128])
        self.assertEqual(pose_rgba(a,t,m.shape)[0,1].tolist(),[128,0,128,255])
        np.testing.assert_array_equal(clip_stack({'a':m*0,'b':m+np.uint8(0)},dict(b=['a']),
                                      scopes={'b':255-m})['b'],m)

    def test_binding_edges(self):
        self.assertEqual(single_clips(['a','b'],{'b':['a']}),{'b':'a'})
        for bad in ({'b':['b']},{'a':['b']},{'b':['a','a']},{'b':['a'],'c':['b']},{'c':['a','b']}):
            self.assertRaises(ValueError,single_clips,['a','b','c'],bad)
        self.assertRaises(ValueError,place,self.a,np.zeros((3,3)),self.v.shape)
        self.assertRaises(ValueError,clip_stack,{'x':self.a},{'y':['x']})
        self.assertRaises(ValueError,pose_rgba,self.a,np.eye(3),self.a.shape)


class Integration(unittest.TestCase):
    def test_unanswered_island(self):
        src = np.zeros((20,26,3),'uint8')
        src[:,:9] = (100,123,41)
        repair = np.zeros(src.shape[:2],'uint8')
        repair[2:18,4:16] = 255
        repair[5:10,20:25] = 255
        samples = np.zeros_like(repair)
        samples[:,:4] = 255
        for refine in (True, False):
            filled,pending = transfer(src,repair,samples,refine=refine)
            self.assertEqual(pending.sum(),25)
            self.assertTrue(pending[6,21])
            np.testing.assert_array_equal(filled[5,8],(100,123,41))
            np.testing.assert_array_equal(filled[repair==0],src[repair==0])
        images,report = lift(src,repair,samples)
        self.assertEqual(report['unreached'],25)
        self.assertEqual(images['unreached'][7,22],255)

    def test_estimator_ignores_hidden_rgb(self):
        y,x = np.indices((64,69))
        truth = np.stack((130+y-x,20+x,110+y),axis=2).astype('uint8')
        gap = np.zeros(x.shape,'uint8')
        gap[17:43,12:55] = 255
        bad = truth.copy()
        bad[gap>0] = 255
        for mode in (False, True):
            first,_=transfer(bad,gap,refine=mode)
            second,_=transfer(truth,gap,refine=mode)
            np.testing.assert_array_equal(first,second)
        actual,_ = crossed_surface(bad,255-gap,gap)
        np.testing.assert_array_equal(actual,truth)
        self.assertRaises(ValueError,crossed_surface,bad,gap,gap)
        gap[:,:4] = 255
        self.assertRaises(ValueError,crossed_surface,bad,255-gap,gap)

    def test_material_isolation(self):
        y,x=np.indices((51,63))
        src=np.stack((x+y,x*4,y*5),2).astype('uint8')
        anchors=np.full(x.shape,255,'uint8')
        gap=np.zeros_like(anchors)
        gap[22:35,10:29]=255
        anchors[(gap>0)|(x==30)]=0
        poison=src.copy()
        poison[x>30]=206
        for fn in (lambda im:reconnect(im,gap,samples=anchors)['rgb'],
                   lambda im:transfer(im,gap,anchors,refine=True)[0]):
            np.testing.assert_array_equal(fn(src)[gap>0],fn(poison)[gap>0])

    def test_repeat_needs_two_flanks(self):
        y,x=np.indices((136,264))
        mask=np.zeros(x.shape,'uint8')
        mask[48:88,125:140]=255
        source=np.full((*x.shape,3),194,'uint8')
        source[(abs(y-68)<4)&(abs((x-132+16)%32-16)>4)]=(14,17,90)
        obs=source.copy()
        obs[mask>0]=0
        answer=reconnect(obs,mask)
        self.assertEqual(answer['pairs'][0]['reason'],'repeated-break')
        self.assertGreater(answer['rgb'][68,132,0],175)
        obs[(x>=140)&(abs(y-68)<4)]=(14,17,90)
        self.assertFalse(any('repeat' in p for p in reconnect(obs,mask)['pairs']))

    def test_ambiguous_release_is_opt_in(self):
        o=Aperture()
        o.setUp()
        source=o.case(0)
        images,report=lift(source,o.m,255-o.m,release='field')
        self.assertEqual(report['released'],[])
        self.assertEqual(images['foreground'][53,72,3],255)
        images,report=lift(source,o.m,255-o.m,release=[1])
        self.assertEqual(images['foreground'][53,72,3],0)
        self.assertEqual(images['error'].max(),0)
        self.assertRaises(ValueError,lift,source,o.m,255-o.m,release=[8])
        self.assertRaises(ValueError,lift,source,o.m,255-o.m,refine=True,fallback=source)

    def test_example_and_reentry(self):
        from tools.cutout_example import make
        with TemporaryDirectory() as d:
            example = Path(d)/'example'
            make(example)
            folder=example/'buckle'
            for a,b in [('pose000','pose003'),('pose000','assembled')]:
                with Image.open(folder/'result'/(a+'.png')) as x, Image.open(folder/'result'/(b+'.png')) as y:
                    np.testing.assert_array_equal(x.convert('RGB'),y.convert('RGB'))
            self.assertRaises(FileExistsError,run,folder/'job.json',folder/'result')


if __name__ == '__main__':
    unittest.main()
