"""Functional checks for the Skill's pre-cut estimates and a TurnRig envelope."""
from copy import deepcopy
import json
from pathlib import Path
import re
import subprocess
import sys
import unittest

import numpy as np

HERE = Path(__file__).resolve().parent
SKILL = HERE.parent / '.agents/skills/animare'
sys.path.insert(0, str(SKILL/'scripts'))
HERE = HERE/'data'
from check_contacts import evaluate
from turnrig.underpaint import reveal_zone


def read(p):
    return json.loads(p.read_bytes())


class Contacts(unittest.TestCase):
    def setUp(self):
        self.case=read(HERE/'clasp.json')
        self.c=self.case['contacts'][0]
        self.p=self.c['points'][0]

    def run_one(self):
        return evaluate(self.case)['contacts'][self.c['id']]

    def test_external_example(self):
        before=deepcopy(self.case)
        self.assertEqual(evaluate(self.case),read(HERE/'clasp-result.json'))
        r=self.run_one()
        self.assertEqual(self.case,before)
        self.assertEqual(r['riskSample']['pose'],'转身')
        self.assertEqual(r['bounds'][0]['inwardPose'],'起步')
        self.assertEqual(r['sampledXY'],[-6,7,-1,14])
        self.assertEqual(r['bounds'][0]['lateral'],[-1,14])

    def test_guide_example(self):
        s=(SKILL/'references/parts-plan.md').read_text(encoding='utf-8')
        data=json.loads(re.search(r'```json\n(.*?)\n```',s,re.S).group(1))
        b=next(iter(evaluate(data)['contacts'].values()))['bounds'][0]
        self.assertEqual((b['inward'],b['lateral']),(8,[-1,6]))

    def test_matches_turnrig_for_translation(self):
        bounds=self.run_one()['sampledXY']
        base=np.full((48,64),255,np.uint8)
        cover=np.zeros_like(base)
        cover[8:33,16:52]=255
        zone=reveal_zone(base,[(cover,bounds)])
        expected=np.zeros_like(base,dtype=bool)
        for x in range(-6,8):
            for y in range(-1,15):
                moved=np.zeros_like(cover)
                moved[8+y:33+y,16+x:52+x]=255
                expected |= (cover>0) & (moved==0)
        np.testing.assert_array_equal(zone>0,expected)
        self.assertTrue((zone[22,16:23]==255).all())
        self.assertEqual(zone[22,23],0)

    def test_common_motion_disappears(self):
        self.p['backShift']=deepcopy(self.p['frontShift'])
        r=self.run_one()
        self.assertEqual(r['sampledXY'],[0]*4)
        self.assertEqual(r['riskSample']['slip'],0)
        self.assertIsNone(r['bounds'][0]['inwardPose'])
        self.assertEqual(r['bounds'][0]['lateralPoses'],[None,None])

    def test_normal_and_rounding(self):
        self.p['intoCover']=[0,-7]
        self.p['frontShift'][1][1]=-2.05
        r=self.run_one()
        self.assertEqual(r['sampledXY'],[-6,7,-2,14])
        self.assertAlmostEqual(r['bounds'][0]['inward'],1.05)
        self.assertEqual(r['bounds'][0]['lateral'],[-6,7])

    def test_inward_only(self):
        self.p['intoCover']=[-3,-4]
        self.p['frontShift']=[[0,0],[5,3],[7,3],[4,4]]
        self.p['backShift']=[[0,0]]*4
        b=self.run_one()['bounds'][0]
        self.assertEqual(b['inward'],0)
        self.assertIsNone(b['inwardPose'])

    def test_neighbour_of_anchor(self):
        self.c['relation']='continuous'
        self.p.pop('intoCover')
        self.c['points'].append(deepcopy(self.p))
        self.p['backShift']=self.p['frontShift']
        self.c['points'][1]['at']=[80,70]
        self.assertNotIn('overAllowance',self.run_one())
        self.c['allowance']=4.5
        self.assertTrue(self.run_one()['overAllowance'])
        self.assertEqual(self.run_one()['riskSample']['at'],[80,70])
        self.c['relation']='attached'
        self.c['allowance']=self.run_one()['riskSample']['slip']
        self.assertFalse(self.run_one()['overAllowance'])

    def test_crossing(self):
        self.c['relation']='crossing'
        self.c['strokes']=['cord','cord']
        with self.assertRaises(ValueError):self.run_one()
        self.c['strokes']=['cord','seam']
        self.assertEqual(self.run_one()['strokes'],['cord','seam'])
        self.assertNotIn('overAllowance',self.run_one())

    def test_invalid(self):
        for obj,k,values in [
            (self.p,'frontShift',[[],[[0,0]]*3,[None]*4,[[True,1]]*4]),
            (self.p,'at',[[1],['x',2],None,[1,float('nan')]]),
            (self.p,'intoCover',[[0,0],[True,0],[1,float('inf')]]),
            (self.c,'relation',['overlap2',None]),
            (self.c,'exclude',[[],True,['']]), (self.c,'reveal',[[]]),
            (self.c,'points',[[]]), (self.case,'poses',[[],['a']*4]),
            (self.case,'contacts',[[],[self.c,self.c]])]:
            old=obj[k]
            for value in values:
                obj[k]=value
                with self.subTest(key=k,value=value):
                    with self.assertRaises(ValueError):self.run_one()
            obj[k]=old
        self.c['relation']='attached'
        for val in [-1,float('nan'),True,'0']:
            self.c['allowance']=val
            with self.assertRaises(ValueError):self.run_one()

    def test_cli_success_and_bad_input(self):
        cmd=[sys.executable,'-B','-E','-s','-X','utf8',SKILL/'scripts/check_contacts.py']
        self.assertEqual(json.loads(subprocess.check_output(cmd+[HERE/'clasp.json'])),evaluate(self.case))
        p=subprocess.run(cmd+[HERE/'clasp-result.json'],capture_output=True)
        self.assertEqual(p.returncode,2)
        self.assertNotIn(b'Traceback',p.stderr)


if __name__=='__main__':
    unittest.main(verbosity=2)
