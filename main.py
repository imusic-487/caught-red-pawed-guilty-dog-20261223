#!/usr/bin/env python3
"""Caught Red-Pawed: a guilty dog beside the ruined Christmas dinner.

Pure standard library. Draws the whole scene procedurally on a 2x
supersampled canvas (filled polygons / ellipses / thick strokes), box
downsamples to 1024x1024 and writes a deterministic PNG. No network,
no external assets, byte-identical on every run.
"""
import math
import os
import struct
import zlib

W = 1024
SS = 2  # supersampling factor for anti-aliasing


def lerp(a, b, t):
    return tuple(int(round(a[i] + (b[i] - a[i]) * t)) for i in range(3))


class Canvas:
    def __init__(self, w, h):
        self.w, self.h = w, h
        self.buf = bytearray(w * h * 3)

    def span(self, y, x0, x1, color, alpha=255):
        if y < 0 or y >= self.h:
            return
        x0 = max(0, int(x0))
        x1 = min(self.w - 1, int(x1))
        if x1 < x0:
            return
        i = (y * self.w + x0) * 3
        n = x1 - x0 + 1
        if alpha >= 255:
            self.buf[i:i + n * 3] = bytes(color) * n
        else:
            buf = self.buf
            r, g, b = color
            ia = 255 - alpha
            for k in range(i, i + n * 3, 3):
                buf[k] = (r * alpha + buf[k] * ia) // 255
                buf[k + 1] = (g * alpha + buf[k + 1] * ia) // 255
                buf[k + 2] = (b * alpha + buf[k + 2] * ia) // 255

    def rect(self, x, y, w, h, color, alpha=255):
        for yy in range(int(y), int(y + h)):
            self.span(yy, x, x + w - 1, color, alpha)

    def ellipse(self, cx, cy, rx, ry, color, alpha=255, rot=0.0):
        if rot:
            pts = []
            ca, sa = math.cos(rot), math.sin(rot)
            for i in range(48):
                t = 2 * math.pi * i / 48
                ex, ey = rx * math.cos(t), ry * math.sin(t)
                pts.append((cx + ex * ca - ey * sa, cy + ex * sa + ey * ca))
            self.poly(pts, color, alpha)
            return
        for yy in range(int(cy - ry), int(cy + ry) + 1):
            t = (yy - cy) / ry
            if abs(t) > 1:
                continue
            dx = rx * math.sqrt(1 - t * t)
            self.span(yy, cx - dx, cx + dx, color, alpha)

    def circle(self, cx, cy, r, color, alpha=255):
        self.ellipse(cx, cy, r, r, color, alpha)

    def poly(self, pts, color, alpha=255):
        ys = [p[1] for p in pts]
        y0, y1 = int(min(ys)), int(max(ys))
        n = len(pts)
        for yy in range(y0, y1 + 1):
            xs = []
            for i in range(n):
                x1, yy1 = pts[i]
                x2, yy2 = pts[(i + 1) % n]
                if (yy1 <= yy < yy2) or (yy2 <= yy < yy1):
                    xs.append(x1 + (yy - yy1) * (x2 - x1) / (yy2 - yy1))
            xs.sort()
            for i in range(0, len(xs) - 1, 2):
                self.span(yy, xs[i], xs[i + 1], color, alpha)

    def line(self, p1, p2, width, color, alpha=255):
        dist = math.hypot(p2[0] - p1[0], p2[1] - p1[1])
        steps = max(1, int(dist / max(1.0, width * 0.3)))
        r = width / 2
        for i in range(steps + 1):
            t = i / steps
            self.circle(p1[0] + (p2[0] - p1[0]) * t,
                        p1[1] + (p2[1] - p1[1]) * t, r, color, alpha)

    def curve(self, p0, p1, p2, width, color, alpha=255, w2=None):
        steps = 40
        prev = None
        for i in range(steps + 1):
            t = i / steps
            x = (1 - t) ** 2 * p0[0] + 2 * (1 - t) * t * p1[0] + t * t * p2[0]
            y = (1 - t) ** 2 * p0[1] + 2 * (1 - t) * t * p1[1] + t * t * p2[1]
            w = width if w2 is None else width + (w2 - width) * t
            if prev is not None:
                self.line(prev, (x, y), w, color, alpha)
            prev = (x, y)

    def arc(self, cx, cy, rx, ry, a0, a1, width, color, alpha=255, rot=0.0):
        steps = 36
        ca, sa = math.cos(rot), math.sin(rot)
        prev = None
        for i in range(steps + 1):
            t = a0 + (a1 - a0) * i / steps
            ex, ey = rx * math.cos(t), ry * math.sin(t)
            p = (cx + ex * ca - ey * sa, cy + ex * sa + ey * ca)
            if prev is not None:
                self.line(prev, p, width, color, alpha)
            prev = p


