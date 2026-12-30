import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
import numpy as np
from tools.exposure_example import make
from turnrig.exposure import inspect, run, relative_poses


class Exposure(unittest.TestCase):
    def setUp(self):
        self.lab = np.zeros((90,128),np.uint16)
        self.lab[17:70,10:-10] = 5
        self.lab[8:77,54:74] = 321
        t = [[1.,0,11.5],[0,1,5.25]]
        self.moves = {'same':{'receiver':t,'covers':{321:t}},
                      'shift':{'covers':{321:t}}, 'inspect':{'covers':{321:None}}}

    def test_suggested_surface_and_stop(self):
        stop = np.zeros(self.lab.shape,np.uint8)
        stop[39:44,60:68] = 255
        maps, report = inspect(self.lab,5,{321:None},self.moves,reach=16,stop=stop,withdraw=['inspect'])
        self.assertEqual(report['domain'],'proposal')
        self.assertEqual(report['relations'][0]['observed'],'multiple')
        self.assertEqual(report['poses'][0]['missing'],0)
        self.assertGreater(report['poses'][1]['missing'],0)
        self.assertGreater(report['poses'][2]['missing'],report['poses'][1]['missing'])
        for m in maps.values():
            self.assertFalse(m[stop!=0].any())

    def test_order_conflict_visible(self):
        z = np.zeros(self.lab.shape,'uint8')
        z[self.lab==5] = 255
        m,r = inspect(self.lab,321,{5:None},{'q':{'covers':{5:None}}},
                      backing=z,footprint=z,reach=9)
        self.assertEqual(r['relations'][0]['observed'],'opposite')
        self.assertFalse(m['missing'].any())

    def test_one_ended_review_is_not_a_write_mask(self):
        # The same opaque edge can hide the end of a short sleeve
        # or a much longer one. Only rank the existing uncertainty.
        self.lab[:,74:] = 0
        self.lab[8:77,74:96] = 321
        a,report = inspect(self.lab,5,{321:None},self.moves,reach=16,withdraw=['inspect'])
        self.assertFalse(a['bridge'].any())
        self.assertTrue(a['priority'][45,61])   # 8 px from the visible backing
        self.assertFalse(a['priority'][45,62])
        self.assertFalse(a['priority'][8,54])   # competes with air
        self.assertFalse(np.any((a['priority']>0)&(a['review']==0)))
        self.assertTrue(a['priorityMissing'].any())
        self.assertLess(report['counts']['priority'],report['counts']['review'])
        self.assertLess(report['counts']['priorityMissing'],report['counts']['missing'])
        a,_ = inspect(self.lab,5,{321:None},self.moves,reach=16,
                      backing=np.full_like(self.lab,255,dtype=np.uint8),withdraw=['inspect'])
        self.assertTrue(a['priority'].any())
        self.assertFalse(a['priorityMissing'].any())

    def test_one_ended_cannot_cross_stop_or_use_off_canvas(self):
        self.lab[:,74:] = 0
        stop = np.zeros_like(self.lab,dtype='uint8')
        stop[:,63] = 255
        a,_ = inspect(self.lab,5,{321:None},self.moves,reach=16,stop=stop,withdraw=['inspect'])
        self.assertTrue(a['priority'][43,54])
        self.assertFalse(a['priority'][:,61:].any())
        a,_ = inspect(self.lab[:,:62],5,{321:None},self.moves,reach=16,withdraw=['inspect'])
        self.assertFalse(a['priority'][:,60:].any())

    def test_priority_keeps_withdrawals_separate_and_is_symmetric(self):
        self.lab[:,74:] = 0
        states = {k:self.moves[k] for k in ('same','inspect')}
        a,_ = inspect(self.lab,5,{321:None},states,reach=16,withdraw=['inspect'])
        b,_ = inspect(self.lab.T,5,{321:None},states,reach=16,withdraw=['inspect'])
        self.assertTrue((a['priority'] & a['inspectMissing']).any())
        self.assertFalse(a['priorityMissing'].any())
        np.testing.assert_array_equal(a['priority'],b['priority'].T)

    def test_boundaries_and_relative_frame(self):
        w = [[.5,1.1,34],[-1.2,.03,-47]]
        r = relative_poses({'a':{'receiver':w,'covers':{11:w}}},[11])
        np.testing.assert_allclose(r['a'][11],np.eye(3)[:2],atol=1e-10)
        for poses in [{'wrong':{'covers':{4:None}}},{'bad':{'receiver':[[0]*3]*2,'covers':{321:None}}}]:
            with self.assertRaises(ValueError):
                inspect(self.lab,5,{321:None},poses,reach=10)
        with self.assertRaises(ValueError):
            inspect(self.lab,5,{5:None},self.moves,reach=10)

    def test_runner(self):
        with TemporaryDirectory() as w:
            d = Path(w)/'case'
            a = make(d)
            b = run(d/'job.json',d/'again')
            self.assertEqual(a,b)
            self.assertEqual(b['domain'],'supplied')
            self.assertEqual(b['counts']['inspectMissing'],35*67)
            self.assertTrue((d/'again/bridge.png').is_file())
            with self.assertRaises(FileExistsError):
                run(d/'job.json',d/'again')
            p = json.loads((d/'job.json').read_text())
            p['covers']['23'] = '../outside.png'
            (Path(w)/'outside.png').write_bytes((d/'left.png').read_bytes())
            (d/'bad.json').write_text(json.dumps(p))
            with self.assertRaises(ValueError):
                run(d/'bad.json',d/'wrong')
