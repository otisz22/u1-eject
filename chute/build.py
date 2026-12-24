#!/usr/bin/env python3
"""U1 Nonstop - parts chute. Parametric model: writes the STL files (in print orientation) and an assembly for checks.
Frame of the assembly: x across (0 = plate centre, printer X = x + 135), y forward from printer Y = 0 (y = -Y),
z up from the plate surface in the eject position (nozzle 0.6 mm above the plate). All numbers in mm.
  python3 build.py OUTDIR"""
import sys, os, json
import numpy as np, trimesh
import manifold3d as m3
from shapely.geometry import Polygon, box
from shapely.ops import unary_union

# ---------------- measured on the printer's own camera pictures ----------------
EDGE_SIDE = 5.0            # front edge of the steel sheet, in front of Y = 0 (read 4.2 .. 5.6 on four pictures)
EDGE_TAB = 14.0            # front edge of the label tab (read 13.2 .. 14.5)
TAB_X = (-71.0, 85.0)      # the tab reaches from printer X 64 to X 220
HEAD_REACH, HEAD_Z = 66.0, 3.2   # carriage housing: this far in front of Y = 0, this high above the plate
# ---------------- estimated (covered by the adjustments) ----------------
T0 = 352.0                 # plate surface above the table, nominal (legs adjust -35 .. +35)
# ---------------- design ----------------
GAP, LIP_DROP = 3.0, 4.0
A1, A2, LA, R = 55.0, 35.0, 85.0, 150.0     # slope at the top, slope at the end, length of the steep part, radius between
Y_END = 178.0
TF, WALL_H, SKIRT, RIB_T, RIB_D = 1.6, 16.0, 10.0, 2.0, 6.0
JOISTS, JH = (60.0, 190.0), 14.0             # two cross beams under the chute carry both halves; path length of their places, their height
XI, FL = 131.0, 2.4                         # half inner width of the chute, thickness of the side wall
XO = XI + FL
XC = 0.1                                    # half gap between the two halves
TAB_M = 3.0
PL = 5.0                                    # thickness of arms, legs and bars
ARM_X0 = 125.6; LEG_X0 = ARM_X0 + PL + 0.3  # inner faces
ARM_D = 22.0
HOLE, PIN = 6.35, 6.0
COL1, COL2 = 195.0, 232.0
ARM_H1 = [-193.0 - 12.5 * i for i in range(4)]
ARM_H2 = [z - 26.0 for z in ARM_H1]
LEG_H1 = [-263.0 + 10.0 * m for m in range(11)]
LEG_H2 = [z - 26.0 for z in LEG_H1]
Y_REAR, Y_FRONT, FOOT_H = 122.0, 330.0, 26.0
BAR_Y = (128.0, 322.0); TEN_H, TEN_Z = 14.0, 6.0
SCR_X, SCR_Z, SCR_R, SCR_E, SCR_P, SCR_C = 95.0, 14.0, 5.3, 0.7, 6.0, 0.35   # bumper screws: position, core radius, eccentricity, pitch, clearance
BOSS_R, BOSS_H, PAD_R, PAD_T, SCR_L = 12.0, 8.0, 13.8, 3.0, 50.0   # the pad nearly touches the table: it is the rearmost foot
F_NOM = 98.5                                # front face of the printer in front of Y = 0, nominal (screws adjust 85 .. 122)

a1, a2 = np.radians(A1), np.radians(A2)
P0 = np.array([EDGE_SIDE + GAP, -LIP_DROP])
tA = np.array([np.cos(a1), -np.sin(a1)]); nA = np.array([np.sin(a1), np.cos(a1)])
P1 = P0 + LA * tA; C = P1 + R * nA
S2 = LA + R * (a1 - a2)
P2 = C - R * np.array([np.sin(a2), np.cos(a2)])
tB = np.array([np.cos(a2), -np.sin(a2)]); nB = np.array([np.sin(a2), np.cos(a2)])
S = S2 + (Y_END - P2[0]) / tB[0]

def path(s):
    """point and upward normal of the sliding surface at path length s (s = 0 at the lip)"""
    if s <= LA: return P0 + s * tA, nA
    if s <= S2:
        f = a1 - (s - LA) / R; n = np.array([np.sin(f), np.cos(f)]); return C - R * n, n
    return P2 + (s - S2) * tB, nB

