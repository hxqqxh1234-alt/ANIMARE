"""Synthetic geometry and workflow regression for the local turn check."""
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import sys
import unittest
from unittest.mock import patch

import numpy as np
from PIL import Image
HERE = Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/'.agents/skills/animare/scripts'))
import flow
import turn_mesh
import turn_qc as q
import turn_surface as surface

X,Y = 'ParamHeadYaw','ParamHeadPitch'
PARAMS = {X:dict(min=-29,default=1,max=21), Y:dict(min=-18,default=2,max=12)}


class Geometry(unittest.TestCase):
    def test_similarity_and_reflection(self):
        a = np.array([[1,0],[5,2],[11,0]])
        rot = np.array([[.6,.8],[-.8,.6]])
        for pts in (a, 2.7*a@rot+[60,87], a*[-3,3]):
            self.assertAlmostEqual(q.chord(pts)['fraction'],.4)
            self.assertAlmostEqual(abs(q.chord(pts)['normal']),.2)
        # A pure translation doesn't simulate the shift of a painted seam.
        self.assertAlmostEqual(q.chord([[1,0],[7,2],[11,0]])['fraction'],.6)
        with self.assertRaises(ValueError):
            q.chord([[1,0],[2,2],[1,0]])

    def test_reversed_chord_and_overshoot(self):
        self.assertAlmostEqual(q.chord([[11,0],[5,0],[1,0]])['fraction'],.6)
        self.assertGreater(q.chord([[0,0],[4,0],[1,0]])['fraction'],1)

    def test_asymmetric_axes_same_pitch(self):
        poses = q.schedule(PARAMS,X,Y)
        self.assertEqual(len(poses),21)
        self.assertEqual(poses['X20Y-100'],{X:5,Y:-18})
        self.assertEqual(poses['X-20Y100'],{X:-5,Y:12})
        self.assertEqual(len(q.schedule(PARAMS,X,None)),7)
        one = q.schedule({X:dict(min=0,default=0,max=1)},X,None)
        self.assertEqual(set(one),{'X0Y0','X20Y0','X50Y0','X100Y0'})
        with self.assertRaises(ValueError):
            q.schedule({X:dict(min=0,default=0,max=0)},X,None)
        pts = [['A',x,0] for x in (0,5,10)]
        plan = dict(sections={'one':pts})
        def sample(row):
            return {tuple(p):np.array([p[1]+((row[Y]-2)*.08+(row[X]-1)*.1 if p[1]==5 else 0),0])
                    for p in pts}, {}, {}
        m = q.measure(plan,poses,map(sample,poses.values()))
        for y in (-100,0,100):
            self.assertAlmostEqual(m['samples'][f'X-20Y{y}']['sections']['one']['deltaPP'],-6)

    def test_support_uses_paint_and_pixels(self):
        args = dict(donor={'rect':[0,0,1,2]},source_anchor=(0,0),target_anchor=(3,5),scale=(1,.5),
                    origin=(6,10),units=2,marks={'inside':[7,11],'outside':[11,9]})
        p = surface.footprint(alpha=[[1,1,0],[1,1,0]],**args)
        self.assertEqual(p['outsideFraction'],0)
        self.assertEqual(p['toSupportPx'],{'inside':[0,0],'outside':[-3,1]})
        self.assertAlmostEqual(surface.footprint(alpha=[[1,1,.5]],**args)['outsideFraction'],.2)
        with self.assertRaises(ValueError):
            surface.footprint(alpha=[[0.]],**args)

    def test_interior_is_bounded_and_additive(self):
        warp = dict(kind='warp',rect=[0,0,100,100],cols=10,rows=10)
        rows = [[0,10,50,90,0,0],[50,10,50,90,-6,2],[100,10,50,90,0,0]]
        prev = deepcopy(warp)
        d = surface.interior(warp,rows).reshape(11,11,2)
        self.assertEqual(warp,prev)
        np.testing.assert_allclose(d[5,5],[-6,2])
        np.testing.assert_allclose(d[5,3],[-3,1])
        self.assertFalse(d[:,[0,1,9,10]].any() or d[[0,10]].any())
        for index,column,value in [(0,4,1),(2,0,10),(1,1,60),(1,4,float('nan'))]:
            bad = deepcopy(rows)
            bad[index][column] = value
            with self.assertRaises(ValueError):
                surface.interior(warp,bad)

    def test_shrink_and_cover_are_different(self):
        ones = np.ones((5,6))
        half = ones.copy()
        half[:,:3]=0
        below = [('target',ones,ones,1.)]
        a,_ = turn_mesh.compose([('target',half,half,1.)],{'target'})
        b,marks = turn_mesh.compose([('front',half,half,1.)]+below,{'target'},
                                     {'target':[('hidden',4,2),('open',1,2)]})
        c,_ = turn_mesh.compose([('target',ones,ones,.5)],{'target'})
        self.assertEqual([x['target']['shown'] for x in (a,b,c)],[15]*3)
        self.assertEqual([x['target']['exposure'] for x in (a,b,c)],[1,.5,1])
        self.assertEqual([x['target']['projected'] for x in (a,b,c)],[15,30,30])
        self.assertEqual(marks['hidden']['shown'],0)
        self.assertEqual(marks['open']['shown'],1)
        z,_ = turn_mesh.compose([('target',ones,half,0.)],{'target'})
        self.assertEqual(z['target']['clipped'],15)
        self.assertIsNone(z['target']['exposure'])

    def test_protected_mount_can_still_have_a_flat_detail(self):
        cfg = {'details':{'disc':['a','b','c','d']},'contacts':{'pin':['seat','carrier']}}
        base = dict(a=[-1,0],b=[1,0],c=[0,-1],d=[0,1],seat=[0,0],carrier=[0,0])
        posed = {k:(np.array(x)*[.75,1]+[6,3]).tolist() for k,x in base.items()}
        obj,pin = q.attachments(cfg,base,posed)
        self.assertEqual(pin['pin']['gapPx'],0)
        np.testing.assert_allclose(obj['disc']['singular'],[1,.75])
        turn = {k:[-y,x] for k,(x,y) in base.items()}
        obj,_ = q.attachments(cfg,base,turn)
        self.assertAlmostEqual(obj['disc']['axisDegrees'],90.)
        self.assertAlmostEqual(obj['disc']['anisotropy'],1.)
        with self.assertRaises(ValueError):
            q.attachments({'details':{'bad':['a','b','seat']}},base,posed)

    def test_gap_and_hidden_contour_are_not_valid_edges(self):
        surface = np.ones((5,11))
        mask = np.zeros_like(surface)
        mask[:,:2] = 1
        point = {'back':[('mark',5,2)]}
        _,marks = turn_mesh.compose([('front',mask,mask,1),('back',surface,surface,1)],
                                    set(),point,edges={'mark':105.5},origin=100)
        self.assertAlmostEqual(marks['mark']['outline']['own']['fraction'],.5)
        self.assertAlmostEqual(marks['mark']['outline']['shown']['fraction'],3/8)
        surface[:,7]=0
        gap = turn_mesh.edge_band(surface,105.5,100,.5)
        self.assertIsNone(gap['fraction'])
        self.assertEqual(gap['maxRuns'],2)
        self.assertIsNone(turn_mesh.edge_band(surface*0.,105.5,100,.5)['rawFraction'])

    def test_script_example(self):
        import re
        guide = (flow.SKILL/'references/turn-qc.md').read_text('utf-8')
        block, = re.findall(r'^```python\n(.+?)^```$',guide,flags=re.M|re.S)
        base = dict(kind='warp',rect=[0,0,4,4],cols=2,rows=2,
                    forms=[dict(key={X:x},offsets=[[0,0]]*9) for x in (0,1)])
        def rows(key):
            return None if not key[X] else [[0,0,2,4,0,0],[2,0,2,4,.2,0],[4,0,2,4,0,0]]
        ns = dict(donor=base,src=(0,0),dst=(0,0),xy_scale=(1,1),tile_alpha=np.ones((4,4)),
                  tile_left_top=(0,0),spec=dict(scale=1),canvas_marks={'x':[2,2]},base_warp=base,local_rows=rows)
        exec(compile(block,'turn-qc.md','exec'),ns)
        self.assertEqual(ns['candidate']['forms'][1]['offsets'][4],[.2,0])
        self.assertEqual(ns['candidate']['forms'][0],base['forms'][0])
        self.assertEqual(base['forms'][1]['offsets'][4],[0,0])


