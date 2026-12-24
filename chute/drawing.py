#!/usr/bin/env python3
"""Side view of the chute with its main dimensions. python3 drawing.py OUTDIR"""
import sys, os, json
import numpy as np, matplotlib; matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.patches import Polygon as MP
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import build as B
from shapely.geometry import box

out = sys.argv[1]; LANG = sys.argv[2] if len(sys.argv) > 2 else 'en'
T = B.T0; F = B.F_NOM
tx = dict(title='U1 Nonstop chute - side view, dimensions in mm (nominal setting)', plate='print bed in the eject position', table='table top', front='front of\nthe printer', box='collection box', gap='gap 3, lip 4 below\nthe plate surface', end='end of the chute', h='plate above the table top: %d\n(legs: %d to %d, in steps of 2.5)', scr='bumper screw:\nprinter front at %d to %d\n(nominal %.1f)', foot='feet: %d to %d from printer Y = 0', free='free table in front of the printer: about %d', endh='%d above the table top\n(%d to %d)', y0='printer Y = 0', w='overall width: %d (bar end to bar end)  ·  inner width of the chute: %d', head='the carriage housing reaches this far\n(%d mm, from %.1f above the plate)')
if LANG != 'en': tx = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'labels_%s.json' % LANG), encoding='utf-8'))['drawing']

fig, ax = plt.subplots(figsize=(17, 10.5)); ax.set_aspect('equal')
def fill(g, fc, ec='k', lw=0.8, a=1.0, z=2):
    for p in (g.geoms if hasattr(g, 'geoms') else [g]):
        ax.add_patch(MP(np.array(p.exterior.coords), closed=True, fc=fc, ec=ec, lw=lw, alpha=a, zorder=z))
        for h in p.interiors: ax.add_patch(MP(np.array(h.coords), closed=True, fc='white', ec=ec, lw=lw, zorder=z + 0.1))
def dim(p, q, txt, off=(0, 0), ha='center', va='center', fs=10):
    ax.annotate('', xy=p, xytext=q, arrowprops=dict(arrowstyle='<->', color='#1a4f9c', lw=1.1), zorder=9)
    ax.text((p[0] + q[0]) / 2 + off[0], (p[1] + q[1]) / 2 + off[1], txt, color='#1a4f9c', fontsize=fs, ha=ha, va=va, zorder=10, bbox=dict(fc='white', ec='none', pad=1.0, alpha=0.85))
def note(xy, xyt, txt, ha='left', fs=10):
    ax.annotate(txt, xy=xy, xytext=xyt, fontsize=fs, ha=ha, va='center', arrowprops=dict(arrowstyle='-', color='#444', lw=0.8), zorder=10, bbox=dict(fc='white', ec='none', pad=1.0, alpha=0.85))

# printer, table
fill(box(-120, -T - 8, 470, -T), '#d9cfbd', z=1)
fill(box(-120, -T + 8, F, -T + 40), '#c9cbd0', z=1); fill(box(F - 38, -T + 40, F, 60), '#c9cbd0', a=0.45, z=1)
fill(box(-120, -1.5, B.EDGE_SIDE, 0), '#3a3d45', z=3); fill(box(-120, -26, B.EDGE_SIDE - 1, -1.5), '#22232a', z=3)
fill(box(B.EDGE_SIDE, -1.5, B.EDGE_TAB, 0), '#3a3d45', a=0.5, z=3)
# stand
F0, B0, B1 = B.chute_shapes()
fill(B.leg_shape(), '#6f9fe0', z=4); fill(B.arm_shape(), '#7cc487', z=5)
for y in B.BAR_Y: fill(box(y - B.PL / 2, -T, y + B.PL / 2, -T + B.FOOT_H), '#a98ad0', z=6)
fill(box(F, -T + B.SCR_Z - 5.3, B.BAR_Y[0] + 25, -T + B.SCR_Z + 5.3), '#d9534f', z=6); fill(box(F, -T + B.SCR_Z - B.PAD_R, F + B.PAD_T, -T + B.SCR_Z + B.PAD_R), '#d9534f', z=6)
for st in B.JOISTS:
    fill(B.band(st - B.PL / 2, st + B.PL / 2, -B.TF - B.JH, -B.TF), '#2f9e99', z=7)