def line(s0, s1, o, step=2.0):
    ss = np.unique(np.r_[np.arange(s0, s1, step), s1, [x for x in (LA, S2) if s0 < x < s1]])
    return [tuple(path(s)[0] + o * path(s)[1]) for s in ss]

def band(s0, s1, o0, o1):
    return Polygon(line(s0, s1, o0) + line(s0, s1, o1)[::-1]).buffer(0)

BIG = 2000.0
KEEP_SIDE = box(EDGE_SIDE + GAP, -BIG, BIG, BIG)
KEEP_TAB = box(EDGE_TAB + GAP, -BIG, BIG, BIG)
HEADZONE = box(-BIG, -1.5, HEAD_REACH + 9.0, BIG)

RIBS = [28.0, 110.0, 160.0, S - RIB_T / 2]    # plain cross ribs: they stiffen the floor and steady the tall thin wall while it is printed
def drift(st, depth):
    """the halves are lowered onto the frame along the normal at the first cross beam; at station st a feature of this depth
    moves this far down the slope on the way, so notches and slots are made longer by it"""
    n0 = path(JOISTS[0])[1]; n = path(st)[1]
    return depth * abs(n0[0] * n[1] - n0[1] * n[0]) / (n0 @ n)

def chute_shapes():
    floor = band(-14, S, -TF, 0)
    wall = band(-14, S, -0.01, WALL_H)
    skirt = band(-14, S, -TF - SKIRT, -TF + 0.01)
    st = JOISTS[0]                                # a pair of ribs sits astride the first cross beam and keeps the chute from sliding
    ribs = [band(st - PL / 2 - 0.2 - RIB_T, st - PL / 2 - 0.2, -TF - RIB_D, -TF + 0.01), band(st + PL / 2 + 0.2, st + PL / 2 + 0.2 + RIB_T, -TF - RIB_D, -TF + 0.01)]
    ribs += [band(r - RIB_T / 2, r + RIB_T / 2, -TF - RIB_D, -TF + 0.01) for r in RIBS]
    for st in JOISTS:                             # the cross beams pass through slots in the skirt
        skirt = skirt.difference(band(st - PL / 2 - 0.5 - drift(st, SKIRT + 0.6), st + PL / 2 + 0.5, -TF - SKIRT - 1, -TF - 0.01))
    F0 = unary_union([floor, wall, skirt] + ribs).intersection(KEEP_SIDE).difference(HEADZONE)
    B0 = unary_union([floor] + ribs).intersection(KEEP_SIDE).difference(HEADZONE)
    B1 = B0.intersection(KEEP_TAB)
    return F0, B0, B1

def polys(g):
    import shapely
    g = shapely.set_precision(g.simplify(0.004), 0.001).buffer(0)
    return [p for p in (g.geoms if hasattr(g, 'geoms') else [g]) if p.area > 1e-6]

def prism(shape, lo, hi, axes='x'):
    """extrude a 2D shape. axes 'x': shape in (y, z), along x from lo to hi. axes 'y': shape in (x, z), along y from lo to hi"""
    out = []
    for p in polys(shape):
        m = trimesh.creation.extrude_polygon(p, hi - lo, engine='triangle')
        if axes == 'x': M = np.array([[0, 0, 1, lo], [1, 0, 0, 0], [0, 1, 0, 0], [0, 0, 0, 1.0]])
        elif axes == 'y': M = np.array([[1, 0, 0, 0], [0, 0, -1, hi], [0, 1, 0, 0], [0, 0, 0, 1.0]])
        else: M = np.array([[1, 0, 0, 0], [0, 1, 0, 0], [0, 0, 1, lo], [0, 0, 0, 1.0]])
        m.apply_transform(M); out.append(m)
    return out

def union(ms):
    ms = [m for m in ms if m is not None]
    r = ms[0] if len(ms) == 1 else trimesh.boolean.union(ms, engine='manifold')
    r.merge_vertices(); return r

def chute_half(side):
    F0, B0, B1 = chute_shapes(); e = 0.02
    ta, tb = TAB_X[0] - TAB_M, TAB_X[1] + TAB_M
    if side < 0:
        parts = prism(F0, -XO, -XI) + prism(B0, -XI - e, ta) + prism(B1, ta - e, -XC)
    else:
        parts = prism(F0, XI, XO) + prism(B0, tb, XI + e) + prism(B1, XC, tb + e)
    return union(parts)

