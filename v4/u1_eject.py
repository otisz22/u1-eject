#!/usr/bin/env python3
r"""
U1 Eject: clear the plate at the end of a Snapmaker U1 print, so the next job can start by itself.

Every plate carries a printed SWEEPER behind the parts (seen from above, front of the bed on top):

      \          parts ...          /      wings open outwards: they collect parts near the edges
       \BBBBBBBBBBBBBBBBBBBBBBBBBBB/       B = blade (4 mm tall), in front of the carriage housing
         \       P|       |P      /        P = guide posts (15 mm tall), left and right of the housing
            \     |       |    /           side beams and braces (2.4 mm tall)
               \ P|RRRRRRR|P/              R = rail (2 mm tall), under the housing: keeps the sweeper level

v4: two front stops ("teeth", 14 mm) stand right behind the blade. The sloping lower front edge of the
housing pushes them, so the nozzle no longer touches anything; posts 15 mm, thinner beams and rail, blade 4 x 2.4 mm.

After the print, the block written by this script
  1. retracts, switches the heaters off and waits until the bed and the nozzle are cool,
  2. lowers the head between the guide posts, so the 55 mm wide carriage housing keeps the sweeper
     from turning,
  3. pushes the sweeper to the front in one straight move, until the blade is far beyond the front
     edge and the parts fall off; the sweeper is left lying across the front edge, so the housing comes
     down behind it three times, at the same bed height, and pushes a rear post until it falls too,
  4. restores the motor current, re-homes X/Y and prints the motor positions before and after
     (GET_POSITION). u1_loop.py compares them: a difference means the push was blocked.

The housing dimensions come from published models (docs/carriage_geometry.md), so the posts have
1.3 mm of room on each side and a 2.5 mm lead-in at the top. The sweeper can therefore sit up to
about 3.3 degrees off square.

Safety choices: the nozzle touches nothing (the housing pushes), the nozzle is cold, all moves are slow,
the descent between the posts is extra slow, and the X/Y motor current is reduced to 0.5 A while
pushing. The U1's own homing runs the gantry into its end stop at 0.65 A.

  python3 u1_eject.py sweeper -o sweeper.stl         # the sweeper model (plate coordinates)
  python3 u1_eject.py post plate.gcode -o out.gcode  # add the eject block to a sliced file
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


class Geo:
    """Fixed geometry, plate coordinates in mm. NX is the nozzle X while pushing."""
    NX = 135.0
    H_L, H_R, H_F = 30.9, 24.3, 66.2     # carriage housing left / right / in front of the nozzle
    H_Z = 2.6                            # housing underside above the nozzle tip (2.1 to 3.1)
    # curved lower front edge of the housing: (mm behind the front face, mm above the underside)
    CHIN = ((0.6, 24.0), (1.7, 20.0), (3.5, 16.0), (5.3, 13.0), (7.7, 10.0), (9.6, 8.0), (12.0, 6.0),
            (15.1, 4.0), (19.3, 2.0), (22.4, 1.0), (26.0, 0.0))
    CLEAR = 1.3                          # room between housing and guide posts, each side
    BH, BEAM_H, RAIL_H, POST_H = 4.0, 2.4, 2.0, 15.0
    BEAM_W, BRACE_W = 3.0, 2.6
    YF, BT = 192.0, 2.4                  # blade front face, thickness
    X0, X1 = 28.0, 242.0                 # straight part of the blade
    WX, WY = 14.0, 20.0                  # wings: this far outwards and forwards
    RAIL_R, RAIL_T = 259.0, 3.5          # rail rear face, depth
    POST_T = 4.0
    LEAD = 2.5
    FP, RP = (218.5, 226.5), (251.0, 259.0)     # guide posts, Y ranges
    # front stops ("teeth") behind the blade: the sloping front edge of the housing pushes here
    TOOTH_R, TOOTH_H, TOOTH_W, TOOTH_TOP, TOOTH_IN = 204.0, 14.0, 5.0, 2.0, 6.1
    # after the push: nudges at the same bed height, the housing against a rear post (nozzle X, nozzle Y at the end)
    KICK_Y = 75.0
    NUDGES = ((105.0, 38.0), (165.0, 1.5), (105.0, 1.5))

    def __init__(self):
        self.yb = self.YF + self.BT
        self.gl = self.NX - self.H_L - self.CLEAR     # inner face of the left posts
        self.gr = self.NX + self.H_R + self.CLEAR
        self.play = math.degrees(math.atan2(2 * self.CLEAR, self.RP[1] - self.FP[0]))
        hl, hr = self.NX - self.H_L, self.NX + self.H_R
        self.teeth = ((hl + self.TOOTH_IN, hl + self.TOOTH_IN + self.TOOTH_W),
                      (hr - self.TOOTH_IN - self.TOOTH_W, hr - self.TOOTH_IN))
        self.KICK_X = tuple(sorted(set(x for x, _ in self.NUDGES)))

    def chin(self, d):
        """Height of the housing underside above its lowest plane, d mm behind the front face."""
        if d < 0:
            return 99.0
        if d <= self.CHIN[0][0]:
            return self.CHIN[0][1]
        for (d0, h0), (d1, h1) in zip(self.CHIN, self.CHIN[1:]):
            if d <= d1:
                return h0 + (h1 - h0) * (d - d0) / (d1 - d0)
        return 0.0

    def chin_at(self, h):
        """mm behind the front face where the underside is h mm above its lowest plane."""
        if h >= self.CHIN[0][1]:
            return 0.0
        for (d0, h0), (d1, h1) in zip(self.CHIN, self.CHIN[1:]):
            if h1 <= h <= h0:
                return d0 + (d1 - d0) * (h0 - h) / (h0 - h1)
        return self.CHIN[-1][0]

    def tooth_fit(self, land, zpush, h_f=None, h_z=None, shift=0.0):
        """(room above the teeth when the head comes down, push travel until the housing meets the teeth)."""
        h_f = self.H_F if h_f is None else h_f
        h_z = self.H_Z if h_z is None else h_z
        front = land - h_f
        room = min(self.chin(y - front - shift) for y in (self.TOOTH_R - self.TOOTH_TOP, self.TOOTH_R)) + h_z + zpush - self.TOOTH_H
        travel = front + shift + self.chin_at(self.TOOTH_H - h_z - zpush) - self.TOOTH_R
        return room, travel

    def worst_fit(self, land, zpush):
        """Smallest room and the range of travel over the tolerances of the housing data (+-1 mm, underside 2.1-3.1)."""
        fits = [self.tooth_fit(land, zpush, hf, hz, sh) for hf in (self.H_F - 0.9, self.H_F, self.H_F + 0.9)
                for hz in (2.1, 2.6, 3.1) for sh in (-1.0, 0.0, 1.0)]
        return min(f[0] for f in fits), min(f[1] for f in fits), max(f[1] for f in fits)

    def bbox(self):
        return (self.X0 - self.WX, self.YF - self.WY, self.X1 + self.WX, self.RAIL_R)

    def pieces(self):
        """Convex pieces (bottom polygon, top polygon, z0, z1); neighbours overlap so the slicer unions them."""
        out = []
        def add(p, z1, z0=0.0, top=None):
            out.append((p, top or p, z0, z1))
        def rect(x0, y0, x1, y1):
            return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
        def bar(p, q, w):
            d = math.hypot(q[0] - p[0], q[1] - p[1]); nx, ny = -(q[1] - p[1]) / d * w / 2, (q[0] - p[0]) / d * w / 2
            r = [(p[0] - nx, p[1] - ny), (q[0] - nx, q[1] - ny), (q[0] + nx, q[1] + ny), (p[0] + nx, p[1] + ny)]
            return r
        yf, yb = self.YF, self.yb
        add(rect(self.X0, yf, self.X1, yb), self.BH)
        # wings: parallelograms with a flat tip
        for sx, x in ((-1, self.X0), (1, self.X1)):
            xo = x + sx * self.WX
            p = [(x + sx * 0.0, yb), (x - sx * 3.0, yb), (xo - sx * 3.0, yf - self.WY), (xo, yf - self.WY)]
            add(p if sx > 0 else p[::-1], self.BH)
        bl, br = self.gl - self.BEAM_W, self.gr + self.BEAM_W
        add(rect(bl, yb - 0.3, self.gl, self.RAIL_R), self.BEAM_H)
        add(rect(self.gr, yb - 0.3, br, self.RAIL_R), self.BEAM_H)
        add(rect(bl, self.RAIL_R - self.RAIL_T, br, self.RAIL_R), self.RAIL_H)
        add(bar((bl + 0.5, 246.0), (self.X0 + 12.0, yb - 0.5), self.BRACE_W), self.BEAM_H)
        add(bar((self.X1 - 12.0, yb - 0.5), (br - 0.5, 246.0), self.BRACE_W), self.BEAM_H)
        for x0, x1 in self.teeth:      # wedge: upright rear face, sloping down to the blade
            add(rect(x0, yb - 0.3, x1, self.TOOTH_R), self.TOOTH_H, 0.0,
                rect(x0, self.TOOTH_R - self.TOOTH_TOP, x1, self.TOOTH_R))
        zc = self.POST_H - self.LEAD * 1.2
        for y0, y1 in (self.FP, self.RP):
            for sx, x in ((-1, self.gl), (1, self.gr)):
                xo = x + sx * self.POST_T
                lo, hi = min(x, xo), max(x, xo)
                add(rect(lo, y0, hi, y1), zc)
                xi = x + sx * self.LEAD
                add(rect(lo, y0, hi, y1), self.POST_H, zc, rect(min(xi, xo), y0, max(xi, xo), y1))
        return out

    def limit(self, x):
        """Largest allowed Y for a part at this X (3 mm in front of the blade or wing)."""
        if x < self.X0:
            return self.YF - 3.0 - (self.X0 - x) * self.WY / self.WX - 1.5
        if x > self.X1:
            return self.YF - 3.0 - (x - self.X1) * self.WY / self.WX - 1.5
        return self.YF - 3.0


def write_stl(path, pieces):
    tris = []
    for lo, hi, z0, z1 in pieces:
        n = len(lo)
        for i in range(1, n - 1):
            tris.append((lo[0] + (z0,), lo[i + 1] + (z0,), lo[i] + (z0,)))
            tris.append((hi[0] + (z1,), hi[i] + (z1,), hi[i + 1] + (z1,)))
        for i in range(n):
            k = (i + 1) % n
            tris.append((lo[i] + (z0,), lo[k] + (z0,), hi[k] + (z1,)))
            tris.append((lo[i] + (z0,), hi[k] + (z1,), hi[i] + (z1,)))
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
        out.append(dict(cells=body, g=m, x=sum(grid[k] * (k[0] + 0.5) for k in body) / m * cell,
                        x0=min(k[0] for k in body) * cell, x1=(max(k[0] for k in body) + 1) * cell,
                        y0=min(k[1] for k in body) * cell, y1=(max(k[1] for k in body) + 1) * cell))
    return sorted(out, key=lambda b: -b['y1']), sw_g


def block(a, g, tool, zmax):
    ext = 'extruder' if tool == 0 else 'extruder%d' % tool
    zsafe = min(round(max(zmax, g.POST_H) + 5.0, 2), 268.0)
    out = []
    w = out.append
    w('; ===== U1 Eject (u1_eject.py): cool, push the sweeper off the plate, re-home =====')
    w('; v4: one push at X %.1f, blade Y %.1f-%.1f, front stops at Y %.1f, rail rear Y %.1f, active tool T%d, top Z %.2f' % (g.NX, g.YF, g.yb, g.TOOTH_R, g.RAIL_R, tool, zmax))
    w('M83')
    w('G1 E-%.1f F1800 ; retract like a toolchange, so the nozzle does not drip while it cools' % a.retract)
    w('G90')
    w('G1 Z%.2f F600' % zsafe)
    w('G1 X%.1f Y%.1f F12000 ; wait above the blade: a drip lands on the sweeper and leaves with it' % (g.NX, g.YF + g.BT / 2.0))
    for t in range(4):
        w('M104 S0 T%d' % t)
    w('M140 S0')
    w('M106 S255')
    w('M106 P2 S255')
    w('RESPOND MSG="U1 Eject: cooling the bed to %d C"' % a.release)
    w('TEMPERATURE_WAIT SENSOR=heater_bed MAXIMUM=%d' % a.release)
    if a.soak > 0:      # then a fixed time with the fans on: as close to room temperature as it gets, and it cannot hang
        w('RESPOND MSG="U1 Eject: bed at %d C, fans stay on for %d more minutes"' % (a.release, a.soak))
        for _ in range(a.soak):
            w('G4 P60000')
    w('TEMPERATURE_WAIT SENSOR=%s MAXIMUM=%d' % (ext, a.nozzle_max))
    w('M106 S0')
    w('M106 P2 S0')
    w('RESPOND MSG="U1 Eject: sweeping"')
    w('M400')
    w('GET_POSITION ; motor positions before the push, for the blocked-push check')
    w('SET_VELOCITY_LIMIT ACCEL=%d ACCEL_TO_DECEL=%d' % (a.accel, a.accel // 2))
    w('G1 X%.1f Y%.1f F%d ; above the guide posts' % (g.NX, a.land, a.travel))
    w('SET_TMC_CURRENT STEPPER=stepper_x CURRENT=%.2f' % a.current)
    w('SET_TMC_CURRENT STEPPER=stepper_y CURRENT=%.2f' % a.current)
    w('G1 Z%.2f F600' % (g.POST_H + 1.0))
    w('G1 Z%.2f F%d ; slowly down between the posts' % (a.zpush, a.down_feed))
    w('G1 Y%.2f F%d ; one push to the front' % (a.yend, a.feed))
    # The sweeper now lies across the front edge. Push it on at the SAME bed height (a lowered bed
    # jammed it in the first test): the housing comes down behind it and pushes a rear post.
    for x, y in g.NUDGES:
        w('G1 Z%.2f F600 ; the bed drops, the head is clear of the posts' % zsafe)
        w('G1 X%.1f Y%.1f F%d' % (x, g.KICK_Y, a.travel))
        w('G1 Z%.2f F600' % (a.zpush + 6.0))
        w('G1 Z%.2f F120 ; the last 6 mm slowly' % a.zpush)
        w('G1 Y%.2f F%d ; nudge the %s rear post' % (max(y, a.yend), a.feed, 'left' if x < g.NX else 'right'))
    w('G1 Z%.2f F600' % zsafe)
    w('SET_TMC_CURRENT STEPPER=stepper_x CURRENT=%.2f' % a.run_current)
    w('SET_TMC_CURRENT STEPPER=stepper_y CURRENT=%.2f' % a.run_current)
    w('G28 X Y ; re-home: steps lost in a blocked push must not reach the tool dock')
    w('M400')
    w('GET_POSITION ; motor positions after re-homing')
    w('RESPOND MSG="U1 Eject: done"')
    w('; ===== end of U1 Eject =====')
    return out


def check_block(blk, g, a, zmax):
    """Follow the moves and fail on anything but: travel above everything, straight down at the landing
    point, one push, then the nudges (straight down at their start points, straight to the front)."""
    x = y = z = None
    pushes = kicks = 0
    safe = max(zmax, g.POST_H) + 2.9
    for ln in blk:
        code = ln.split(';')[0].strip()
        if not code.startswith('G1 ') or not re.search(r'[XYZ]', code):
            continue
        v = {k: float(n) for k, n in re.findall(r'([XYZ])(-?\d*\.?\d+)', code)}
        nx, ny, nz = v.get('X', x), v.get('Y', y), v.get('Z', z)
        def bad(msg):
            raise SystemExit('internal check failed: %s: %s' % (msg, ln))
        if nx is not None and not (0.5 <= nx <= 270.5): bad('X off the plate')
        if ny is not None and not (1.0 <= ny <= 268.0): bad('Y off the plate')
        if nz is not None and nz < a.zpush - 1e-6: bad('Z below the push height')
        if None not in (x, y, z):
            side, down = (nx, ny) != (x, y), nz != z
            if side and down: bad('mixed move')
            if side and z < safe:
                if abs(z - a.zpush) > 1e-6 or nx != x: bad('low move that is not a straight push')
                if pushes == 0 and x == g.NX and y == a.land and ny == a.yend:
                    pushes += 1
                elif pushes == 1 and x in g.KICK_X and y == g.KICK_Y and a.yend <= ny < y:
                    kicks += 1
                else:
                    bad('low move that is neither the push nor a nudge')
            if down and nz < z and nz < safe:
                at_land = pushes == 0 and (x, y) == (g.NX, a.land)
                at_kick = pushes == 1 and x in g.KICK_X and y == g.KICK_Y
                if not (at_land or at_kick): bad('descent away from the landing points')
        x, y, z = nx, ny, nz
    if pushes != 1 or kicks != len(g.NUDGES):
        raise SystemExit('internal check failed: %d pushes, %d nudges' % (pushes, kicks))


def cmd_sweeper(a):
    g = Geo()
    n = write_stl(a.out, g.pieces())
    bb = g.bbox()
    print('sweeper: %s (%d triangles), footprint X %.1f-%.1f Y %.1f-%.1f, play about %.1f degrees' % (a.out, n, bb[0], bb[2], bb[1], bb[3], g.play))
    print('parts: Y 3-%.0f for X %.0f-%.0f; towards the edges (X %.0f and %.0f) up to Y %.0f' % (
        g.limit(135), g.X0, g.X1, bb[0] + 3, bb[2] - 3, g.limit(bb[0] + 3)))
    return 0


def cmd_post(a):
    g = Geo()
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
    loads, sw_g = find_loads(lines, sw[0], end_idx)
    if not loads or sw_g <= 0:
        raise SystemExit('ERROR: could not read the parts from the extrusion moves.')
    problems = []
    if not (g.RAIL_R + 1.5 <= a.land <= 268.0):
        problems.append('--land must be between %.1f and 268' % (g.RAIL_R + 1.5))
    if a.land - g.H_F < g.yb + 2.0:
        problems.append('the carriage housing would land on the blade')
    room, t_min, t_max = g.worst_fit(a.land, a.zpush)
    if room < 1.5:
        problems.append('the housing could land on the front stops (%.1f mm of room in the worst case)' % room)
    if t_min < 0.5 or t_max > a.land - g.RAIL_R - 1.0:
        problems.append('the housing would not reach the front stops before the nozzle reaches the rail (%.1f-%.1f mm)' % (t_min, t_max))
    back = g.KICK_Y - a.yend - (g.RP[1] - g.TOOTH_R) - g.chin_at(g.TOOTH_H - g.H_Z - a.zpush)
    if back < 8.0:
        problems.append('the nudges would start on top of the sweeper')
    if not (0.4 <= a.zpush <= g.RAIL_H - 0.8):
        problems.append('--zpush must be between 0.4 and rail height - 0.8 mm')
    for b in loads:
        for i, j in b['cells']:
            x, y = (i + 0.5) * 2.0, (j + 0.5) * 2.0
            if not (want[0] + 3.0 <= x <= want[2] - 3.0) or y < 3.0 or y > g.limit(x):
                problems.append('a part (X %.0f-%.0f, Y %.0f-%.0f) is outside the swept area at X %.0f Y %.0f' % (b['x0'], b['x1'], b['y0'], b['y1'], x, y))
                break
    if problems:
        raise SystemExit('ERROR: plate not ready for ejection:\n  ' + '\n  '.join(problems))
    idx = [i for i, ln in enumerate(lines) if ln.strip() == START_LINE]
    note = 'start line: left where it was'
    if not a.keep_start_line:
        if len(idx) != 1:
            raise SystemExit('ERROR: expected exactly one "%s" line, found %d (use --keep-start-line to skip this).' % (START_LINE, len(idx)))
        nxt = [ln.split(';')[0].strip() for ln in lines[idx[0] + 1: idx[0] + 8]]
        if 'G1 X185 E15 F360' not in nxt:
            raise SystemExit('ERROR: the start line block looks different from the one this script knows.')
        ysl = g.YF - a.start_line_gap
        lines[idx[0]] = 'G0 X85 Y%.2f Z2 F18000 ; U1 Eject: start line moved in front of the blade' % ysl
        note = 'start line: moved from Y 1 to Y %.2f (X 85-185), against the blade front' % ysl
    blk = block(a, g, tool, zmax)
    check_block(blk, g, a, zmax)
    out = lines[:end_idx] + blk + lines[end_idx:]
    dst = a.out or re.sub(r'\.gcode$', '', a.gcode) + '.eject.gcode'
    with open(dst, 'w', encoding='utf-8', newline='') as f:
        f.write('\n'.join(out))
    m = sum(b['g'] for b in loads)
    print('sweeper %s, %.1f g; %d separate bodies, %.1f g:' % (sw[0], sw_g, len(loads), m))
    for b in loads[:12]:
        print('  %.1f g, X %.0f-%.0f, Y %.0f-%.0f' % (b['g'], b['x0'], b['x1'], b['y0'], b['y1']))
    print('load centre X %.1f, nozzle X %.1f' % ((sw_g * g.NX + sum(b['g'] * b['x'] for b in loads)) / (sw_g + m), g.NX))
    print(note)
    print('active tool at the end: T%d, top Z %.2f' % (tool, zmax))
    fit = g.tooth_fit(a.land, a.zpush)
    print('front stops: %.1f mm of room when the head comes down (worst case %.1f), the housing meets them after %.1f mm (%.1f-%.1f)' % (fit[0], room, fit[1], t_min, t_max))
    print('one push of %.0f mm in %.0f s, blade front ends at Y %.1f; then %d nudges at the same height' % (a.land - a.yend, (a.land - a.yend) / a.feed * 60, a.yend + fit[1] - (a.land - g.YF), len(g.NUDGES)))
    print('release: bed <= %d C, then %d min more with the fans on; nozzle <= %d C' % (a.release, a.soak, a.nozzle_max))
    print('eject block: %d lines before PRINT_END (line %d), moves checked -> %s' % (len(blk), end_idx + 1, dst))
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description='U1 Eject')
    sub = ap.add_subparsers(dest='cmd', required=True)
    p = sub.add_parser('sweeper', help='write the sweeper STL')
    p.add_argument('-o', '--out', required=True)
    p = sub.add_parser('post', help='add the eject block to a sliced file')
    p.add_argument('gcode')
    p.add_argument('-o', '--out')
    p.add_argument('--release', type=int, default=25, help='bed temperature to wait for, C')
    p.add_argument('--soak', type=int, default=0, help='minutes of extra fan cooling after that temperature')
    p.add_argument('--nozzle-max', type=int, default=50, help='nozzle temperature to wait for, C')
    p.add_argument('--current', type=float, default=0.5, help='X/Y motor current while pushing, A (stock 1.2)')
    p.add_argument('--run-current', type=float, default=1.2, help='stock X/Y run current to restore, A')
    p.add_argument('--feed', type=int, default=1500, help='push speed, mm/min')
    p.add_argument('--down-feed', type=int, default=60, help='descent between the guide posts, mm/min')
    p.add_argument('--travel', type=int, default=6000)
    p.add_argument('--accel', type=int, default=1000)
    p.add_argument('--zpush', type=float, default=0.6, help='nozzle height while pushing, mm')
    p.add_argument('--land', type=float, default=267.0, help='nozzle Y where the head comes down, mm')
    p.add_argument('--yend', type=float, default=1.5, help='front limit of the nozzle, mm')
    p.add_argument('--retract', type=float, default=8.0, help='extra retraction before cooling, mm')
    p.add_argument('--start-line-gap', type=float, default=0.7, help='start line centre in front of the blade, mm')
    p.add_argument('--keep-start-line', action='store_true', help='do not move the start line')
    a = ap.parse_args(argv)
    return cmd_sweeper(a) if a.cmd == 'sweeper' else cmd_post(a)


if __name__ == '__main__':
    sys.exit(main())
