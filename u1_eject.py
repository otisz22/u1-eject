#!/usr/bin/env python3
"""
U1 Eject: clear the plate at the end of a Snapmaker U1 print, so the next job can start by itself.

Every plate carries a printed SWEEPER behind the parts (seen from above, front of the bed on top):

      |  parts ...                         |
      |W                                  W|   W = side wings (5 mm tall)
      |BBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBB|   B = blade (5 mm tall)
      |  a                              a  |   a = low arms (2 mm tall)
      |RRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRR|   R = rear rail (2 mm tall): can be pushed anywhere
      |\\_/                            \\_/ |   V-pockets at both ends of the rail

After the print, the block written by this script
  1. retracts, switches the heaters off and waits until the bed and the nozzle are cool,
  2. lowers the nozzle behind the rail and moves the sweeper forward step by step. Every step has
     three pushes: first on the rail, in line with the friction centre of the sweeper and the parts
     it has picked up so far (computed from the G-code); then at the left and the right V-pocket, to
     the same Y. These two trim the sweeper square and keep it from drifting sideways,
  3. goes on until the blade is far beyond the front edge, so the parts and the sweeper fall off,
  4. restores the motor current, re-homes X/Y and prints the motor positions before and after
     (GET_POSITION). u1_loop.py compares them: a difference means the push was blocked.

Why three pushes: a bar pushed at one fixed point turns as soon as the load is off-centre, and a bar
pushed only at its two ends see-saws around a heavy part in the middle without moving it.

Safety choices: the nozzle only touches 2 mm tall features (the tall blade stays 5 cm in front of
it), the nozzle is cold, all moves are slow, and the X/Y motor current is reduced to 0.5 A while
pushing. The U1's own homing runs the gantry into its end stop at 0.65 A (homing_xyz_override in
the printer configuration) and restores the run current afterwards.

  python3 u1_eject.py sweeper -o sweeper.stl         # the sweeper model (plate coordinates)
  python3 u1_eject.py post plate.gcode -o out.gcode  # add the eject block to a sliced file
The geometry options must be the same for both commands (defaults fit the 270 mm U1 plate).
`post` refuses to write a file it cannot vouch for.
"""
import argparse
import math
import re
import sys

RE_OBJ = re.compile(r'^EXCLUDE_OBJECT_DEFINE NAME=(\S+) CENTER=\S+ POLYGON=(\[\[.*\]\])')
RE_T = re.compile(r'^T(\d)\s*$')
RE_Z = re.compile(r'^;Z:([\d.]+)')
START_LINE = 'G0 X85 Y1 Z2 F18000'
PLATE_CX, PLATE_CY = 135.5, 136.0       # where Snapmaker Orca puts an object's origin


def add_geometry_args(p):
    p.add_argument('--x0', type=float, default=20.0, help='blade left end, mm')
    p.add_argument('--x1', type=float, default=250.0, help='blade right end, mm')
    p.add_argument('--yf', type=float, default=195.0, help='blade front face, mm')
    p.add_argument('--blade-t', type=float, default=3.0, help='blade thickness, mm')
    p.add_argument('--blade-h', type=float, default=5.0, help='blade and wing height, mm')
    p.add_argument('--wing', type=float, default=15.0, help='side wing length towards the front, mm')
    p.add_argument('--arm', type=float, default=45.0, help='arm length (blade to pocket), mm')
    p.add_argument('--pad-h', type=float, default=2.0, help='arm and pocket height, mm')
    p.add_argument('--pocket-dx', type=float, default=97.0, help='pocket distance from the middle, mm')


