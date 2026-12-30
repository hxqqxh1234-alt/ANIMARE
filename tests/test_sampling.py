"""Source permissions and cutout integration on synthetic, registered pixels."""
import hashlib
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

import cv2 as cv
import numpy as np
from PIL import Image

from tools.review_openings import prepare
from turnrig.cutout import lift, run
from turnrig.material import transfer
from turnrig.model import read_json, write_json
from turnrig.sampling import permit, assert_samples


class Permissions(unittest.TestCase):
    def setUp(self):
        self.zero = np.zeros((5,9),'uint8')
        self.full = 255-self.zero
        self.rgba = np.full((5,9,4),(90,110,130,255),'uint8')

    def test_rejection_counts_and_veto_scope(self):
        source = self.rgba.copy()
        layer = self.rgba.copy()
        allowed = self.full.copy()
        surface = self.full.copy()
        forbidden = self.zero.copy()
        above = self.zero.copy()
        repair = self.zero.copy()
        allowed[1,0] = 0
        source[1,1,3] = 254
        layer[1,2,3] = 1
        layer[1,3,1] += 1
        above[1,4:6] = [1,255]
        surface[1,6] = 0
        forbidden[1,7] = 255
        repair[3,2:4] = 255
        forbidden[3,2] = 255  # May paint here, may never observe here.
        surface[3,3] = 0
        layer[3,2:4,3] = 0
        p = permit(source,layer,above,allowed,forbidden,repair,surface=surface)
        expected = self.full.copy()
        expected[1,:8] = expected[3,2:4] = 0
        np.testing.assert_array_equal(p['samples'],expected)
        np.testing.assert_array_equal(p['pending'],repair & ~surface)
        r = p['report']
        self.assertEqual(r['status'],'manual')
        self.assertEqual((r['allowed'],r['repair'],r['pending'],r['outsideSurface']),(44,2,1,1))
        self.assertEqual(r['rejected'],dict(repair=2,outsideSurface=1,forbidden=1,
            sourceAlpha=1,layerAlpha=1,covered=2,differentRGB=1,disconnected=0))
        self.assertEqual(r['allowed'],sum(r['rejected'].values())+r['samples'])
        self.assertEqual(assert_samples(p,expected),35)
        for y,x in np.argwhere(expected==0):
            bad = self.zero.copy()
            bad[y,x] = 255
            self.assertRaisesRegex(ValueError,'outside permission',assert_samples,p,bad)

    def test_only_connected_supported_targets(self):
        allowed = self.zero.copy()
        repair = self.zero.copy()
        allowed[2,0] = allowed[2,6] = allowed[3,7] = 255
        repair[2,1] = repair[2,5] = repair[4,8] = 255
        p = permit(self.rgba,self.rgba,self.zero,allowed,self.zero,repair)
        r = p['report']
        self.assertEqual((r['liveComponents'],r['emptyComponents']),(2,1))
        self.assertEqual(r['rejected']['disconnected'],1)
        self.assertEqual(p['samples'][3,7],0)  # A diagonal cannot bridge a gap.
        self.assertEqual(p['pending'][4,8],255)
        target = self.zero.copy()
        target[2,1] = 255
        claim = self.zero.copy()
        claim[2,0] = 255
        self.assertEqual(assert_samples(p,claim,for_repair=target),1)
        self.assertRaises(ValueError,assert_samples,p,p['samples'],for_repair=target)
        self.assertRaises(ValueError,assert_samples,p,claim,for_repair=p['pending'])
        target[2,5] = 255
        self.assertRaises(ValueError,assert_samples,p,claim,for_repair=target)

    def test_no_request_and_invalid_inputs(self):
        args = [self.rgba,self.rgba,self.zero,self.full,self.zero,self.zero]
        p = permit(*args)
        self.assertEqual(p['report']['status'],'no-repair')
        self.assertFalse(p['samples'].any())
        for i,bad in [(0,self.rgba[:,:,:3]),(1,self.rgba.astype(float)),(1,self.rgba[:-1]),
                      (2,self.rgba),(2,self.zero.astype(bool)),(3,self.full//2),
                      (4,self.full[:2]),(5,self.full//3)]:
            self.assertRaises(ValueError,permit,*args[:i],bad,*args[i+1:])
        self.assertRaises(ValueError,permit,*args,surface=self.full//2)
        self.assertRaises(ValueError,assert_samples,p,self.full//2)
        self.assertRaises(ValueError,assert_samples,p,self.full[:2])


class Cutout(unittest.TestCase):
    def setUp(self):
        y,x = np.indices((64,96))
        self.paper = np.stack((55+x,135+y,55+x+y),2).astype('uint8')
        self.zero = np.zeros(x.shape,'uint8')
        self.full = 255-self.zero
        self.front = self.zero.copy()
        self.front[12:52,40:56] = 255
        self.rgb = self.paper.copy()
        self.rgb[30:35] = (15,30,50)
        self.rgb[self.front>0] = (207,65,23)
        self.layer = np.dstack((self.rgb,self.full))
        self.samples = self.full.copy()
        self.samples[15:23,37:40] = 0  # Explicitly a different material.
        self.ban = self.zero.copy()
        self.ban[39:46,56:60] = 255
        self.above = self.zero.copy()
        self.above[20:26,56:58] = 1
        self.layer[23:26,37:40,3] = 254
        self.layer[38:40,37:40,0] = 233
        self.surface = self.full.copy()
        self.surface[2:6,5:10] = 0
        self.options = dict(layer=self.layer,above=self.above,forbidden=self.ban,surface=self.surface)

    def test_poison_does_not_reach_transfer_or_strokes(self):
        expected = self.samples & ~self.front & ~self.ban & self.surface
        expected[self.above>0] = 0
        expected[23:26,37:40] = expected[38:40,37:40] = 0
        poison = self.rgb.copy()
        poison[expected==0] = (255,0,255)
        gap = self.front>0
        for refine in (False,True):
            a,r = lift(self.rgb,self.front,self.samples,refine=refine,**self.options)
            b,q = lift(poison,self.front,self.samples,refine=refine,**self.options)
            np.testing.assert_array_equal(a['observed'],expected)
            np.testing.assert_array_equal(b['observed'],expected)
            self.assertEqual(r['sampling'],q['sampling'])
            self.assertEqual(r['sampling']['status'],'ok')
            ground,pending = transfer(self.rgb,self.front,expected,refine=refine)
            self.assertFalse(pending.any())
            np.testing.assert_array_equal(a['direction'],ground)
            self.assertTrue(r['strokes']['decisions'])
            self.assertEqual(r['strokes'],q['strokes'])
            for key in ('receiver','alternative','noStroke','direction'):
                np.testing.assert_array_equal(a[key][gap],b[key][gap])
                np.testing.assert_array_equal(b[key][~gap],poison[~gap])
            np.testing.assert_array_equal(b['receiver'][32,41],(15,30,50))
            np.testing.assert_array_equal(b['assembled'],poison)

    def test_crossed_field_rejects_wrong_material_even_when_layer_matches(self):
        source = self.paper.copy()
        source[self.front>0] = (209,47,21)
        changed = source.copy()
        changed[self.samples==0] = (1,245,228)
        changed[self.ban>0] = (245,1,228)
        for rgb in (source,changed):
            layer = np.dstack((rgb,self.full))
            a,r = lift(rgb,self.front,self.samples,layer=layer,above=self.zero,forbidden=self.ban)
            self.assertTrue(r['usedSurface'])
            np.testing.assert_array_equal(a['observed'],self.samples & ~self.ban & ~self.front)
            np.testing.assert_array_equal(a['receiver'][self.front>0],self.paper[self.front>0])

    def test_outside_surface_cannot_bridge_to_empty_component(self):
        self.surface[:,47] = 0
        left = self.samples.copy()
        left[:,47:] = 0
        a,r = lift(self.rgb,self.front,left,**self.options)
        expected = self.front.copy()
        expected[:,:47] = 0
        np.testing.assert_array_equal(a['unreached'],expected)
        self.assertEqual(r['sampling']['pending'],r['unreached'])
        self.assertEqual((r['unreached'],r['sampling']['outsideSurface']),(360,40))
        self.assertEqual(r['sampling']['emptyComponents'],1)
        self.assertEqual(r['sampling']['status'],'manual')
        for key in ('receiver','alternative','direction'):
            np.testing.assert_array_equal(a[key][expected>0],self.rgb[expected>0])
        self.assertRaisesRegex(ValueError,'disconnected',lift,self.rgb,self.front,self.samples,**self.options)

    def test_release_never_promotes_a_new_hole_to_samples(self):
        y,x = np.indices(self.front.shape)
        front = self.zero.copy()
        front[8:56,17:79] = 255
        hole = np.hypot(x-48,y-32)<10
        source = self.paper.copy()
        source[(front>0)&~hole] = (225,22,11)
        a,r = lift(source,front,self.full,layer=np.dstack((source,self.full)),
                   above=self.zero,forbidden=self.zero,release='field')
        self.assertEqual(r['released'],[1])
        self.assertTrue(r['usedSurface'])
        self.assertEqual(r['sampling']['rejected']['covered'],int(hole.sum()))
        np.testing.assert_array_equal(a['selected'][hole],0)
        np.testing.assert_array_equal(a['openingObserved'],255-front)
        np.testing.assert_array_equal(a['observed'],255-front)
        np.testing.assert_array_equal(a['receiver'],self.paper)

    def test_no_bypass_through_external_ink_or_fallback(self):
        args = self.rgb,self.front,self.samples
        self.assertRaises(ValueError,lift,*args,layer=self.layer)
        self.assertRaises(ValueError,lift,*args,surface=self.surface)
        self.assertRaisesRegex(ValueError,'external fallback',lift,*args,fallback=self.rgb,**self.options)
        self.assertRaisesRegex(ValueError,'outside permission',lift,*args,ink=self.ban,**self.options)
        self.ban.fill(255)
        self.assertRaises(ValueError,lift,*args,ink=self.front,**self.options)
        self.assertRaises(ValueError,lift,*args,release=[1],**self.options)

    def test_legacy_job_still_accepts_independent_fallback(self):
        a,r = lift(self.rgb,self.front,255-self.front,fallback=self.paper)
        self.assertNotIn('sampling',r)
        self.assertTrue(r['supplied'])
        np.testing.assert_array_equal(a['observed'],255-self.front)
        self.assertEqual(r['recomposition']['max'],0)

    def save(self,folder):
        inputs = dict(source=self.rgb,front=self.front,samples=self.samples,**self.options)
        job = folder/'job.json'
        spec = dict(origin=[11,-7],states=dict(off=None),withdraw=['off'])
        for name,data in inputs.items():
            spec[name] = name+'.png'
            Image.fromarray(data).save(folder/spec[name])
        write_json(job,spec)
        return job

    def test_cli_records_permissions_and_no_sample_manual_review(self):
        with TemporaryDirectory() as tmp:
            folder = Path(tmp)
            for name in ('checked','manual'):
                if name=='manual':
                    self.ban.fill(255)
                job = self.save(folder)
                dest = folder/name
                cmd = [sys.executable,'-B','-E','-s','-X','utf8','-m','turnrig.cutout',str(job),str(dest)]
                result = subprocess.run(cmd,cwd=Path(__file__).resolve().parents[1],
                                        capture_output=True,text=True,encoding='utf8',check=True)
                report = read_json(dest/'report.json')
                self.assertEqual(report['origin'],[11,-7])
                for key in self.options:
                    self.assertEqual(report['inputs'][key],hashlib.sha256((folder/(key+'.png')).read_bytes()).hexdigest())
                a,r = lift(self.rgb,self.front,self.samples,**self.options)
                self.assertEqual(report['sampling'],r['sampling'])
                for key in ('observed','unreached','receiver'):
                    with Image.open(dest/(key+'.png')) as im:
                        np.testing.assert_array_equal(np.asarray(im),a[key])
                if name=='manual':
                    self.assertIn('Manual repair required',result.stdout)
                    self.assertFalse(a['observed'].any())
                    self.assertEqual(r['sampling']['status'],'manual')
                    np.testing.assert_array_equal(a['unreached'],self.front)
                    np.testing.assert_array_equal(a['receiver'],self.rgb)
                else:
                    self.assertEqual(report['sampling']['status'],'ok')
                    self.assertGreater(report['sampling']['samples'],0)

    def test_job_rejects_silent_conversion_and_incomplete_permissions(self):
        with TemporaryDirectory() as tmp:
            folder = Path(tmp)
            job = self.save(folder)
            dest = folder/'out'
            _,data = cv.imencode('.png',self.layer.astype('uint16')*257)
            (folder/'layer.png').write_bytes(data.tobytes())
            self.assertRaisesRegex(ValueError,'8-bit RGBA',run,job,dest)
            spec = read_json(job)
            del spec['layer']
            write_json(job,spec)
            self.assertRaisesRegex(ValueError,'together',run,job,dest)
            self.assertFalse(dest.exists())

    def test_reviewed_opening_round_trip_preserves_strict_permissions(self):
        self.front[8:56,17:79] = 255
        y,x = np.indices(self.front.shape)
        hole = np.hypot(x-48,y-32)<10
        self.rgb[:] = self.paper
        self.rgb[(self.front>0)&~hole] = (225,22,11)
        self.layer[:,:,:3] = self.rgb
        self.ban[1:3,12:20] = 255
        expected = (~self.front & self.samples & ~self.ban & self.surface)
        with TemporaryDirectory() as tmp:
            folder = Path(tmp)
            job = self.save(folder)
            dest = folder/'review'
            r = prepare(job,dest,points=[[48,32]],lift=True)
            self.assertEqual(r['selected'][0]['reason'],'selected')
            new = read_json(dest/'job.json')
            self.assertEqual(new['release'],[])
            for key in self.options:
                self.assertEqual((dest/new[key]).read_bytes(),(folder/(key+'.png')).read_bytes())
            for key in ('openingObserved','samples','result/observed'):
                with Image.open(dest/(key+'.png')) as im:
                    np.testing.assert_array_equal(np.asarray(im),expected)
            with Image.open(dest/'result/foreground.png') as im:
                self.assertEqual(np.asarray(im)[32,48,3],0)
            self.assertEqual(r['sampling']['samples'],int(np.count_nonzero(expected)))
            self.ban.fill(255)
            self.assertRaisesRegex(ValueError,'manual repair',prepare,self.save(folder),folder/'blocked')


if __name__ == '__main__':
    unittest.main()
