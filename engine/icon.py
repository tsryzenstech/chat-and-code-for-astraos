#!/usr/bin/env python3
"""Draws the icon of the app: icon.py OUT.rgba (1024 x 1024, four bytes a point)."""
import math, sys

N = 1024
box = lambda x, y, cx, cy, w, h, r: math.hypot(max(abs(x - cx) - w + r, 0), max(abs(y - cy) - h + r, 0)) + min(max(abs(x - cx) - w + r, abs(y - cy) - h + r), 0) - r
def seg(x, y, ax, ay, bx, by, r):
    dx, dy = bx - ax, by - ay; t = max(0, min(1, ((x - ax) * dx + (y - ay) * dy) / (dx * dx + dy * dy))); return math.hypot(x - ax - t * dx, y - ay - t * dy) - r
def tri(x, y, p):
    d = -1e9
    for (ax, ay), (bx, by) in zip(p, p[1:] + p[:1]): l = math.hypot(bx - ax, by - ay); d = max(d, ((by - ay) * (x - ax) - (bx - ax) * (y - ay)) / l)
    return d
cov = lambda d: max(0.0, min(1.0, 0.5 - d))
def over(b, c, a): return tuple(b[i] + (c[i] - b[i]) * a for i in range(3))
o = bytearray()
for y in range(N):
    for x in range(N):
        px, py = x + .5, y + .5; e = cov(box(px, py, 512, 512, 512, 512, 230))
        if not e: o += b"\0\0\0\0"; continue
        t = (px + py) / 2048; c = tuple(a + (b - a) * t for a, b in zip((124, 108, 255), (41, 31, 120))); g = max(0, 1 - math.hypot(px - 250, py - 130) / 620); c = over(c, (190, 180, 255), g * g * .45)
        back = min(box(px, py, 636, 400, 226, 168, 92), tri(px, py, [(760, 520), (800, 660), (640, 540)][::-1]) - 14); c = over(c, (255, 255, 255), cov(back) * .30)
        front = min(box(px, py, 440, 556, 268, 206, 104), tri(px, py, [(250, 700), (232, 868), (400, 740)]) - 16); s = max(0, 1 - max(0, min(box(px, py - 26, 440, 556, 268, 206, 104), 1e9)) / 60); c = over(c, (20, 12, 80), .30 * s * s * (1 - cov(front))); c = over(c, (255, 255, 255), cov(front))
        ink = min(seg(px, py, 322, 482, 398, 556, 25), seg(px, py, 398, 556, 322, 630, 25), seg(px, py, 456, 634, 566, 634, 25)); c = over(c, (74, 58, 200), cov(ink))
        o += bytes([*(int(max(0, min(255, v)) + .5) for v in c), int(e * 255 + .5)])
open(sys.argv[1], "wb").write(o)
