#!/usr/bin/env python3
"""Top view of a plate with the sweeper (from its STL) and the parts (from the object outlines in a sliced file).
  python3 make_layout.py sweeper.stl plate.gcode out.png "caption"     (needs Pillow)"""
import re, struct, sys
from PIL import Image, ImageDraw, ImageFont

stl, gcode, out, caption = sys.argv[1:5]
CX, CY = 135.5, 136.0                      # where the slicer puts the STL origin
S, M, TOP = 5.0, 70, 90                    # pixels per mm, side margin, top margin
W, H = int(270 * S) + 2 * M, int(285 * S) + TOP + 110
def P(x, y):                               # plate mm -> pixel; the front of the bed is at the bottom
    return (M + x * S, TOP + (285 - y) * S)

d = open(stl, 'rb').read()
tris = []
if d[:5] == b'solid' and b'facet' in d[:400]:          # text STL
    v = [tuple(map(float, m)) for m in re.findall(rb'vertex\s+(\S+)\s+(\S+)\s+(\S+)', d)]
    faces = [v[i:i + 3] for i in range(0, len(v), 3)]
else:                                                  # binary STL
    faces = []
    for i in range(struct.unpack('<I', d[80:84])[0]):
        f = struct.unpack('<12f', d[84 + 50 * i:132 + 50 * i]); faces.append([f[3:6], f[6:9], f[9:12]])
for a, b, c in faces:
    nz = (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])
    if nz > 1e-9:                          # faces that look up
        tris.append(([(q[0] + CX, q[1] + CY) for q in (a, b, c)], max(a[2], b[2], c[2])))
tris.sort(key=lambda t: t[1])
parts = []
for line in open(gcode, encoding='utf-8', errors='replace'):
    m = re.match(r'^EXCLUDE_OBJECT_DEFINE NAME=(\S+) CENTER=\S+ POLYGON=(\[\[.*\]\])', line)
    if m:
        parts.append([tuple(map(float, q.split(','))) for q in re.findall(r'\[([-\d.]+,[-\d.]+)\]', m.group(2))])
    if line.startswith('; filament end gcode') or len(parts) > 40:
        break
parts = parts[1:]                          # the first object is the sweeper

im = Image.new('RGB', (W, H), '#ffffff'); g = ImageDraw.Draw(im)
def font(sz, bold=False):
    for name in ('/System/Library/Fonts/Helvetica.ttc', '/System/Library/Fonts/Supplemental/Arial.ttf'):
        try:
            return ImageFont.truetype(name, sz, index=1 if bold and name.endswith('.ttc') else 0)
        except Exception:
            pass
    return ImageFont.load_default()
F, FB, FS = font(24), font(30, True), font(21)
INK, GREY, BLUE = '#1b1f24', '#6b7280', '#1d4ed8'
g.rectangle([P(0, 270), P(270, 0)], fill='#eef0f3', outline='#9aa1ab', width=2)
for poly in parts:
    g.polygon([P(*q) for q in poly], fill='#c9ced6', outline='#7b8492')
shade = {2.0: '#f6c177', 2.4: '#f0a24a', 4.0: '#e2711d', 14.0: '#9a3412', 15.0: '#7c2d12'}
for pts, z in tris:
    g.polygon([P(*q) for q in pts], fill=shade.get(round(z, 1), '#e2711d'))
# carriage housing at the start of the push (nozzle at X 135, Y 267)
hx0, hx1, hy0 = 135 - 30.9, 135 + 24.3, 267 - 66.2
g.rectangle([P(hx0, 283), P(hx1, hy0)], outline=BLUE, width=3)
g.ellipse([P(135 - 1.2, 267 + 1.2), P(135 + 1.2, 267 - 1.2)], fill=BLUE)
g.text((P(hx1, 283)[0] + 12, P(0, 283)[1] - 4), 'carriage housing, nozzle at the dot', font=FS, fill=BLUE)
def note(txt, at, to):
    g.line([at, to], fill=INK, width=2); g.text((at[0] + (8 if at[0] >= to[0] else -8 - g.textlength(txt, font=FS)), at[1] - 13), txt, font=FS, fill=INK)
note('blade, 4 mm tall', (P(196, 0)[0], P(0, 176)[1]), P(190, 193.5))
note('wing', (P(262, 0)[0] - 20, P(0, 150)[1]), P(250, 180))
note('front stops, 14 mm', (P(206, 0)[0], P(0, 214)[1]), P(153.5, 201.5))
note('guide posts, 15 mm', (P(206, 0)[0], P(0, 240)[1]), P(162.5, 222.5))
note('rail', (P(206, 0)[0], P(0, 262)[1]), P(150, 257))
g.text((P(8, 0)[0], P(0, 266)[1]), 'parts: X 28-242, Y 3-189', font=FS, fill=GREY)
# push arrow
ax = P(135, 0)[0]; y0, y1 = P(0, 150)[1], P(0, 30)[1]
g.line([(ax, y0), (ax, y1)], fill=BLUE, width=5); g.polygon([(ax - 14, y1 - 4), (ax + 14, y1 - 4), (ax, y1 + 24)], fill=BLUE)
g.text((ax + 22, (y0 + y1) / 2 - 14), 'one push, 263 mm', font=F, fill=BLUE)
g.text((M, 22), caption, font=FB, fill=INK)
g.text((M, P(0, 0)[1] + 16), 'front edge of the plate: parts and sweeper fall into a box in front of the open door', font=FS, fill=GREY)
g.text((M, P(0, 0)[1] + 50), 'grey: parts   orange to brown: sweeper, darker is taller   blue: toolhead', font=FS, fill=GREY)
im.save(out); print(out, im.size)
