import json
from pathlib import Path
import tempfile
import unittest
import numpy as np
from PIL import Image
from turnrig.ownership import ownership
from tools.review_openings import prepare


class OwnershipTests(unittest.TestCase):
    def setUp(self):
        y,x = np.indices((73,99))
        self.xy = [37,33]
        self.hole = (x-37)**2+(y-33)**2 <= 9**2
        self.other = (x-65)**2+(y-33)**2 <= 5**2
        self.mask = ((x>12)&(x<83)&(y>10)&(y<64)).astype('uint8')*255
        self.samples = 255-self.mask
        self.art = np.full((*x.shape,3), (74,112,80), np.uint8)
        self.art[(self.mask>0)&~(self.hole|self.other)] = (209,169,159)

    def check(self, **kw):
        return ownership(self.art, self.mask, self.samples, **kw)

    def test_prompt_is_local_and_not_implicit(self):
        obs = self.check()
        np.testing.assert_array_equal(obs['selected'], self.mask)
        np.testing.assert_array_equal(obs['samples'], self.samples)
        self.assertEqual(len(obs['suggestions']), 2)
        self.assertFalse(obs['proposal'][self.other].any())
        applied = self.check(points=[self.xy])
        expect = self.mask.copy()
        expect[self.hole] = 0
        np.testing.assert_array_equal(applied['selected'], expect)
        np.testing.assert_array_equal(applied['samples'], 255-expect)
        self.assertEqual(applied['points'][0]['reason'], 'selected')

    def test_veto_whole_patch(self):
        stop = np.zeros_like(self.mask)
        stop[34,36] = 255
        cut = self.check(points=[self.xy],protect=stop)
        np.testing.assert_array_equal(cut['selected'], self.mask)
        self.assertEqual(cut['points'][0]['reason'],'protected')
        self.assertTrue((cut['proposal'][self.hole] == 255).all())

    def test_existing_alpha_and_order(self):
        self.mask[33,43] = 120
        pts = [self.xy,[65,33]]
        a,b = [self.check(points=v) for v in [pts,pts[::-1]]]
        np.testing.assert_array_equal(a['selected'], b['selected'])
        self.assertEqual(a['selected'][33,43], 120)
        self.assertEqual(a['selected'][33,65], 0)

    def test_flat_or_border_rejected(self):
        self.art[:] = 220
        for pt in (self.xy,[13,28]):
            test = self.check(points=[pt])
            self.assertEqual(test['points'][0]['reason'], 'unbounded')
            np.testing.assert_array_equal(test['selected'], self.mask)

    def test_rotated_view(self):
        a = self.check(points=[self.xy])
        r = ownership(*(np.rot90(v) for v in (self.art,self.mask,self.samples)),
                      points=[[33,99-1-37]])
        np.testing.assert_array_equal(np.rot90(a['selected']), r['selected'])

    def test_continuous_ramp_and_barrier(self):
        y,x = np.indices(self.mask.shape)
        ramp = (x>20)&(x<77)&(y>23)&(y<40)
        self.art[:] = (132,147,126)
        self.art[ramp] = np.stack([x[ramp]+46,x[ramp]+63,x[ramp]+26],axis=1)
        self.art[~(self.mask>0)] = (10,10,10)
        before = self.art.copy()
        self.art.setflags(write=False)
        p = self.check(points=[self.xy])
        q = self.check(points=[self.xy],gradient=True)
        self.assertEqual(q['selected'][31,70],0)
        self.assertNotEqual(p['selected'][31,70],0)
        self.assertEqual(q['selected'][18,70],255)
        np.testing.assert_array_equal(p['proposal'], q['proposal'])
        np.testing.assert_array_equal(before,self.art)
        veto = np.zeros_like(self.mask)
        veto[31,70] = 255
        v = self.check(points=[self.xy],gradient=True,protect=veto)
        np.testing.assert_array_equal(v['selected'],self.mask)

    def test_bad_inputs(self):
        for v in [[-1,0],[2,3],[37,33,2],[37.1,33],[99,22],[True,True]]:
            with self.assertRaises(ValueError):
                self.check(points=[v])
        with self.assertRaises(ValueError):
            self.check(points=[self.xy],protect=self.mask)
        with self.assertRaises(ValueError):
            ownership(self.art,self.mask,self.mask)

    def test_new_job_and_handoff(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            inputs = {'source':self.art,'front':self.mask,'samples':self.samples}
            spec = {}
            for k,v in inputs.items():
                spec[k] = k+'.png'
                Image.fromarray(v).save(root/spec[k])
            job = root/'job.json'
            job.write_text(json.dumps(dict(**spec,release='field')),encoding='utf-8')
            out = root/'new'
            a = prepare(job,out,[self.xy],lift=True)
            self.assertEqual(a['previousRelease'],'field')
            self.assertEqual(json.loads((out/'job.json').read_text())['release'], [])
            self.assertEqual((out/'original-front.png').read_bytes(),(root/'front.png').read_bytes())
            with Image.open(out/'result/foreground.png') as im:
                alpha = np.asarray(im)[:,:,3]
                self.assertFalse(alpha[self.hole].any())
                self.assertTrue((alpha[self.other] == 255).all())
            with self.assertRaises(FileExistsError):
                prepare(job,out)
