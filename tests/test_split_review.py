"""Cross-stage criteria. All drawings are generated local geometry."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import numpy as np
from PIL import Image

from tools.split_example import make
from turnrig.bundle import digest
from turnrig.model import write_json
from turnrig.split_plan import preflight, read
from turnrig.split_review import flat, route, small, review
from turnrig.split_stack import Sheet
from turnrig.split_surfaces import hole_changes


class PlanTest(unittest.TestCase):
    def setUp(self):
        self.p = {'format': 'animare.split/1', 'canvas':[200,100],
                  'actions': {'A':dict(shift=[4,-1], over=['B'], followers=['X']),
                              'B':dict(shift=[-3,1], over=[])}, 'together':{'both':['A','B']}}

    def test_requirement_stays_independent(self):
        trial = preflight(self.p)
        self.assertEqual(trial['independent'], ['A','B'])
        self.assertEqual(trial['tests']['both']['move'],{'A':[4,-1],'X':[4,-1],'B':[-3,1]})
        self.p['actions']['B']['shift'] = None
        self.assertEqual(preflight(self.p)['tests']['B']['poses'],['off'])
        self.assertEqual(preflight(self.p)['tests']['A']['poses'],['P','N','off'])
        self.assertEqual(preflight(self.p)['tests']['both']['poses'],['P','N','off'])
        del self.p['actions']['B']['over']
        self.assertEqual(preflight(self.p)['unspecified'],['B'])

    def test_bad_view_or_switches(self):
        for k,v in [('view',[201,100]),('view',[20,80]),('view',[0,1]),('view',[True,1]),
                    ('together',{'A':['A','B']}),('together',{'AB':['A','C']})]:
            with self.subTest(k=k,v=v), self.assertRaises(ValueError):
                preflight({**self.p,k:v})
        a = self.p['actions']['A']
        for k,v in [('shift',[0,0]),('shift',[1.5,2]),('shift',[201,0]),('over',['A']),
                    ('over',['X']),('critical',1),('followers',['B']),('followers',['X','X'])]:
            with self.subTest(k=k,v=v),self.assertRaises(ValueError):
                preflight({**self.p,'actions':{**self.p['actions'],'A':{**a,k:v}}})

    def test_duplicate_json_field(self):
        with tempfile.TemporaryDirectory() as t:
            p = Path(t)/'case.json'
            p.write_text('{"x":1,"x":2}',encoding='utf8')
            with self.assertRaisesRegex(ValueError,'duplicate'):
                read(p)

    def test_screen_limits_and_veto(self):
        data = dict(visible=dict(peak=7.99, windowMass=127, area2=127))
        self.assertTrue(small(data))
        self.assertEqual(route(True,data),'handoff')
        for k in data['visible']:
            self.assertFalse(small(dict(visible={**data['visible'],k:128})))
        self.assertEqual(route(True,None),'inspect')
        mid = dict(visible=dict(peak=12,area8=1,windowMass=16,area2=2))
        self.assertEqual(route(True,mid),'glance')
        mid['visible']['peak']=40
        self.assertEqual(route(True,mid),'inspect')
        self.assertEqual(route(True,data,critical=True),'inspect')
        self.assertEqual(route(False,data,reasons=['lost']),'inspect')
        self.assertEqual(route(False,data),'unchanged')

    def test_hole_subdivision_is_not_a_match(self):
        a = np.full((13,13),255,np.uint8)
        a[3:10,3:10] = 0
        b = a.copy()
        b[3:10,6] = 255
        result = hole_changes(b,a)
        self.assertEqual(result['current']['all'],dict(count=2,pixels=42))
        self.assertEqual(result['previous']['multiple'],1)


class Receivers(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root=Path(temp.name)
        self.plan=dict(format='animare.split/1',canvas=[60,30],view=[30,15],
                       actions={'A':dict(shift=[2,0],over=['B'])})
        self.image=Image.new('RGBA',(60,30),'blue')
        self.map={}
        self.layers={'C':np.array(self.image),'B':np.array(self.image),
                     'A':np.array(Image.new('RGBA',(40,10),'red'))}
        self.image.paste(Image.fromarray(self.layers['A']),(10,10))

    def stack(self, *, clips=None, edge=10):
        layers=[]
        for name,data in self.layers.items():
            path=self.root/(name+'.png')
            Image.fromarray(data).save(path)
            x,y=(edge,10) if name=='A' else (0,0)
            layers.append(dict(name=name,image=dict(path=path.name),rect=dict(
                left=x,top=y,width=data.shape[1],height=data.shape[0])))
        path=self.root/'layout.json'
        write_json(path,dict(format='psd2live-layout',version=1,canvas=dict(width=60,height=30),layers=layers))
        write_json(self.root/'binding.json',self.map)
        return Sheet(path,self.plan,'fixed',self.root/'binding.json',clips=clips)

    def test_same_colour_different_material(self):
        before=self.stack()
        self.layers['B'][10:20,11:49]=0
        a=review(self.plan,self.image,self.stack(),before)['actions']['A']
        self.assertEqual(a['visual'],'unchanged')
        self.assertEqual(a['route'],'plan')
        self.assertEqual(a['poses']['off']['receiverChanged']['B']['pixels'],380)
        self.assertEqual(a['poses']['P']['receiverChanged']['B']['pixels'],10)

    def test_action_and_support_are_checked_separately(self):
        self.map=dict(checks={'side':dict(action='A',receiver='B',support=[10,10,11,20]),
                              'middle':dict(action='A',receiver='B',support=[20,11,30,19])})
        a=review(self.plan,self.image,self.stack())['actions']['A']
        self.assertEqual(a['planning'],['support-misses-motion/middle'])
        self.map={}
        self.layers['B'][:,11:]=0
        a=review(self.plan,self.image,self.stack())['actions']['A']
        self.assertIn('receiver-one-sided/B',a['planning'])
        self.layers['B'][:,0:11]=0
        self.layers['B'][:,13:40]=[0,0,255,255]
        a=review(self.plan,self.image,self.stack())['actions']['A']
        self.assertIn('receiver-misses-motion/B',a['planning'])

    def test_old_coverage_cannot_become_a_donor(self):
        self.map={'paint':{'seam':dict(receiver='B',repair=[10,14,11,16],allowed=[8,14,10,16],
                                       samples=[9,14,10,16])}}
        previous=self.stack(edge=9)
        updated=self.stack()
        first=review(self.plan,self.image,updated)
        self.assertEqual(first['paint']['seam']['samples'],4)
        result=review(self.plan,self.image,updated,previous)
        self.assertEqual(result['paint']['seam']['previousVeto'],dict(pixels=2,box=[9,14,10,16]))
        self.assertEqual(result['paint']['seam']['pending'],2)
        self.assertEqual(result['status'],'blocked')

    def test_preserve_separate_historical_watch_area(self):
        self.map={'checks':{'see':dict(action='A',scope=[20,12,30,18])}}
        out=self.root/'demo'
        after=self.stack()
        report=review(self.plan,self.image,after,after,out=out)
        a=report['actions']['A']['poses']['P']
        self.assertEqual(a['ownership']['released'],20)
        self.assertEqual(a['contextOnly'],60)
        self.assertEqual(a['reviewMask']['pixels'],80)
        self.assertEqual(a['delta']['changed'],0)
        with Image.open(out/'000'/a['reviewMask']['file']) as im:
            self.assertEqual(im.getpixel((28,16)),255)
            self.assertEqual(im.getpixel((11,16)),255)
            self.assertEqual(im.getpixel((12,16)),0)

    def test_clip_hole_rejects_repair(self):
        self.map={'paint':{'seam':dict(receiver='B',repair=[10,14,11,16],allowed=[9,14,10,16])}}
        self.layers['C'][14:16,10]=0
        self.assertEqual(review(self.plan,self.image,self.stack())['paint']['seam']['pending'],0)
        a=review(self.plan,self.image,self.stack(clips={'B':'C'}))
        self.assertEqual(a['paint']['seam']['outsideSurface'],2)
        self.assertEqual(a['status'],'blocked')

    def test_bleed_kept_when_actor_moves_back_in(self):
        sheet=self.stack(edge=-1)
        a=review(self.plan,self.image,sheet)['actions']['A']
        self.assertEqual(a['poses']['P']['clear'],10)
        self.assertEqual(a['poses']['N']['clear'],20)

    def test_withdrawal_and_translation_can_coexist(self):
        self.plan['actions']['B']=dict(shift=None,over=[])
        self.plan['together']=dict(both=['A','B'])
        a=review(self.plan,self.image,self.stack())['actions']['both']
        self.assertFalse(a['reasons'])
        self.assertEqual([a['poses'][k]['clear'] for k in ('P','N','off')],[1400,1400,1800])


class ExportTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)/'example'
        make(self.root)
        self.plan = read(self.root/'plan.json')
        self.mapping = read(self.root/'map.json')
        self.original = self.root/'source.png'
        self.layout = self.root/'v02/layout.json'
        self.older = self.root/'v01/layout.json'

    def run_trial(self, *, previous=True, out=None):
        write_json(self.root/'current.json',self.mapping)
        write_json(self.root/'trial.json',self.plan)
        return flat(self.root/'trial.json',self.original,self.layout,
                    mapping=self.root/'current.json',before=self.older if previous else None,
                    before_map=self.root/'map.json' if previous else None,out=out)

    def edit(self, folder, name, fn):
        manifest = self.root/folder/'layout.json'
        spec = read(manifest)
        tile = next(v for v in spec['layers'] if v['id']==name)
        path = manifest.parent/tile['path']
        with Image.open(path) as im:
            pixels = np.array(im)
        fn(pixels,tile)
        Image.fromarray(pixels).save(path)
        tile['hash'] = digest(path)
        write_json(manifest,spec)

    def test_real_order_off_receivers_and_repeat(self):
        out = self.root/'proof'
        report = self.run_trial(out=out)
        self.assertEqual(report,read(out/'report.json'))
        self.assertEqual(report,self.run_trial())
        self.assertTrue((out/'index.html').is_file())
        with self.assertRaises(FileExistsError):
            self.run_trial(out=out)
        self.assertEqual(report['blockers'],[])
        self.assertEqual(report['handoff'],['Stud'])
        self.assertEqual(report['actions']['Buckle']['route'],'inspect')
        self.assertEqual(report['actions']['Together']['route'],'inspect')
        for k,v in report['actions'].items():
            self.assertTrue(v['returnExact'])
            self.assertEqual(set(v['poses']),{'P','N','off'})
            self.assertGreater(v['poses']['off']['ownership']['assigned']['Cloth'],0)
        self.assertEqual(report['actions']['Stud']['poses']['N']['display']['visible']['peak'],.5)
        proof=report['paint']['upper-rim']
        self.assertGreater(proof['samples'],0)
        self.assertGreater(proof['rejected']['forbidden'],0)
        self.assertEqual(proof['pending'],0)
        self.assertEqual(proof['declaration']['unsupported'],0)
        with Image.open(out/'canvas.png') as canvas, Image.open(self.original) as original:
            self.assertEqual(canvas.tobytes(),original.tobytes())
        single=self.run_trial(previous=False)
        self.assertEqual(single['status'],'checked')
        self.assertEqual(single['actions']['Buckle']['route'],'first')
        self.assertTrue(single['actions']['Buckle']['poses']['P']['gradient'])
        self.assertNotIn('delta',single['actions']['Buckle']['poses']['P'])

    def test_shared_static_error_outside_all_motion_windows(self):
        def blemish(a, tile):
            a[54-tile['y'], 72-tile['x'], 2] ^= 1
            a[55-tile['y'], 72-tile['x'], 3] ^= 1
        for tag in ('v01', 'v02'):
            self.edit(tag, 'cloth', blemish)
        out = self.root/'changed'
        result = self.run_trial(out=out)
        expected = dict(pixels=2, box=[72,54,73,56])
        self.assertEqual(result['neutral'], dict(current=expected, previous=expected))
        self.assertEqual(result['alerts']['neutral/current'], expected)
        with Image.open(out/'difference.png') as mask:
            self.assertEqual(mask.getbbox(), (72,54,73,56))
        self.assertEqual(self.run_trial(previous=False)['status'], 'review')
        self.edit('v02', 'cloth', blemish)
        restored = self.run_trial()
        self.assertEqual(restored['neutral']['current']['pixels'], 0)
        self.assertNotIn('neutral/current',restored['alerts'])

    def test_transparent_rgb_does_not_raise_a_source_difference(self):
        def hidden(a, tile):
            self.assertEqual(a[0, 0, 3], 0)
            a[0, 0, :3] = [240, 120, 10]
        self.edit('v02', 'cloth', hidden)
        self.assertEqual(self.run_trial(previous=False)['neutral']['current']['pixels'], 0)

    def test_no_handoff_for_protected_or_unknown_size(self):
        self.plan['actions']['Stud']['critical']=True
        self.assertEqual(self.run_trial()['handoff'],[])
        self.plan['actions']['Stud']['critical']=False
        del self.plan['view']
        self.assertEqual(self.run_trial()['handoff'],[])

    def test_missing_merges_and_wrong_files(self):
        self.mapping['roles']['Shadow']=['buckle']
        with self.assertRaisesRegex(ValueError,'cannot share'):
            self.run_trial()
        self.mapping['roles']['Shadow']=['nonexistent']
        with self.assertRaisesRegex(ValueError,'missing layer'):
            self.run_trial()
        self.mapping['roles']['Shadow']=['shade']
        p=read(self.layout)
        p['layers'][0]['hash']='bad'
        write_json(self.layout,p)
        with self.assertRaisesRegex(ValueError,'hash mismatch'):
            self.run_trial()
        p['format']='psd2live-layout'
        write_json(self.layout,p)
        with self.assertRaisesRegex(ValueError,'rig opacity'):
            self.run_trial()

    def test_same_named_check_cannot_silently_shrink(self):
        self.mapping['checks']['stud-seat']['support']=[486,191,498,210]
        r=self.run_trial()
        self.assertEqual(r['alerts']['commitment/checks/stud-seat']['fields'],['support'])
        self.assertNotIn('Stud',r['handoff'])
        self.assertEqual(r['actions']['Stud']['route'],'inspect')

    def test_new_gap_created_by_a_formerly_fixed_dot(self):
        # Take one stationary pixel with the stud. Leave no receiver under it.
        def missing(a,q):
            x,y=old[0]-q['x'],old[1]-q['y']
            a[y,x]=0
        def gain(a,q):
            a[0,0]=[45,42,55,255]
        # The top left of the stud's rectangle used to be transparent.
        old=(476,180)
        self.edit('v02','cloth',missing)
        self.edit('v02','stud',gain)
        v=self.run_trial()['actions']['Stud']
        self.assertGreater(v['poses']['off']['newGap']['pixels'],0)
        self.assertIn('new-gap/off',v['reasons'])
        self.assertEqual(v['route'],'inspect')

    def test_upper_layer_is_not_a_receiver(self):
        # Put an opaque unrelated patch over half the stud; it is never revealed.
        p=read(self.layout)
        tile=p['layers'][-1]
        im=Image.new('RGBA',(21,41),'navy')
        path=self.layout.parent/'cover.png'
        im.save(path)
        p['layers'].append({**tile,'id':'cover','w':21,'path':'cover.png','hash':digest(path)})
        write_json(self.layout,p)
        self.plan['actions']['Stud']['over']=['cover']
        del self.mapping['checks']['stud-seat']
        v=self.run_trial(previous=False)['actions']['Stud']
        info=v['poses']['off']['ownership']
        self.assertGreater(info['upperLayers']['cover'],0)
        self.assertEqual(info['assigned']['cover'],0)
        self.assertIn('receiver-not-exposed/cover',v['reasons'])
        self.assertEqual(v['route'],'plan')

    def test_missing_main_with_visible_follower(self):
        p=read(self.layout)
        cover=self.layout.parent/'cover.png'
        Image.new('RGBA',(171,169),'navy').save(cover)
        p['layers'].append(dict(id='cover',name='cover',x=220,y=116,w=171,h=169,
                                path=cover.name,hash=digest(cover)))
        write_json(self.layout,p)
        del self.mapping['checks']['frame']
        v=self.run_trial(previous=False)['actions']['Buckle']
        self.assertIn('primary-not-visible',v['reasons'])
        self.assertFalse(v['blockers'])

    def test_hard_promises_and_empty_samples(self):
        self.mapping['checks']['stud-seat']['air']=[486,190,488,192]
        self.mapping['checks']['frame']['open']=[230,192,235,199]
        self.mapping['paint']['upper-rim']['samples']=[273,72,275,77]
        result=self.run_trial()
        self.assertEqual(result['status'],'blocked')
        self.assertTrue(any('open' in s for s in result['blockers']))
        self.assertTrue(any('air' in s for s in result['blockers']))
        self.assertEqual(result['paint']['upper-rim']['declaration']['outside']['pixels'],10)
        self.mapping['paint']['upper-rim']['allowed']=[260,116,313,143]
        self.assertEqual(self.run_trial()['paint']['upper-rim']['pending'],53*27)

    def test_opening_blocks_cross_material_and_surface(self):
        self.mapping['checks']['frame']['air']=[280,119,290,123]
        self.assertEqual(self.run_trial()['paint']['upper-rim']['outsideSurface'],40)
        self.mapping['paint']['upper-rim']['repair']=[260,109,313,143]
        self.assertEqual(self.run_trial()['paint']['upper-rim']['exposedRepair']['pixels'],53*7)

    def test_rounded_coverage_is_not_a_hidden_surface(self):
        # Two translucent colours round up to an opaque stack.
        def faint(a, tile):
            a[130-tile['y'],291-tile['x'],3]=254
        for layer in ('shade','buckle'):
            self.edit('v02',layer,faint)
        result=self.run_trial(previous=False)
        self.assertEqual(result['status'],'blocked')
        self.assertEqual(result['paint']['upper-rim']['exposedRepair'],
                         dict(pixels=1,box=[291,130,292,131]))

    def test_follower_cannot_hide_a_new_opening(self):
        def patch(alpha):
            def apply(a, tile):
                y,x=171-tile['y'],239-tile['x']
                a[y:y+4,x:x+4,3]=alpha
            return apply
        for tag in ('v01','v02'):
            self.edit(tag,'shade',patch(255))
        self.edit('v02','buckle',patch(0))
        item=self.run_trial()['actions']['Buckle']
        self.assertEqual(item['coverageChanged'],0)
        self.assertEqual(item['primaryChanged'],16)
        self.assertIn('primary-opening-changed',item['reasons'])
        self.assertNotIn('opening-changed',item['reasons'])

    def test_invisible_old_layer_and_explicit_scope(self):
        self.edit('v01','stud',lambda a,q:a.fill(0))
        self.mapping['checks']['stud-seat']['scope']=[70,50,82,80]
        v=self.run_trial()['actions']['Stud']
        self.assertIn('previous-not-visible',v['reasons'])
        self.assertIn('scope-misses-motion/stud-seat',v['reasons'])
        self.assertEqual(v['route'],'inspect')

    def test_version_and_source_files_stay_bound(self):
        self.mapping['previous']='v01'
        with self.assertRaisesRegex(ValueError,'use --before'):
            self.run_trial()
        del self.mapping['previous']
        self.original.write_bytes((self.root/'v01/stud.png').read_bytes())
        with self.assertRaisesRegex(ValueError,'registered flat stack'):
            self.run_trial()

    def test_local_mask_and_path_checks(self):
        mask=self.root/'mask.png'
        Image.new('L',(2,2),255).save(mask)
        region=dict(path='mask.png',origin=[230,192],sha256=digest(mask))
        self.mapping['checks']['frame']['carry']=region
        self.assertFalse(self.run_trial()['blockers'])
        Image.new('L',(2,2),0).save(mask)
        with self.assertRaisesRegex(ValueError,'mask changed'):
            self.run_trial()
        region['path']='../mask.png'
        with self.assertRaises(ValueError):
            self.run_trial()

    def test_cli_exit_codes(self):
        run=[sys.executable,'-B','-E','-s','-X','utf8','-m','turnrig.split_review']
        plan=self.root/'plan.json'
        path=self.root/'map.json'
        def call(*args):
            return subprocess.run([*run,*args],cwd=Path(__file__).resolve().parents[1],
                                  text=True,encoding='utf8',capture_output=True)
        result=call('plan',plan)
        self.assertEqual(result.returncode,0,result.stderr)
        self.assertEqual(len(json.loads(result.stdout)['tests']),3)
        task=['check',plan,self.original,self.layout]
        result=call(*task,self.root/'one','--map',path)
        self.assertEqual(result.returncode,0,result.stderr)
        result=call(*task,self.root/'two','--map',path,'--before',self.older,'--before-map',path)
        self.assertEqual(result.returncode,1,result.stderr)
        self.assertEqual(json.loads(result.stdout)['handoff'],['Stud'])


if __name__=='__main__':
    unittest.main()
