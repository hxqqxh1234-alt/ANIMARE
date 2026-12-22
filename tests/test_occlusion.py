"""Tests for ear apertures and for non-character-specific cage interpolation."""
import unittest
from dataclasses import asdict
import numpy as np
from PIL import Image,ImageDraw
from turnrig.articulation import Ears
from turnrig.cervical import Neck
from turnrig.jointcheck import audit,Grid
from turnrig.model import Plan,validate
from turnrig import occlusion
from test_articulation import specimen

class OcclusionTest(unittest.TestCase):
    def test_default_packing_contract(self):
        from contextlib import nullcontext
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from unittest.mock import patch
        from turnrig.model import read_json
        from turnrig.bundle import _check_tiles
        class Editor:
            def edit(self,operation,**args):
                if operation=='settings_update':self.settings=args['changes']
            def query(self,key):
                p=self.settings.get('texturePadding',2)
                return dict(tiles=[dict(layer_id='ear_R',page=0,x=p,y=p,width=20,height=20,rotation=0)])
        layout=dict(layers=[dict(id=k,name=k,image=dict(path='a.png',width=20,height=20))
                            for k in ('ear_R','aperture_R')])
        with TemporaryDirectory() as t:
            root=Path(t)
            (root/'layers').mkdir()
            Image.new('RGBA',(20,20),'red').save(root/'layers/a.png')
            for settings in ({},{'atlasSize':1024},{'texturePadding':3}):
                original=settings.copy()
                with patch('turnrig.editor.editor',return_value=nullcontext(Editor())):
                    path=occlusion.neutral_placement(None,root,layout,settings)
                tiles=read_json(path)['tiles']
                _check_tiles(layout,dict(settings=settings),tiles)
                self.assertEqual(list(tiles),['aperture_R','ear_R'])
                self.assertEqual(settings,original)

    def test_preserves_neutral_alpha_and_mirrors(self):
        for s in (26,53,91,170,240):
            im=Image.new('RGBA',(s,s+11))
            ImageDraw.Draw(im).ellipse((1,2,int(s*.87),s+7),fill='white')
            a,b=occlusion.make('ear_R',im)
            c,d=occlusion.make('ear_L',im.transpose(Image.Transpose.FLIP_LEFT_RIGHT))
            self.assertEqual(b,d)
            self.assertEqual(a.tobytes(),c.transpose(Image.Transpose.FLIP_LEFT_RIGHT).tobytes())
            region=np.asarray(a)[b:b+im.height,b:b+im.width,3]
            self.assertTrue(np.all(region[np.asarray(im)[:,:,3]>0]==255))

    def test_painted_occlusion_preserves_rim_and_internal_clip(self):
        for degrees in (17,30,45):
            data,l=specimen()
            data={'F00':data['F00']}
            plan=Plan('Subject')
            plan.param('Yaw',-degrees,degrees)
            l.update(format='psd2live-layout',version=1)
            for k in ('ear_R','ear_L'):
                l['layers'].insert(0,dict(name=occlusion.name(k),
                    rect=dict(left=111,top=231,width=84,height=131)))
            ears=Ears.fit(data,l,yaw_limit=degrees)
            l['layers'].append(dict(name='inner'))
            plan.spec['clips']['inner']='ear_R'
            occlusion.bind(plan,ears,l,'Yaw')
            self.assertEqual(validate(plan.spec,l)['masks'],1)
            self.assertEqual(plan.spec['clips'],{'inner':'ear_R'})
            self.assertEqual(set(plan.spec['opacity']),{'aperture_R','aperture_L'})
            self.assertTrue(all(row['opacity']==0 for v in plan.spec['opacity'].values() for row in v))
            for layer in ('ear_R','ear_L'):
                self.assertTrue(all(v==1 for _,v in ears.visibility(layer,True)))
            self.assertFalse(plan.spec['controls'])

    def test_scaled_joint_audit(self):
        for w,tx,ty in [(.4,11,17),(1,5,9),(2.35,-15,-8)]:
            data,l=specimen(w,tx,ty)
            ears=Ears.fit(data,l)
            joint=Neck.fit(ears,data,l)
            plan=Plan('Subject')
            ax,ay,az='ParamAngleX','ParamAngleY','ParamAngleZ'
            keys={ax:[-30,-22.5,-15,-7.5,0,7.5,15,22.5,30],ay:[-30,-15,0,15,30]}
            for p in (ax,ay,az):
                plan.param(p,-30,30)
            for k in ('ear_R','ear_L','hair'):
                x0=(73 if k=='ear_R' else 321 if k=='ear_L' else 75)
                def project(x,y,**args):
                    a=args[ax]
                    if k=='hair':
                        return x+w*63*ears.frame.theta(a),y
                    return ears.ear(k).project(x,y,a,args[ay])
                plan.warp('Orbit_'+k,[k],(tx+x0*w,ty+208*w,(450 if k=='hair' else 206)*w,w*208),
                          (10,6),keys,project)
            joint.bind(plan,['neck'],ax,ay,az)
            trace={'ears':asdict(ears),'neck':asdict(joint)}
            result=audit(plan.spec,trace,17)
            self.assertTrue(result['ok'],result['problems'])
            self.assertTrue(all(row['nonPositive']==0 for row in result['cages'].values()))

    def test_bilinear_interior_flip(self):
        # Two positive determinants at 0 and 180 degrees collapse at the midpoint.
        controls=[]
        for a in (-1,1):
            for b in (-1,1):
                d=([[0.,0.]]*4 if a<0 else [[1.,1.],[-1.,1.],[1.,-1.],[-1.,-1.]])
                controls.append(dict(key={'ParamAngleX':a,'ParamAngleY':b},offsets=d))
        grid=Grid(dict(id='interior',cols=1,rows=1,rect=[0.,0.,1.,1.],forms=controls))
        self.assertEqual(grid.corners(2)['nonPositive'],0)
        self.assertGreater(grid.corners(41)['nonPositive'],0)

if __name__=='__main__':unittest.main()