# ---- palette -------------------------------------------------------------
INK = (58, 36, 24)          # warm dark-brown outline
FUR = (222, 164, 92)        # golden dog
FUR_D = (176, 118, 58)
FUR_DD = (128, 80, 40)
CREAM = (250, 232, 200)
PINK = (240, 150, 150)
RED = (196, 30, 42)
RED_D = (140, 18, 30)
CRAN = (172, 20, 44)        # cranberry sauce
GREEN = (34, 110, 62)
GREEN_D = (22, 78, 46)
GOLD = (246, 196, 64)
WHITE = (252, 250, 244)
GREY = (150, 152, 160)


class Art:
    """Scene coordinates are in final 1024 space; scaled by SS on draw."""

    def __init__(self):
        self.c = Canvas(W * SS, W * SS)

    def s(self, v):
        return v * SS

    def ellipse(self, cx, cy, rx, ry, color, alpha=255, rot=0.0):
        self.c.ellipse(self.s(cx), self.s(cy), self.s(rx), self.s(ry),
                       color, alpha, rot)

    def circle(self, cx, cy, r, color, alpha=255):
        self.ellipse(cx, cy, r, r, color, alpha)

    def blob(self, cx, cy, rx, ry, color, ow=5, rot=0.0, alpha=255):
        """Filled ellipse with an ink outline."""
        self.ellipse(cx, cy, rx + ow, ry + ow, INK, alpha, rot)
        self.ellipse(cx, cy, rx, ry, color, alpha, rot)

    def poly(self, pts, color, alpha=255):
        self.c.poly([(self.s(x), self.s(y)) for x, y in pts], color, alpha)

    def poly_o(self, pts, color, ow=5, alpha=255):
        self.poly(pts, color, alpha)
        n = len(pts)
        for i in range(n):
            self.line(pts[i], pts[(i + 1) % n], ow, INK)

    def line(self, p1, p2, width, color, alpha=255):
        self.c.line((self.s(p1[0]), self.s(p1[1])),
                    (self.s(p2[0]), self.s(p2[1])), self.s(width), color, alpha)

    def curve(self, p0, p1, p2, width, color, alpha=255, w2=None):
        self.c.curve((self.s(p0[0]), self.s(p0[1])),
                     (self.s(p1[0]), self.s(p1[1])),
                     (self.s(p2[0]), self.s(p2[1])), self.s(width), color,
                     alpha, None if w2 is None else self.s(w2))

    def arc(self, cx, cy, rx, ry, a0, a1, width, color, alpha=255, rot=0.0):
        self.c.arc(self.s(cx), self.s(cy), self.s(rx), self.s(ry), a0, a1,
                   self.s(width), color, alpha, rot)

    def rect(self, x, y, w, h, color, alpha=255):
        self.c.rect(self.s(x), self.s(y), self.s(w), self.s(h), color, alpha)

    def splat(self, cx, cy, r, color, alpha=255, seed=0):
        radii = [1.0, 0.55, 0.9, 0.45, 0.95, 0.6, 0.85, 0.5, 1.0, 0.62,
                 0.88, 0.48]
        pts = []
        for i, f in enumerate(radii):
            t = 2 * math.pi * i / len(radii) + seed
            pts.append((cx + r * f * math.cos(t),
                        cy + r * 0.62 * f * math.sin(t)))
        self.poly(pts, color, alpha)
        for dx, dy, dr in ((1.25, 0.3, 0.16), (-1.3, -0.2, 0.13),
                           (0.7, -0.75, 0.11), (-0.8, 0.65, 0.12)):
            self.ellipse(cx + dx * r, cy + dy * r, dr * r, dr * r * 0.7,
                         color, alpha)

    def pawprint(self, cx, cy, scale, rot, color, alpha=255):
        ca, sa = math.cos(rot), math.sin(rot)

        def place(dx, dy):
            return (cx + (dx * ca - dy * sa) * scale,
                    cy + (dx * sa + dy * ca) * scale)
        px, py = place(0, 8)
        self.ellipse(px, py, 17 * scale, 13 * scale, color, alpha, rot)
        for dx, dy in ((-20, -8), (-7, -16), (7, -16), (20, -8)):
            px, py = place(dx, dy)
            self.ellipse(px, py, 7 * scale, 9.5 * scale, color, alpha, rot)

    def star(self, cx, cy, r, color, rot=0.0, ow=0):
        pts = []
        for i in range(10):
            t = rot + math.pi * i / 5 - math.pi / 2
            rr = r if i % 2 == 0 else r * 0.45
            pts.append((cx + rr * math.cos(t), cy + rr * math.sin(t)))
        if ow:
            self.poly_o(pts, color, ow)
        else:
            self.poly(pts, color)