fill(B.band(-14, B.S, -0.01, B.WALL_H).intersection(B.KEEP_SIDE).difference(B.HEADZONE), '#ffd9a0', ec='#b06a00', lw=0.6, a=0.6, z=7)
fill(B0, '#ff9f29', ec='#7a4a00', z=8)
# box
bx = box(140, -T, 316, -T + 150); ax.add_patch(MP(np.array(bx.exterior.coords), closed=True, fc='none', ec='#8a6a3a', lw=1.6, ls='--', zorder=3)); ax.text(300, -T + 158, tx['box'], color='#8a6a3a', ha='center', fontsize=11)
# head housing
ax.plot([B.HEAD_REACH, B.HEAD_REACH], [B.HEAD_Z, 45], color='#888', lw=1, ls=':'); ax.plot([-20, B.HEAD_REACH], [B.HEAD_Z, B.HEAD_Z], color='#888', lw=1, ls=':')
note((B.HEAD_REACH, 30), (150, 48), (tx['head'] % (B.HEAD_REACH, B.HEAD_Z)).replace('.', '.' if LANG == 'en' else ','))
ax.axvline(0, color='#999', lw=0.8, ls='-.', zorder=0); ax.text(-3, -T - 14, tx['y0'], rotation=90, ha='right', va='top', fontsize=9, color='#666')
# dimensions
end = B.path(B.S)[0]
note((B.P0[0], B.P0[1]), (-112, -62), tx['gap'], ha='left')
ax.text(70, -52, '%d°' % B.A1, fontsize=13, color='#7a4a00', zorder=11, weight='bold'); ax.text(150, -120, '%d°' % B.A2, fontsize=13, color='#7a4a00', zorder=11, weight='bold')
dim((0, 22), (end[0], 22), '%d' % round(end[0])); ax.plot([end[0], end[0]], [end[1], 22], color='#1a4f9c', lw=0.6, ls=':')
dim((345, 0), (345, end[1]), '%d' % round(-end[1]), off=(8, 0), ha='left'); ax.plot([B.EDGE_SIDE, 445], [0, 0], color='#1a4f9c', lw=0.6, ls=':'); ax.plot([end[0], 349], [end[1], end[1]], color='#1a4f9c', lw=0.6, ls=':')
dim((345, end[1]), (345, -T), tx['endh'] % (round(T + end[1]), round(T + end[1] - 35), round(T + end[1] + 35)), off=(8, 0), ha='left')
dim((440, 0), (440, -T), tx['h'] % (T, T - 35, T + 35), off=(8, 80), ha='left')
dim((B.Y_REAR, -T - 22), (B.Y_FRONT, -T - 22), tx['foot'] % (B.Y_REAR, B.Y_FRONT), off=(0, -11))
dim((F, -T - 44), (B.Y_FRONT, -T - 44), tx['free'] % (round((B.Y_FRONT - F) / 10 + 0.5) * 10), off=(0, -11))
note((F + 1, -T + B.SCR_Z + 6), (-112, -T + 95), (tx['scr'] % (85, 122, F)).replace('.', '.' if LANG == 'en' else ','), ha='left')
note((F - 19, -205), (-112, -180), tx['front'], ha='left'); note((-60, -0.7), (-112, 30), tx['plate'], ha='left'); ax.text(465, -T - 4, tx['table'], ha='right', va='center', fontsize=9, color='#6b5d45', zorder=11)
note((end[0] - 2, end[1] + 1), (225, -95), tx['end'])
ax.text(200, -T - 78, tx['w'] % (round(2 * (B.LEG_X0 + B.PL + 12)), round(2 * B.XI)), ha='center', fontsize=10.5, color='#1a4f9c')
ax.set_xlim(-125, 600); ax.set_ylim(-T - 92, 72); ax.axis('off'); ax.set_title(tx['title'], fontsize=14)
fig.savefig(out + '/' + ('chute_dimensions.png' if LANG == 'en' else tx['file']), dpi=105, bbox_inches='tight', facecolor='white')
