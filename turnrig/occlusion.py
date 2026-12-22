"""The painted cheek and foreground locks occlude the ear in draw order.

Legacy templates may still reserve a neutral matte in the texture atlas.
Its free edge does not describe a foreground occluder.
"""
from __future__ import annotations
from math import ceil
from PIL import Image
from .articulation import SIDES, box, clamp, ease
from .model import require

def name(layer):
    return 'aperture_'+layer.rsplit('_',1)[-1]


def make(layer,neutral):
    """Generate a padded one-sided matte from the unmodified auricle alpha."""
    side=SIDES[layer]
    alpha=neutral.getchannel('A')
    w,h=alpha.size
    pad=max(4,ceil(w*.078))
    feather=max(1.8,.043*w)
    # Parameterise horizontal distance from the outside for both ears.
    if side<0:
        alpha=alpha.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
    edge=[]
    for y in range(h):
        bounds=alpha.crop((0,y,w,y+1)).getbbox()
        edge.append(bounds[0] if bounds else None)
    require(any(x is not None for x in edge),'empty '+layer)
    extent=w+2*pad
    reach=max(1,round(.066*h))
    result=Image.new('L',(extent,h+2*pad))
    data=[]
    curve=[]
    for yy in range(-pad,h+pad):
        y=clamp(yy,0,h-1)
        # Include the entire neutral envelope. Smooth the free border on
        # both sides of a lobe, including the extrapolated hidden region.
        u=min((e for e in edge[max(0,y-reach):y+reach+1] if e is not None),default=0)
        curve.append(min(u,int(w*.42)))
    # Keep the original rim solid. A short, smooth sub-pixel transition
    # removes the stair-step that results from integer source-alpha runs.
    radius=max(2,round(.042*h))
    for i,x0 in enumerate(curve):
        taps=[(radius+1-abs(k),curve[clamp(i+k,0,len(curve)-1)]) for k in range(-radius,radius+1)]
        u=min(sum(a*b for a,b in taps)/sum(a for a,b in taps),x0+.025*w)
        data.extend(round(255*ease((x-u)/feather)) for x in range(extent))
    result.putdata(data)
    if side<0:
        result=result.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
    matte=Image.new('RGBA',result.size,'white')
    matte.putalpha(result)
    return matte,pad


def bind(plan,ears,layout,param,*,rear=None):
    """Keep inner-ear clips intact. Never clip an ear to its own moving silhouette."""
    from .scalp import Scalp
    require(plan.scalp is None, 'ear binding already registered')
    for layer in SIDES:
        mask=name(layer)
        if box(layout,mask) is None: continue
        limit=ears.frame.yaw_limit
        plan.opacity([mask],param,[(-limit,0.),(0.,0.),(limit,0.)])
    plan.scalp=Scalp(ears,layout,param,rear,scale=plan.spec['scale'])
    plan.scalp.bind(plan.spec)

def neutral_placement(exe,art,layout,settings):
    """Reserve the neutral drawing's UVs before adding auxiliary masks.

    An additional mask must not shuffle small lashes, glints and teeth to
    different texels. Ask the editor to pack the unmodified drawing first.
    This is recalculated on every generation and requires no earlier project.
    """
    from pathlib import Path
    from shutil import copyfile
    from tempfile import TemporaryDirectory
    from .model import write_json
    from .editor import editor
    art=Path(art)
    mask_ids={name(k) for k in SIDES}
    masks=[l for l in layout['layers'] if l['name'] in mask_ids]
    if not masks:return None
    neutral=dict(layout,layers=[])
    # The editor's own unconfigured padding may be smaller than the bundle
    # validator's default. Use the same reservation for plates and masks,
    # including when a new layout omits the optional texture settings.
    packing={'atlasSize':4096,'texturePadding':8,**settings}
    with TemporaryDirectory(dir=art) as directory,editor(exe) as api:
        dest=Path(directory)
        for l in layout['layers']:
            if l in masks:continue
            label=f'TRPlate{len(neutral["layers"]):03}'
            file=label+'.png'
            src=(art/'layers'/l['image']['path']).resolve(strict=True)
            require(src.is_relative_to((art/'layers').resolve()),'unregistered atlas input')
            copyfile(src,dest/file)
            neutral['layers'].append(dict(l,name=label,image=dict(l['image'],path=file)))
        write_json(dest/'layout.json',neutral)
        api.edit('project_import_layout',path=str(dest/'layout.json'))
        api.edit('settings_update',changes=packing)
        raw=api.query('atlas_get')['tiles']
    side,pad=packing['atlasSize'],packing['texturePadding']
    items={l['id']:l['image'] for l in neutral['layers']}
    pins={r['layer_id']:{k:r[k] for k in ('page','x','y')} for r in raw}
    require(items.keys()==pins.keys(),'neutral atlas incomplete')
    require(all((r['width'],r['height'])==(items[r['layer_id']]['width'],items[r['layer_id']]['height'])
                and r['rotation']==0 for r in raw),'neutral atlas requires unscaled tiles')
    occupied=[(r['page'],r['x']-pad,r['y']-pad,r['x']+r['width']+pad,r['y']+r['height']+pad)
              for r in raw]
    auxiliary={}
    for l in masks:
        w,h=[l['image'][k]+2*pad for k in ('width','height')]
        # Test all lower-right corners, including the first row on a fresh page.
        def free():
            for page in range(max(r[0] for r in occupied)+2):
                obstacles=[r[1:] for r in occupied if r[0]==page]
                for y in sorted({0}|{r[3] for r in obstacles}):
                    if y+h>side:continue
                    for x in sorted({0}|{r[2] for r in obstacles}):
                        if x+w>side:continue
                        if all(x+w<=a or y+h<=b or x>=u or y>=v for a,b,u,v in obstacles):
                            return page,x,y
            raise ValueError('mask does not fit in atlas')
        page,x,y=free()
        auxiliary[l['id']]=dict(page=page,x=x+pad,y=y+pad)
        occupied.append((page,x,y,x+w,y+h))
    path=art/'atlas.json'
    # The editor eagerly repacks unpinned tiles. Auxiliary plates can be
    # larger than the parts they displace and occupy those exact slots
    # initially. Reserve the new gaps first or a valid packing can be
    # rejected with tile_collides while pinning the old neutral positions.
    write_json(path,{'tiles':{**auxiliary,**pins}},pretty=True)
    return path