FONT = {
    'A': ["01110", "10001", "10001", "11111", "10001", "10001", "10001"],
    'C': ["01110", "10001", "10000", "10000", "10000", "10001", "01110"],
    'E': ["11111", "10000", "10000", "11110", "10000", "10000", "11111"],
    'H': ["10001", "10001", "10001", "11111", "10001", "10001", "10001"],
    'I': ["01110", "00100", "00100", "00100", "00100", "00100", "01110"],
    'S': ["01111", "10000", "10000", "01110", "00001", "00001", "11110"],
    'T': ["11111", "00100", "00100", "00100", "00100", "00100", "00100"],
    'W': ["10001", "10001", "10001", "10101", "10101", "11011", "10001"],
    '.': ["00000", "00000", "00000", "00000", "00000", "01100", "01100"],
    '!': ["00100", "00100", "00100", "00100", "00100", "00000", "00100"],
    ' ': ["00000"] * 7,
}


def draw_text(art, cx, y, text, scale, color):
    width = len(text) * 6 * scale - scale
    x = cx - width / 2
    for ch in text:
        glyph = FONT[ch]
        for row, line in enumerate(glyph):
            for col, bit in enumerate(line):
                if bit == '1':
                    art.rect(x + col * scale, y + row * scale, scale, scale,
                             color)
        x += 6 * scale