class Geo:
    WEB = 4.0          # solid part of the pocket in front of the seat
    SEAT = 3.0         # half width of the flat seat
    MOUTH = 9.0        # half width of the V mouth
    DEPTH = 7.0        # V depth
    TIP = 9.0          # flat width of a cheek tip
    ARM_W = 8.0
    WING_W = 3.0

    def __init__(self, a):
        self.x0, self.x1, self.yf = a.x0, a.x1, a.yf
        self.bt, self.bh, self.wing, self.arm, self.ph = a.blade_t, a.blade_h, a.wing, a.arm, a.pad_h
        self.xm = (a.x0 + a.x1) / 2.0
        self.xc = [self.xm - a.pocket_dx, self.xm + a.pocket_dx]
        self.yb = self.yf + self.bt                       # blade back face
        self.yweb = self.yb + self.arm                    # pocket web front
        self.ys = self.yweb + self.WEB                    # seat
        self.yr = self.ys + self.DEPTH                    # pocket rear (cheek tips)
        self.half = self.MOUTH + self.TIP                 # pocket half width
        self.reach = self.ys - self.yf                    # seat to blade front
        self.free = (self.xc[0] + self.half + 4.0, self.xc[1] - self.half - 4.0)   # rail without cheeks

    def bbox(self):
        return (self.x0, self.yf - self.wing, self.x1, self.yr)

    def pieces(self):
        """Convex pieces (polygon, z0, z1); neighbours overlap by 0.3 mm so the slicer unions them."""
        o = 0.3
        out = [([(self.x0, self.yf), (self.x1, self.yf), (self.x1, self.yb), (self.x0, self.yb)], 0, self.bh)]
        for xa, xb in ((self.x0, self.x0 + self.WING_W), (self.x1 - self.WING_W, self.x1)):
            out.append(([(xa, self.yf - self.wing), (xb, self.yf - self.wing), (xb, self.yf + o), (xa, self.yf + o)], 0, self.bh))
        out.append(([(self.x0, self.yweb), (self.x1, self.yweb), (self.x1, self.ys), (self.x0, self.ys)], 0, self.ph))
        for xc in self.xc:
            w = self.ARM_W / 2.0
            out.append(([(xc - w, self.yb - o), (xc + w, self.yb - o), (xc + w, self.yweb + o), (xc - w, self.yweb + o)], 0, self.ph))
            out.append(([(xc + self.SEAT, self.ys - o), (xc + self.half, self.ys - o), (xc + self.half, self.yr), (xc + self.MOUTH, self.yr)], 0, self.ph))
            out.append(([(xc - self.half, self.ys - o), (xc - self.SEAT, self.ys - o), (xc - self.MOUTH, self.yr), (xc - self.half, self.yr)], 0, self.ph))
        return out


def write_stl(path, pieces):
    tris = []
    for poly, z0, z1 in pieces:
        n = len(poly)
        for i in range(1, n - 1):
            a, b, c = poly[0], poly[i], poly[i + 1]
            tris.append(((a[0], a[1], z0), (c[0], c[1], z0), (b[0], b[1], z0)))
            tris.append(((a[0], a[1], z1), (b[0], b[1], z1), (c[0], c[1], z1)))
        for i in range(n):
            a, b = poly[i], poly[(i + 1) % n]
            tris.append(((a[0], a[1], z0), (b[0], b[1], z0), (b[0], b[1], z1)))
            tris.append(((a[0], a[1], z0), (b[0], b[1], z1), (a[0], a[1], z1)))
    with open(path, 'w') as f:
        f.write('solid u1_eject_sweeper\n')
        for t in tris:
            t = [(p[0] - PLATE_CX, p[1] - PLATE_CY, p[2]) for p in t]
            ux, uy, uz = [t[1][i] - t[0][i] for i in range(3)]
            vx, vy, vz = [t[2][i] - t[0][i] for i in range(3)]
            nx, ny, nz = uy * vz - uz * vy, uz * vx - ux * vz, ux * vy - uy * vx
            ln = math.sqrt(nx * nx + ny * ny + nz * nz) or 1.0
            f.write(' facet normal %.6f %.6f %.6f\n  outer loop\n' % (nx / ln, ny / ln, nz / ln))
            for p in t:
                f.write('   vertex %.4f %.4f %.4f\n' % p)
            f.write('  endloop\n endfacet\n')
        f.write('endsolid u1_eject_sweeper\n')
    return len(tris)


def bbox(poly):
    xs = [p[0] for p in poly]; ys = [p[1] for p in poly]
    return min(xs), min(ys), max(xs), max(ys)


def parse(lines):
    objs, tool, zmax, end_idx = {}, 0, 0.0, None
    for i, ln in enumerate(lines):
        m = RE_OBJ.match(ln)
        if m:
            pts = [tuple(float(v) for v in p.split(',')) for p in re.findall(r'\[([-\d.]+,[-\d.]+)\]', m.group(2))]
            objs[m.group(1)] = bbox(pts)
            continue
        m = RE_T.match(ln)
        if m:
            tool = int(m.group(1)); continue
        m = RE_Z.match(ln)
        if m:
            zmax = max(zmax, float(m.group(1))); continue
        if ln.strip() == 'PRINT_END':
            end_idx = i
    return objs, tool, zmax, end_idx


