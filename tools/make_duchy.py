"""Build a duchy from its plan and draw its map.

Usage: python -B tools/make_duchy.py [--duchy first-duchy] [--out DIR] [--px 8]
Writes DIR/<duchy>-map.png (land, height, rivers, meres, animal trails, settlements
and the land each claims) and DIR/<duchy>-summary.json. Needs Pillow for the map;
the engine itself does not.
"""
import argparse
import json
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'FulcrumEngine' / 'runtime'))
import duchy  # noqa: E402

COLOURS = {'arable': (214, 205, 140), 'pasture': (160, 196, 120), 'woodland': (52, 110, 58),
           'heath_moor': (150, 110, 140), 'marsh': (112, 150, 140), 'water': (70, 120, 200), 'rock': (140, 136, 130)}
LABELS = {'arable': 'land fit for the plough', 'pasture': 'rough grazing', 'woodland': 'woodland',
          'heath_moor': 'heath and moor', 'marsh': 'marsh and fen', 'water': 'water', 'rock': 'rock and scree'}
MARK = {'city site': 9, 'town': 7, 'large village': 5, 'small village': 4, 'hamlet': 3}


def draw(r, path, px):
    from PIL import Image, ImageDraw, ImageFont
    n = r['side_cells']
    lo = min(c['elevation_m'] for c in r['cells'])
    hi = max(c['elevation_m'] for c in r['cells'])
    side_km = n * math.isqrt(r['cell_m2']) // 1000
    panel = 300
    img = Image.new('RGB', (n * px + panel, max(n * px, 640)), (250, 248, 242))
    d = ImageDraw.Draw(img)
    font = ImageFont.load_default(size=13)
    small = ImageFont.load_default(size=11)
    title = ImageFont.load_default(size=18)
    elev = {(c['x'], c['y']): c['elevation_m'] for c in r['cells']}
    for c in r['cells']:
        total = sum(c['cover'].values())
        rgb = [sum(COLOURS[k][j] * m2 for k, m2 in c['cover'].items()) // total for j in range(3)]
        # light from the north-west, and higher ground paler
        west = elev.get((c['x'] - 1, c['y'] - 1), c['elevation_m'])
        shade = max(-40, min(40, (c['elevation_m'] - west) * 2))
        lift = (c['elevation_m'] - lo) * 50 // max(1, hi - lo)
        rgb = [max(0, min(255, v + shade + lift - 20)) for v in rgb]
        d.rectangle([c['x'] * px, c['y'] * px, c['x'] * px + px - 1, c['y'] * px + px - 1], fill=tuple(rgb))

    def centre(i):
        c = r['cells'][i]
        return c['x'] * px + px // 2, c['y'] * px + px // 2

    for p in r['trails']['paths']:
        pts = [centre(i) for i in p['cells']]
        colour = (120, 70, 30) if p['kind'].startswith('seasonal') else (110, 85, 55)
        for a, b in zip(pts, pts[1:]):
            d.line([a, b], fill=colour, width=2 if p['kind'].startswith('seasonal') else 1)
    for road in r.get('roads', []):
        pts = [centre(i) for i in road['cells']]
        for a, b in zip(pts, pts[1:]):
            d.line([a, b], fill=(60, 40, 30), width=3)
            d.line([a, b], fill=(235, 215, 170), width=1)
    for c in r['cells']:
        if c.get('river_m', 0) >= 8 and c.get('flows_to'):
            a = (c['x'] * px + px // 2, c['y'] * px + px // 2)
            b = (c['flows_to'][0] * px + px // 2, c['flows_to'][1] * px + px // 2)
            width = 1 + c['river_m'] * px // 120
            colour = (40, 90, 190) if c['river_m'] >= 20 else (110, 150, 215)
            d.line([a, b], fill=colour, width=width)
        if c.get('mere'):
            m = c['x'] * px + px // 2, c['y'] * px + px // 2
            d.ellipse([m[0] - px // 2, m[1] - px // 2, m[0] + px // 2, m[1] + px // 2], fill=(60, 110, 200))
    for s in r['settlements']:
        x, y = s['x'] * px + px // 2, s['y'] * px + px // 2
        rad = s['claim_radius_m'] * px // math.isqrt(r['cell_m2'])
        d.ellipse([x - rad, y - rad, x + rad, y + rad], outline=(90, 40, 30) if not s.get('reserved') else (170, 30, 30),
                  width=1)
        m = MARK[s['level']]
        if s.get('reserved'):
            d.ellipse([x - m, y - m, x + m, y + m], outline=(170, 30, 30), width=3)
            d.text((x + m + 3, y - 8), 'site for a city', fill=(170, 30, 30), font=font)
        else:
            d.ellipse([x - m, y - m, x + m, y + m], fill=(255, 255, 255), outline=(20, 20, 20), width=2)
            d.text((x + m + 3, y - 7), s['name'], fill=(20, 20, 20), font=small if s['level'] == 'hamlet' else font,
                   stroke_width=2, stroke_fill=(250, 248, 242))
    # the panel
    x0 = n * px + 18
    y = 16
    d.text((x0, y), r['duchy']['name'], fill=(20, 20, 20), font=title)
    y += 28
    d.text((x0, y), f'{side_km} km by {side_km} km, {lo} to {hi} m high', fill=(60, 60, 60), font=font)
    y += 30
    for k in COLOURS:
        d.rectangle([x0, y, x0 + 16, y + 12], fill=COLOURS[k])
        d.text((x0 + 24, y - 1), LABELS[k], fill=(30, 30, 30), font=font)
        y += 20
    y += 8
    d.line([x0, y + 6, x0 + 16, y + 6], fill=(40, 90, 190), width=3)
    d.text((x0 + 24, y - 1), 'river (20 m wide or more)', fill=(30, 30, 30), font=font)
    y += 20
    d.line([x0, y + 6, x0 + 16, y + 6], fill=(110, 150, 215), width=1)
    d.text((x0 + 24, y - 1), 'stream (8 m or more)', fill=(30, 30, 30), font=font)
    y += 20
    d.line([x0, y + 6, x0 + 16, y + 6], fill=(110, 85, 55), width=1)
    d.text((x0 + 24, y - 1), 'animal trail', fill=(30, 30, 30), font=font)
    y += 20
    d.line([x0, y + 6, x0 + 16, y + 6], fill=(120, 70, 30), width=2)
    d.text((x0 + 24, y - 1), 'red deer seasonal route', fill=(30, 30, 30), font=font)
    y += 20
    d.line([x0, y + 6, x0 + 16, y + 6], fill=(60, 40, 30), width=3)
    d.line([x0, y + 6, x0 + 16, y + 6], fill=(235, 215, 170), width=1)
    d.text((x0 + 24, y - 1), 'road (planned, for review)', fill=(30, 30, 30), font=font)
    y += 28
    for level in ('town', 'large village', 'small village', 'hamlet'):
        m = MARK[level]
        d.ellipse([x0 + 8 - m, y + 6 - m, x0 + 8 + m, y + 6 + m], fill=(255, 255, 255), outline=(20, 20, 20), width=2)
        count = sum(1 for s in r['settlements'] if s['level'] == level)
        d.text((x0 + 24, y - 1), f'{level} ({count})', fill=(30, 30, 30), font=font)
        y += 22
    m = MARK['city site']
    d.ellipse([x0 + 8 - m, y + 6 - m, x0 + 8 + m, y + 6 + m], outline=(170, 30, 30), width=3)
    d.text((x0 + 24, y - 1), 'site kept for a future city', fill=(30, 30, 30), font=font)
    y += 24
    d.text((x0, y), 'Thin circles: the land each claims.', fill=(60, 60, 60), font=small)
    y += 26
    d.line([x0, y, x0 + 10 * px, y], fill=(20, 20, 20), width=2)
    d.text((x0, y + 4), '10 km', fill=(20, 20, 20), font=small)
    img.save(path)


if __name__ == '__main__':
    a = argparse.ArgumentParser(description=__doc__)
    a.add_argument('--duchy', default='first-duchy')
    a.add_argument('--out', default='.')
    a.add_argument('--px', type=int, default=8)
    args = a.parse_args()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    r = duchy.build(args.duchy)
    summary = duchy.summary(r)
    summary['settlements'] = [{k: v for k, v in s.items() if k != 'cell'} for s in r['settlements']]
    (out / f'{args.duchy}-summary.json').write_text(json.dumps(summary, indent=1, ensure_ascii=False) + '\n')
    draw(r, out / f'{args.duchy}-map.png', args.px)
    print(json.dumps({k: v for k, v in summary.items() if k != 'settlements'}, indent=1))
