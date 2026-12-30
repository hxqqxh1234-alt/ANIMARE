import unittest
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import numpy as np
from PIL import Image
from tools.review_motion import compare, run


def shift(x):
    return [[1,0,x],[0,1,0]]


class MotionComparison(unittest.TestCase):
    def setUp(self):
        self.paper=np.full((31,52,3),100,'uint8')
        self.mark=self.paper.copy()
        self.mark[15,26:29]=(50,0,90)
        self.piece=np.zeros((31,52,4),'uint8')
        self.piece[10:23,22:30]=(40,65,155,255)
        self.source=self.paper.copy()
        self.source[10:23,22:30]=self.piece[10:23,22:30,:3]
        self.a=(self.paper,self.piece)
        self.b=(self.mark,self.piece)
        self.states={'left':shift(-3),'right':shift(3),'again':shift(0),'off':None}

    def test_opposite_and_return(self):
        saved={}
        d=compare(self.source,self.a,self.b,self.states,save=saved.__setitem__)
        # Amounts are computed by inspection of whole pixel coordinates.
        self.assertEqual(d['focus'],['left'])
        self.assertEqual([r['increase']['total'] for r in d['poses']],[0,200,0,0,300])
        self.assertEqual(d['motion']['nonzero'],2)
        self.assertEqual(d['inspection']['nonzero'],3)
        self.assertEqual(d['neutral']['a']['peak'],0)
        self.assertEqual(d['neutral']['b']['peak'],0)
        np.testing.assert_array_equal(saved['003-b'],self.source)
        np.testing.assert_array_equal(saved['004-b'],self.mark)
        self.assertEqual(compare(self.source,self.a,self.b,self.states,withdraw=['left'])['focus'],[])

    def test_open_and_insert(self):
        fill=self.piece.copy()
        clear=fill.copy()
        clear[15,26:29]=0
        fill[15,26:29]=[100,100,100,255]
        result=compare(self.source,(self.paper,clear),(self.paper,fill),self.states)
        self.assertEqual(result['poses'][0]['difference']['peak'],0)
        self.assertEqual(result['poses'][-1]['difference']['total'],0)
        self.assertEqual(result['focus'],[])
        self.assertGreater(result['neutral']['b']['peak'],0)
        self.assertEqual(result['neutral']['a'],result['neutral']['b'])
        # On a constant backing the two explanations also match after
        # movement. A stripe beneath the moving opening disambiguates them.
        stripe=self.paper.copy()
        stripe[15,23:26]=[10,20,100]
        moved=compare(self.source,(stripe,clear),(stripe,fill),self.states)
        self.assertEqual(moved['focus'],['left'])
        self.assertEqual(moved['motion']['above8'],3)

    def test_no_false_ranking_for_static_error(self):
        unchanged=self.mark.copy()
        unchanged[15,26:29]=100
        unchanged[2,6]=0
        report=compare(self.source,self.a,(unchanged,self.piece),self.states)
        self.assertEqual(report['neutral']['b']['nonzero'],1)
        self.assertEqual(report['focus'],[])

    def test_shared_order_and_offset(self):
        # A cover outside the crop at rest moves over the disputed strip.
        upper=np.full((1,4,4),255,'u1')
        lower=np.full((1,1,4),255,'u1')
        ctx=[dict(rgba=lower,side='below',offset=[26,15]),
             dict(rgba=upper,side='above',offset=[-5,15],states={'left':shift(31)})]
        z=compare(self.source,self.a,self.b,self.states,context=ctx)
        self.assertEqual(z['focus'],[])
        self.assertEqual(z['neutral']['a']['peak'],0)
        self.assertEqual(z['inspection']['nonzero'],2)
        with self.assertRaises(ValueError):
            compare(self.source,self.a,self.b,self.states,context=ctx[::-1])
        with self.assertRaises(ValueError):
            compare(self.source,self.a,self.b,self.states,
                    context=[dict(rgba=lower,side='below',states={'mismatch':None})])

    def test_layer_above_is_not_backing(self):
        overlay=np.full((1,3,4),255,'u1')
        real=self.source.copy()
        real[15,26:29]=255
        d=compare(real,self.a,self.b,self.states)
        self.assertEqual(d['neutral']['a']['above8'],3)
        high=dict(side='above',rgba=overlay,offset=[26,15])
        d=compare(real,self.a,self.b,self.states,context=[high])
        self.assertEqual(d['neutral']['a']['peak'],0)
        self.assertEqual(d['inspection']['nonzero'],0)
        high['states']={'left':None}
        d=compare(real,self.a,self.b,self.states,context=[high])
        self.assertEqual(d['focus'],[])
        self.assertEqual(d['inspection']['nonzero'],2)

    def test_reject_wrong_inputs(self):
        for invalid in [{},{'rest':None},{'t':[[0]*3]*2}]:
            with self.assertRaises(ValueError):
                compare(self.source,self.a,self.b,invalid)
        with self.assertRaises(ValueError):
            compare(self.source,self.a,(self.mark,self.paper),self.states)
        with self.assertRaises(ValueError):
            compare(self.source,self.a,self.b,self.states,withdraw=['absent'])

    def test_run_and_preserve(self):
        with TemporaryDirectory() as tmp:
            d=Path(tmp)
            for k in ['paper','mark','piece','source']:
                Image.fromarray(getattr(self,k)).save(d/(k+'.png'))
            j=d/'job.json'
            j.write_text(json.dumps(dict(source='source.png',states=self.states)))
            def go():
                return run(j,d/'diff',a=(d/'paper.png',d/'piece.png'),b=(d/'mark.png',d/'piece.png'))
            r=go()
            self.assertEqual(r['focus'],['left'])
            self.assertEqual(len(r['inputs']),6)
            self.assertTrue((d/'diff/001-difference.png').is_file())
            with self.assertRaises(FileExistsError):
                go()
            ctx=d/'ctx.json'
            ctx.write_text(json.dumps([dict(side='above',image='piece.png')]))
            r=run(j,d/'more',a=(d/'paper.png',d/'piece.png'),b=(d/'mark.png',d/'piece.png'),context=ctx)
            self.assertIn('shared-0',r['inputs'])
            self.assertFalse(r['focus'])
            ctx.write_text(json.dumps([dict(side='above',image='..')]))
            with self.assertRaises(ValueError):
                run(j,d/'unsafe',a=(d/'paper.png',d/'piece.png'),b=(d/'mark.png',d/'piece.png'),context=ctx)
            self.assertFalse((d/'unsafe').exists())
