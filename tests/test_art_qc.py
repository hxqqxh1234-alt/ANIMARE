"""Local synthetic inputs for the originating window. No editor, player or character files."""
from pathlib import Path
import sys
import tempfile
import unittest

from PIL import Image

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent/'.agents/skills/animare/scripts'))
import flow
from turnrig.bundle import freeze
from turnrig.layercheck import save_regions
from turnrig.model import Plan, write_json


class ArtworkTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.case = root/'case'
        self.version = self.case/'v01'
        self.src = self.version/'source'
        original = Image.new('RGBA',(64,64),'white')
        original.paste('black',(24,20,40,36))
        original.paste('red',(24,24,40,32))
        original.save(root/'original.png')
        flow.intake(self.case,root/'original.png',production=True)
        self.src.mkdir(parents=True)
        # Intentionally leave a pristine preview even when a test changes the cuts.
        original.save(self.src/'joined.png')
        original.save(self.src/'original.png')
        rows = []
        for name,x,y,w,h,color in [
                ('Base',0,0,64,64,'white'),('Tag',24,20,16,16,'black'),
                ('Ink',20,24,24,8,'red'),('Closed',24,20,16,16,'blue')]:
            Image.new('RGBA',(w,h),color).save(self.src/(name+'.png'))
            rows.append(dict(id=name,name=name,tags=[],rect=dict(left=x,top=y,width=w,height=h),
                             image=dict(path=name+'.png',width=w,height=h)))
        self.layout = dict(format='psd2live-layout',version=1,name='TestArt',
                           canvas=dict(width=64,height=64),layers=rows)
        self.save('layout',self.layout)
        self.parts = dict(schema=1,canvas=[64,64],roles={r['name']:dict(layer=r['name']) for r in rows})
        self.save('parts',self.parts)
        self.config = dict(opacity=dict(Closed=0),clips=dict(Ink='Tag'),
                           contacts=[dict(id='pin',front='Tag',behind='Base',points=[[25,21]])])
        self.save('art-qc',self.config)
        self.save('strokes',dict(paper=[255]*3,stages=[['front','original.png'],['join','joined.png']],
             regions=dict(tag=[17,13,47,42]),limits=dict(min_aligned=.90,max_weak=.1)))

    def save(self,name,data):
        write_json(self.src/(name+'.json'),data,pretty=True)

    def bind(self):
        plan = Plan('TestArt')
        plan.param('Blink',0,1,0)
        plan.opacity(['Closed'],'Blink',[(0,0),(1,1)])
        plan.spec['clips']['Ink'] = 'Tag'
        self.save('poses',plan.spec)

    def qc(self,out=None):
        return flow.quality(self.case,'v01',self.version/out if out else None)

    def test_default_opacity_clip_and_frozen_equivalence(self):
        loose = self.qc('early')['artQC']
        self.assertEqual(loose['status'],'clear')
        self.bind()
        self.assertEqual(self.qc('ready')['artQC'],loose)
        freeze(self.src/'layout.json',self.src/'poses.json',self.version/'input')
        self.assertEqual(self.qc()['artQC'],loose)
        self.assertEqual(flow.production_parts(self.version)['artQC'],loose)

    def test_shift_stale_preview_and_pre_editor_stop(self):
        self.bind()
        self.layout['layers'][1]['rect']['left'] = 39
        self.save('layout',self.layout)
        freeze(self.src/'layout.json',self.src/'poses.json',self.version/'input')
        alerts = self.qc()['alerts']
        self.assertEqual(alerts['contact/pin/0']['alpha'],[0,255])
        self.assertIn('stroke/tag',alerts)
        self.assertTrue(any(k.startswith('area/') for k in alerts))
        with self.assertRaisesRegex(ValueError,'Art QC'):
            flow.build(self.case,'v01',self.version/'absent.exe')
        self.assertFalse((self.version/'build').exists())

    def test_white_on_white_alpha_loss_is_a_blocker(self):
        self.config['protect'] = 'keep.png'
        self.save('art-qc',self.config)
        keep = Image.new('L',(64,64))
        keep.putpixel((4,4),255)
        keep.save(self.src/'keep.png')
        base = Image.new('RGBA',(64,64),'white')
        base.putpixel((4,4),(255,255,255,0))
        base.save(self.src/'Base.png')
        self.assertEqual(self.qc()['blockers'],[
            dict(kind='protected-original',pixels=1,box=[4,4,5,5])])

    def test_invisible_repair_needs_reveal_coverage(self):
        import numpy as np
        self.bind()
        self.parts['roles']['Base']['masks'] = ['restored']
        self.save('parts',self.parts)
        save_regions(self.src/'proof',{'Base':{'restored':(np.full((16,16),255,np.uint8),(24,20))}})
        self.assertEqual(self.qc('reveal')['pending'],['under/1/2'])
        self.assertTrue((self.version/'reveal/under-001.png').is_file())

    def test_off_window_difference_and_stale_decision(self):
        base = Image.new('RGBA',(64,64),'white')
        base.putpixel((4,4),(10,10,10,255))
        base.save(self.src/'Base.png')
        first = self.qc('art')
        self.assertEqual(first['pending'],['area/0/0'])
        decision = dict(decision='intentional',reason='Synthetic mark at (4,4)',evidence='art/assembled.png')
        self.save('art-review',dict(fingerprint=first['artQC']['fingerprint'],decisions={'area/0/0':decision}))
        self.assertEqual(self.qc()['artQC']['status'],'explained')
        base.putpixel((4,4),(11,10,10,255))
        base.save(self.src/'Base.png')
        self.assertEqual(self.qc()['artQC']['status'],'blocked')


if __name__=='__main__':
    unittest.main()