def sq(y, z, a=HOLE): return box(y - a / 2, z - a / 2, y + a / 2, z + a / 2)

def arm_shape():
    ext = (COL2 + 14 - Y_END) / tB[0]
    under = band(20.0, S + 2, -TF - ARM_D, -TF)
    beyond = band(S, S + ext, -TF - ARM_D, -3.0)
    below = band(S - 5, S + ext + 5, -500.0, -3.0)
    blade = box(COL1 - 12, ARM_H2[-1] - 8.0, COL2 + 12, 100).intersection(below)
    pu = path(S)[0] - (TF + ARM_D) * nB
    gus = Polygon([(COL1 - 12, pu[1] + 2), (COL1 - 12 - 46, pu[1] + 2 + 46 * np.tan(a2)), (COL1 - 12, pu[1] - 60)])
    a = unary_union([under, beyond, blade, gus]).buffer(0)
    a = a.intersection(box(20.0, -BIG, BIG, BIG))
    for st in JOISTS:
        a = a.difference(band(st - PL / 2 - 0.15, st + PL / 2 + 0.15, -TF - JH / 2, 2.0))
    st = JOISTS[0]
    a = a.difference(band(st - PL / 2 - 0.2 - RIB_T - 0.4, st + PL / 2 + 0.2 + RIB_T + 0.4, -TF - RIB_D - 0.6, 2.0))
    for r in RIBS:
        a = a.difference(band(r - RIB_T / 2 - 0.5, r + RIB_T / 2 + 0.5 + drift(r, RIB_D + 0.6), -TF - RIB_D - 0.6, 2.0))
    for z in ARM_H1: a = a.difference(sq(COL1, z))
    for z in ARM_H2: a = a.difference(sq(COL2, z))
    win = box(COL1 + 9, ARM_H2[-1] + 2, COL2 - 9, 0).intersection(band(S - 5, S + ext + 5, -500.0, -3.0 - 12.0))
    a = a.difference(win.buffer(-2.5, join_style=1).buffer(2.5, join_style=1))
    return a.buffer(-0.6, join_style=1).buffer(0.6, join_style=1)

def leg_shape(T=T0):
    zt = -T
    top1, top2 = LEG_H1[-1] + 10, LEG_H2[-1] + 10
    st1 = box(COL1 - 8, zt, COL1 + 8, top1); st2 = box(COL2 - 8, zt, COL2 + 8, top2)
    rungs = [box(COL1, z, COL2, z + 8) for z in (top2 - 8, -232.0, -282.0)]
    foot = box(Y_REAR, zt, Y_FRONT, zt + FOOT_H)
    g1 = Polygon([(COL1 - 8, zt + FOOT_H), (COL1 - 8 - 34, zt + FOOT_H), (COL1 - 8, zt + FOOT_H + 44)])
    g2 = Polygon([(COL2 + 8, zt + FOOT_H), (COL2 + 8 + 34, zt + FOOT_H), (COL2 + 8, zt + FOOT_H + 44)])
    l = unary_union([st1, st2, foot, g1, g2] + rungs).buffer(0)
    for z in LEG_H1: l = l.difference(sq(COL1, z))
    for z in LEG_H2: l = l.difference(sq(COL2, z))
    for y in BAR_Y: l = l.difference(box(y - PL / 2 - 0.15, zt + TEN_Z - 0.15, y + PL / 2 + 0.15, zt + TEN_Z + TEN_H + 0.15))
    return l.buffer(-0.5, join_style=1).buffer(0.5, join_style=1)

def to_tm(man):
    me = man.to_mesh(); return trimesh.Trimesh(vertices=np.asarray(me.vert_properties)[:, :3], faces=np.asarray(me.tri_verts), process=True)
