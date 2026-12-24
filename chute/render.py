#!/usr/bin/env python3
"""Pictures of the chute assembly. python3 render.py OUTDIR"""
import sys, os, json, pickle, subprocess, struct
import numpy as np, trimesh
from PIL import Image, ImageDraw, ImageFont
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import build as B
from shapely.geometry import box, Polygon
from shapely.ops import unary_union

out = sys.argv[1]; A, P = pickle.load(open(out + '/asm.pkl', 'rb'))
LANG = sys.argv[2] if len(sys.argv) > 2 else 'en'            # another language: labels_XX.json beside this file
TR = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'labels_%s.json' % LANG), encoding='utf-8')) if LANG != 'en' else {}

HERE = os.path.dirname(os.path.abspath(__file__))

def cube(x0, x1, y0, y1, z0, z1):
    m = trimesh.creation.box(extents=[x1 - x0, y1 - y0, z1 - z0]); m.apply_translation([(x0 + x1) / 2, (y0 + y1) / 2, (z0 + z1) / 2]); return m

COL = dict(chute=(1.0, 0.62, 0.16), arm=(0.36, 0.72, 0.40), leg=(0.30, 0.52, 0.85), bar=(0.62, 0.45, 0.80), screw=(0.86, 0.25, 0.22),
           locknut=(0.86, 0.25, 0.22), pin=(0.95, 0.9, 0.3), wedge=(0.95, 0.9, 0.3), joist=(0.25, 0.62, 0.60), gauge=(0.2, 0.8, 0.85))

def scene(gauge=False, box_=True, beam=True):
    S = []                                     # (mesh, colour, alpha)
    for k, m in A.items():
        if k == 'gauge' and not gauge: continue
        S.append((m, COL[k.split('_')[0]], 1.0))
    T = B.T0; F = B.F_NOM
    sheet = unary_union([box(-133, -270, 133, B.EDGE_SIDE), box(B.TAB_X[0], 0, B.TAB_X[1], B.EDGE_TAB)])
    S.append((B.union(B.prism(sheet, -1.5, 0, axes='z')), (0.23, 0.24, 0.27), 1.0))
    S.append((cube(-133, 133, -270, B.EDGE_SIDE - 1, -26, -1.5), (0.13, 0.13, 0.15), 1.0))
    S.append((cube(-208, 208, -395, F, -T + 8, -T + 40), (0.80, 0.81, 0.83), 1.0))           # base of the printer
    for sx in (-1, 1):
        S.append((cube(min(sx * 165, sx * 208), max(sx * 165, sx * 208), F - 38, F, -T + 40, 95), (0.80, 0.81, 0.83), 1.0))   # front pillars
        S.append((cube(min(sx * 165, sx * 208), max(sx * 165, sx * 208), -395, F - 38, -T + 40, 95), (0.86, 0.87, 0.89), 1.0 if sx < 0 else 0.25))
    S.append((cube(-208, 208, -395, -380, -T + 40, 95), (0.86, 0.87, 0.89), 1.0))
    if beam: S.append((cube(-165, 165, F - 38, F, -8, 95), (0.80, 0.81, 0.83), 0.22))
    S.append((cube(-520, 520, -420, 560, -T - 6, -T), (0.93, 0.90, 0.84), 1.0))               # table
    if box_:
        x0, x1, y0, y1, z0, z1 = -118, 118, 182, 314, -T, -T + 150; w = 3; c = (0.72, 0.56, 0.36)
        for m in (cube(x0, x1, y0, y1, z0, z0 + w), cube(x0, x0 + w, y0, y1, z0, z1), cube(x1 - w, x1, y0, y1, z0, z1), cube(x0, x1, y0, y0 + w, z0, z1), cube(x0, x1, y1 - w, y1, z0, z1)):
            S.append((m, c, 1.0))
    return S

def render(S, eye, target, fov, name, size=(1500, 1100), ss=2, labels=()):
    if LANG != 'en': name = TR['files'][name]; labels = [(TR['labels'][t], p, o) for t, p, o in labels]
    W, H = size[0] * ss, size[1] * ss
    eye = np.array(eye, float); target = np.array(target, float); f = target - eye; f /= np.linalg.norm(f)
    r = np.cross(f, [0, 0, 1.0]); r /= np.linalg.norm(r); u = np.cross(r, f); foc = (H / 2) / np.tan(np.radians(fov) / 2)
    L = np.array([0.35, 0.55, 0.75]); L /= np.linalg.norm(L)
    def proj(V):
        d = V - eye; z = d @ f; return np.stack([W / 2 + foc * (d @ r) / z, H / 2 - foc * (d @ u) / z, z], -1)
    rec = []
    for m, c, a in S:
        tri = m.triangles; n = m.face_normals; pr = proj(tri.reshape(-1, 3)).reshape(-1, 9)
        ok = (pr[:, [2, 5, 8]] > 5).all(1)
        vdir = tri.mean(1) - eye; vdir /= np.linalg.norm(vdir, axis=1)[:, None]
        nn = np.where((n * vdir).sum(1)[:, None] > 0, -n, n)                     # face the camera
        sh = 0.42 + 0.58 * np.clip(nn @ L, 0, 1) + 0.10 * np.clip(nn @ np.array([-0.6, 0.2, 0.3]), 0, 1)
        col = np.clip(np.array(c)[None, :] * sh[:, None], 0, 1)
        rec.append(np.hstack([pr, col, np.full((len(tri), 1), a)])[ok])
    R = np.vstack(rec).astype(np.float32)
    raw = out + '/_r.bin'
    with open(raw, 'wb') as fh:
        fh.write(struct.pack('iii', W, H, len(R))); fh.write(R.tobytes())
    subprocess.run([HERE + '/rast', raw, out + '/_r.ppm', '0.97', '0.97', '0.98'], check=True)
    im = Image.open(out + '/_r.ppm').resize(size, Image.LANCZOS); d = ImageDraw.Draw(im)
    def font(s, b=False): return ImageFont.truetype('/usr/share/fonts/truetype/dejavu/DejaVuSans%s.ttf' % ('-Bold' if b else ''), s)
    for txt, p3, off in labels:
        q = proj(np.array([p3], float))[0] / ss; tx, ty = q[0] + off[0], q[1] + off[1]
        d.line([(q[0], q[1]), (tx, ty)], fill=(40, 40, 40), width=2); d.ellipse([q[0] - 4, q[1] - 4, q[0] + 4, q[1] + 4], fill=(40, 40, 40))
        bb = d.textbbox((0, 0), txt, font=font(22)); w, h = bb[2] - bb[0], bb[3] - bb[1]
        x0 = tx - (w + 16 if off[0] < 0 else 0); y0 = ty - h / 2 - 8
        d.rounded_rectangle([x0, y0, x0 + w + 16, y0 + h + 16], 6, fill=(255, 255, 255), outline=(40, 40, 40)); d.text((x0 + 8, y0 + 6), txt, font=font(22), fill=(20, 20, 20))
    im.save(out + '/' + name, quality=92); os.remove(raw); os.remove(out + '/_r.ppm'); return im

