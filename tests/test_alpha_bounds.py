import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
import numpy as np
from PIL import Image
from turnrig.alpha_bounds import bounds, constrain, run


class Coverage(unittest.TestCase):
    def test_exact_inverse_for_all_pairs(self):
        x = np.arange(256,dtype='uint8')
        back,front = np.meshgrid(x,x)
        layer = Image.new('RGBA',back.shape)
        source = layer.copy()
        layer.putalpha(Image.fromarray(back))
        source.putalpha(Image.fromarray(front))
        merged = np.array(Image.alpha_composite(layer,source).getchannel(3))
        lo,hi,ok = bounds(merged,plate=back)
        self.assertTrue(ok.all())
        self.assertTrue(((lo<=front)&(front<=hi)).all())
        self.assertTrue((merged>=front).all())
        # Every possible quantised observation has an interval, or is
        # impossible. Reconstruct the entire table by direct enumeration.
        target,plate = np.meshgrid(x,x,indexing='ij')
        a,b,possible = bounds(target,plate=plate)
        for j in range(256):
            for v in np.unique(merged[:,j]):
                ids = np.flatnonzero(merged[:,j]==v)
                self.assertEqual((a[v,j],b[v,j]),(ids[0],ids[-1]))
                self.assertEqual(len(ids),int(ids[-1])-int(ids[0])+1)
            self.assertEqual(np.count_nonzero(possible[:,j]),len(np.unique(merged[:,j])))
        self.assertTrue((a[~possible]==0).all() and (b[~possible]==255).all())

    def test_opaque_does_not_prove_a_hole(self):
        alpha = np.array([[255,0,12,129,127,198]],'uint8')
        old = np.array([[188,255,11,129,255,120]],'uint8')
        saved = old.copy()
        m = constrain(alpha,old)
        self.assertEqual(m['candidate'].tolist(),[[188,0,11,129,127,120]])
        self.assertEqual(m['opened'].tolist(),[[0,255,0,0,255,0]])
        self.assertEqual(m['cleared'].tolist(),[[0,255,0,0,0,0]])
        np.testing.assert_array_equal(old,saved)
        m['original'][:]=0
        np.testing.assert_array_equal(old,saved)

    def test_disabled_growth_and_bad_plate(self):
        old = np.array([[228,210,88,25,128]],'uint8')
        m = constrain(np.array([[32,0,153,255,255]],'uint8'),old,
                      plate=np.array([[40,0,0,255,254]],'uint8'),
                      protect=np.array([[0,1,0,0,0]],'uint8'))
        np.testing.assert_array_equal(m['candidate'],old)
        self.assertEqual(m['invalid'].tolist(),[[255,0,0,0,0]])
        self.assertEqual(m['insufficient'].tolist(),[[0,0,255,0,0]])
        self.assertEqual(m['blocked'].tolist(),[[0,255,0,0,0]])
        self.assertEqual(m['lower'].tolist(),[[0,0,153,0,128]])
        self.assertTrue((m['upper']>=m['lower']).all())

    def test_io_and_rejections(self):
        with TemporaryDirectory() as tmp:
            folder=Path(tmp)
            old=folder/'rough.png'
            im=folder/'merged.png'
            dest=folder/'job'
            Image.new('L',(11,9),255).save(old)
            Image.new('RGBA',(11,9),(80,90,0,65)).save(im)
            info=run(im,old,dest)
            self.assertEqual(info['counts']['opened'],99)
            self.assertEqual(info['counts']['cleared'],0)
            with Image.open(dest/'candidate.png') as data:
                self.assertEqual(data.getextrema(),(65,65))
            with self.assertRaises(FileExistsError):
                run(im,old,dest)
            with self.assertRaises(ValueError):
                run(old,old,folder/'wrong')
            self.assertFalse((folder/'wrong').exists())
        a = np.ones((7,7),'u1')
        for bad in [a.T.astype('i2'),a[:1],a[...,None]]:
            with self.assertRaises(ValueError):
                constrain(a,bad)
            with self.assertRaises(ValueError):
                bounds(a,plate=bad)