def thread(r, h, n=96, dz=0.2):
    """screw thread as a round bar whose centre runs on a helix: every cross-section is a circle, moved sideways by SCR_E"""
    zs = np.linspace(0, h, int(round(h / dz)) + 1); th = np.linspace(0, 2 * np.pi, n, endpoint=False)
    V = []; F = []
    for z in zs:
        a = 2 * np.pi * z / SCR_P
        V += [(SCR_E * np.cos(a) + r * np.cos(t), SCR_E * np.sin(a) + r * np.sin(t), z) for t in th]
    for i in range(len(zs) - 1):
        for j in range(n):
            a, b, c, d = i * n + j, i * n + (j + 1) % n, (i + 1) * n + j, (i + 1) * n + (j + 1) % n
            F += [(a, b, d), (a, d, c)]
    c0 = len(V); V.append((SCR_E, 0, 0)); a = 2 * np.pi * h / SCR_P; c1 = len(V); V.append((SCR_E * np.cos(a), SCR_E * np.sin(a), h)); top = (len(zs) - 1) * n
    for j in range(n):
        F += [(c0, (j + 1) % n, j), (c1, top + j, top + (j + 1) % n)]
    return to_man(trimesh.Trimesh(vertices=np.array(V), faces=np.array(F), process=False))
def to_man(t): return m3.Manifold(m3.Mesh(vert_properties=np.asarray(t.vertices, dtype=np.float32), tri_verts=np.asarray(t.faces, dtype=np.uint32)))
def screw_print():
    pad = m3.Manifold.cylinder(PAD_T, PAD_R, PAD_R, 96)
    th = thread(SCR_R, SCR_L).translate((0, 0, PAD_T))
    key = m3.Manifold.cube((6.0, 6.0, 10.0), True).translate((0, 0, PAD_T + SCR_L + 5.0 - 0.01))
    return to_tm(pad + th + key)
def locknut_print():
    hexa = m3.CrossSection.circle(11.0 / np.cos(np.pi / 6), 6)
    return to_tm(m3.Manifold.extrude(hexa, 6.0) - thread(SCR_R + SCR_C, 6.0 + 2 * SCR_P).translate((0, 0, -SCR_P)))
def bar_rear_print(shape):
    """rear bar lying on the bed, with two threaded bosses on top"""
    x0, y0, _, _ = shape.bounds
    m = to_man(union(prism(shape, 0, PL, axes='z')))
    for sx in (-SCR_X, SCR_X):
        c = (sx, -T0 + SCR_Z, 0)
        m = m + m3.Manifold.cylinder(BOSS_H + 0.01, BOSS_R, BOSS_R, 96).translate((c[0], c[1], PL - 0.01))
        m = m - thread(SCR_R + SCR_C, PL + BOSS_H + 2 * SCR_P).translate((c[0], c[1], -SCR_P))
    return to_tm(m)

def bar_shape(T=T0, rear=False):
    zt = -T; sh = LEG_X0 - 0.15; out = LEG_X0 + PL
    b = box(-sh, zt, sh, zt + FOOT_H)
    for sgn in (-1, 1):
        t = box(min(sgn * (sh - 1), sgn * (out + 12)), zt + TEN_Z, max(sgn * (sh - 1), sgn * (out + 12)), zt + TEN_Z + TEN_H)
        w = box(min(sgn * (out - 0.4), sgn * (out + 5.6)), zt + TEN_Z + 3, max(sgn * (out - 0.4), sgn * (out + 5.6)), zt + TEN_Z + TEN_H - 3)
        b = b.union(t).difference(w)
    for x0 in ((-44, 0, 44) if rear else (-88, -44, 0, 44, 88)):
        b = b.difference(box(x0 - 16, zt + 8, x0 + 16, zt + FOOT_H - 8).buffer(-3, join_style=1).buffer(3, join_style=1))
    return b

def wedge_shape(): return Polygon([(0, 0), (26, 0), (26, 6.4), (0, 5.0)])
def pin_shape():
    r = [(3, 0), (3, 10.5), (3.45, 10.5), (3.45, 11.0), (2.3, 13.4)]
    p = Polygon([(-6, -3), (6, -3), (6, 0)] + r + [(-x, y) for x, y in r[::-1]] + [(-6, 0)])
    return p.difference(box(-0.7, 3.5, 0.7, 14))
