#!/usr/bin/env python3
"""One Image: a cat working the night shift at a convenience store.

Drawn entirely with the Python standard library.  The scene is rendered
at 2x on a raw RGB buffer and box-downscaled to 1024x1024 for smooth
edges, then written as a PNG by hand (zlib + struct).
"""

import math
import os
import struct
import zlib

S = 2                # supersampling factor
SIZE = 1024          # final image is SIZE x SIZE
W = SIZE * S

INK = (58, 38, 34)
CREAM = (255, 240, 214)
ORANGE = (244, 164, 72)
ORANGE_D = (196, 104, 44)
MUZZLE = (255, 228, 182)
PINK = (255, 138, 160)
TEAL = (20, 138, 132)
TEAL_D = (12, 94, 96)
RED = (255, 64, 80)
YELLOW = (255, 205, 64)


class Canvas:
    def __init__(self):
        self.buf = bytearray(W * W * 3)

    # -- low level -----------------------------------------------------
    def span(self, x0, x1, y, color):
        if y < 0 or y >= W:
            return
        x0 = max(0, x0)
        x1 = min(W - 1, x1)
        if x1 < x0:
            return
        i = (y * W + x0) * 3
        n = x1 - x0 + 1
        self.buf[i:i + n * 3] = bytes(color) * n

    def span_alpha(self, x0, x1, y, color, alpha):
        if y < 0 or y >= W:
            return
        x0 = max(0, x0)
        x1 = min(W - 1, x1)
        r, g, b = color
        ia = 1.0 - alpha
        buf = self.buf
        i = (y * W + x0) * 3
        for _ in range(x0, x1 + 1):
            buf[i] = int(buf[i] * ia + r * alpha)
            buf[i + 1] = int(buf[i + 1] * ia + g * alpha)
            buf[i + 2] = int(buf[i + 2] * ia + b * alpha)
            i += 3

    # -- shapes (coordinates in final 1024 space) ----------------------
    def rect(self, x, y, w, h, color, radius=0):
        x0, y0 = int(x * S), int(y * S)
        x1, y1 = int((x + w) * S) - 1, int((y + h) * S) - 1
        r = int(radius * S)
        for yy in range(y0, y1 + 1):
            inset = 0
            if r:
                dy = min(yy - y0, y1 - yy)
                if dy < r:
                    inset = r - int(math.sqrt(max(0, r * r - (r - dy) ** 2)))
            self.span(x0 + inset, x1 - inset, yy, color)

    def rect_outline(self, x, y, w, h, color, width=4, radius=0):
        self.rect(x, y, w, h, color, radius)
        # caller redraws the inside; this helper is used via frame()
        raise AssertionError("use frame()")

    def frame(self, x, y, w, h, fill, line, width=4, radius=0):
        self.rect(x, y, w, h, line, radius)
        self.rect(x + width, y + width, w - 2 * width, h - 2 * width,
                  fill, max(0, radius - width))

    def ellipse(self, cx, cy, rx, ry, color, alpha=None):
        cx, cy, rx, ry = cx * S, cy * S, rx * S, ry * S
        for yy in range(int(cy - ry), int(cy + ry) + 1):
            t = (yy - cy) / ry
            if abs(t) > 1:
                continue
            dx = rx * math.sqrt(1 - t * t)
            if alpha is None:
                self.span(int(cx - dx), int(cx + dx), yy, color)
            else:
                self.span_alpha(int(cx - dx), int(cx + dx), yy, color, alpha)

    def ring(self, cx, cy, rx, ry, width, color):
        cx, cy, rx, ry, wdt = cx * S, cy * S, rx * S, ry * S, width * S
        irx, iry = rx - wdt, ry - wdt
        for yy in range(int(cy - ry), int(cy + ry) + 1):
            t = (yy - cy) / ry
            if abs(t) > 1:
                continue
            dx = rx * math.sqrt(1 - t * t)
            ti = (yy - cy) / iry if iry else 2
            if abs(ti) < 1:
                dxi = irx * math.sqrt(1 - ti * ti)
                self.span(int(cx - dx), int(cx - dxi), yy, color)
                self.span(int(cx + dxi), int(cx + dx), yy, color)
            else:
                self.span(int(cx - dx), int(cx + dx), yy, color)

    def disc(self, cx, cy, r, color, alpha=None):
        self.ellipse(cx, cy, r, r, color, alpha)

    def poly(self, pts, color):
        pts = [(x * S, y * S) for x, y in pts]
        ys = [p[1] for p in pts]
        for yy in range(int(min(ys)), int(max(ys)) + 1):
            nodes = []
            n = len(pts)
            for i in range(n):
                x1, y1 = pts[i]
                x2, y2 = pts[(i + 1) % n]
                if y1 == y2:
                    continue
                if min(y1, y2) <= yy < max(y1, y2):
                    nodes.append(x1 + (yy - y1) * (x2 - x1) / (y2 - y1))
            nodes.sort()
            for i in range(0, len(nodes) - 1, 2):
                self.span(int(nodes[i]), int(nodes[i + 1]), yy, color)

    def line(self, p1, p2, width, color):
        x1, y1 = p1
        x2, y2 = p2
        dist = math.hypot(x2 - x1, y2 - y1)
        steps = max(1, int(dist * 2))
        for i in range(steps + 1):
            t = i / steps
            self.disc(x1 + (x2 - x1) * t, y1 + (y2 - y1) * t,
                      width / 2, color)

    def poly_outline(self, pts, width, color):
        n = len(pts)
        for i in range(n):
            self.line(pts[i], pts[(i + 1) % n], width, color)

    def arc(self, cx, cy, rx, ry, a0, a1, width, color):
        steps = max(8, int(abs(a1 - a0) * 60))
        prev = None
        for i in range(steps + 1):
            a = a0 + (a1 - a0) * i / steps
            p = (cx + rx * math.cos(a), cy + ry * math.sin(a))
            if prev:
                self.line(prev, p, width, color)
            prev = p

    def gradient(self, top, bottom):
        for yy in range(W):
            t = yy / W
            c = tuple(int(top[i] + (bottom[i] - top[i]) * t) for i in range(3))
            self.span(0, W - 1, yy, c)


