#!/usr/bin/env python3
"""Is the plate empty? Compares a camera frame (bed 19 mm below the nozzle, whole plate in view) with a reference frame
of the empty plate taken at the same pose. Returns (fraction of changed pixels in the plate area, number of changed blocks).
Usage: plate_check.py reference.jpg frame.jpg [frame2.jpg ...]"""
import sys
import numpy as np
from PIL import Image, ImageDraw
# plate area in the 1920x1080 frame of the U1 camera at this pose (a little inside the real outline)
POLY = [(300, 585), (450, 535), (900, 495), (1150, 480), (1500, 505), (1820, 570), (1820, 660), (1650, 790),
        (1400, 950), (1200, 1050), (860, 1050), (600, 800), (430, 760), (300, 610)]
K, THR, BLOCK = 4, 28.0, 6          # shrink factor, grey-level difference that counts, block size in shrunk pixels

def load(path):
    im = Image.open(path).convert('L')
    if im.size != (1920, 1080): im = im.resize((1920, 1080))
    return np.asarray(im.resize((1920 // K, 1080 // K), Image.BOX), dtype=np.float32)

def mask():
    m = Image.new('L', (1920 // K, 1080 // K), 0)
    ImageDraw.Draw(m).polygon([(x / K, y / K) for x, y in POLY], fill=1)
    return np.asarray(m, dtype=bool)

def score(ref_path, frame_path):
    m = mask(); r = load(ref_path); f = load(frame_path)
    gain = np.median(r[m]) / max(1.0, np.median(f[m]))          # exposure differences between the two frames
    hot = (np.abs(f * gain - r) > THR) & m
    frac = hot.sum() / float(m.sum())
    h, w = hot.shape; blocks = 0
    for y in range(0, h - BLOCK + 1, BLOCK):
        for x in range(0, w - BLOCK + 1, BLOCK):
            if m[y:y + BLOCK, x:x + BLOCK].all() and hot[y:y + BLOCK, x:x + BLOCK].mean() > 0.5: blocks += 1
    return frac, blocks

def empty(ref_path, frame_path, max_frac=0.004, max_blocks=1):
    frac, blocks = score(ref_path, frame_path)
    return frac <= max_frac and blocks <= max_blocks, frac, blocks

if __name__ == '__main__':
    for p in sys.argv[2:]:
        ok, frac, blocks = empty(sys.argv[1], p)
        print('%-28s changed %.3f %% of the plate area, %d blocks -> %s' % (p.split('/')[-1], frac * 100, blocks, 'EMPTY' if ok else 'NOT EMPTY'))
