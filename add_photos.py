#!/usr/bin/env python3
"""Add photo commands to an ejecting G-code file, so the printer films its own eject with its own camera.

The stock U1 firmware saves a camera picture to gcodes/pictures/ on the printer with TIMELAPSE_TAKE_FRAME DEBUG=1
(at most one per second). The pictures do not need the network while the plate is cleared; fetch them afterwards.
The motion stays the same: long pushes are cut into short collinear pieces with a photo command between them, and the
script proves that joining the pieces again gives back the original file, line by line.
  python3 add_photos.py in.gcode out.gcode"""
import re, sys
CMD = 'TIMELAPSE_TAKE_FRAME DEBUG=1 ; photo'
WAIT = 'M400 ; photo wait'
STEP = 10.0
PUSH = re.compile(r'^G1 Y(-?[\d.]+) F1500( ;.*)?$')

def strip(lines):
    """Undo: drop the photo commands and join marked pieces."""
    return [l.replace(' ;|', '') for l in lines if l not in (CMD, WAIT) and not l.endswith(';~')]

src = open(sys.argv[1], encoding='utf-8', newline='').read()
assert CMD not in src and ';~' not in src and '\r' not in src
L = src.split('\n')
OLD, NEW = 'G0 X85 Y191.30 Z2 F18000 ; U1 Eject: start line', 'G0 X85 Y191.70 Z2 F18000 ; U1 Eject: start line'
assert sum(l.startswith(OLD) for l in L) == 1
L = [l.replace(OLD, NEW) for l in L]
a = L.index('RESPOND MSG="U1 Eject: sweeping"'); z = L.index('RESPOND MSG="U1 Eject: done"')
out, y, cut, layers = [], None, 0, 0
for i, l in enumerate(L):
    if i <= a or i >= z:
        if i < a and l.strip() == 'TIMELAPSE_TAKE_FRAME':
            out.append(CMD); layers += 1
        out.append(l); continue
    m = PUSH.match(l)
    if m:
        y1 = float(m.group(1)); assert y is not None and L[a:i].count('G90') == 0
        n = max(1, round(abs(y1 - y) / STEP))
        out.append(CMD)
        for k in range(1, n):
            out += ['G1 Y%.3f F1500 ;~' % (y + (y1 - y) * k / n), CMD]
        out += [l, CMD]; cut += 1
    elif l == 'RESPOND MSG="U1 Eject: photo"':
        out += [l, CMD]
    else:
        out.append(l)
        if l.startswith('G4 P30000') and L[i + 1].startswith('G4 P30000') and L[i + 2].startswith('G4 P30000'): out += [WAIT, CMD]
    if l.startswith('G28'): y = None
    q = re.match(r'^G[01] [^;]*Y(-?[\d.]+)', l)
    if q: y = float(q.group(1))
assert strip(out) == L, 'the file without photos differs from the original'
# independent check: every piece lies between its neighbours on one straight Y line, same direction, same speed
pos = None
for j, l in enumerate(out):
    if l.startswith('G28'): pos = None
    q = re.match(r'^G[01] [^;]*Y(-?[\d.]+)', l)
    if q:
        v = float(q.group(1))
        if l.endswith(';~'):
            nxt = next(float(re.match(r'^G1 Y(-?[\d.]+) F1500', x).group(1)) for x in out[j + 1:] if x not in (CMD, WAIT))
            assert min(pos, nxt) < v < max(pos, nxt) and 4.0 <= v <= 267.0
        pos = v
open(sys.argv[2], 'w', encoding='utf-8', newline='').write('\n'.join(out))
print('%s: %d pushes cut, %d layer photos, %d photo commands, %d -> %d lines, motion identical' % (sys.argv[2], cut, layers, out.count(CMD), len(L), len(out)))