FONT = {
    "O": ["01110", "10001", "10001", "10001", "10001", "10001", "01110"],
    "P": ["11110", "10001", "10001", "11110", "10000", "10000", "10000"],
    "E": ["11111", "10000", "10000", "11110", "10000", "10000", "11111"],
    "N": ["10001", "11001", "10101", "10011", "10001", "10001", "10001"],
    "M": ["10001", "11011", "10101", "10101", "10001", "10001", "10001"],
    "I": ["01110", "00100", "00100", "00100", "00100", "00100", "01110"],
    "S": ["01111", "10000", "10000", "01110", "00001", "00001", "11110"],
    "2": ["01110", "10001", "00001", "00110", "01000", "10000", "11111"],
    "4": ["00010", "00110", "01010", "10010", "11111", "00010", "00010"],
    "H": ["10001", "10001", "10001", "11111", "10001", "10001", "10001"],
    "3": ["11110", "00001", "00001", "01110", "00001", "00001", "11110"],
    "$": ["00100", "01111", "10100", "01110", "00101", "11110", "00100"],
    "!": ["00100", "00100", "00100", "00100", "00100", "00000", "00100"],
}


def text(cv, x, y, s, scale, color):
    cx = x
    for ch in s:
        glyph = FONT.get(ch)
        if glyph:
            for row, bits in enumerate(glyph):
                for col, bit in enumerate(bits):
                    if bit == "1":
                        cv.rect(cx + col * scale, y + row * scale,
                                scale, scale, color)
        cx += 6 * scale
    return cx - x


def paw(cv, cx, cy, size, color):
    cv.ellipse(cx, cy + size * 0.35, size * 0.62, size * 0.48, color)
    for dx, dy in ((-0.72, -0.28), (-0.25, -0.55), (0.25, -0.55), (0.72, -0.28)):
        cv.ellipse(cx + dx * size, cy + dy * size, size * 0.24, size * 0.32, color)


