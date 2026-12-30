"""Synthetic behavior cases for the receiving window. No renderer, original model or VTS required."""
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import sys
import unittest
from unittest.mock import patch

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'.agents/skills/animare/scripts'))
import flow
import physics_qc as qc
from physics_capture import commands


def fixture():
    skip = {'omit': 'Synthetic strand only'}
    plan = dict(format=qc.FORMAT, yaw='Yaw', body='Body', secondary=skip, chains=[
        dict(name='strand', root=['Hair', 100, 150], mid=['Hair', 100, 340], tip=['Hair', 130, 540],
             edge=['left', 510, 540])], **dict.fromkeys(qc.FACE, skip))
    spec = dict(parameters={k: dict(min=-1, default=0, max=1) for k in ('Yaw','Body','M','T')},
                controls=[dict(kind='warp', layers=['Hair'], forms=[
                    dict(key={key: n}, offsets=[[n, 0]]) for n in (-1,0,1)]) for key in ('M','T')], opacity={})
    layout = dict(layers=[dict(name='Hair', rect=dict(left=0, top=0, width=700, height=700))])
    origins = {'M': {'Yaw'}, 'T': {'Yaw'}}
    jobs, skipped = qc.protocol(plan, spec, layout, origins)
    data = dict(idleError={'Yaw':0,'Body':0}, idle={p:[0.]*qc.COUNT for p in origins}, tests={})
    for label, job in jobs.items():
        main = commands(job, {'Yaw':0, 'Body':0})[:-1]
        rows = {p:[r[p] for r in main] for p in job['inputs']}
        sign = 1 if label.endswith('+') else -1
        m = sign*np.interp(np.arange(qc.COUNT), [30,54,72,94,122], [0,3,-1.5,.5,0])
        t = sign*np.interp(np.arange(qc.COUNT), [30,54,65,86,105,145], [0,2,6,-3,1,0])
        rows.update(M=(m/10).tolist(), T=(t/10).tolist())
        trace = np.column_stack((np.zeros(qc.COUNT), m, t))
        visible = [[150+round(x),150] for x in t[57:115]] if job['kind'] != 'tiny' else []
        data['tests'][label] = dict(errors={'Yaw':0,'Body':0}, imageError=0, rows=rows,
                                    chains=[dict(addedX=trace.tolist(), visible=visible)], boxes=[])
    return plan, spec, layout, origins, jobs, skipped, data


