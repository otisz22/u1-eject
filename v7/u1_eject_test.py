#!/usr/bin/env python3
r"""
U1 Eject: clear the plate at the end of a Snapmaker U1 print, so the next job can start by itself.

Every plate carries a printed SWEEPER behind the parts (seen from above, front of the bed on top):

      \          parts ...          /      wings open outwards: they collect parts near the edges
       \BBBBBBBBBBBBBBBBBBBBBBBBBBB/       B = blade (4 mm tall), in front of the carriage housing
         \       P|       |P      /        P = guide posts (15 mm tall), left and right of the housing
            \     |       |    /           side beams and braces (2.4 mm tall)
               \ P|RRRRRRR|P/              R = rail (2 mm tall), under the housing: keeps the sweeper level

Two front stops ("teeth", 14 mm) stand right behind the blade. The sloping lower front edge of the
housing pushes them, so the nozzle touches nothing while the sweeper is pushed.
v5 (2026-12-22): blade 3.6 mm thick (was 2.4) and a second brace per side that reaches the blade end, because
2 mm thick parts at the blade ends stayed on the plate; all pushes end at Y 4 (the head meets its front end
stop below that); lanes with the housing and with the nozzle after the sweeper; a photo pose at the end.

After the print, the block written by this script
  1. retracts, switches the heaters off and waits until the bed and the nozzle are cool,
  2. lowers the head between the guide posts, so the 55 mm wide carriage housing keeps the sweeper
     from turning,
  3. pushes the sweeper to the front in one straight move, until the blade is far beyond the front
     edge and the parts fall off; the sweeper is left lying across the front edge, so the housing comes
     down behind it three times, at the same bed height, and pushes a rear post until it falls too,
  4. restores the motor current, re-homes X/Y and prints the motor positions before and after
     (GET_POSITION): a difference means the push was blocked,
  5. drives five lanes with the carriage housing, nozzle 3 mm above the plate, over the whole width,
  6. drives lanes with the cold nozzle 0.6 mm above the plate at 0.30 A, 14 mm apart, wherever parts of
     up to 6.5 mm height were printed; after every lane of steps 5 and 6 it re-homes X/Y and reports,
  7. moves the bed 19 mm below the nozzle with the head at the back right and waits there, so the printer's
     camera sees the whole plate; u1_loop3.py fetches the picture and compares it with one of the empty plate.

The housing dimensions come from published models (docs/carriage_geometry.md), so the posts have
1.3 mm of room on each side and a 2.5 mm lead-in at the top. The sweeper can therefore sit up to
about 3.3 degrees off square.

Design choices meant to keep the forces low: the housing pushes the sweeper, the nozzle is cold, the
descents are slow, the head comes down only between the posts or at one fixed point where nothing is printed,
and the X/Y motor current is reduced to 0.5 A while pushing (0.30 A in the low lanes). The U1's own homing
runs the gantry into its end stop at 0.65 A.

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
    YF, BT = 192.0, 3.6                  # blade front face, thickness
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
    # v5: after the sweeper, lanes with the carriage housing and low lanes with the nozzle
    SAFE_X = 200.0                       # the head only ever comes down at (SAFE_X, --land): no part is printed under it there
    LANE_Z = 3.0                         # nozzle height of the housing lanes: the 4 mm blade passes under the housing
    LANES2 = (141.0, 86.0, 31.0, 196.0, 246.0)
    FLAT_H = 0.0                         # no low nozzle lanes: they leave small flat parts on the front rim
    SKIN, BLOCK, GAP = 0.45, 6.4, 0.6    # comb: blocks of this length on a skin of this height, with gaps
    GRID0, PITCH = 8.0, 14.0             # low lanes at X = GRID0 + k * PITCH
    PHOTO_Z = 19.0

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
        bl, br = self.gl - self.BEAM_W, self.gr + self.BEAM_W
        def lerp(p, q, f):
            return (p[0] + (q[0] - p[0]) * f, p[1] + (q[1] - p[1]) * f)
        def comb(quad_at, length, z1, ends=7.0):
            """A bar as a skin plus separate blocks. quad_at(f0, f1) gives the piece between two fractions of its length."""
            add(quad_at(0.0, 1.0), self.SKIN)
            n = max(1, int(round((length - 2 * ends) / (self.BLOCK + self.GAP))))
            step = (length - 2 * ends) / n
            cuts = [0.0, ends - self.GAP / 2.0]
            for i in range(n):
                a0 = ends + self.GAP / 2.0 + i * step
                cuts += [a0, a0 + step - self.GAP]
            cuts += [length - ends + self.GAP / 2.0, length]
            for a0, a1 in zip(cuts[0::2], cuts[1::2]):
                add(quad_at(a0 / length, a1 / length), z1)
        # blade: the left part is a comb, the rest is solid
        xs = bl - 5.5                                   # the comb ends here; from here on the blade is solid
        add(rect(xs - 0.3, yf, self.X1, yb), self.BH)
        comb(lambda f0, f1: rect(self.X0 + (xs - self.X0) * f0, yf, self.X0 + (xs - self.X0) * f1, yb), xs - self.X0, self.BH, ends=8.0)
        # wings: parallelograms with a flat tip; the left one is a comb
        for sx, x in ((-1, self.X0), (1, self.X1)):
            xo = x + sx * self.WX
            a0, a1 = (x, yb), (xo, yf - self.WY)                    # outer edge, from the blade to the tip
            def wing(f0, f1, sx=sx, a0=a0, a1=a1):
                p, q = lerp(a0, a1, f0), lerp(a0, a1, f1)
                quad = [p, (p[0] - sx * 3.0, p[1]), (q[0] - sx * 3.0, q[1]), q]
                return quad if sx > 0 else quad[::-1]
            if sx < 0:
                comb(wing, math.hypot(a1[0] - a0[0], a1[1] - a0[1]), self.BH, ends=6.0)
            else:
                add(wing(0.0, 1.0), self.BH)
        add(rect(bl, yb - 0.3, self.gl, self.RAIL_R), self.BEAM_H)
        add(rect(self.gr, yb - 0.3, br, self.RAIL_R), self.BEAM_H)
        add(rect(bl, self.RAIL_R - self.RAIL_T, br, self.RAIL_R), self.RAIL_H)
        for dx in (3.0, 40.0):       # two braces per side, the outer one ends at the blade end; the left ones are combs
            p, q = (bl + 0.5, 246.0), (self.X0 + dx, yb - 0.5)
            ln = math.hypot(q[0] - p[0], q[1] - p[1])
            def brace(f0, f1, p=p, q=q):
                return bar(lerp(p, q, f0), lerp(p, q, f1), self.BRACE_W)
            comb(brace, ln, self.BEAM_H, ends=9.0)
            add(bar((self.X1 - dx, yb - 0.5), (br - 0.5, 246.0), self.BRACE_W), self.BEAM_H)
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


def block(a, g, tool, zmax, lanes3):
    ext = 'extruder' if tool == 0 else 'extruder%d' % tool
    zsafe = min(round(max(zmax, g.POST_H) + 5.0, 2), 268.0)
    out = []
    w = out.append
    w('; ===== U1 Eject (u1_eject.py): cool, push the sweeper off the plate, re-home =====')
    w('; v7 test (left half comb, right half as v5): one push at X %.1f, blade Y %.1f-%.1f, front stops at Y %.1f, rail rear Y %.1f, active tool T%d, top Z %.2f' % (g.NX, g.YF, g.yb, g.TOOTH_R, g.RAIL_R, tool, zmax))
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
    def rehome(note):
        w('G1 Z%.2f F600' % zsafe)
        w('SET_TMC_CURRENT STEPPER=stepper_x CURRENT=%.2f' % a.run_current)
        w('SET_TMC_CURRENT STEPPER=stepper_y CURRENT=%.2f' % a.run_current)
        w('G28 X Y ; re-home: steps lost in a blocked push must not reach the tool dock')
        w('M400')
        w('GET_POSITION ; %s' % note)
    def lane(x, z, cur, feed):
        w('G1 X%.1f Y%.1f F%d ; the safe point at the back' % (g.SAFE_X, a.land, a.travel))
        w('G1 Z%.2f F600' % (z + 5.0))
        w('G1 Z%.2f F120' % z)
        w('SET_TMC_CURRENT STEPPER=stepper_x CURRENT=%.2f' % cur)
        w('SET_TMC_CURRENT STEPPER=stepper_y CURRENT=%.2f' % cur)
        w('G1 X%.1f F%d ; sideways along the back row' % (x, feed))
        w('G1 Y%.2f F%d ; lane to the front' % (a.yend, feed))
    rehome('after the sweeper push')
    w('RESPOND MSG="U1 Eject: stage 2, %d housing lanes"' % len(g.LANES2))
    for x in g.LANES2:
        lane(x, g.LANE_Z, a.current, a.feed)
        rehome('after housing lane X %.0f' % x)
    w('RESPOND MSG="U1 Eject: stage 3, %d low lanes"' % len(lanes3))
    for x in lanes3:
        lane(x, a.zpush, a.current3, a.feed3)
        rehome('after low lane X %.0f' % x)
    w('G1 X%.1f Y%.1f F%d ; photo pose: head at the safe point, bed %.0f mm below the nozzle' % (g.SAFE_X, a.land, a.travel, g.PHOTO_Z))
    w('G1 Z%.2f F600' % g.PHOTO_Z)
    w('M400')
    w('RESPOND MSG="U1 Eject: photo"')
    for _ in range(max(1, a.photo // 30)):
        w('G4 P30000')
    w('RESPOND MSG="U1 Eject: done"')
    w('; ===== end of U1 Eject =====')
    return out


def object_tops(lines, end_idx):
    """Top Z of every labelled object, from the extrusion moves."""
    z, cur, top = 0.0, None, {}
    for ln in lines[:end_idx]:
        if ln.startswith(';Z:'):
            z = float(ln[3:])
        elif ln.startswith('EXCLUDE_OBJECT_START'):
            cur = ln.split('NAME=')[1].strip()
        elif ln.startswith('EXCLUDE_OBJECT_END'):
            cur = None
        elif cur and ln.startswith('G1') and ' E' in ln and 'E-' not in ln:
            top[cur] = max(top.get(cur, 0.0), z)
    return top


def check_block(blk, g, a, zmax, lanes3):
    """Follow the moves and fail on anything unexpected. Below the safe height only this is allowed:
    stage 1 as in v4 (straight down at the landing point, one push, the nudges);
    stages 2 and 3: straight down at (SAFE_X, land), sideways along Y = land, straight to the front.
    After every lane the head must be re-homed (G28 X Y, bed lowered) before it travels again."""
    x = y = z = None
    pushes = kicks = 0
    lanes = []
    stage, need_home, lane_state, homed = 1, False, 0, True
    safe = max(zmax, g.POST_H) + 2.9
    def bad(msg, ln):
        raise SystemExit('internal check failed: %s: %s' % (msg, ln))
    for ln in blk:
        code = ln.split(';')[0].strip()
        if code.startswith('RESPOND') and 'stage 2' in code:
            if not homed: bad('stage 2 starts without re-homing', ln)
            stage = 2
        if code.startswith('RESPOND') and 'stage 3' in code:
            stage = 3
        if code.startswith('G28'):
            if code != 'G28 X Y' or z is None or z < safe: bad('homing below the safe height', ln)
            x = y = None; need_home = False; homed = True
            continue
        if not code.startswith('G1 ') or not re.search(r'[XYZ]', code):
            continue
        v = {k: float(n) for k, n in re.findall(r'([XYZ])(-?\d*\.?\d+)', code)}
        nx, ny, nz = v.get('X', x), v.get('Y', y), v.get('Z', z)
        if nx is not None and not (0.5 <= nx <= 270.5): bad('X off the plate', ln)
        if ny is not None and not (1.0 <= ny <= 268.0): bad('Y off the plate', ln)
        if nz is not None and nz < a.zpush - 1e-6: bad('Z below the push height', ln)
        if 'X' in v or 'Y' in v:
            if need_home: bad('travel without re-homing after a lane', ln)
            if (x is None or y is None) and not ('X' in v and 'Y' in v): bad('the first move after homing must give X and Y', ln)
        if None not in (x, y, z):
            side, down = (nx, ny) != (x, y), nz != z
            if side and down: bad('mixed move', ln)
            if side and z < safe:
                homed = False
                if stage == 1:
                    if abs(z - a.zpush) > 1e-6 or nx != x: bad('low move that is not a straight push', ln)
                    if pushes == 0 and x == g.NX and y == a.land and ny == a.yend:
                        pushes += 1
                    elif pushes == 1 and x in g.KICK_X and y == g.KICK_Y and a.yend <= ny < y:
                        kicks += 1
                    else:
                        bad('low move that is neither the push nor a nudge', ln)
                else:
                    want = g.LANE_Z if stage == 2 else a.zpush
                    if abs(z - want) > 1e-6: bad('lane at the wrong height', ln)
                    if lane_state == 1 and ny == y == a.land and x == g.SAFE_X:
                        lane_state = 2
                    elif lane_state in (1, 2) and nx == x and y == a.land and ny == a.yend:
                        lane_state = 3; lanes.append((stage, x))
                    else:
                        bad('low move that is not part of a lane', ln)
            if down and nz < z and nz < safe:
                if stage == 1:
                    at_land = pushes == 0 and (x, y) == (g.NX, a.land)
                    at_kick = pushes == 1 and x in g.KICK_X and y == g.KICK_Y
                    if not (at_land or at_kick): bad('descent away from the landing points', ln)
                else:
                    if (x, y) != (g.SAFE_X, a.land): bad('descent away from the safe point', ln)
                    lane_state = 1
            if stage >= 2 and nz > z and z < safe <= nz and lane_state == 3:
                need_home = True
        x, y, z = nx, ny, nz
    if pushes != 1 or kicks != len(g.NUDGES):
        raise SystemExit('internal check failed: %d pushes, %d nudges' % (pushes, kicks))
    want = [(2, float(v)) for v in g.LANES2] + [(3, float(v)) for v in lanes3]
    if lanes != want or need_home:
        raise SystemExit('internal check failed: lanes %s, expected %s' % (lanes, want))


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
    tops = object_tops(lines, end_idx)
    flats = [(n, b, tops.get(n, 99.0)) for n, b in objs.items() if n != sw[0] and tops.get(n, 99.0) <= g.FLAT_H]
    grid = [g.GRID0 + k * g.PITCH for k in range(int((262.0 - g.GRID0) / g.PITCH) + 1)]
    pick = [x for x in grid if any(b[0] - g.PITCH / 2 <= x <= b[2] + g.PITCH / 2 for _, b, _ in flats)]
    lanes3 = sorted([x for x in pick if x > g.NX], reverse=True) + sorted([x for x in pick if x <= g.NX])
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
    blk = block(a, g, tool, zmax, lanes3)
    check_block(blk, g, a, zmax, lanes3)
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
    print('stage 2: %d housing lanes at Z %.1f (X %s); stage 3: %d low lanes at Z %.1f, %.2f A (X %s) for %d flat parts (<= %.1f mm); photo pose %d s' % (
        len(g.LANES2), g.LANE_Z, ' '.join('%.0f' % v for v in g.LANES2), len(lanes3), a.zpush, a.current3, ' '.join('%.0f' % v for v in lanes3), len(flats), g.FLAT_H, a.photo))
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
    p.add_argument('--yend', type=float, default=4.0, help='front limit of the nozzle, mm (the front end stop is near Y 3)')
    p.add_argument('--current3', type=float, default=0.30, help='X/Y motor current in the low nozzle lanes, A')
    p.add_argument('--feed3', type=int, default=3000, help='speed of the low nozzle lanes, mm/min')
    p.add_argument('--photo', type=int, default=180, help='seconds the head waits at the photo pose')
    p.add_argument('--retract', type=float, default=8.0, help='extra retraction before cooling, mm')
    p.add_argument('--start-line-gap', type=float, default=0.7, help='start line centre in front of the blade, mm')
    p.add_argument('--keep-start-line', action='store_true', help='do not move the start line')
    a = ap.parse_args(argv)
    return cmd_sweeper(a) if a.cmd == 'sweeper' else cmd_post(a)


if __name__ == '__main__':
    sys.exit(main())