def starburst(cv, cx, cy, r_out, r_in, spikes, color):
    pts = []
    for i in range(spikes * 2):
        a = math.pi * i / spikes - math.pi / 2
        r = r_out if i % 2 == 0 else r_in
        pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
    cv.poly(pts, color)
    cv.poly_outline(pts, 4, INK)


def draw(cv):
    # ---- room --------------------------------------------------------
    cv.gradient((22, 56, 70), (40, 98, 100))
    # faint wall tiles
    for x in range(0, 1025, 128):
        cv.rect(x, 0, 2, 760, (30, 72, 84))
    for y in range(0, 761, 128):
        cv.rect(0, y, 1024, 2, (30, 72, 84))

    # window with the night outside (left)
    cv.frame(36, 52, 252, 308, (14, 30, 68), INK, 7, 18)
    cv.disc(228, 122, 34, (255, 238, 190))            # moon
    cv.disc(212, 110, 30, (14, 30, 68))
    for sx, sy in ((80, 96), (130, 150), (70, 200), (180, 210), (110, 84), (250, 190)):
        cv.disc(sx, sy, 4, CREAM)
        cv.line((sx - 9, sy), (sx + 9, sy), 3, CREAM)
        cv.line((sx, sy - 9), (sx, sy + 9), 3, CREAM)
    for bx, bh in ((52, 90), (118, 130), (196, 76)):  # rooftops
        cv.rect(bx, 360 - bh, 62, bh, (10, 22, 50))
        for wy in range(360 - bh + 14, 344, 26):
            cv.rect(bx + 12, wy, 12, 14, (255, 214, 110))
            cv.rect(bx + 36, wy, 12, 14, (255, 214, 110))
    cv.rect(36, 52, 252, 26, (16, 44, 54))            # blind
    for x in range(52, 284, 24):
        cv.rect(x, 52, 3, 26, (30, 72, 84))

    # shelves of snacks (centre/right, behind the cat)
    snack_colors = [(255, 107, 107), (255, 205, 64), (96, 200, 160),
                    (120, 170, 255), (255, 150, 90), (200, 140, 255),
                    (255, 120, 170), (140, 220, 120)]
    for row, sy in enumerate((96, 222)):
        x = 332
        i = row * 3
        while x < 952:
            wdt = 52 + (i * 17) % 26
            col = snack_colors[i % len(snack_colors)]
            cv.frame(x, sy, wdt, 92, col, INK, 4, 8)
            cv.rect(x + 4, sy + 4, wdt - 8, 10, INK, 4)
            cv.rect(x + 8, sy + 22, wdt - 16, 24, CREAM, 6)
            cv.disc(x + wdt / 2, sy + 68, 12, CREAM)
            cv.disc(x + wdt / 2, sy + 68, 6, col)
            x += wdt + 14
            i += 1
        cv.rect(318, sy + 96, 668, 14, (16, 44, 54), 5)
        cv.rect(318, sy + 96, 668, 5, (52, 110, 116), 3)

    # drinks fridge (far right)
    cv.frame(902, 392, 104, 348, (168, 216, 232), INK, 6, 12)
    cv.rect(916, 412, 76, 300, (196, 232, 244), 8)
    for ry, cols in ((452, [(255, 107, 107), (255, 205, 64), (96, 200, 160)]),
                     (556, [(120, 170, 255), (255, 150, 90), (200, 140, 255)]),
                     (660, [(140, 220, 120), (255, 120, 170), (255, 205, 64)])):
        for j, col in enumerate(cols):
            bx = 924 + j * 26
            cv.rect(bx + 6, ry - 34, 8, 12, col, 3)
            cv.frame(bx, ry - 24, 20, 58, col, INK, 3, 6)
            cv.rect(bx + 3, ry - 6, 14, 18, CREAM, 3)
        cv.rect(916, ry + 38, 76, 6, (140, 190, 210))

    # clock showing three in the morning (left wall)
    cv.disc(150, 452, 58, INK)
    cv.disc(150, 452, 50, CREAM)
    for a in range(12):
        ang = a * math.pi / 6
        cv.disc(150 + 40 * math.cos(ang), 452 + 40 * math.sin(ang), 4, INK)
    cv.line((150, 452), (150, 416), 8, INK)           # minute hand up
    cv.line((150, 452), (184, 452), 8, RED)           # hour hand at 3
    cv.disc(150, 452, 7, INK)

    # hanging OPEN sign
    cv.line((756, 0), (756, 40), 4, INK)
    cv.line((956, 0), (956, 40), 4, INK)
    cv.frame(726, 40, 260, 72, (24, 34, 58), INK, 6, 16)
    text(cv, 784, 56, "OPEN", 6, (255, 120, 170))
    cv.ring(856, 76, 118, 28, 3, (255, 120, 170))

    # warm lamp glow over the till area
    cv.ellipse(450, 430, 430, 380, (255, 214, 140), alpha=0.13)
    cv.ellipse(450, 430, 300, 270, (255, 224, 160), alpha=0.13)
    cv.line((450, 0), (450, 44), 5, INK)
    cv.poly([(398, 92), (502, 92), (474, 42), (426, 42)], TEAL_D)
    cv.poly_outline([(398, 92), (502, 92), (474, 42), (426, 42)], 5, INK)
    cv.ellipse(450, 94, 52, 12, (255, 226, 150))

    # ---- the cat -----------------------------------------------------
    # ears
    for pts, inner in (
            ([(272, 356), (296, 168), (438, 272)], [(312, 322), (326, 216), (398, 282)]),
            ([(612, 356), (592, 168), (452, 272)], [(574, 322), (562, 216), (490, 282)])):
        cv.poly(pts, ORANGE)
        cv.poly_outline(pts, 7, INK)
        cv.poly(inner, PINK)
    # body in uniform (behind the counter)
    cv.frame(282, 596, 322, 170, TEAL, INK, 7, 46)
    cv.poly([(398, 600), (488, 600), (443, 700)], CREAM)      # shirt V
    cv.poly_outline([(398, 600), (488, 600), (443, 700)], 5, INK)
    cv.poly([(398, 600), (443, 664), (404, 700), (368, 612)], TEAL_D)   # lapels
    cv.poly([(488, 600), (443, 664), (482, 700), (518, 612)], TEAL_D)
    for by in (706, 736):
        cv.disc(443, by, 7, YELLOW)
        cv.ring(443, by, 7, 7, 2, INK)
    # name tag
    cv.frame(496, 672, 86, 42, CREAM, INK, 4, 8)
    text(cv, 506, 682, "MISO", 3, INK)
    paw(cv, 316, 660, 20, YELLOW)                              # chest badge

    # head
    cv.ellipse(443, 462, 228, 202, ORANGE)
    cv.ring(443, 462, 228, 202, 7, INK)
    # cheek tufts
    for pts in ([(228, 500), (178, 536), (234, 560)],
                [(658, 500), (708, 536), (652, 560)]):
        cv.poly(pts, ORANGE)
        cv.line(pts[0], pts[1], 6, INK)
        cv.line(pts[1], pts[2], 6, INK)
    # side stripes
    for sx, sy, ex in ((258, 420, 308), (252, 468, 304), (628, 420, 578), (634, 468, 582)):
        cv.line((sx, sy), (ex, sy + 10), 11, ORANGE_D)
    # cap between the ears
    cv.ellipse(443, 300, 162, 92, TEAL)
    cv.arc(443, 300, 162, 92, math.pi, 2 * math.pi, 7, INK)
    cv.ellipse(443, 332, 196, 34, TEAL_D)
    cv.ring(443, 332, 196, 34, 6, INK)
    cv.disc(443, 252, 30, CREAM)
    cv.ring(443, 252, 30, 30, 4, INK)
    paw(cv, 443, 252, 17, TEAL_D)

    # muzzle, nose, unimpressed mouth, one fang
    cv.ellipse(443, 552, 118, 74, MUZZLE)
    cv.ellipse(443, 528, 26, 17, PINK)
    cv.ring(443, 528, 26, 17, 4, INK)
    cv.line((443, 545), (443, 560), 5, INK)
    cv.arc(420, 556, 24, 14, 0.15 * math.pi, 0.95 * math.pi, 6, INK)
    cv.arc(466, 556, 24, 14, 0.05 * math.pi, 0.85 * math.pi, 6, INK)
    cv.poly([(486, 568), (502, 568), (494, 592)], (255, 255, 255))
    cv.poly_outline([(486, 568), (502, 568), (494, 592)], 3, INK)
    # whiskers
    for wy, tilt in ((528, -14), (552, 0), (576, 14)):
        cv.line((330, wy), (216, wy + tilt), 5, INK)
        cv.line((556, wy), (670, wy + tilt), 5, INK)
    # blush
    cv.ellipse(296, 536, 40, 22, PINK, alpha=0.45)
    cv.ellipse(590, 536, 40, 22, PINK, alpha=0.45)

    # tired half-lidded eyes, glancing sideways at the customer
    for ex in (356, 530):
        cv.ellipse(ex, 458, 37, 44, (255, 252, 244))
        cv.ring(ex, 458, 37, 44, 5, INK)
        cv.ellipse(ex + 13, 466, 17, 26, INK)          # pupil to the right
        cv.disc(ex + 18, 456, 6, (255, 255, 255))
        cv.poly([(ex - 40, 414), (ex + 40, 414), (ex + 40, 448),
                 (ex, 462), (ex - 40, 448)], ORANGE)   # heavy eyelid
        cv.arc(ex, 436, 40, 26, 0.08 * math.pi, 0.92 * math.pi, 7, INK)
        cv.arc(ex, 492, 34, 16, 0.15 * math.pi, 0.85 * math.pi, 5, ORANGE_D)  # eye bag
    # flat, done-with-this brows
    cv.line((312, 402), (398, 414), 10, INK)
    cv.line((574, 402), (488, 414), 10, INK)

    # left paw propping up the cheek
    cv.line((330, 700), (292, 596), 62, INK)
    cv.line((330, 700), (292, 596), 48, ORANGE)
    cv.ellipse(290, 582, 44, 38, ORANGE)
    cv.ring(290, 582, 44, 38, 6, INK)
    for tx in (268, 290, 312):
        cv.line((tx, 556), (tx, 574), 5, INK)

    # ---- counter -----------------------------------------------------
    cv.poly([(0, 742), (1024, 742), (1024, 798), (0, 798)], (238, 178, 110))
    cv.poly_outline([(0, 742), (1024, 742), (1024, 798), (0, 798)], 6, INK)
    cv.rect(0, 798, 1024, 226, (22, 100, 108))
    cv.rect(0, 798, 1024, 16, TEAL_D)
    for x in range(128, 1024, 128):
        cv.rect(x, 830, 5, 170, (16, 76, 84))
    cv.frame(64, 856, 210, 96, CREAM, INK, 6, 16)      # 24H sign on the front
    text(cv, 96, 876, "24H", 8, TEAL_D)
    paw(cv, 472, 906, 46, (140, 220, 210))
    cv.ellipse(512, 770, 480, 16, (120, 70, 40), alpha=0.18)

    # tail draped over the counter front from behind it, tip curling up
    tail = [(624, 748), (636, 842), (696, 928), (796, 952), (872, 902), (884, 828)]
    for width, col in ((52, INK), (38, ORANGE)):
        for i in range(len(tail) - 1):
            cv.line(tail[i], tail[i + 1], width, col)
    for px, py in ((648, 884), (736, 940), (852, 880)):
        cv.line((px - 16, py - 12), (px + 16, py + 12), 10, ORANGE_D)
    cv.disc(884, 828, 21, MUZZLE)
    cv.ring(884, 828, 21, 21, 5, INK)

    # ---- till (left) -------------------------------------------------
    cv.ellipse(150, 756, 118, 14, (120, 70, 40), alpha=0.35)
    cv.poly([(206, 556), (212, 498), (240, 494), (240, 556)], CREAM)  # receipt
    cv.poly_outline([(206, 556), (212, 498), (240, 494), (240, 556)], 4, INK)
    for ry in (514, 532):
        cv.line((218, ry), (234, ry - 2), 4, (170, 170, 170))
    cv.frame(58, 548, 196, 128, (44, 58, 72), INK, 7, 16)             # screen
    cv.frame(74, 564, 164, 96, (178, 240, 210), INK, 4, 10)
    text(cv, 104, 586, "$3", 7, TEAL_D)
    cv.disc(196, 600, 12, RED)
    cv.rect(88, 632, 120, 10, TEAL, 5)
    cv.frame(44, 676, 224, 72, (58, 74, 90), INK, 7, 14)              # base
    for kx in range(66, 240, 34):
        for ky in (692, 718):
            cv.frame(kx, ky, 24, 18, CREAM, INK, 3, 5)
    cv.disc(246, 700, 9, RED)

    # noodle cup and milk carton waiting their turn
    cv.poly([(300, 700), (356, 700), (346, 756), (310, 756)], (255, 120, 90))
    cv.poly_outline([(300, 700), (356, 700), (346, 756), (310, 756)], 5, INK)
    cv.ellipse(328, 700, 28, 9, CREAM)
    cv.ring(328, 700, 28, 9, 4, INK)
    cv.arc(328, 690, 12, 16, math.pi, 2 * math.pi, 4, (200, 200, 200))
    cv.poly([(372, 742), (372, 676), (398, 652), (424, 676), (424, 742)],
            (140, 190, 255))
    cv.poly_outline([(372, 742), (372, 676), (398, 652), (424, 676), (424, 742)], 5, INK)
    cv.disc(398, 706, 15, CREAM)
    paw(cv, 398, 706, 9, (90, 140, 220))

    # ---- scanner and the tuna can (centre right) ---------------------
    cv.ellipse(700, 758, 104, 14, (120, 70, 40), alpha=0.35)
    cv.frame(612, 706, 176, 52, (44, 58, 72), INK, 7, 16)
    cv.ellipse(700, 712, 62, 13, RED)
    cv.ring(700, 712, 62, 13, 4, INK)
    # can
    cv.frame(640, 634, 122, 80, (96, 170, 230), INK, 6, 12)
    cv.ellipse(701, 634, 61, 16, (210, 220, 230))
    cv.ring(701, 634, 61, 16, 5, INK)
    cv.ellipse(701, 634, 34, 9, (170, 185, 200))
    # little fish on the label
    cv.ellipse(678, 676, 30, 17, CREAM)
    cv.poly([(704, 676), (728, 660), (728, 692)], CREAM)
    cv.disc(664, 672, 4, INK)
    # barcode the scanner is reading
    cv.rect(716, 656, 38, 44, (255, 255, 255), 4)
    bx = 720
    for bw in (3, 2, 4, 2, 3, 5, 2, 3):
        cv.rect(bx, 660, bw, 36, INK)
        bx += bw + 2
    # scanner beam and beep burst
    cv.line((700, 712), (734, 678), 7, RED)
    cv.line((668, 712), (724, 686), 4, (255, 150, 150))
    starburst(cv, 806, 622, 46, 26, 8, YELLOW)
    text(cv, 790, 612, "!", 3, INK)

    # cat's right arm, paw pressed on the can like a professional
    cv.line((586, 668), (668, 640), 58, INK)
    cv.line((586, 668), (668, 640), 44, ORANGE)
    cv.ellipse(678, 632, 42, 32, ORANGE)
    cv.ring(678, 632, 42, 32, 6, INK)
    for tx in (656, 678, 700):
        cv.line((tx, 610), (tx, 628), 5, INK)

    # ---- the customer: a very small mouse with very big cheese -------
    cv.ellipse(902, 758, 84, 12, (120, 70, 40), alpha=0.35)
    # tail
    cv.arc(952, 716, 44, 30, -0.4 * math.pi, 0.9 * math.pi, 9, PINK)
    # body and head, facing the cat
    cv.ellipse(908, 706, 56, 48, (168, 176, 190))
    cv.ring(908, 706, 56, 48, 6, INK)
    cv.ellipse(914, 720, 34, 30, (226, 230, 238))
    cv.disc(862, 648, 44, (168, 176, 190))
    cv.ring(862, 648, 44, 44, 6, INK)
    cv.disc(896, 612, 30, (168, 176, 190))              # big ear
    cv.ring(896, 612, 30, 30, 6, INK)
    cv.disc(896, 612, 18, PINK)
    cv.poly([(824, 640), (786, 664), (828, 678)], (168, 176, 190))  # snout
    cv.poly_outline([(824, 640), (786, 664), (828, 678)], 5, INK)
    cv.disc(790, 663, 8, PINK)
    cv.ring(790, 663, 8, 8, 3, INK)
    cv.disc(852, 640, 8, INK)                          # hopeful eye
    cv.disc(855, 637, 3, (255, 255, 255))
    for wy, tilt in ((656, -8), (668, 2)):
        cv.line((806, wy), (764, wy + tilt), 4, INK)
    cv.ellipse(884, 752, 20, 10, (140, 148, 164))      # feet
    cv.ellipse(934, 752, 20, 10, (140, 148, 164))
    # cheese wedge nearly as big as the mouse, held up proudly
    cheese = [(786, 750), (822, 654), (908, 750)]
    cv.poly(cheese, YELLOW)
    cv.poly_outline(cheese, 6, INK)
    for hx, hy, hr in ((832, 716, 12), (868, 732, 9), (830, 686, 8)):
        cv.disc(hx, hy, hr, (240, 180, 50))
        cv.ring(hx, hy, hr, hr, 3, (210, 150, 40))
    cv.line((896, 696), (862, 714), 26, INK)           # little arm to the cheese
    cv.line((896, 696), (862, 714), 17, (168, 176, 190))
    cv.disc(860, 715, 13, (168, 176, 190))
    cv.ring(860, 715, 13, 13, 4, INK)


