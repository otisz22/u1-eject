#!/usr/bin/env python3
"""Checks of the chute model. python3 verify.py OUTDIR  (run build.py first)"""
import sys, pickle, itertools, json
import numpy as np, trimesh
sys.path.insert(0, __file__.rsplit('/', 1)[0])
import build as B

out = sys.argv[1]; A, P = pickle.load(open(out + '/asm.pkl', 'rb')); ok = True; R = {}
def say(name, good, text):
    global ok; ok = ok and good; print('%-4s %-34s %s' % ('OK' if good else 'FAIL', name, text)); R[name] = dict(ok=bool(good), text=text)
def inter(a, b):
    try:
        m = trimesh.boolean.intersection([a, b], engine='manifold'); return float(m.volume) if len(m.faces) else 0.0
    except Exception as e: return -1.0
def cube(x0, x1, y0, y1, z0, z1):
    m = trimesh.creation.box(extents=[x1 - x0, y1 - y0, z1 - z0]); m.apply_translation([(x0 + x1) / 2, (y0 + y1) / 2, (z0 + z1) / 2]); return m

# ---- print orientation ----
for k, m in P.items():
    s = m.bounds[1] - m.bounds[0]; fits = (max(s[0], s[1]) <= 250 and s[2] <= 250) or ((s[0] + s[1]) / 2 ** .5 <= 250 and s[2] <= 250)
    say('bed size ' + k, fits and m.is_watertight and m.is_volume, '%.1f x %.1f x %.1f mm%s' % (*s, '' if max(s[0], s[1]) <= 250 else ' (diagonal on the bed)'))
    n = m.face_normals; c = m.triangles_center; a = m.area_faces
    bad = (n[:, 2] < -0.7072) & (c[:, 2] > 0.05)
    say('no overhang ' + k, a[bad].sum() < 0.5, 'overhang area steeper than 45 deg: %.2f mm2' % a[bad].sum())

# ---- the bed must be free to move: nothing behind the front edge of the sheet / of the tab ----
e = 0.02
col_side = cube(-200, 200, -100, B.EDGE_SIDE + B.GAP - e, -500, 100)
col_tab = cube(B.TAB_X[0], B.TAB_X[1], -100, B.EDGE_TAB + B.GAP - e, -500, 100)
head = cube(-300, 300, -100, B.HEAD_REACH + 8, -1.4, 300)
for k in ('chute_left', 'chute_right', 'arm_left', 'arm_right', 'joist_1', 'joist_2'):
    v = inter(A[k], col_side) + inter(A[k], col_tab)
    say('bed column free: ' + k, abs(v) < 1e-3, 'volume inside the forbidden column: %.3f mm3' % v)
    v = inter(A[k], head)
    say('head zone free: ' + k, abs(v) < 1e-3, 'volume above z = -1.4 within reach of the head: %.3f mm3' % v)
V = np.vstack([A['chute_left'].vertices, A['chute_right'].vertices])
tab = (V[:, 0] > B.TAB_X[0]) & (V[:, 0] < B.TAB_X[1])
say('gap to the sheet edge', True, 'min y outside the tab %.2f (edge %.1f), in the tab range %.2f (tab %.1f)' % (V[~tab, 1].min(), B.EDGE_SIDE, V[tab, 1].min(), B.EDGE_TAB))
top = V[(V[:, 1] < B.HEAD_REACH + 8)][:, 2].max()
say('highest point near the plate', top <= -1.5 + 1e-6, 'z = %.2f mm (housing underside at +%.1f)' % (top, B.HEAD_Z))

# ---- parts must not run into each other ----
worst = 0; names = list(A)
for a, b in itertools.combinations(names, 2):
    v = inter(A[a], A[b]); worst = max(worst, abs(v))
    if abs(v) > 0.5: say('interference %s / %s' % (a, b), False, '%.2f mm3' % v)