class Workflow(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.case = self.root/'case'
        img = Image.new('RGBA',(16,16),(128,123,155,255))
        img.putpixel((8,4),(0,0,0,0))
        img.save(self.root/'f.png')
        with patch.object(flow,'doctor',return_value={}):
            flow.intake(self.case,self.root/'f.png',production=True)
        self.dest = self.case/'test'
        self.tiles = self.dest/'input/layers'
        self.tiles.mkdir(parents=True)
        for sub in ['build','source']:
            (self.dest/sub).mkdir()
        img.save(self.tiles/'A.png')
        self.layout = dict(canvas={'width':16,'height':16},
                           layers=[dict(name='A',rect=dict(left=0,top=0,width=16,height=16),image=dict(path='A.png'))])
        self.spec = dict(parameters=PARAMS,scale=2,controls=[dict(id='turn',layers=['A'],kind='warp',
                         rect=[0,0,8,8],cols=1,rows=1,forms=[dict(key={X:x,Y:y},offsets=[[x-1,0]]*4)
                         for x in (-29,1,21) for y in (-18,2,12)])])
        self.plan = dict(format=q.FORMAT,intent='check both rows',yaw=X,pitch=Y,
                         sections={str(y):[['A',x,y] for x in (3,8,13)] for y in (5,10)},visibility=['A'])
        self.file = self.dest/'source/turn-qc.json'
        self.out = self.case/'measurement'
        self.br = dict(input='example-input',receipt='example-receipt')
        flow.write_new(self.dest/'build/receipt.json',{'input':{'name':'Demo'}})
        flow.write_new(self.dest/'input/poses.json',self.spec)
        flow.write_new(self.tiles/'layout.json',self.layout)
        for p in (patch('turnrig.rebuild.verify_build',side_effect=lambda *a, **k: dict(self.br)),
                  patch('flow.production_parts',return_value=dict(artQC={'status':'passed'})),
                  patch('physics_qc.approve',return_value={'status':'mock-physics'}),
                  patch('physics_qc.check_saved'),patch.object(q,'render',self.fake_render),
                  patch.object(q, 'BRIDGE', Path(__file__).resolve())):  # hash the fake renderer above
            p.start()
            self.addCleanup(p.stop)
        self.build = flow.inspect(self.case,'test',building=dict(artQC={'status':'passed'}))

    def fake_render(self,case,version,out,poses,size):
        out.mkdir()
        manifest = dict(build=self.build,returned=True,poses={})
        for k,v in flow.read(poses).items():
            f = out/(k+'.png')
            f.write_bytes((self.tiles/'A.png').read_bytes())
            manifest['poses'][k] = dict(values=v,png=flow.sha(f))
        flow.write_new(out/'frames.json',manifest)

    def capture(self,external=False):
        source = self.case/'external.json' if external else self.file
        flow.write_new(self.file,self.plan)
        if external:
            flow.write_new(source,self.plan)
        r = flow.motion_quality(self.case,'test',self.out,plan=source,turn=True,design=True)
        self.assertEqual(r['status'],'review-required',str(r))
        self.assertEqual((r['material'],r['visibility']),('design','visual-only'))
        self.assertTrue(r['diagnostic']==external)
        self.assertEqual(flow.read(self.out/'report.json')['samples']['X100Y0']['sections']['5']['points'][1],[48,5])

    def review(self):
        p = self.out/'review.json'
        notes = flow.read(p)
        notes.update(decision='keep',turn='unit test',coverage='unit test',likeness='unit test',motion='unit test')
        p.write_text(json.dumps(notes),encoding='utf-8')

    def choose(self):
        return flow.select(self.case,'select','test',physics_qc=self.out,turn_qc=self.out)

    def test_no_plan_yet_and_empty_cells(self):
        self.assertIn('turnQC',self.build)
        with self.assertRaisesRegex(ValueError,'turn-qc'):
            flow.select(self.case,'select','test',physics_qc=self.out)
        self.assertFalse((self.case/'selection.json').exists())
        r = flow.motion_quality(self.case,'test',self.out,turn=True)
        self.assertEqual(r['status'],'incomplete')
        self.assertTrue((self.out/'incomplete.json').exists())
        with self.assertRaises(FileExistsError):
            flow.motion_quality(self.case,'test',self.out,turn=True)
        with self.assertRaises(ValueError):
            flow.motion_quality(self.case,'test',self.dest/'input/out',turn=True)
        self.plan['sections']['5'][1][2] = 4
        with self.assertRaisesRegex(ValueError,'Unpainted'):
            q.protocol(self.plan,self.spec,self.layout,self.tiles)

    def test_invalid_plan_and_justified_sparse_case(self):
        for change in [dict(visibility=['unknown']),dict(visibility=[]),dict(pitch=None),dict(intent=''),
                       dict(sections={}),dict(yaw=Y,pitch=X),dict(anchors={'r':['A',True,5]}),
                       dict(sections={'one':self.plan['sections']['5'],'two':self.plan['sections']['5'][::-1]})]:
            with self.assertRaises(ValueError):
                q.protocol(self.plan|change,self.spec,self.layout,self.tiles)
        plan = dict(self.plan,sections={},sectionReason='no stable seam',visibility=[],visibilityReason='all painted together')
        poses,marks = q.protocol(plan,self.spec,self.layout,self.tiles)
        self.assertEqual((len(poses),marks),(21,[]))

    def test_no_yaw_and_existing_cases(self):
        # Omit a plan for these two cases only.
        self.assertFalse(self.file.exists())
        p = self.dest/'input/poses.json'
        before = p.read_bytes()
        p.write_text(json.dumps(dict(self.spec,controls=[])))
        self.assertNotIn('turnQC',flow.inspect(self.case,'test'))
        p.write_bytes(before)
        src = self.case/'source.json'
        record = flow.read(src)
        record.pop('turnQC')
        src.write_text(json.dumps(record))
        self.assertNotIn('turnQC',flow.inspect(self.case,'test'))
        flow.write_new(self.file,self.plan)
        self.assertIn('turnQC',flow.inspect(self.case,'test'))

    def test_external_plan_cannot_select(self):
        self.capture(external=True)
        self.review()
        with self.assertRaisesRegex(ValueError,'Wrong version'):
            self.choose()
        self.assertFalse((self.case/'selection.json').exists())

    def test_review_and_evidence_are_pinned(self):
        self.capture()
        with self.assertRaisesRegex(ValueError,'Review'):
            self.choose()
        self.review()
        self.assertEqual(self.choose()['turnQC']['status'],'maker-reviewed')
        pointer = (self.case/'selection.json').read_bytes()
        with patch.object(q,'binding',side_effect=AssertionError('historical restore must not require new software')):
            self.assertEqual(flow.current(self.case)['version'],'test')
        for f in (self.file, self.out/'report.json', self.out/'review.json',self.out/'frames/frames.json',
                  self.out/'frames/X20Y0.png'):
            data = f.read_bytes()
            f.write_bytes(data+b' ')
            with self.assertRaises(ValueError):
                flow.current(self.case)
            f.write_bytes(data)
            self.assertEqual((self.case/'selection.json').read_bytes(),pointer)

    def test_reject_wrong_version_or_changed_tool(self):
        self.capture()
        self.review()
        with self.assertRaises(ValueError):
            q.evidence(self.case,self.build|dict(receipt='other'),self.out,fresh=True)
        with patch.object(q,'binding',return_value={}):
            with self.assertRaisesRegex(ValueError,'current tools'):
                self.choose()
        self.assertFalse((self.case/'selection.json').exists())


if __name__ == '__main__':
    unittest.main(verbosity=2)
