#!/usr/bin/env python3
"""Look for tangled filament in a layer picture of the U1's own camera (the printer's built-in detector scored 0.0 on a
black tangle on the black plate). Only the parts of the plate that must be EMPTY are judged: every printed part, the sweeper
and the area behind the head are masked with a camera model (cam_u1.json). A clean plate is smooth; strings are full of edges.
  score(picture, plate json, nozzle z) -> (share of the free plate with strong fine structure in %, free pixels)"""
import json, os
import numpy as np, cv2
from calib import proj
P = np.array(json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'cam_u1.json'))))
S = 2                                                     # work at 960 x 540

def px(X, Y, Zc):
    X, Y, Zc = np.broadcast_arrays(np.asarray(X, float), Y, Zc)
    return (proj(P, np.stack([X.ravel(), Y.ravel(), Zc.ravel()], 1)) / S).round().astype(np.int32)

def free_mask(plate, z, shape):
    m = np.zeros(shape, np.uint8)
    e = [(x, 8) for x in range(46, 262, 8)] + [(262, y) for y in range(8, 182, 8)] + [(x, 180) for x in range(262, 44, -8)] + [(46, y) for y in range(180, 6, -8)]
    cv2.fillPoly(m, [px([a for a, _ in e], [b for _, b in e], -z)], 1)
    for o in plate['objects']:
        g = 7; x0, x1 = o['x'][0] - g, o['x'][1] + g; y0, y1 = o['y'][0] - g, o['y'][1] + g; h = min(o['h'], z) + 1.5
        q = px([x0, x1, x1, x0] * 2, [y0, y0, y1, y1] * 2, [-z] * 4 + [h - z] * 4)
        cv2.fillConvexPoly(m, cv2.convexHull(q), 0)
    q = px([20, 268, 268, 20] * 2, [170, 170, 205, 205] * 2, [-z] * 4 + [min(18, z) + 1.5 - z] * 4)
    cv2.fillConvexPoly(m, cv2.convexHull(q), 0)
    # the camera model is good to about 25 px: keep that much distance from every part, the sweeper and the plate rim
    return cv2.erode(m, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (27, 27)))

def score(img, plate, z, debug=None):
    I = cv2.imread(img, 0) if isinstance(img, str) else img
    if I is None or I.shape != (1080, 1920): return None
    I = cv2.resize(I, None, fx=1 / S, fy=1 / S, interpolation=cv2.INTER_AREA)
    m = free_mask(plate, z, I.shape)
    head = cv2.morphologyEx((I > 215).astype(np.uint8), cv2.MORPH_OPEN, np.ones((9, 9), np.uint8))      # head housing, light strip
    m[cv2.dilate(head, np.ones((25, 25), np.uint8)) > 0] = 0
    f = I.astype(np.float32)
    hp = np.abs(f - cv2.medianBlur(I, 21).astype(np.float32))
    hp = cv2.GaussianBlur(hp, (3, 3), 0)
    e = (hp > 22) & (m > 0)
    n, lab, st, _ = cv2.connectedComponentsWithStats(e.astype(np.uint8), connectivity=8)
    keep = np.zeros(e.shape, bool)
    for i in range(1, n):
        if st[i, 4] >= 25: keep |= lab == i
    a = int(m.sum())
    if debug:
        c = cv2.cvtColor(I, cv2.COLOR_GRAY2BGR); c[(m > 0) & ~keep] = (c[(m > 0) & ~keep] * .7 + np.array([60, 60, 0])).clip(0, 255); c[keep] = (0, 0, 255); cv2.imwrite(debug, c)
    return (100.0 * keep.sum() / max(a, 1), a)