def downscale(buf):
    out = bytearray(SIZE * SIZE * 3)
    for y in range(SIZE):
        row0 = (2 * y) * W * 3
        row1 = (2 * y + 1) * W * 3
        o = y * SIZE * 3
        for x in range(SIZE):
            i0 = row0 + 6 * x
            i1 = row1 + 6 * x
            out[o] = (buf[i0] + buf[i0 + 3] + buf[i1] + buf[i1 + 3]) // 4
            out[o + 1] = (buf[i0 + 1] + buf[i0 + 4] + buf[i1 + 1] + buf[i1 + 4]) // 4
            out[o + 2] = (buf[i0 + 2] + buf[i0 + 5] + buf[i1 + 2] + buf[i1 + 5]) // 4
            o += 3
    return out


def write_png(path, pixels):
    raw = bytearray()
    stride = SIZE * 3
    for y in range(SIZE):
        raw.append(0)
        raw += pixels[y * stride:(y + 1) * stride]

    def chunk(tag, data):
        return (struct.pack(">I", len(data)) + tag + data
                + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF))

    png = (b"\x89PNG\r\n\x1a\n"
           + chunk(b"IHDR", struct.pack(">IIBBBBB", SIZE, SIZE, 8, 2, 0, 0, 0))
           + chunk(b"IDAT", zlib.compress(bytes(raw), 9))
           + chunk(b"IEND", b""))
    with open(path, "wb") as fh:
        fh.write(png)
    return len(png)


def main():
    cv = Canvas()
    draw(cv)
    pixels = downscale(cv.buf)
    out_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "output")
    os.makedirs(out_dir, exist_ok=True)
    path = os.path.join(out_dir, "entry.png")
    size = write_png(path, pixels)
    print(f"wrote {path} {SIZE}x{SIZE} {size} bytes")


if __name__ == "__main__":
    main()
