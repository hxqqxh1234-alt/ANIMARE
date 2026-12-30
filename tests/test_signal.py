"""Small end-to-end fixture for turn, motion and package review."""
from copy import deepcopy
import base64
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
import unittest

from tools import signal_example as signal
from studio.pack_source import comparable
from turnrig.model import read_json, write_json
import body_actions
import hair_paths
import j4
import physics_pairs


class SignalTests(unittest.TestCase):
    def test_portable_project(self):
        with TemporaryDirectory() as d:
            root = Path(d)/'signal'
            path = signal.make(root)
            packet = read_json(path)
            self.assertEqual(packet['kind'], 'turnrig')
            files = packet['files']
            self.assertEqual(len(files), 15)
            saved = root/'case/v01/input'
            for name, value in files.items():
                if name != 'recipe.json':
                    self.assertEqual(base64.b64decode(value, validate=True), (saved/name).read_bytes())
            report = read_json(root/'case/art-review/report.json')
            self.assertFalse(report['blockers'] or report['pending'])
            with self.assertRaises(FileExistsError):
                signal.make(root)
            self.assertEqual(path.read_bytes(), signal.packet(saved))
            pair = read_json(root/'Signal-AB.animare')
            self.assertNotEqual(pair['id'], packet['id'])
            self.assertEqual([k for k,v in pair['files'].items() if v != files[k]], ['recipe.json'])
            cfg = hair_paths.load(saved/'poses.json')
            _, chain, axes = hair_paths.chain(cfg, 'Needle')
            self.assertEqual([c['control'] for c in hair_paths.summary(chain)], ['Bank','Spindle','Readout'])
            self.assertIn('ParamDial', axes)
            self.assertNotIn('ParamCord', axes)
            with self.assertRaises(ValueError):
                hair_paths.chain(cfg, 'missing')

    def test_source_pair_cannot_change_membership(self):
        b, a = signal.controls(False), signal.controls(False, flat=True)
        self.assertEqual(comparable(b, a), a['controls'])
        self.assertNotEqual(b['controls'], a['controls'])
        with self.assertRaises(ValueError):
            comparable(b, signal.controls(True))
        a['controls'][0]['layers'].reverse()
        with self.assertRaises(ValueError):
            comparable(b, a)

    def test_shared_split_plan_across_versions(self):
        with TemporaryDirectory() as d:
            root = Path(d).resolve()
            original = root/'sample'
            signal.make(original)
            plan = root/'plan.json'
            sketch = dict(format='animare.split/1', canvas=[600,600], view=[300,300],
                          actions=dict(Needle=dict(shift=[7,0], over=['Housing'])))
            write_json(plan, sketch)
            for production in (False, True):
                case = root/str(production)
                signal.flow.intake(case, original/'source.png', production=production, split_plan=plan)
                for name in ('v01','v02'):
                    for sub in ('source','input'):
                        shutil.copytree(original/'case/v01'/sub, case/name/sub)
                first = signal.flow.quality(case,'v01',case/'proof')
                self.assertEqual(first['scope']['split']['first'], ['Needle'])
                self.assertFalse(first['pending'] or first['blockers'])
                with self.assertRaisesRegex(ValueError, 'record previous'):
                    signal.flow.quality(case,'v02')
                write_json(case/'v02/source/split-map.json', dict(previous='v01'))
                second = signal.flow.quality(case,'v02')
                self.assertEqual(second['scope']['split']['compared'], 'v01')
                self.assertFalse(second['pending'] or second['blockers'])
                write_json(case/'split-plan.json', sketch | dict(view=[200,200]))
                with self.assertRaisesRegex(ValueError, 'intake split plan changed'):
                    signal.flow.production_parts(case/'v02')

    def test_interrupt(self):
        spec = signal.controls(True)
        groups, files = signal.actions(spec)
        for name in ('Port', 'Starboard', 'Both'):
            motion = files[groups[name][0]['File']]
            values = {c['Id']:c['Segments'][1::3] for c in motion['Curves']}
            self.assertEqual(set(values), {signal.LEFT,signal.RIGHT})
            for key, channel in values.items():
                self.assertEqual(len(channel), 97)
                self.assertEqual(channel[:7]+channel[-10:], [0]*17)
                self.assertEqual(max(channel), int(name=='Both' or name=='Port' and key==signal.LEFT
                                                   or name=='Starboard' and key==signal.RIGHT))
        sweep = files['Sweep.motion3.json']
        self.assertEqual(sweep['Meta']['TotalSegmentCount'], 144*4)
        self.assertFalse({'ParamLink','ParamCord'} & {c['Id'] for c in sweep['Curves']})

    def test_follow_and_shortcuts_respect_owners(self):
        spec = signal.controls(True)
        original = dict(Version=1, FileReferences=dict(Model='Signal.model3.json'),
                        ParameterSettings=[], Hotkeys=[], ModelID='fixture')
        turns = {signal.YAW:('FaceAngleX',(-25,25),(-12,12),18)}
        cfg = body_actions.follow(spec, original, turns=turns, breath=signal.RIGHT)
        self.assertFalse(original['ParameterSettings'])
        self.assertTrue(cfg['ParameterSettings'][1]['UseBreathing'])
        cfg['ParameterSettings'][0]['Smoothing'] = 33
        self.assertEqual(cfg, body_actions.follow(spec, cfg, turns=turns))
        keys = [(0,0),(3,0),(5,1),(10,0),(19,0)]

        def add(pid, profile=cfg, name='Raise', rows=keys):
            return body_actions.presets(spec, {}, {name:('Raise', 2, {pid:rows})},
                                        channels=[pid], profile=profile)
        _, _, extra = add(signal.LEFT)
        self.assertEqual(extra['Hotkeys'][0]['Triggers']['ScreenButton'], 2)
        self.assertFalse(cfg['Hotkeys'])
        for pid in ('ParamDial','ParamCord',signal.YAW,signal.RIGHT,'Missing'):
            with self.assertRaises(ValueError):
                add(pid)
        with self.assertRaises(ValueError):
            add(signal.LEFT, extra, 'New')
        with self.assertRaises(ValueError):
            add(signal.LEFT, name='../Raise')
        with self.assertRaises(ValueError):
            add(signal.LEFT, rows=keys[:-1]+[(11,0)])
        for pid in ('ParamDial','ParamCord'):
            with self.assertRaises(ValueError):
                body_actions.follow(spec, original, turns={}, breath=pid)

    def test_static_reset_is_local(self):
        spec = signal.controls(True)
        outputs = ['ParamLink','ParamCord']
        groups = [dict(Id='Drive'+str(i), Input=[dict(Source=dict(Id=source))],
                       Output=[dict(Destination=dict(Id=dest))])
                  for i, (source,dest) in enumerate(zip([signal.YAW, outputs[0]], outputs))]
        info = physics_pairs.channels(spec,groups)
        self.assertEqual(info['ParamLink']['downstream'], [dict(group='Drive1',order=1)])
        self.assertEqual(info['ParamCord']['controls'], ['Swing'])
        params = spec['parameters']
        frame = {k:p['max'] for k,p in params.items()}
        pair = physics_pairs.pairs(params,[frame],info,[0],['ParamLink'])
        self.assertEqual(pair['f000000_live'], frame)
        self.assertEqual(pair['f000000_reset'], frame | dict(ParamLink=0))
        for frames, reset in [([0,0],None), ([2],None), ([0],[signal.YAW]), ([-1],None)]:
            with self.assertRaises(ValueError):
                physics_pairs.pairs(params,[frame],info,frames,reset)
        with self.assertRaises(ValueError):
            physics_pairs.channels(spec,groups+groups)

    def test_resample_and_mapped_extent(self):
        donor = dict(kind='warp', id='Patch', rect=[0,0,2,2], cols=1, rows=1, forms=[
            dict(key={'yaw':1},offsets=[[0,0],[2,0],[0,2],[2,2]])])
        cfg = dict(layers=['Stripe'],rect=[10,20,4,6],source_anchor=[0,0],
                   target_anchor=[10,20],scale=[2,3],grid=[2,2])
        old = deepcopy(donor)
        result, outside = j4.transfer(donor, **cfg)
        self.assertEqual(outside, 0)
        self.assertEqual(result['forms'][0]['offsets'][4], [2,3])
        self.assertEqual(donor, old)
        wide, outside = j4.transfer(donor, **(cfg | dict(rect=[10,20,5,6])))
        self.assertEqual(outside, 3)
        self.assertEqual(wide['forms'][0]['offsets'][-1], [4,6])
        for change in (dict(grid=[1,0]),dict(layers='Stripe'),dict(scale=[-1,1])):
            with self.assertRaises(ValueError):
                j4.transfer(donor, **(cfg | change))
        for change in (dict(kind='rotation'),dict(cols=0),dict(forms=[])):
            with self.assertRaises(ValueError):
                j4.transfer(donor | change, **cfg)
