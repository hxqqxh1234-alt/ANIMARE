"""Two ribbons and one clasp. Test motion ownership, root contact and draw order separately."""
import argparse
from pathlib import Path

from PIL import Image, ImageDraw

from turnrig import strand_depth, strand_motion, strand_pins
from turnrig.bundle import digest
from turnrig.model import require, write_json
from turnrig.split_review import flat


def example(root):
    root = Path(root)
    root.mkdir(parents=True)
    size = (240, 160)

    def save(name, value):
        path = root / (name + '.json')
        write_json(path, value, pretty=True)
        return path

    plan = save('plan', {
        'format': 'animare.split/1', 'canvas': list(size), 'view': [120, 80],
        'actions': {
            'Outer': {'shift': [18, 0], 'over': ['Base']},
            'Inner': {'shift': [-14, 0], 'over': ['Base']},
            'Clasp': {'shift': [0, 6], 'over': ['Outer', 'Base']},
        },
        'together': {'Cross': ['Outer', 'Inner']},
    })
    canvas = Image.new('RGBA', size)
    layers = []

    def add(name, x, y, tile):
        path = root / (name+'.png')
        tile.save(path)
        canvas.alpha_composite(tile, (x, y))
        layers.append(dict(id=name, x=x, y=y, w=tile.width, h=tile.height,
                           path=path.name, hash=digest(path)))

    # Intentionally attach a 12 px strip of the green ribbon to the orange one.
    add('Base', 0, 0, Image.new('RGBA', size, '#f1f3ed'))
    add('Inner', 108, 30, Image.new('RGBA', (70, 110), '#23605d'))
    outer = Image.new('RGBA', (44, 110), '#e1913d')
    ImageDraw.Draw(outer).rectangle((32, 0, 43, 109), fill='#23605d')
    add('Outer', 64, 30, outer)
    add('Clasp', 71, 10, Image.new('RGBA', (18, 32), '#12353a'))
    source = root/'source.png'
    canvas.save(source)
    layout = save('layout', dict(origin='top-left', order='bottom-to-top', width=size[0],
                                 height=size[1], source=digest(source), layers=layers))
    anchors = save('anchors', dict(box=[52, 47, 188, 133], radius=1,
                                   anchors=dict(Outer=[[80, 80]], Inner=[[144, 80]])))
    pins = save('pins', dict(ribbon=dict(part='Outer', driver='Outer', mount='Clasp',
                                         path=[[80, 34], [80, 59], [80, 90], [80, 128]], release=64)))
    slots = save('slots', {'Outer': ['Inner']})

    flat(plan, source, layout, out=root/'review')
    cue = strand_motion.review(source, plan, layout, anchors, root/'roots')
    link = strand_pins.review(source, plan, layout, pins, root/'contact.json')['links']['ribbon']
    trial = strand_depth.review(source, plan, layout, slots, root/'depth.json')['trials'][0]
    require(cue['flagged'] and link['slips'] and not trial['rest'] and trial['changes'],
            'expected a disputed strip, a rigid slip and an order change visible only after motion')
    print('Flagged pixels', cue['flagged'], '· rigid slips', link['slips'],
          '· poses affected by order', len(trial['changes']), '/', trial['tested'])
    print(root/'review/index.html')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output', type=Path)
    example(parser.parse_args().output)