if __name__ == '__main__':
    T = B.T0
    lab = [('chute (two halves)', (30, 120, -118), (170, -150)), ('arm', (128, 150, -165), (210, -60)), ('leg, height set with pins', (133, 232, -300), (150, 40)),
           ('bumper screw', (95, 104, -T + 14), (-210, 120)), ('bar, held by wedges', (-60, 322, -T + 20), (60, 95)),
           ('print bed', (-70, -60, 0), (-120, -70)), ('collection box (your own)', (60, 314, -T + 130), (120, -120)), ('front of the printer', (186, 98, -90), (-10, 70))]
    render(scene(), (470, 700, 250), (-10, 120, -185), 36, 'chute_assembly.jpg', labels=lab)
    lab2 = [('label tab of the steel sheet', (20, 10, 0), (-60, -150)), ('3 mm gap', (-100, 6.5, -1), (-170, 110)), ('setting gauge', (-110, 20, 3), (-120, -170)),
            ('cut-out for the tab', (60, 17.5, -17), (160, 90))]
    render(scene(gauge=True, box_=False, beam=False), (-170, 260, 135), (-25, 15, -25), 30, 'chute_lip.jpg', labels=lab2)
    S = [(m, COL[k.split('_')[0]], 1.0) for k, m in A.items() if k != 'gauge'] + [(cube(-520, 520, -420, 560, -T - 6, -T), (0.93, 0.90, 0.84), 1.0)]
    lab3 = [('cross beam (2)', (0, 132, -155), (-200, -150)), ('arm', (-128, 100, -125), (-200, 20)), ('leg', (-133, 195, -300), (-190, 90)),
            ('wedge', (-143, 128, -T + 13), (-190, 40)), ('pin', (-137, 195, -193), (-200, -40)), ('bumper screw + lock nut', (-95, 150, -T + 14), (60, 180))]
    render(S, (-430, -330, -40), (0, 150, -230), 36, 'chute_underside.jpg', labels=lab3)

    # ---- all printed parts as they lie on the bed ----
    names = dict(chute_half_left='chute, left half  x1', chute_half_right='chute, right half  x1', arm_x2='arm  x2', leg_x2='leg  x2', bar_front_x1='front bar  x1',
                 bar_rear_x1='rear bar (threaded)  x1', screw_x2='bumper screw  x2', locknut_x2='lock nut  x2', wedge_x4='wedge  x4', pin_x6='pin  x4 (+2 spare)',
                 joist_x2='cross beam  x2', gauge_x1='setting gauge  x1')
    pos = dict(chute_half_left=(0, 300), chute_half_right=(230, 300), arm_x2=(470, 280), leg_x2=(740, 300), bar_front_x1=(0, 190), bar_rear_x1=(0, 120), joist_x2=(0, 50),
               screw_x2=(360, 120), locknut_x2=(430, 120), wedge_x4=(500, 125), pin_x6=(570, 120), gauge_x1=(640, 122))
    S = [(cube(-80, 1010, -40, 600, -4, 0), (0.90, 0.90, 0.88), 1.0)]; lab = []
    cc = dict(chute=COL['chute'], arm=COL['arm'], leg=COL['leg'], bar=COL['bar'], screw=COL['screw'], locknut=COL['locknut'], wedge=COL['wedge'], pin=COL['pin'], joist=COL['joist'], gauge=COL['gauge'])
    for k, m in P.items():
        m = m.copy(); m.apply_translation([pos[k][0], pos[k][1], 0]); S.append((m, cc[k.split('_')[0]], 1.0))
        b = m.bounds; top = ((b[0][0] + b[1][0]) / 2, (b[0][1] + b[1][1]) / 2, b[1][2])
        off = dict(bar_front_x1=(-120, -50), bar_rear_x1=(-90, -42), joist_x2=(-60, -40), screw_x2=(-10, -120), locknut_x2=(20, -75), wedge_x4=(40, -125), pin_x6=(60, -80), gauge_x1=(40, -40)).get(k, (0, -30))
        lab.append((names[k], top, off))
    render(S, (465, -520, 760), (465, 265, 0), 40, 'chute_parts.jpg', size=(1600, 1000), labels=lab)
