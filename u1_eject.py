#!/usr/bin/env python3
"""
U1 Eject: clear the plate at the end of a Snapmaker U1 print, so the next job can start by itself.

How it works
------------
Every plate carries a printed SWEEPER behind the parts:

      front of the bed (Y = 0, door)
      |  parts ...                         |
      |W                                  W|   W = side wings (5 mm tall)
      |BBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBB|   B = blade (5 mm tall)
           a                        a          a = low arms (2 mm tall)
          \\_/                      \\_/         V-pockets (2 mm tall) - the nozzle sits in these
      back of the bed (docks)

After the print the block written by this script
  1. retracts like a toolchange, switches the heaters off and waits until the bed and the nozzle
     are cool (PLA lets go of a cool textured PEI plate),
  2. lowers the nozzle behind a V-pocket and pushes. The V centres the sweeper on the nozzle, so it
     cannot slip sideways. A bar pushed at ONE point turns as soon as the load is uneven, so the
     nozzle pushes the LEFT and the RIGHT pocket alternately in short steps: the sweeper "walks"
     forward and stays square (worst case: step / pocket distance, about 3 degrees),
  3. pushes until the blade is far beyond the front edge, so the parts and the sweeper fall off,
  4. restores the motor current and re-homes X/Y, so steps lost in a blocked push cannot reach the
     tool dock, then the stock PRINT_END follows.
Safety choices: the nozzle only touches 2 mm tall features (the tall blade stays 5 cm in front of
it), the nozzle is cold, all moves are slow, and the X/Y motor current is reduced to 0.5 A while
pushing. The U1's own homing runs the gantry into its end stop at 0.65 A (homing_xyz_override in
the printer configuration) and restores the run current afterwards, so the push is weaker than a
stock homing move, and the G28 at the end of the block restores the current by itself as well.

Commands
--------
  python3 u1_eject.py sweeper -o sweeper.stl        # the sweeper model (plate coordinates)
  python3 u1_eject.py post plate.gcode -o out.gcode  # add the eject block to a sliced file
The geometry options must be the same for both commands (defaults fit the 270 mm U1 plate).
`post` checks the plate (sweeper found where expected, every part inside the swept area) and
refuses to write a file it cannot vouch for.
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
    p.add_argument('--pocket-dx', type=float, default=80.0, help='pocket distance from the middle, mm')


class Geo:
    WEB = 4.0          # solid part of the pocket in front of the seat
    SEAT = 3.0         # half width of the flat seat
    MOUTH = 15.0       # half width of the V mouth
    DEPTH = 12.0       # V depth
    TIP = 3.0          # flat width of a cheek tip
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

    def bbox(self):
        return (self.x0, self.yf - self.wing, self.x1, self.yr)

    def pieces(self):
        """Convex pieces (polygon, z0, z1); neighbours overlap by 0.3 mm so the slicer unions them."""
        o = 0.3
        out = [([(self.x0, self.yf), (self.x1, self.yf), (self.x1, self.yb), (self.x0, self.yb)], 0, self.bh)]
        for xa, xb in ((self.x0, self.x0 + self.WING_W), (self.x1 - self.WING_W, self.x1)):
            out.append(([(xa, self.yf - self.wing), (xb, self.yf - self.wing), (xb, self.yf + o), (xa, self.yf + o)], 0, self.bh))
        for xc in self.xc:
            w = self.ARM_W / 2.0
            out.append(([(xc - w, self.yb - o), (xc + w, self.yb - o), (xc + w, self.yweb + o), (xc - w, self.yweb + o)], 0, self.ph))
            out.append(([(xc - self.half, self.yweb), (xc + self.half, self.yweb), (xc + self.half, self.ys), (xc - self.half, self.ys)], 0, self.ph))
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


def walk_plan(g, a):
    """Seat targets for the alternating pushes: [(pocket index, seat Y after the push)]."""
    s_end = a.yend - a.rc
    targets = []
    k = 1
    while True:
        s = g.ys - k * a.step
        if s <= s_end:
            break
        targets.append(s)
        k += 1
    plan = [(i % 2, s) for i, s in enumerate(targets)]
    n = len(plan)
    plan.append((n % 2, s_end))
    plan.append(((n + 1) % 2, s_end))
    return plan


def block(a, g, tool, zmax):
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
    w('SET_VELOCITY_LIMIT ACCEL=%d ACCEL_TO_DECEL=%d' % (a.accel, a.accel // 2))
    w('SET_TMC_CURRENT STEPPER=stepper_x CURRENT=%.2f' % a.current)
    w('SET_TMC_CURRENT STEPPER=stepper_y CURRENT=%.2f' % a.current)
    # knock off a hanging drip on the pocket's top before the nozzle goes down to the bed
    xc0 = g.xc[0]
    ymid = g.ys + g.DEPTH / 2.0
    w('G1 X%.1f Y%.1f F%d' % (xc0 - g.half - 7.0, ymid, a.travel))
    w('G1 Z%.2f F600' % (g.ph + 0.5))
    w('G1 X%.1f F%d ; pass over the pocket: a drip longer than 0.5 mm is knocked off' % (xc0 + g.half + 7.0, a.feed))
    w('G1 X%.1f Y%.1f F%d' % (xc0, y_back, a.travel))
    w('G1 Z%.2f F300' % a.zpush)
    plan = walk_plan(g, a)
    prev_pocket = None
    seat = [g.ys, g.ys]
    for pocket, s in plan:
        xc = g.xc[pocket]
        if prev_pocket is not None and pocket != prev_pocket:
            ytr = min(y_back, seat[pocket] + g.DEPTH + 0.5 * a.step + 7.0)
            w('G1 Y%.1f F%d' % (ytr, a.travel))
            w('G1 X%.1f F%d' % (xc, a.travel))
        w('G1 Y%.2f F%d ; pocket %s -> seat Y %.1f' % (s + a.rc, a.feed, 'LR'[pocket], s))
        seat[pocket] = s
        prev_pocket = pocket
    w('G1 Z%.2f F600' % zsafe)
    w('SET_TMC_CURRENT STEPPER=stepper_x CURRENT=%.2f' % a.run_current)
    w('SET_TMC_CURRENT STEPPER=stepper_y CURRENT=%.2f' % a.run_current)
    w('G28 X Y ; re-home: steps lost in a blocked push must not reach the tool dock')
    w('M400')
    w('RESPOND MSG="U1 Eject: done"')
    w('; ===== end of U1 Eject =====')
    return out, plan


def check_block(blk, g, a):
    """Follow the moves with the nominal sweeper position and fail on anything unsafe."""
    x = y = z = None
    seat = [g.ys, g.ys]
    n_push = 0
    for ln in blk:
        code = ln.split(';')[0].strip()
        if not code.startswith('G1 ') or not re.search(r'[XYZ]', code):
            continue
        nx = float(re.search(r'X(-?[\d.]+)', code).group(1)) if 'X' in code else x
        ny = float(re.search(r'Y(-?[\d.]+)', code).group(1)) if 'Y' in code else y
        nz = float(re.search(r'Z(-?[\d.]+)', code).group(1)) if 'Z' in code else z
        if nx is not None and not (0.5 <= nx <= 270.5):
            raise SystemExit('internal check failed: X off the plate: ' + ln)
        if ny is not None and not (1.0 <= ny <= 268.0):
            raise SystemExit('internal check failed: Y off the plate: ' + ln)
        if nz is not None and nz < a.zpush - 1e-6:
            raise SystemExit('internal check failed: Z below the push height: ' + ln)
        known = None not in (x, y, z, nx, ny, nz)
        moved_xy = known and (abs(nx - x) > 1e-6 or abs(ny - y) > 1e-6)
        if known and moved_xy and max(z, nz) <= g.ph + 1e-6:
            # the nozzle is at push height: it may only be behind the pockets or inside a V
            if abs(nx - x) > 1e-6:
                if abs(ny - y) > 1e-6:
                    raise SystemExit('internal check failed: diagonal move at push height: ' + ln)
                if y < max(seat) + g.DEPTH + 3.0:
                    raise SystemExit('internal check failed: sideways move too close to a pocket: ' + ln)
            else:
                i = min((0, 1), key=lambda k: abs(g.xc[k] - nx))
                if abs(g.xc[i] - nx) > 0.01:
                    raise SystemExit('internal check failed: push not in line with a pocket: ' + ln)
                if ny < seat[i] + a.rc - 1e-6:
                    adv = seat[i] - (ny - a.rc)
                    if adv > 2 * a.step + 1e-6:
                        raise SystemExit('internal check failed: push longer than two steps: ' + ln)
                    seat[i] = ny - a.rc
                    n_push += 1
                    if abs(seat[0] - seat[1]) > a.step + 1e-6:
                        raise SystemExit('internal check failed: pockets more than one step apart: ' + ln)
        elif known and moved_xy and min(z, nz) < g.bh + 0.5:
            # travelling below the blade top is only allowed above/behind the pockets (the drip pass)
            if min(y, ny) < g.ys - 1.0 or min(z, nz) < g.ph + 0.5 - 1e-6:
                raise SystemExit('internal check failed: low travel outside the pocket zone: ' + ln)
        x, y, z = nx, ny, nz
    if abs(seat[0] - seat[1]) > 1e-6 or abs(seat[0] - (a.yend - a.rc)) > 1e-6:
        raise SystemExit('internal check failed: the walk does not end with both pockets at the front')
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
    blk, plan = block(a, g, tool, zmax)
    n_push = check_block(blk, g, a)
    out = lines[:end_idx] + blk + lines[end_idx:]
    dst = a.out or re.sub(r'\.gcode$', '', a.gcode) + '.eject.gcode'
    with open(dst, 'w', encoding='utf-8', newline='') as f:
        f.write('\n'.join(out))
    print('sweeper: %s' % sw[0])
    for n, b in parts.items():
        print('part: %s X %.1f-%.1f Y %.1f-%.1f' % (n, b[0], b[2], b[1], b[3]))
    print(note)
    print('active tool at the end: T%d, top Z %.2f' % (tool, zmax))
    print('walk: %d pushes of up to %.0f mm, blade front ends at Y %.1f (%.1f mm beyond the nozzle)' % (
        n_push, 2 * a.step, a.yend - a.rc - g.reach, g.reach))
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
    p.add_argument('--step', type=float, default=8.0, help='walk step, mm (one pocket leads by this much)')
    p.add_argument('--rc', type=float, default=1.0, help='nozzle centre to seat distance when seated, mm')
    p.add_argument('--yend', type=float, default=1.5, help='front limit of the nozzle, mm')
    p.add_argument('--behind', type=float, default=6.0, help='free distance behind the pockets at the start, mm')
    p.add_argument('--retract', type=float, default=8.0, help='extra retraction before cooling, mm')
    p.add_argument('--start-line-gap', type=float, default=0.7, help='start line centre behind the blade back, mm')
    p.add_argument('--keep-start-line', action='store_true', help='do not move the start line')
    a = ap.parse_args(argv)
    return cmd_sweeper(a) if a.cmd == 'sweeper' else cmd_post(a)


if __name__ == '__main__':
    sys.exit(main())