def draw(art):
    # ---- room: teal wall, warm spotlight --------------------------------
    top, bottom = (26, 82, 78), (14, 48, 54)
    for y in range(W):
        art.rect(0, y, W, 1, lerp(top, bottom, y / W))
    for r, a in ((560, 26), (450, 30), (340, 34)):
        art.ellipse(512, 430, r, r * 0.92, (255, 214, 140), a)
    # skirting / floor hint behind the table
    art.rect(0, 712, W, 60, (70, 44, 34))
    art.rect(0, 712, W, 8, (96, 62, 44))

    # ---- string lights sagging across the top ---------------------------
    bulb_cols = [RED, GOLD, (84, 190, 230), (120, 220, 130), (250, 140, 190)]
    for (x0, x1, sag) in ((-20, 430, 86), (430, 1044, 96)):
        art.curve((x0, 6), ((x0 + x1) / 2, sag * 2), (x1, 6), 4, INK)
        for i in range(1, 9):
            t = i / 9
            x = (1 - t) ** 2 * x0 + 2 * (1 - t) * t * (x0 + x1) / 2 + t * t * x1
            y = 2 * (1 - t) * t * sag * 2
            col = bulb_cols[i % len(bulb_cols)]
            art.circle(x, y + 14, 17, col, 60)
            art.line((x, y), (x, y + 8), 5, INK)
            art.circle(x, y + 16, 10, col)
            art.circle(x - 3, y + 12, 3.5, WHITE)

    # ---- crooked wreath, right ------------------------------------------
    wx, wy = 888, 330
    for i in range(14):
        t = 2 * math.pi * i / 14
        art.circle(wx + 74 * math.cos(t), wy + 80 * math.sin(t), 30,
                   GREEN_D if i % 2 else GREEN)
    for i in range(14):
        t = 2 * math.pi * i / 14 + 0.22
        art.circle(wx + 74 * math.cos(t), wy + 80 * math.sin(t), 8,
                   RED if i % 3 else GOLD)
    art.poly_o([(wx - 8, wy + 96), (wx - 52, wy + 70), (wx - 46, wy + 122)],
               RED, 4)
    art.poly_o([(wx + 8, wy + 96), (wx + 52, wy + 70), (wx + 46, wy + 122)],
               RED, 4)
    art.circle(wx, wy + 98, 13, RED_D)
    # one bauble mid-fall
    art.circle(wx - 40, wy + 190, 12, (84, 190, 230))
    art.line((wx - 40, wy + 150), (wx - 40, wy + 172), 4, WHITE, 160)

    # ---- leaning Christmas tree, left ------------------------------------
    lean = 46  # top shifted right: the tree is tipping over
    art.poly_o([(150, 700), (196, 700), (190, 640), (156, 640)], (110, 70, 40), 4)
    layers = [(596, 660, 205), (452, 540, 168), (322, 428, 128), (206, 330, 92)]
    for i, (ty, by, half) in enumerate(layers):
        cx = 172 + lean * (660 - ty) / 460
        art.poly_o([(cx, ty), (cx - half, by), (cx + half, by)],
                   GREEN if i % 2 == 0 else GREEN_D, 5)
    art.curve((66, 610), (190, 668), (330, 596), 7, GOLD)
    art.curve((96, 492), (205, 544), (322, 480), 7, (250, 140, 190))
    art.curve((128, 386), (218, 430), (310, 378), 7, (84, 190, 230))
    orns = [(120, 620, RED), (238, 636, GOLD), (300, 580, (84, 190, 230)),
            (150, 512, GOLD), (262, 500, RED), (196, 438, (250, 140, 190)),
            (150, 360, RED), (252, 352, GOLD), (208, 286, (84, 190, 230))]
    for x, y, col in orns:
        art.circle(x, y, 15, col, 70)
        art.circle(x, y, 10, col)
        art.circle(x - 3, y - 3, 3, WHITE)
    art.star(172 + lean, 196, 34, GOLD, rot=0.5, ow=4)  # crooked star

    # ---- the cat, sitting by the tree, deeply unimpressed ---------------
    cat = (128, 668)
    art.ellipse(cat[0], cat[1] + 58, 52, 44, (104, 108, 122))       # body
    art.curve((cat[0] + 44, cat[1] + 84), (cat[0] + 96, cat[1] + 92),
              (cat[0] + 104, cat[1] + 44), 15, (104, 108, 122))     # tail
    art.poly_o([(cat[0] - 42, cat[1] - 26), (cat[0] - 48, cat[1] - 72),
                (cat[0] - 8, cat[1] - 48)], (104, 108, 122), 4)    # ears
    art.poly_o([(cat[0] + 42, cat[1] - 26), (cat[0] + 48, cat[1] - 72),
                (cat[0] + 8, cat[1] - 48)], (104, 108, 122), 4)
    art.blob(cat[0], cat[1], 50, 44, (128, 132, 146), 4)            # head
    for dx in (-20, 20):  # half-lidded side-eye at the dog
        art.ellipse(cat[0] + dx, cat[1] - 4, 11, 9, WHITE)
        art.circle(cat[0] + dx + 5, cat[1] - 2, 4.5, INK)
        art.line((cat[0] + dx - 12, cat[1] - 12), (cat[0] + dx + 12,
                 cat[1] - 12), 6, (104, 108, 122))
    art.poly([(cat[0] - 5, cat[1] + 10), (cat[0] + 5, cat[1] + 10),
              (cat[0], cat[1] + 17)], PINK)
    art.line((cat[0] - 12, cat[1] + 28), (cat[0] + 12, cat[1] + 28), 4, INK)
    for sgn in (-1, 1):
        for dy in (8, 16):
            art.line((cat[0] + sgn * 16, cat[1] + dy),
                     (cat[0] + sgn * 52, cat[1] + dy - 4), 3, WHITE, 200)

    # ---- THE DOG ----------------------------------------------------------
    # tail wagging out to the right, motion arcs
    art.curve((712, 700), (838, 668), (852, 556), 44, INK)
    art.curve((712, 700), (838, 668), (852, 556), 34, FUR_D)

    # body
    art.blob(512, 716, 252, 226, FUR, 6)
    art.ellipse(512, 742, 150, 168, CREAM)                  # chest
    art.ellipse(356, 640, 62, 84, FUR_D, 160, rot=0.5)      # shoulder shade
    art.ellipse(676, 640, 62, 84, FUR_D, 160, rot=-0.5)

    # left arm reaching down to the cranberry bowl (paw drawn later)
    art.curve((348, 656), (262, 726), (248, 806), 96, INK)
    art.curve((348, 656), (262, 726), (248, 806), 82, FUR)

    # ears: left floppy, right flipped inside-out
    art.poly_o([(372, 238), (286, 300), (272, 500), (318, 592), (392, 560),
                (402, 380)], FUR_DD, 6)
    art.poly([(330, 330), (306, 480), (330, 548), (366, 520), (368, 380)],
             FUR_D)
    art.poly_o([(652, 238), (748, 286), (792, 404), (742, 470), (668, 420),
                (632, 330)], FUR_DD, 6)
    art.poly([(668, 300), (736, 340), (756, 408), (712, 438), (662, 384)],
             PINK)  # inside-out ear lining

    # head
    art.blob(512, 392, 208, 190, FUR, 6)
    art.ellipse(512, 300, 150, 92, (238, 192, 118))         # forehead light
    art.ellipse(348, 470, 52, 66, FUR_D, 120, rot=0.4)      # cheek shade
    art.ellipse(676, 470, 52, 66, FUR_D, 120, rot=-0.4)
    # spot patch over one eye
    art.ellipse(618, 336, 84, 92, FUR_D, 200, rot=0.3)

    # muzzle
    art.blob(512, 492, 132, 94, CREAM, 5)
    # cranberry smear across the muzzle: exhibit A
    art.splat(428, 522, 34, CRAN, 235, seed=0.7)
    art.splat(596, 548, 20, CRAN, 220, seed=2.1)
    # nose
    art.blob(512, 448, 50, 34, (46, 32, 34), 4)
    art.ellipse(494, 436, 16, 9, WHITE, 200, rot=-0.4)
    art.line((512, 480), (512, 512), 6, INK)
    # sheepish wavy mouth, one tooth, turkey bone poking out
    art.curve((452, 528), (482, 514), (512, 528), 7, INK)
    art.curve((512, 528), (542, 542), (572, 526), 7, INK)
    art.poly_o([(478, 524), (502, 524), (500, 550), (482, 550)], WHITE, 3)
    art.line((566, 532), (648, 576), 26, INK)
    art.line((566, 532), (648, 576), 17, (246, 238, 220))
    for bx, by in ((652, 562), (656, 592)):
        art.blob(bx, by, 17, 17, (246, 238, 220), 4)
    art.ellipse(566, 532, 20, 13, (196, 140, 92), 255, rot=0.5)  # meat remnant

    # eyes: huge, pupils slid sideways toward the cat
    for ex in (420, 604):
        art.blob(ex, 352, 54, 64, WHITE, 5)
        art.circle(ex - 24, 366, 21, (70, 44, 26))          # iris
        art.circle(ex - 24, 366, 11, INK)                   # pupil
        art.circle(ex - 31, 358, 6, WHITE)                  # glint
        art.circle(ex - 16, 376, 3.5, WHITE)
        art.arc(ex, 352, 54, 64, math.pi * 1.08, math.pi * 1.92, 8, INK)
    # raised, pleading eyebrows + forehead wrinkles
    art.curve((362, 268), (420, 238), (478, 262), 13, FUR_DD)
    art.curve((546, 262), (604, 238), (662, 268), 13, FUR_DD)
    art.curve((448, 300), (512, 286), (576, 300), 5, FUR_D, 200)

    # slipped halo, hanging over the left ear
    art.arc(352, 168, 86, 30, 0, 2 * math.pi, 13, GOLD, 255, rot=-0.42)
    art.arc(352, 168, 86, 30, math.pi * 1.1, math.pi * 1.7, 13,
            (255, 226, 130), 255, rot=-0.42)

    # Santa hat, knocked sideways, pompom flopped down
    art.poly_o([(452, 252), (520, 168), (618, 138), (700, 176), (756, 262),
                (742, 318), (668, 268), (580, 238), (500, 262)], RED, 6)
    art.poly([(540, 196), (632, 168), (700, 204), (640, 238), (560, 230)],
             RED_D, 150)
    art.blob(752, 326, 34, 34, WHITE, 5)                    # pompom
    art.line((448, 258), (664, 208), 70, INK)               # brim outline
    art.line((448, 258), (664, 208), 58, WHITE)             # brim
    for t in (0.08, 0.3, 0.52, 0.74, 0.94):                 # brim fluff
        art.circle(448 + 216 * t, 258 - 50 * t + 24, 18, WHITE)

    # collar + bell + tag
    art.arc(512, 566, 168, 128, math.pi * 0.18, math.pi * 0.82, 34, RED)
    art.arc(512, 566, 168, 128, math.pi * 0.18, math.pi * 0.82, 34, INK, 0)
    art.blob(512, 700, 24, 24, GOLD, 4)
    art.line((498, 706), (526, 706), 5, INK)
    art.circle(512, 714, 5, INK)

    # raised right paw: "not me!" pads to camera
    art.curve((688, 652), (792, 612), (812, 540), 98, INK)
    art.curve((688, 652), (792, 612), (812, 540), 84, FUR)
    art.blob(822, 478, 64, 76, FUR, 6, rot=0.12)
    for tx, ty in ((776, 424), (812, 406), (848, 410), (876, 434)):
        art.ellipse(tx, ty, 15, 20, (120, 70, 70), 255, rot=0.1)
    art.ellipse(824, 492, 30, 36, (120, 70, 70), 255, rot=0.12)
    art.ellipse(824, 492, 18, 24, (150, 92, 92), 255, rot=0.12)
    for mx, my, ang in ((916, 420, -0.6), (930, 486, 0.0), (912, 552, 0.6)):
        art.line((mx, my), (mx + 30 * math.cos(ang), my + 30 * math.sin(ang)),
                 7, WHITE, 200)

    # ---- the ruined dinner table -----------------------------------------
    # tabletop (perspective) + front apron
    art.poly([(0, 792), (1024, 756), (1024, 924), (0, 952)], (250, 240, 222))
    art.poly([(0, 952), (1024, 924), (1024, 1024), (0, 1024)], RED_D)
    art.poly([(0, 952), (1024, 924), (1024, 946), (0, 974)], RED)
    for i in range(9):  # cloth checks, fading with perspective
        x = i * 128
        art.poly([(x, 792 - x * 0.035), (x + 34, 791 - x * 0.035),
                  (x + 44, 950 - x * 0.027), (x + 6, 951 - x * 0.027)],
                 RED, 42)
    art.line((0, 792), (1024, 756), 7, INK)
    # big sauce / wine stains on the cloth
    art.splat(520, 862, 88, CRAN, 120, seed=1.3)
    art.splat(700, 912, 60, (120, 20, 40), 110, seed=4.0)
    art.splat(330, 918, 54, (150, 96, 44), 120, seed=2.6)

    # red paw-print trail: bowl -> turkey -> dog
    for px, py, sc, rot in ((330, 884, 0.9, 1.2), (428, 852, 0.95, 1.5),
                            (540, 884, 0.9, 1.1), (640, 848, 0.95, 1.45),
                            (452, 812, 0.8, 2.6), (586, 806, 0.8, 2.9)):
        art.pawprint(px, py, sc, rot, CRAN, 225)

    art.pawprint(296, 920, 1.15, 2.7, CRAN, 215)
    art.pawprint(652, 810, 0.95, 2.2, CRAN, 215)

    # cranberry bowl, left paw still in it
    art.ellipse(246, 872, 118, 30, (90, 90, 104))           # bowl shadow base
    art.poly_o([(140, 818), (352, 818), (322, 884), (170, 884)],
               (238, 240, 246), 5)
    art.ellipse(246, 818, 106, 30, CRAN)                    # sauce surface
    art.ellipse(246, 818, 106, 30, RED_D, 90)
    for bx, by in ((186, 810), (300, 826), (262, 806)):
        art.circle(bx, by, 11, (214, 44, 66))
        art.circle(bx - 3, by - 3, 3.5, WHITE)
    art.splat(246, 828, 58, CRAN, 200, seed=5.1)            # splash
    # the red paw itself, dripping
    art.blob(246, 800, 52, 44, FUR, 5, rot=-0.15)
    art.ellipse(246, 812, 50, 34, CRAN, 235, rot=-0.15)     # sauce-soaked
    for tx, ty in ((206, 772), (238, 762), (270, 764), (296, 780)):
        art.ellipse(tx, ty, 14, 18, CRAN, 255, rot=-0.1)
        art.ellipse(tx, ty - 6, 8, 9, (214, 44, 66))
    for dx, dy in ((214, 852), (252, 862), (288, 850)):
        art.curve((dx, dy - 26), (dx + 3, dy - 8), (dx, dy), 9, CRAN)

    # turkey carcass on a platter, right: one leg already gone
    art.ellipse(782, 902, 186, 46, (206, 210, 220))
    art.ellipse(782, 894, 186, 46, WHITE)
    art.arc(782, 894, 186, 46, 0, 2 * math.pi, 5, GREY)
    art.ellipse(782, 894, 140, 32, (232, 236, 242))
    art.blob(776, 842, 126, 62, (172, 104, 58), 5, rot=-0.06)
    art.ellipse(742, 816, 72, 34, (204, 140, 84), 255, rot=-0.1)
    art.ellipse(786, 850, 74, 36, (110, 62, 36), 255, rot=-0.05)  # cavity
    for i in range(4):  # exposed ribs across the cavity
        art.arc(742 + i * 32, 856, 24, 38, math.pi * 1.12, math.pi * 1.98,
                10, (246, 238, 220))
    art.line((676, 866), (612, 894), 24, INK)               # remaining leg
    art.line((676, 866), (612, 894), 15, (246, 238, 220))
    art.blob(606, 882, 15, 15, (246, 238, 220), 4)
    art.blob(608, 908, 15, 15, (246, 238, 220), 4)
    art.ellipse(684, 858, 38, 27, (150, 88, 46), 255, rot=0.45)  # drumstick meat
    art.ellipse(676, 848, 20, 12, (196, 130, 76), 255, rot=0.45)
    art.ellipse(862, 820, 34, 20, (150, 88, 46), 200, rot=-0.4)  # wing
    for px, py in ((690, 916), (724, 928), (856, 920), (892, 906)):
        art.circle(px, py, 9, (96, 170, 80))                # escaped peas
        art.circle(px - 3, py - 3, 3, (160, 220, 140))
    art.splat(884, 862, 34, (150, 96, 44), 200, seed=0.4)   # gravy splash
    for lx, ly in ((700, 902), (880, 896)):
        art.blob(lx, ly, 20, 14, (250, 214, 80), 3, rot=0.3)
        art.ellipse(lx, ly, 13, 8, (252, 236, 150), 255, rot=0.3)
    for hx, hy, hr in ((736, 906, 0.4), (828, 910, -0.3)):
        for k in range(5):
            art.line((hx, hy), (hx + 26 * math.cos(hr + k * 0.35 - 0.7),
                                hy + 12 * math.sin(hr + k * 0.35 - 0.7)),
                     5, GREEN)

    # tipped gravy boat, centre, still pouring
    art.splat(566, 922, 52, (150, 96, 44), 230, seed=3.3)
    art.curve((540, 884), (548, 906), (560, 920), 16, (150, 96, 44))
    art.blob(500, 872, 62, 36, WHITE, 5, rot=0.5)
    art.poly_o([(536, 838), (584, 856), (548, 884)], WHITE, 4)   # spout
    art.arc(462, 856, 26, 30, math.pi * 0.6, math.pi * 1.7, 9, GREY)
    art.ellipse(500, 866, 44, 22, (150, 96, 44), 255, rot=0.5)
    art.arc(500, 872, 56, 30, math.pi * 0.15, math.pi * 0.85, 7,
            (84, 140, 190), 255, rot=0.5)

    # broken plate shards, centre-left
    for pts in ([(386, 916), (452, 900), (446, 940), (392, 946)],
                [(458, 906), (512, 924), (478, 950), (450, 934)],
                [(404, 884), (446, 878), (440, 900), (410, 902)]):
        art.poly_o(pts, WHITE, 4)
        art.arc((pts[0][0] + pts[2][0]) / 2, (pts[0][1] + pts[2][1]) / 2,
                30, 16, math.pi * 0.1, math.pi * 0.9, 4, (84, 140, 190))
    art.circle(368, 936, 10, GOLD)                          # fallen bauble
    art.circle(364, 932, 3, WHITE)

    # knocked-over wine glass, left-centre
    art.splat(352, 850, 46, (120, 16, 44), 215, seed=1.9)
    art.line((404, 818), (462, 798), 9, GREY)
    art.ellipse(470, 796, 34, 13, (210, 226, 238), 210, rot=-0.3)
    art.arc(470, 796, 34, 13, 0, 2 * math.pi, 5, GREY, 255, rot=-0.3)
    art.poly([(312, 786), (398, 806), (388, 856), (306, 842)],
             (196, 222, 238), 170)
    art.line((312, 786), (398, 806), 6, GREY)
    art.line((306, 842), (388, 856), 6, GREY)
    art.line((312, 786), (306, 842), 6, GREY)
    art.poly([(322, 812), (384, 826), (380, 850), (318, 838)],
             (150, 24, 52), 200)

    # scattered cutlery + a cracker that went off
    art.line((606, 934), (676, 918), 9, GREY)
    for i in range(3):
        art.line((676, 918), (700, 906 + i * 9), 5, GREY)
    art.poly_o([(118, 934), (196, 918), (202, 940), (124, 956)], RED, 4)
    art.poly([(150, 928), (172, 924), (176, 944), (154, 948)], GOLD)
    for sx, sy in ((228, 906), (246, 928), (212, 940)):
        art.star(sx, sy, 9, GOLD)

    # ---- speech bubble: the defence --------------------------------------
    art.blob(826, 118, 168, 82, WHITE, 6)
    draw_text(art, 826, 62, "IT WAS", 6, INK)
    draw_text(art, 826, 118, "THE CAT!", 6, RED_D)

    # ---- vignette ---------------------------------------------------------
    for i in range(26):
        a = int(70 * (1 - i / 26))
        art.rect(0, i, W, 1, (8, 20, 24), a)
        art.rect(0, W - 1 - i, W, 1, (8, 20, 24), a)
        art.rect(i, 0, 1, W, (8, 20, 24), a)
        art.rect(W - 1 - i, 0, 1, W, (8, 20, 24), a)


