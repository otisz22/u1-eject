#!/usr/bin/env python3
"""Is the plate empty? Compares a camera frame (bed 19 mm below the nozzle, whole plate in view) with a reference frame
of the empty plate taken at the same pose. Returns (fraction of changed pixels in the plate area, number of changed blocks).
A pixel counts as changed only if it differs from every reference pixel within SH pixels around it: after a new Z homing
the picture can sit a few pixels off, and the embossed label at the front edge then looked like a change.
Usage: plate_check.py reference.jpg frame.jpg [frame2.jpg ...]"""
import sys
import numpy as np
from PIL import Image, ImageDraw
# plate area in the 1920x1080 frame of the U1 camera at this pose (a little inside the real outline)
# v8: the front boundary now follows the front edge of the plate (14 px inside it), so that a part lying on the front
# rim is seen as well; the old outline left the rim out and missed a tab that hung over the edge.
POLY = [(300, 585), (450, 535), (900, 495), (1150, 480), (1500, 505), (1820, 570), (1820, 660), (1650, 790),
        (1400, 950), (1200, 1050), (880, 1050), (808, 1000), (743, 950), (679, 900), (629, 860), (603, 842), (463, 818),
        (436, 800), (401, 760), (368, 720), (334, 680), (303, 640), (273, 600)]
# where the start line of a print lies in the frame (Y 191.3, X 85-185); a 0.25 mm line that stays there is printed over
# by the next start line and does not stop the loop. A part there is far larger than this band.
LINE, LINE_W = [(1190, 505), (1510, 537)], 12
K, THR, BLOCK, SH = 4, 40.0, 4, 2   # shrink factor, grey-level difference that counts, block size and shift tolerance in shrunk pixels
# Measured on one U1 (2026-12-23), against the empty plate: four 10 x 30 mm tabs 6.9 %, 145 blocks; one tab hanging on the
# front rim plus a 100 mm start line 0.46 %, 3 blocks; the start line alone (0.5 mm wide) 0.29 %, 2 blocks.

def load(path):
    im = Image.open(path).convert('L')
    if im.size != (1920, 1080): im = im.resize((1920, 1080))
    return np.asarray(im.resize((1920 // K, 1080 // K), Image.BOX), dtype=np.float32)

def mask():
    m = Image.new('L', (1920 // K, 1080 // K), 0)
    d = ImageDraw.Draw(m)
    d.polygon([(x / K, y / K) for x, y in POLY], fill=1)
    d.line([(x / K, y / K) for x, y in LINE], fill=0, width=int(2 * LINE_W / K))    # the start line is judged by the sweeper, not here
    return np.asarray(m, dtype=bool)

def score(ref_path, frame_path):
    m = mask(); r = load(ref_path); f = load(frame_path)
    gain = np.median(r[m]) / max(1.0, np.median(f[m]))          # exposure differences between the two frames
    g = f * gain
    h, w = r.shape
    pad = np.pad(r, SH, mode='edge')
    d = np.full(r.shape, 1e9, dtype=np.float32)
    for dy in range(-SH, SH + 1):
        for dx in range(-SH, SH + 1):
            d = np.minimum(d, np.abs(g - pad[SH + dy:SH + dy + h, SH + dx:SH + dx + w]))
    hot = (d > THR) & m
    frac = hot.sum() / float(m.sum()); blocks = 0
    for y in range(0, h - BLOCK + 1, BLOCK):
        for x in range(0, w - BLOCK + 1, BLOCK):
            if m[y:y + BLOCK, x:x + BLOCK].all() and hot[y:y + BLOCK, x:x + BLOCK].mean() > 0.5: blocks += 1
    return frac, blocks

def empty(ref_path, frame_path, max_frac=0.003, max_blocks=1):
    frac, blocks = score(ref_path, frame_path)
    return frac <= max_frac and blocks <= max_blocks, frac, blocks

if __name__ == '__main__':
    for p in sys.argv[2:]:
        ok, frac, blocks = empty(sys.argv[1], p)
        print('%-28s changed %.3f %% of the plate area, %d blocks -> %s' % (p.split('/')[-1], frac * 100, blocks, 'EMPTY' if ok else 'NOT EMPTY'))
