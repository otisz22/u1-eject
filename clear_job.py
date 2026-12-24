"""G-code that clears a plate after a failed print. Low prints (up to 5 mm so far): the cold nozzle pushes the unfinished
sweeper from behind, then combs the plate. Higher prints: the eject block of the plate's own file, then the comb.
Z is homed again at a spot in front that no part of this plate uses; without such a spot there is no automatic clearing."""
import json
P = 'TIMELAPSE_TAKE_FRAME DEBUG=1'
hi = ['SET_TMC_CURRENT STEPPER=stepper_x CURRENT=1.20', 'SET_TMC_CURRENT STEPPER=stepper_y CURRENT=1.20']
lo = [s.replace('1.20', '0.30') for s in hi]; mid = [s.replace('1.20', '0.50') for s in hi]

def spot(plate, h_now):
    """Nozzle position for Z homing: nothing under the carriage (33 mm left, 27 mm right, all the way to the front) and
    nothing taller than 10 mm behind it (toolhead underside is 13 mm above the nozzle tip)."""
    best = None
    for x in range(40, 238, 2):
        for y in (25, 20, 16, 12):
            near = [a for a in plate['objects'] if a['x'][0] - 3 < x + 27 and a['x'][1] + 3 > x - 33 and a['y'][0] - 3 < y + 60]
            if any(a['y'][0] - 3 < y + 4 for a in near): continue
            h = max([min(a['h'], h_now) for a in near] or [0])
            if h > 10: continue
            if best is None or (h, -y) < best[0]: best = ((h, -y), x, y)
    return best and best[1:]

def make(plate, h_now, gcode_lines, attempt=1):
    s = spot(plate, h_now)
    if s is None: return None
    rehome = ['G1 Z45 F900'] + hi + ['G28 X Y', 'M400', 'GET_POSITION']
    g = ['; U1 clear (%s, printed height %.1f mm). No heating.' % (plate['id'], h_now), 'M140 S0'] + ['M104 S0 T%d' % t for t in range(4)]
    g += ['TEMPERATURE_WAIT SENSOR=%s MAXIMUM=100' % e for e in ('extruder', 'extruder1', 'extruder2', 'extruder3')]
    g += ['G90', 'M83', 'G28 X Y', 'G28 Z I%d J%d' % s, 'G90', 'G1 Z45 F900', 'SET_VELOCITY_LIMIT VELOCITY=500 ACCEL=1000 ACCEL_TO_DECEL=500',
          'G1 X135 Y150 F6000', 'M106 S255', 'M106 P2 S255', 'TEMPERATURE_WAIT SENSOR=heater_bed MAXIMUM=25', 'M106 S0', 'M106 P2 S0', 'M400', P, 'GET_POSITION']
    if attempt > 1:
        pass                                  # the sweeper is gone, only the comb
    elif h_now <= 5:
        g += ['G1 X135 Y267 F6000', 'G1 Z6 F600'] + mid + ['G1 Z0.7 F120']
        for y in range(257, 4, -10): g += ['G1 Y%d F1200' % y, P]
        g += ['G1 Y4 F1200', P] + rehome
    else:
        a = gcode_lines.index('RESPOND MSG="U1 Eject: sweeping"'); z = next(i for i, l in enumerate(gcode_lines) if l.startswith('RESPOND MSG="U1 Eject: stage 3'))
        g += [l for l in gcode_lines[a + 1:z]]
    xs = [4 + 8 * i for i in range(34)] if attempt == 1 else ([268 - 6 * i for i in range(45)] if attempt % 2 == 0 else [1 + 6 * i for i in range(45)])
    for n, x in enumerate(xs):
        if n % 5 == 0: g += ['G1 Z6 F900', 'G1 X%d Y267 F6000' % x] + lo
        g += ['G1 X%d Y267 F6000' % x, 'G1 Z0.7 F600', 'G1 Y4 F3000', P, 'G1 Z6 F900']
        if n % 5 == 4 or n == len(xs) - 1: g += rehome
    # thin strips on the front rim: part fan along the edge
    g += ['G1 X4 Y12 F6000', 'G1 Z2.5 F600', 'M106 S255', 'G4 P2000', 'G1 X268 F900', 'G1 Y5 F600', 'G1 X4 F900', 'M106 S0', 'G1 Z25 F900', 'G28 X Y']
    g += ['G1 X200 Y267 F6000', 'G1 Z19 F600', 'M400', 'G4 P9000', 'M400', 'RESPOND MSG="U1 clear: photo"', P, 'G4 P4000', 'M400', P, 'G4 P4000', 'M400', P, 'G4 P3000', 'M400', 'RESPOND MSG="U1 clear: end"']
    for l in g:
        if l.startswith('G1 '):
            for w in l.split(';')[0].split()[1:]:
                v = float(w[1:])
                if (w[0] == 'X' and not 0.5 <= v <= 268.5) or (w[0] == 'Y' and not 4 <= v <= 267) or (w[0] == 'Z' and v < 0.55): raise ValueError(l)
    return '\n'.join(g) + '\nG1 Z200 F1500\nM400\nM84\n'      # ends parked, like a finished print