G_PER_MM = math.pi * (1.75 / 2.0) ** 2 * 1.24e-3     # PLA filament, g per mm of extrusion


def find_loads(lines, sweeper, end_idx, cell=2.0):
    """Separate bodies on the plate (sweeper excluded), from the extrusion moves themselves:
    [dict(g, x, x0, x1, y0, y1)]. Bodies are connected areas of the extruded footprint."""
    grid = {}
    obj, x, y, on = None, None, None, False
    sw_g = 0.0
    for ln in lines[:end_idx]:
        if ln.startswith('EXCLUDE_OBJECT_START'):
            obj, on = ln.split('NAME=')[1].strip(), True; continue
        if ln.startswith('EXCLUDE_OBJECT_END'):
            on = False; continue
        if not ln.startswith(('G0 ', 'G1 ')):
            continue
        c = ln.split(';')[0]
        v = {k: float(n) for k, n in re.findall(r'([XYE])(-?\d*\.?\d+)', c)}
        nx, ny = v.get('X', x), v.get('Y', y)
        e = v.get('E', 0.0)
        if on and e > 0 and ('X' in v or 'Y' in v) and None not in (x, y):
            if obj == sweeper:
                sw_g += e * G_PER_MM
            else:
                n = max(1, int(math.hypot(nx - x, ny - y) / (cell / 2.0)))
                for i in range(n):
                    t = (i + 0.5) / n
                    k = (int((x + (nx - x) * t) // cell), int((y + (ny - y) * t) // cell))
                    grid[k] = grid.get(k, 0.0) + e * G_PER_MM / n
        x, y = nx, ny
    out, todo = [], set(grid)
    while todo:
        st, body = [todo.pop()], []
        while st:
            k = st.pop(); body.append(k)
            for dx in (-1, 0, 1):
                for dy in (-1, 0, 1):
                    q = (k[0] + dx, k[1] + dy)
                    if q in todo:
                        todo.remove(q); st.append(q)
        m = sum(grid[k] for k in body)
        out.append(dict(g=m, x=sum(grid[k] * (k[0] + 0.5) for k in body) / m * cell,
                        x0=min(k[0] for k in body) * cell, x1=(max(k[0] for k in body) + 1) * cell,
                        y0=min(k[1] for k in body) * cell, y1=(max(k[1] for k in body) + 1) * cell))
    return sorted(out, key=lambda b: -b['y1']), sw_g


def walk_plan(g, a, loads, sw_g):
    """[(seat Y, [push X, ...])] for every step."""
    s_end = a.yend - a.rc
    plan, k = [], 1
    while True:
        s = max(g.ys - k * a.step, s_end)
        got = [b for b in loads if b['y1'] >= s - g.reach]
        m = sw_g + sum(b['g'] for b in got)
        cx = (sw_g * g.xm + sum(b['g'] * b['x'] for b in got)) / m
        cx = min(max(cx, g.free[0]), g.free[1])
        ends = g.xc if k % 2 else g.xc[::-1]
        plan.append((s, [cx, ends[0], ends[1]]))
        if s <= s_end:
            return plan
        k += 1


def block(a, g, tool, zmax, plan):
    ext = 'extruder' if tool == 0 else 'extruder%d' % tool
    zsafe = min(round(zmax + 3.0, 2), 268.0)
    y_back = g.yr + a.behind
    out = []
    w = out.append
    w('; ===== U1 Eject (u1_eject.py): cool, walk the sweeper off the plate, re-home =====')
    w('; sweeper X %.1f-%.1f, blade Y %.1f-%.1f, seats at X %.1f / %.1f Y %.1f, active tool T%d, top Z %.2f' % (
        g.x0, g.x1, g.yf, g.yb, g.xc[0], g.xc[1], g.ys, tool, zmax))
    w('M83')
    w('G1 E-%.1f F1800 ; retract like a toolchange, so the nozzle does not drip while it cools' % a.retract)
    w('G90')
    w('G1 Z%.2f F600' % zsafe)
    w('G1 X%.1f Y%.1f F12000 ; wait above the blade: a drip lands on the sweeper and leaves with it' % (g.xm, g.yf + g.bt / 2.0))
    for t in range(4):
        w('M104 S0 T%d' % t)
    w('M140 S0')
    w('M106 S255')
    w('M106 P2 S255')
    w('RESPOND MSG="U1 Eject: cooling the bed to %d C"' % a.release)
    w('TEMPERATURE_WAIT SENSOR=heater_bed MAXIMUM=%d' % a.release)
    w('TEMPERATURE_WAIT SENSOR=%s MAXIMUM=%d' % (ext, a.nozzle_max))
    w('M106 S0')
    w('M106 P2 S0')
    w('RESPOND MSG="U1 Eject: sweeping"')
    w('M400')
    w('GET_POSITION ; motor positions before the push, for the blocked-push check')
    w('SET_VELOCITY_LIMIT ACCEL=%d ACCEL_TO_DECEL=%d' % (a.accel, a.accel // 2))
    w('SET_TMC_CURRENT STEPPER=stepper_x CURRENT=%.2f' % a.current)
    w('SET_TMC_CURRENT STEPPER=stepper_y CURRENT=%.2f' % a.current)
    # knock off a hanging drip on the pocket's top before the nozzle goes down to the bed
    xc0 = g.xc[0]
    ymid = g.ys + g.DEPTH / 2.0
    w('G1 X%.1f Y%.1f F%d' % (xc0 - g.half - 7.0, ymid, a.travel))
    w('G1 Z%.2f F600' % (g.ph + 0.5))
    w('G1 X%.1f F%d ; pass over the pocket: a drip longer than 0.5 mm is knocked off' % (xc0 + g.half + 7.0, a.feed))
    w('G1 X%.1f Y%.1f F%d' % (plan[0][1][0], y_back, a.travel))
    w('G1 Z%.2f F300' % a.zpush)
    first, seat = True, g.ys
    for s, xs in plan:
        for i, x in enumerate(xs):
            if not first:
                w('G1 Y%.1f F%d' % (min(y_back, seat + g.DEPTH + a.behind), a.travel))
                w('G1 X%.1f F%d' % (x, a.travel))
            w('G1 Y%.2f F%d ; %s -> seat Y %.1f' % (s + a.rc, a.feed, 'push at the load centre' if i == 0 else 'trim', s))
            first = False
        seat = s
    w('G1 Z%.2f F600' % zsafe)
    w('SET_TMC_CURRENT STEPPER=stepper_x CURRENT=%.2f' % a.run_current)
    w('SET_TMC_CURRENT STEPPER=stepper_y CURRENT=%.2f' % a.run_current)
    w('G28 X Y ; re-home: steps lost in a blocked push must not reach the tool dock')
    w('M400')
    w('GET_POSITION ; motor positions after re-homing')
    w('RESPOND MSG="U1 Eject: done"')
    w('; ===== end of U1 Eject =====')
    return out


def check_block(blk, g, a):
    """Follow the moves with the nominal sweeper position and fail on anything unsafe."""
    def bad(msg):
        raise SystemExit('internal check failed: %s: %s' % (msg, ln))
    x = y = z = None
    seat, trims, n_push = g.ys, set(), 0
    for ln in blk:
        code = ln.split(';')[0].strip()
        if not code.startswith('G1 ') or not re.search(r'[XYZ]', code):
            continue
        v = {k: float(n) for k, n in re.findall(r'([XYZ])(-?\d*\.?\d+)', code)}
        nx, ny, nz = v.get('X', x), v.get('Y', y), v.get('Z', z)
        if nx is not None and not (0.5 <= nx <= 270.5):
            bad('X off the plate')
        if ny is not None and not (1.0 <= ny <= 268.0):
            bad('Y off the plate')
        if nz is not None and nz < a.zpush - 1e-6:
            bad('Z below the push height')
        known = None not in (x, y, z, nx, ny, nz)
        mx, my = known and abs(nx - x) > 1e-6, known and abs(ny - y) > 1e-6
        if (mx or my) and max(z, nz) <= g.ph + 1e-6:
            if mx and my:
                bad('diagonal move at push height')
            if mx and y < seat + g.DEPTH + 4.0:
                bad('sideways move too close to the rail')
            if my and ny < y:
                trim = min(abs(nx - c) for c in g.xc) < 0.06
                if not trim and not (g.free[0] - 0.06 <= nx <= g.free[1] + 0.06):
                    bad('push neither on the free rail nor in a pocket')
                s = ny - a.rc
                if s < seat - a.step - 0.01:
                    bad('push longer than one step')
                if s < seat - 0.01:
                    if n_push and len(trims) != 2:
                        bad('next step started before both ends were trimmed')
                    seat, trims = s, set()
                if trim:
                    trims.add(round(nx))
                n_push += 1
        elif (mx or my) and min(z, nz) < g.bh + 0.5:
            if min(y, ny) < g.ys - 1.0 or min(z, nz) < g.ph + 0.5 - 1e-6:
                bad('low travel outside the pocket zone')
        x, y, z = nx, ny, nz
    if abs(seat - (a.yend - a.rc)) > 0.01 or len(trims) != 2:
        raise SystemExit('internal check failed: the walk does not end square at the front')
    return n_push


def cmd_sweeper(a):
    g = Geo(a)
    n = write_stl(a.out, g.pieces())
    vol = sum(abs(sum(p[i][0] * p[(i + 1) % len(p)][1] - p[(i + 1) % len(p)][0] * p[i][1] for i in range(len(p)))) / 2.0 * (z1 - z0)
              for p, z0, z1 in g.pieces())
    bb = g.bbox()
    print('sweeper: %s (%d triangles), footprint X %.1f-%.1f Y %.1f-%.1f, about %.1f cm3 before infill' % (
        a.out, n, bb[0], bb[2], bb[1], bb[3], vol / 1000.0))
    print('parts must stay inside X %.1f-%.1f, Y 3.0-%.1f' % (g.x0 + g.WING_W + 2, g.x1 - g.WING_W - 2, g.yf - 2))
    return 0


def cmd_post(a):
    g = Geo(a)
    lines = open(a.gcode, encoding='utf-8', errors='replace').read().replace('\r\n', '\n').split('\n')
    if any('U1 Eject (u1_eject.py)' in ln for ln in lines):
        raise SystemExit('ERROR: this file already has an eject block.')
    objs, tool, zmax, end_idx = parse(lines)
    if end_idx is None:
        raise SystemExit('ERROR: no PRINT_END line found.')
    if not objs:
        raise SystemExit('ERROR: no EXCLUDE_OBJECT_DEFINE lines (enable "Label objects" in the slicer).')
    want = g.bbox()
    sw = [n for n, b in objs.items() if all(abs(b[i] - want[i]) <= 0.8 for i in range(4))]
    if len(sw) != 1:
        raise SystemExit('ERROR: sweeper not found where expected (X %.1f-%.1f Y %.1f-%.1f). Objects: %s' % (
            want[0], want[2], want[1], want[3], '; '.join('%s %s' % (n, [round(v, 1) for v in b]) for n, b in objs.items())))
    parts = {n: b for n, b in objs.items() if n != sw[0]}
    px0, px1, py1 = g.x0 + g.WING_W + 2.0, g.x1 - g.WING_W - 2.0, g.yf - 2.0
    problems = []
    if g.yr + a.behind > 268.0:
        problems.append('the pockets are too far back (rear Y %.1f): the nozzle needs %.0f mm behind them' % (g.yr, a.behind))
    if not (0.4 <= a.zpush <= g.ph - 0.8):
        problems.append('--zpush must be between 0.4 and pocket height - 0.8 mm')
    if g.reach < 30.0:
        problems.append('the blade is closer than 30 mm to the nozzle')
    if not parts:
        problems.append('no parts on the plate')
    for n, b in parts.items():
        if b[0] < px0 or b[2] > px1 or b[3] > py1 or b[1] < 3.0:
            problems.append('%s is outside the swept area X %.1f-%.1f, Y 3.0-%.1f (it is X %.1f-%.1f, Y %.1f-%.1f)' % (
                n, px0, px1, py1, b[0], b[2], b[1], b[3]))
    if problems:
        raise SystemExit('ERROR: plate not ready for ejection:\n  ' + '\n  '.join(problems))
    # the start line: print it against the blade's back face, so it leaves with the sweeper
    idx = [i for i, ln in enumerate(lines) if ln.strip() == START_LINE]
    note = 'start line: left where it was'
    if not a.keep_start_line:
        if len(idx) != 1:
            raise SystemExit('ERROR: expected exactly one "%s" line, found %d (use --keep-start-line to skip this).' % (START_LINE, len(idx)))
        nxt = [ln.split(';')[0].strip() for ln in lines[idx[0] + 1: idx[0] + 8]]
        if 'G1 X185 E15 F360' not in nxt:
            raise SystemExit('ERROR: the start line block looks different from the one this script knows.')
        ysl = g.yb + a.start_line_gap
        lines[idx[0]] = 'G0 X85 Y%.2f Z2 F18000 ; U1 Eject: start line moved against the blade' % ysl
        note = 'start line: moved from Y 1 to Y %.2f (X 85-185), against the blade back' % ysl
    loads, sw_g = find_loads(lines, sw[0], end_idx)
    if not loads or sw_g <= 0:
        raise SystemExit('ERROR: could not read the parts from the extrusion moves.')
    plan = walk_plan(g, a, loads, sw_g)
    blk = block(a, g, tool, zmax, plan)
    n_push = check_block(blk, g, a)
    out = lines[:end_idx] + blk + lines[end_idx:]
    dst = a.out or re.sub(r'\.gcode$', '', a.gcode) + '.eject.gcode'
    with open(dst, 'w', encoding='utf-8', newline='') as f:
        f.write('\n'.join(out))
    print('sweeper: %s' % sw[0])
    for n, b in parts.items():
        print('part: %s X %.1f-%.1f Y %.1f-%.1f' % (n, b[0], b[2], b[1], b[3]))
    print('sweeper %.1f g, %d separate bodies, %.1f g:' % (sw_g, len(loads), sum(b['g'] for b in loads)))
    for b in loads[:12]:
        print('  %.1f g, X %.0f-%.0f, Y %.0f-%.0f' % (b['g'], b['x0'], b['x1'], b['y0'], b['y1']))
    print('push line (load centre): X %.1f to %.1f' % (min(p[1][0] for p in plan), max(p[1][0] for p in plan)))
    print(note)
    print('active tool at the end: T%d, top Z %.2f' % (tool, zmax))
    print('walk: %d steps of %.0f mm, %d pushes, blade front ends at Y %.1f (%.1f mm beyond the nozzle)' % (
        len(plan), a.step, n_push, a.yend - a.rc - g.reach, g.reach))
    print('eject block: %d lines before PRINT_END (line %d), moves checked -> %s' % (len(blk), end_idx + 1, dst))
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description='U1 Eject')
    sub = ap.add_subparsers(dest='cmd', required=True)
    p = sub.add_parser('sweeper', help='write the sweeper STL')
    p.add_argument('-o', '--out', required=True)
    add_geometry_args(p)
    p = sub.add_parser('post', help='add the eject block to a sliced file')
    p.add_argument('gcode')
    p.add_argument('-o', '--out')
    add_geometry_args(p)
    p.add_argument('--release', type=int, default=35, help='bed temperature to wait for, C')
    p.add_argument('--nozzle-max', type=int, default=50, help='nozzle temperature to wait for, C')
    p.add_argument('--current', type=float, default=0.5, help='X/Y motor current while pushing, A (stock 1.2)')
    p.add_argument('--run-current', type=float, default=1.2, help='stock X/Y run current to restore, A')
    p.add_argument('--feed', type=int, default=1500, help='push speed, mm/min')
    p.add_argument('--travel', type=int, default=6000, help='travel speed between the pockets, mm/min')
    p.add_argument('--accel', type=int, default=1000)
    p.add_argument('--zpush', type=float, default=0.6, help='nozzle height while pushing, mm')
    p.add_argument('--step', type=float, default=8.0, help='walk step, mm')
    p.add_argument('--rc', type=float, default=1.0, help='nozzle centre to seat distance when seated, mm')
    p.add_argument('--yend', type=float, default=1.5, help='front limit of the nozzle, mm')
    p.add_argument('--behind', type=float, default=13.0, help='free distance behind the pockets when crossing, mm')
    p.add_argument('--retract', type=float, default=8.0, help='extra retraction before cooling, mm')
    p.add_argument('--start-line-gap', type=float, default=0.7, help='start line centre behind the blade back, mm')
    p.add_argument('--keep-start-line', action='store_true', help='do not move the start line')
    a = ap.parse_args(argv)
    return cmd_sweeper(a) if a.cmd == 'sweeper' else cmd_post(a)


if __name__ == '__main__':
    sys.exit(main())