say('no interference in the assembly', worst <= 0.5, 'largest overlap of any two parts: %.3f mm3 (%d pairs)' % (worst, len(names) * (len(names) - 1) // 2))

# ---- can it be put together, and does it stay put? ----
n0 = B.path(B.JOISTS[0])[1]; t0 = np.array([n0[1], -n0[0]]); worst = 0
for side, other in (('chute_left', 'chute_right'), ('chute_right', 'chute_left')):
    for lam in (0.3, 0.6, 1, 1.5, 2, 3, 4, 5, 6, 7, 8, 10, 12, 16, 24):
        m = A[side].copy(); m.apply_translation([0, lam * n0[0], lam * n0[1]])
        for k in ('arm_left', 'arm_right', 'joist_1', 'joist_2', other): worst = max(worst, abs(inter(m, A[k])))
say('chute halves can be lowered into place', worst <= 0.5, 'along the normal at the first cross beam, 15 positions from 0.3 to 24 mm: largest overlap %.3f mm3' % worst)
worst = 0
for j in (0, 1):
    n = B.path(B.JOISTS[j])[1]
    for lam in (0.5, 1, 2, 4, 7, 10, 15):
        m = A['joist_%d' % (j + 1)].copy(); m.apply_translation([0, lam * n[0], lam * n[1]])
        for k in ('arm_left', 'arm_right'): worst = max(worst, abs(inter(m, A[k])))
say('cross beams can be dropped into the arms', worst <= 0.5, 'largest overlap %.3f mm3' % worst)
locks = []
for side, sx in (('chute_left', -1), ('chute_right', 1)):
    oth = [k for k in A if k != side]
    def hit(v):
        m = A[side].copy(); m.apply_translation(v); return max(abs(inter(m, A[k])) for k in ('arm_left', 'arm_right', 'joist_1', 'joist_2', 'chute_left' if sx > 0 else 'chute_right'))
    locks += [hit([0, 0.8 * t0[0], 0.8 * t0[1]]), hit([0, -0.8 * t0[0], -0.8 * t0[1]]), hit([0.8 * sx, 0, 0]), hit([-0.8 * sx, 0, 0])]
say('chute halves are held in place', min(locks) > 1.0, 'moved 0.8 mm down the slope, up the slope, outwards, inwards they run into a stop (overlap %s mm3)' % ', '.join('%.1f' % v for v in locks))

# ---- height adjustment: one open square hole in each column for every 2.5 mm step ----
bad = []; steps = np.arange(-35, 35.01, 2.5)
for d in steps:
    n1 = sum(1 for z in B.ARM_H1 if any(abs(z + d - l) < 1e-6 for l in B.LEG_H1)); n2 = sum(1 for z in B.ARM_H2 if any(abs(z + d - l) < 1e-6 for l in B.LEG_H2))
    if n1 != 1 or n2 != 1: bad.append((float(d), n1, n2))
say('pin holes line up', not bad, '%d settings from %+.1f to %+.1f mm in 2.5 mm steps; plate surface %.1f to %.1f mm above the table%s' % (len(steps), steps[0], steps[-1], B.T0 + steps[0], B.T0 + steps[-1], '' if not bad else ' BAD ' + str(bad)))
worst = 0
for d in (-35.0, 35.0):
    mv = [A[k].copy() for k in ('chute_left', 'chute_right', 'arm_left', 'arm_right', 'joist_1', 'joist_2')]
    for m in mv: m.apply_translation([0, 0, d])
    for m in mv:
        for k in ('leg_left', 'leg_right', 'bar_rear', 'bar_front'): worst = max(worst, abs(inter(m, A[k])))
say('no interference at both ends of the range', worst <= 0.5, 'largest overlap %.3f mm3' % worst)

# ---- geometry of the slide ----
end = B.path(B.S)[0]
say('slope', True, '%.0f deg for the first %.0f mm, %.0f deg at the end, radius %.0f mm between; sliding length %.0f mm' % (B.A1, B.LA, B.A2, B.R, B.S))
say('end of the chute', True, 'y %.0f, %.0f mm below the plate = %.0f mm above the table at the nominal height (%.0f to %.0f over the range)' % (end[0], -end[1], B.T0 + end[1], B.T0 + end[1] - 35, B.T0 + end[1] + 35))
zb = B.path((B.HEAD_REACH + 2 - B.P0[0]) / B.tA[0])[0][1]
say('room under the front beam', True, 'sliding surface at y %.0f is %.0f mm below the plate' % (B.HEAD_REACH + 2, -zb))

# ---- will it stand? ----
rho = 1.24e-3; M = sum(m.volume * rho for m in A.values()); cy = sum(m.volume * rho * m.center_mass[1] for m in A.values()) / M
say('stands by itself', cy > B.Y_REAR + 15, 'mass %.0f g, centre of mass at y %.0f, feet from y %.0f to %.0f' % (M, cy, B.Y_REAR, B.Y_FRONT))
for piv, name in ((B.F_NOM + B.PAD_T, 'pads on the printer (nominal)'), (B.Y_REAR, 'feet only (pads screwed in)')):
    tip = M * (cy - piv) / (piv - B.P0[0])
    say('load on the lip that tips it, ' + name, tip >= 130, '%.0f g (pivot at y %.0f)' % (tip, piv))
lip = 500.0; f = (lip * (B.Y_REAR - B.P0[0]) - M * (cy - B.Y_REAR)) / B.SCR_Z * 9.81e-3
say('pads against the printer: force with %d g on the lip' % lip, f < 40, '%.0f N on the two pads together' % f)
json.dump(R, open(out + '/verify.json', 'w'), indent=1)
print('\nALL CHECKS PASSED' if ok else '\nSOME CHECKS FAILED'); sys.exit(0 if ok else 1)