def downsample(canvas):
    """Box-downsample the supersampled canvas to W x W RGB bytes."""
    src, sw = canvas.buf, canvas.w
    out = bytearray(W * W * 3)
    for y in range(W):
        r0 = (2 * y) * sw * 3
        r1 = (2 * y + 1) * sw * 3
        o = y * W * 3
        for x in range(W):
            i0 = r0 + 6 * x
            i1 = r1 + 6 * x
            out[o] = (src[i0] + src[i0 + 3] + src[i1] + src[i1 + 3]) >> 2
            out[o + 1] = (src[i0 + 1] + src[i0 + 4] + src[i1 + 1] +
                          src[i1 + 4]) >> 2
            out[o + 2] = (src[i0 + 2] + src[i0 + 5] + src[i1 + 2] +
                          src[i1 + 5]) >> 2
            o += 3
    return bytes(out)


def png_bytes(rgb):
    raw = bytearray()
    stride = W * 3
    for y in range(W):
        raw.append(0)
        raw += rgb[y * stride:(y + 1) * stride]

    def chunk(tag, data):
        return (struct.pack(">I", len(data)) + tag + data +
                struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF))

    ihdr = struct.pack(">IIBBBBB", W, W, 8, 2, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) +
            chunk(b"IDAT", zlib.compress(bytes(raw), 9)) +
            chunk(b"IEND", b""))


def main():
    art = Art()
    draw(art)
    data = png_bytes(downsample(art.c))
    out_dir = os.environ.get("MAKEFUN_OUTPUT_DIR")
    candidates = []
    if out_dir:
        candidates.append(os.path.join(out_dir, "entry.png"))
    candidates.append("/output/entry.png")
    candidates.append("entry.png")
    for path in candidates:
        try:
            with open(path, "wb") as fh:
                fh.write(data)
            return
        except OSError:
            continue
    raise OSError("no writable output path")


if __name__ == "__main__":
    main()
