import tempfile
import unittest
from pathlib import Path
import numpy as np
from PIL import Image
from tools.review_bands import prepare
from turnrig.bands import bands,variant
from turnrig.containment import bounded_pose,rest_excess
from turnrig.visibility import pose_rgba


class ReviewBands(unittest.TestCase):
    def setUp(self):
        y,x = np.indices((124,146))
        self.gap = (x>=49)&(x<94)&(y>10)&(y<109)
        self.mask = self.gap.astype('uint8')*255
        self.source = np.full((*x.shape,3), (82,155,51), np.uint8)
        self.stripes = (abs(y-44)<8)|(abs(y-78)<6)
        self.source[self.stripes] = (236,236,211)
        self.observed = self.source.copy()
        self.observed[self.gap] = 0
        self.bed = self.source.copy()
        self.bed[self.gap] = (82,155,51)

    def test_identical_evidence_multiple_marks(self):
        rows = bands(self.observed,self.mask)
        self.assertEqual(len(rows),2)
        self.assertEqual(rows,bands(self.source,self.mask))
        joined = self.bed
        stopped = self.source
        patches = []
        for r in rows:
            joined,patch = variant(joined,self.mask,r)
            stopped,_ = variant(stopped,self.mask,r,stop=(.2,.8))
            patches.append(patch)
        self.assertFalse((patches[0]&patches[1]).any())
        np.testing.assert_array_equal(joined,self.source)
        np.testing.assert_array_equal(stopped[~self.gap],self.source[~self.gap])
        np.testing.assert_array_equal(stopped[44,70],self.source[20,70])
        self.assertFalse(self.observed[self.gap].any())

    def test_mirrored_and_perpendicular(self):
        for view in (np.fliplr,np.flipud,np.rot90):
            q,m = view(self.observed),view(self.mask)
            options = bands(q,m)
            self.assertEqual(len(options),2)
            q = view(self.bed)
            for row in options:
                q,_ = variant(q,m,row)
            np.testing.assert_array_equal(q,view(self.source))

    def test_keep_marked_island(self):
        item = bands(self.observed,self.mask)[0]
        y = round(item['contacts'][0][1])
        blocked = self.mask.copy()
        blocked[y,70] = 0
        with self.assertRaises(ValueError):
            variant(self.observed,blocked,item)
        for spec in ([1,0],[-1,.5],[0,1.01],['0','1']):
            with self.assertRaises(ValueError):
                variant(self.observed,self.mask,item,stop=spec)

    def test_no_crossing_open_end(self):
        source = self.source.copy()
        source[:,94:] = (82,155,51)
        self.assertFalse(bands(source,self.mask))
        with self.assertRaises(ValueError):
            bands(self.observed,self.mask,samples=self.mask)

    def test_file_inputs(self):
        with tempfile.TemporaryDirectory() as w:
            w = Path(w)
            for k,a in [('src',self.observed),('mask',self.mask),('base',self.source)]:
                Image.fromarray(a).save(w/(k+'.png'))
            args = [w/q for q in ['src.png','mask.png','base.png','test']]
            items = prepare(*args)
            self.assertEqual(len(items),2)
            self.assertTrue((w/'test/1/break.png').is_file())
            with self.assertRaises(FileExistsError):
                prepare(*args)

    def test_hold_mixed_edge_while_changing_the_centre(self):
        with tempfile.TemporaryDirectory() as w:
            root=Path(w)
            coverage=self.mask.copy()
            coverage[:,58:66]=254
            for k,a in [('src',self.observed),('gap',self.mask),('prior',self.bed),('coverage',coverage)]:
                Image.fromarray(a).save(root/(k+'.png'))
            items=prepare(root/'src.png',root/'gap.png',root/'prior.png',root/'review',
                          coverage=root/'coverage.png')
            self.assertEqual(len(items),2)
            for row in items:
                self.assertGreater(row['permitted'],0)
                self.assertLess(row['permitted'],row['pixels'])
                with Image.open(root/'review'/str(row['id'])/'join.png') as f:
                    proposal=np.asarray(f)
                np.testing.assert_array_equal(proposal[coverage!=255],self.bed[coverage!=255])
                self.assertTrue((proposal!=self.bed).any())


class BoundedEdges(unittest.TestCase):
    def test_all_neutral_alpha_pairs(self):
        y,x = np.indices((256,256),dtype=np.uint8)
        tile = np.stack([x,y,255-x,x],axis=2)
        rem = rest_excess(tile,[y])
        np.testing.assert_array_equal(rem,np.maximum(0,x.astype(int)-y))
        r = bounded_pose(tile,np.eye(3),y.shape,receivers=[y])
        np.testing.assert_array_equal(r[:,:,3],np.minimum(x,y))
        z = bounded_pose(tile,np.eye(3),y.shape,receivers=[y],scope=np.full_like(y,255))
        np.testing.assert_array_equal(r,z)
        self.assertFalse((r[r[:,:,3]==0]).any())

    def test_subpixel_keeps_colour(self):
        # Half a red body and half a blue shadow on an 8-bit gate of 64.
        image = np.array([[[255,0,0,255],[0,0,255,255]]],'uint8')
        scope = np.array([[0,255]],'uint8')
        gate = np.full_like(scope,64)
        m = [[1,0,.5],[0,1,0]]
        a = bounded_pose(image,m,gate.shape,receivers=[gate],scope=scope)
        np.testing.assert_allclose(a[0,1],[170,0,85,192],atol=1)
        z = bounded_pose(image,m,gate.shape,receivers=[gate*0],scope=scope)
        np.testing.assert_array_equal(z[0,1],[255,0,0,128])
        self.assertFalse(np.array_equal(a,pose_rgba(image,m,gate.shape,receivers=[gate],scope=scope)))

    def test_overlapping_receivers(self):
        x = np.full((4,5),128,np.uint8)
        src = np.full((4,5,4),216,np.uint8)
        out = bounded_pose(src,np.eye(3),x.shape,receivers=[x,x])
        self.assertTrue(np.all(out[:,:,3]==192))
        with self.assertRaises(ValueError):
            bounded_pose(src,np.eye(3),x.shape,receivers=[])
        with self.assertRaises(ValueError):
            bounded_pose(src,np.eye(3),x.shape,receivers=[x[:,:2]])