HOOK_H, HOOK_W = 9.0, 3.2                    # the cross beams end in upright hooks outside the side walls: the two halves cannot drift apart
def joist_shape():
    """cross beam: x across, q downwards from the underside of the chute"""
    hx = XO + 0.4; xo = hx + HOOK_W; top = -(TF + HOOK_H)
    j = box(-xo, 0, xo, JH)
    for sgn in (-1, 1):
        j = j.difference(box(min(sgn * (ARM_X0 - 0.15), sgn * (ARM_X0 + PL + 0.15)), JH / 2, max(sgn * (ARM_X0 - 0.15), sgn * (ARM_X0 + PL + 0.15)), JH + 1))
        j = j.union(Polygon([(sgn * hx, 0.01), (sgn * hx, top + 2.0), (sgn * (hx + 1.4), top), (sgn * xo, top), (sgn * xo, 0.01)]))
    return j.buffer(0)
def gauge_shape():
    return Polygon([(-25, 0), (EDGE_SIDE, 0), (EDGE_SIDE, -8), (EDGE_SIDE + GAP, -8), (EDGE_SIDE + GAP, -LIP_DROP), (25, -LIP_DROP), (25, 3), (-25, 3)])

def flat(shape, t):
    """a plate lying on the bed: the 2D shape moved to the origin, thickness t"""
    x0, y0, _, _ = shape.bounds
    m = union(prism(shape, 0, t, axes='z')); m.apply_translation([-x0, -y0, 0]); return m