class MotionCases(unittest.TestCase):
    def setUp(self):
        self.plan, self.spec, self.layout, self.origins, self.jobs, self.skipped, self.data = fixture()

    def decide(self):
        return qc.judge(self.spec, self.jobs, self.skipped, [], self.data)

    def test_separate_signs_and_scales(self):
        result = self.decide()
        self.assertEqual(result['status'], 'limited')
        self.assertEqual(len(result['trials']), 8)
        self.assertEqual(result['trials']['turn-']['chains'][0]['lagFrames'], 11)
        self.assertEqual(self.jobs['together+']['inputs'], {'Yaw':.2,'Body':.2})
        self.assertEqual(self.jobs['wide-']['inputs'], {'Yaw':-.6})

    def test_static_offset_even_when_doubled(self):
        sample = self.data['tests']['turn+']['chains'][0]
        for gain in (1, 2):
            sample['addedX'][54:174] = [[0, -3*gain, 5*gain]]*120
            sample['visible'] = [[150+5*gain, 150]]*58
            result = self.decide()
            self.assertIn('turn+/strand/no-follow-through', result['blockers'])
            self.assertFalse(result['trials']['wide+']['blockers'])

    def test_opposite_synchronous_outputs(self):
        for point in self.data['tests']['turn-']['chains'][0]['addedX']:
            point[1] = -point[2]/2
        self.assertIn('turn-/strand/no-ordered-peaks', self.decide()['blockers'])

    def test_unrelated_edge_or_single_pixel_spike(self):
        sample = self.data['tests']['together-']['chains'][0]
        for series in ([[x,x] for x,_ in sample['visible']], [[150,150]]*57+[[210,150]]):
            sample['visible'] = series
            self.assertIn('together-/strand/insufficient-visible-swing', self.decide()['blockers'])

    def test_no_reverse_or_no_settle(self):
        sample = self.data['tests']['turn+']['chains'][0]
        for i, point in enumerate(sample['addedX'][57:115]):
            point[2] = 8-i*.08
        sample['addedX'][-1][2] = 5
        result = self.decide()
        self.assertIn('turn+/strand/no-reversal', result['blockers'])
        self.assertIn('turn+/strand/not-settled', result['blockers'])

    def test_missing_excitation_and_truncated_data(self):
        self.data['tests']['turn+']['rows']['Yaw'] = [0]*qc.COUNT
        self.assertEqual(self.decide()['status'], 'incomplete')
        self.data['tests'].pop('turn-')
        with self.assertRaises(ValueError):
            self.decide()

    def test_blink_without_physical_route(self):
        self.plan['blinkL'] = dict(axis='EyeOpen', targets=[['Pupil',200,200,280,260]])
        self.spec['parameters']['EyeOpen'] = dict(min=0, default=1, max=1)
        self.layout['layers'].append(dict(name='Pupil'))
        jobs, skipped = qc.protocol(self.plan, self.spec, self.layout, self.origins)
        blink = jobs['blinkL-']
        self.assertEqual(blink['boxes'][0]['outputs'], [])
        rest = {'EyeOpen':1, 'Yaw':0, 'Body':0}
        raw = [r['EyeOpen'] for r in commands(blink, rest)[:-1]]
        self.assertEqual(min(raw), 0)
        self.assertEqual(raw[blink['stop']], 1)
        errors = dict.fromkeys(rest, 0)
        result = qc.judge(self.spec, {'blinkL-':blink}, skipped, [], dict(
            idleError=errors, idle=self.data['idle'], tests={'blinkL-':dict(
                rows={'EyeOpen':raw}, errors=errors, imageError=0, boxes=[[]], chains=[])}))
        self.assertIn('blinkL-/Pupil/no-route', result['blockers'])

    def test_omissions_are_explicit(self):
        del self.plan['gazeY']
        with self.assertRaises(ValueError):
            qc.protocol(self.plan, self.spec, self.layout, self.origins)

    def test_selection_requires_current_proof_and_pins_it(self):
        build = dict(version='v01', input='I', receipt='R', artQC={'status':'clear'})
        with TemporaryDirectory() as root, patch.object(flow, 'inspect', side_effect=lambda *a: deepcopy(build)):
            case = Path(root).resolve()
            out, src = case/'proof', case/'v01/source'
            out.mkdir()
            src.mkdir(parents=True)
            plan = src/'physics-qc.json'
            flow.write_new(plan, self.plan)
            binding = dict(version='v01', input='I', receipt='R', diagnostic=False, plan=flow.sha(plan))
            ctx = (binding, self.spec, self.layout, self.origins, self.jobs, self.skipped, [])
            trace = out/'measurements.json'
            flow.write_new(trace, dict(binding=binding, data=self.data))
            report = qc.report(ctx, self.data, flow.sha(trace))
            with self.assertRaises(ValueError):
                flow.select(case,'select','v01')
            with patch.object(qc, 'inputs', return_value=ctx):
                flow.write_new(out/'report.json', report | {'status':'pass'})
                with self.assertRaises(ValueError):
                    flow.select(case,'select','v01',physics_qc=out)
                self.assertFalse((case/'selection.json').exists())
                (out/'report.json').unlink()
                flow.write_new(out/'report.json', report)
                changed = (binding | {'receipt':'other'}, *ctx[1:])
                with patch.object(qc, 'inputs', return_value=changed), self.assertRaises(ValueError):
                    flow.select(case,'select','v01',physics_qc=out)
                result = flow.select(case,'select','v01',physics_qc=out)
                self.assertEqual(result['physicsQC']['status'], 'limited')
                trace.write_bytes(trace.read_bytes()+b'\n')
                with self.assertRaises(ValueError):
                    flow.current(case)


if __name__ == '__main__':
    unittest.main()
