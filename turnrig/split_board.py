"""Local, static comparison board. Keep filenames independent of artist-supplied labels."""
import json
from pathlib import Path


def write_board(out, report):
    html = Path(__file__).with_suffix('.html').read_text(encoding='utf8')
    data = json.dumps(report, ensure_ascii=False, allow_nan=False, separators=(',', ':'))
    data = data.replace('<', r'\u003c').replace('>', r'\u003e').replace('&', r'\u0026')
    (out/'index.html').write_text(html.replace('__SPLIT_DATA__', data), encoding='utf8', newline='\n')