def build(out):
    os.makedirs(out + '/stl', exist_ok=True)
    A = {}                                         # assembly, in the frame of the printer
    A['chute_left'] = chute_half(-1); A['chute_right'] = chute_half(1)
    arm, leg, bar, barr = arm_shape(), leg_shape(), bar_shape(), bar_shape(rear=True)
    A['arm_left'] = union(prism(arm, -ARM_X0 - PL, -ARM_X0)); A['arm_right'] = union(prism(arm, ARM_X0, ARM_X0 + PL))
    A['leg_left'] = union(prism(leg, -LEG_X0 - PL, -LEG_X0)); A['leg_right'] = union(prism(leg, LEG_X0, LEG_X0 + PL))
    A['bar_front'] = union(prism(bar, BAR_Y[1] - PL / 2, BAR_Y[1] + PL / 2, axes='y'))
    br = bar_rear_print(barr); m = br.copy()           # print frame (u, v, w) -> x = -u, y = rear face + w, z = v
    m.apply_transform(np.array([[-1, 0, 0, 0], [0, 0, 1, BAR_Y[0] - PL / 2], [0, 1, 0, 0], [0, 0, 0, 1.0]])); A['bar_rear'] = m
    sc = screw_print()
    for i, sx in enumerate((-SCR_X, SCR_X)):
        m = sc.copy(); m.apply_transform(np.array([[-1, 0, 0, -sx], [0, 0, 1, F_NOM], [0, 1, 0, -T0 + SCR_Z], [0, 0, 0, 1.0]])); A['screw_%d' % (i + 1)] = m
    P = {}                                         # print orientation
    m = A['chute_left'].copy(); m.apply_transform(np.array([[0, 1, 0, 0], [0, 0, 1, 0], [1, 0, 0, XO], [0, 0, 0, 1.0]])); P['chute_half_left'] = m
    m = A['chute_right'].copy(); m.apply_transform(np.array([[0, 0, 1, 0], [0, 1, 0, 0], [-1, 0, 0, XO], [0, 0, 0, 1.0]])); P['chute_half_right'] = m
    for k in P:
        b = P[k].bounds; P[k].apply_translation([-b[0][0], -b[0][1], -b[0][2]])
    P['arm_x2'] = flat(arm, PL); P['leg_x2'] = flat(leg, PL); P['bar_front_x1'] = flat(bar, PL)
    m = br.copy(); b = m.bounds; m.apply_translation([-b[0][0], -b[0][1], -b[0][2]]); P['bar_rear_x1'] = m
    P['screw_x2'] = sc.copy(); P['locknut_x2'] = locknut_print()
    # ---- small parts in their places (nominal setting), for the checks and the pictures ----
    pin = union(prism(pin_shape(), 0, PIN, axes='z'))
    for side in (-1, 1):
        for j, (yc, zc) in enumerate(((COL1, ARM_H1[0]), (COL2, ARM_H2[0]))):
            m = pin.copy(); xo = LEG_X0 + PL
            if side > 0: M = np.array([[0, -1, 0, xo], [1, 0, 0, yc], [0, 0, 1, zc - PIN / 2], [0, 0, 0, 1.0]])
            else: M = np.array([[0, 1, 0, -xo], [-1, 0, 0, yc], [0, 0, 1, zc - PIN / 2], [0, 0, 0, 1.0]])
            m.apply_transform(M); A['pin_%s%d' % ('L' if side < 0 else 'R', j + 1)] = m
    wed = union(prism(wedge_shape(), 0, 7.6, axes='z')); l0 = (5.57 - 5.0) / 1.4 * 26 - PL
    for side in (-1, 1):
        for j, yb in enumerate(BAR_Y):
            m = wed.copy(); xo = LEG_X0 + PL + 0.01; zc = -T0 + TEN_Z + TEN_H / 2 - 3.8
            if side > 0: M = np.array([[0, 1, 0, xo], [1, 0, 0, yb - PL / 2 - l0], [0, 0, -1, zc + 7.6], [0, 0, 0, 1.0]])
            else: M = np.array([[0, -1, 0, -xo], [1, 0, 0, yb - PL / 2 - l0], [0, 0, 1, zc], [0, 0, 0, 1.0]])
            m.apply_transform(M); A['wedge_%s%d' % ('L' if side < 0 else 'R', j + 1)] = m
    jm = union(prism(joist_shape(), 0, PL, axes='z'))
    for j, st in enumerate(JOISTS):
        pt, n = path(st); t = np.array([n[1], -n[0]]); c0 = pt - TF * n - (PL / 2) * t
        M = np.array([[1, 0, 0, 0], [0, -n[0], t[0], c0[0]], [0, -n[1], t[1], c0[1]], [0, 0, 0, 1.0]])
        m = jm.copy(); m.apply_transform(M); A['joist_%d' % (j + 1)] = m
    A['gauge'] = union(prism(gauge_shape(), -116.0, -104.0))
    ln = locknut_print()
    for i, sx in enumerate((-SCR_X, SCR_X)):
        y0 = BAR_Y[0] + PL / 2 + BOSS_H + 0.05; al = -2 * np.pi * (y0 - (F_NOM + PAD_T)) / SCR_P      # turned until the threads mesh
        m = ln.copy(); m.apply_transform(trimesh.transformations.rotation_matrix(-al, [0, 0, 1]))
        m.apply_transform(np.array([[-1, 0, 0, -sx], [0, 0, 1, y0], [0, 1, 0, -T0 + SCR_Z], [0, 0, 0, 1.0]])); A['locknut_%d' % (i + 1)] = m
    P['wedge_x4'] = flat(wedge_shape(), 7.6); P['pin_x6'] = flat(pin_shape(), PIN)
    P['joist_x2'] = flat(joist_shape(), PL); P['gauge_x1'] = flat(gauge_shape(), 12.0)
    rep = {'S': S, 'P1': P1.tolist(), 'P2': P2.tolist(), 'end': path(S)[0].tolist(), 'parts': {}}
    for k, m in P.items():
        m.export('%s/stl/U1_chute_%s.stl' % (out, k[6:] if k.startswith('chute_') else k))
        rep['parts'][k] = dict(size=[round(float(v), 1) for v in (m.bounds[1] - m.bounds[0])], cm3=round(float(m.volume) / 1000, 1), watertight=bool(m.is_watertight))
    return A, P, rep, dict(arm=arm, leg=leg, bar=bar)

if __name__ == '__main__':
    out = sys.argv[1]; A, P, rep, sh = build(out)
    import pickle; pickle.dump((A, P), open(out + '/asm.pkl', 'wb'))
    json.dump(rep, open(out + '/report.json', 'w'), indent=1)
    print('path length %.1f, end of chute y %.1f z %.1f' % (S, *path(S)[0]))
    tot = 0
    for k, v in rep['parts'].items():
        n = int(k.split('_x')[-1]) if '_x' in k else 1; tot += n * v['cm3']
        print('%-18s %s  %6.1f cm3  x%d  watertight %s' % (k, v['size'], v['cm3'], n, v['watertight']))
    print('total %.0f cm3 = about %.0f g PLA' % (tot, tot * 1.24))
