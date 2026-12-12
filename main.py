import zlib
import struct
import math
import os

W = 1024
H = 1024


def _chunk(kind, data):
    return (
        struct.pack(">I", len(data))
        + kind
        + data
        + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)
    )


def write_png(path, buf, w, h):
    raw = bytearray()
    stride = w * 3
    for y in range(h):
        raw.append(0)
        raw.extend(buf[y * stride:(y + 1) * stride])
    ihdr = struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)
    png = (
        b"\x89PNG\r\n\x1a\n"
        + _chunk(b"IHDR", ihdr)
        + _chunk(b"IDAT", zlib.compress(bytes(raw), 9))
        + _chunk(b"IEND", b"")
    )
    with open(path, "wb") as f:
        f.write(png)


class Canvas:
    def __init__(self, w, h, bg):
        self.w = w
        self.h = h
        self.buf = bytearray(w * h * 3)
        r, g, b = bg
        for i in range(w * h):
            self.buf[i * 3] = r
            self.buf[i * 3 + 1] = g
            self.buf[i * 3 + 2] = b

    def px(self, x, y, col, alpha=1.0):
        if x < 0 or y < 0 or x >= self.w or y >= self.h:
            return
        i = (y * self.w + x) * 3
        if alpha >= 1.0:
            self.buf[i], self.buf[i + 1], self.buf[i + 2] = col
        else:
            a = alpha
            self.buf[i] = int(self.buf[i] * (1 - a) + col[0] * a)
            self.buf[i + 1] = int(self.buf[i + 1] * (1 - a) + col[1] * a)
            self.buf[i + 2] = int(self.buf[i + 2] * (1 - a) + col[2] * a)

    def rect(self, x0, y0, x1, y1, col, alpha=1.0):
        x0, x1 = max(0, int(x0)), min(self.w - 1, int(x1))
        y0, y1 = max(0, int(y0)), min(self.h - 1, int(y1))
        for y in range(y0, y1 + 1):
            for x in range(x0, x1 + 1):
                self.px(x, y, col, alpha)

    def rrect(self, x0, y0, x1, y1, rad, col, alpha=1.0):
        x0, y0, x1, y1 = int(x0), int(y0), int(x1), int(y1)
        for y in range(max(0, y0), min(self.h - 1, y1) + 1):
            for x in range(max(0, x0), min(self.w - 1, x1) + 1):
                cx = min(max(x, x0 + rad), x1 - rad)
                cy = min(max(y, y0 + rad), y1 - rad)
                if (x - cx) ** 2 + (y - cy) ** 2 <= rad * rad or (
                    x0 + rad <= x <= x1 - rad or y0 + rad <= y <= y1 - rad
                ):
                    # inside check for rounded corners
                    in_corner_x = x < x0 + rad or x > x1 - rad
                    in_corner_y = y < y0 + rad or y > y1 - rad
                    if in_corner_x and in_corner_y:
                        if (x - cx) ** 2 + (y - cy) ** 2 <= rad * rad:
                            self.px(x, y, col, alpha)
                    else:
                        self.px(x, y, col, alpha)

    def ellipse(self, cx, cy, rx, ry, col, alpha=1.0):
        cx, cy, rx, ry = int(cx), int(cy), int(rx), int(ry)
        for y in range(max(0, cy - ry), min(self.h - 1, cy + ry) + 1):
            for x in range(max(0, cx - rx), min(self.w - 1, cx + rx) + 1):
                if ((x - cx) / max(1, rx)) ** 2 + ((y - cy) / max(1, ry)) ** 2 <= 1.0:
                    self.px(x, y, col, alpha)

    def circle(self, cx, cy, r, col, alpha=1.0):
        self.ellipse(cx, cy, r, r, col, alpha)

    def ring(self, cx, cy, rx, ry, thick, col, alpha=1.0):
        # draw ellipse outline by stamping along perimeter
        steps = max(60, int(2 * math.pi * max(rx, ry)))
        for i in range(steps + 1):
            a = 2 * math.pi * i / steps
            x = cx + rx * math.cos(a)
            y = cy + ry * math.sin(a)
            self.circle(x, y, thick, col, alpha)

    def polygon(self, pts, col, alpha=1.0):
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        x0, x1 = max(0, int(min(xs))), min(self.w - 1, int(max(xs)))
        y0, y1 = max(0, int(min(ys))), min(self.h - 1, int(max(ys)))
        n = len(pts)
        for y in range(y0, y1 + 1):
            for x in range(x0, x1 + 1):
                inside = False
                j = n - 1
                for i in range(n):
                    xi, yi = pts[i]
                    xj, yj = pts[j]
                    if (yi > y) != (yj > y):
                        xint = xi + (y - yi) * (xj - xi) / (yj - yi)
                        if x < xint:
                            inside = not inside
                    j = i
                if inside:
                    self.px(x, y, col, alpha)

    def line(self, x0, y0, x1, y1, thick, col, alpha=1.0):
        dist = math.hypot(x1 - x0, y1 - y0)
        steps = max(1, int(dist * 2))
        r = max(1, thick // 2)
        for i in range(steps + 1):
            t = i / steps
            x = x0 + (x1 - x0) * t
            y = y0 + (y1 - y0) * t
            self.circle(x, y, r, col, alpha)

    def outline_rrect(self, x0, y0, x1, y1, rad, thick, col):
        self.rrect(x0, y0, x1, y1, rad, col)
        self.rrect(x0 + thick, y0 + thick, x1 - thick, y1 - thick, max(2, rad - thick), (0, 0, 0), alpha=0.0)
        # caller redraws interior; this helper only used via layered draws


# palette
INK = (24, 28, 48)
NIGHT = (10, 16, 40)
NIGHT2 = (18, 28, 62)
CREAM = (255, 243, 196)
PALE = (255, 250, 222)
MINT = (178, 232, 205)
TEAL = (38, 120, 122)
WHITE = (255, 255, 255)
YELLOW = (255, 205, 64)
WARM = (255, 176, 66)
GREEN = (74, 174, 72)
DGREEN = (34, 112, 54)
LGREEN = (150, 220, 110)
RED = (232, 62, 72)
PINK = (255, 150, 170)
BLUE = (66, 132, 235)
BROWN = (146, 92, 52)


def eyes(c, cx, cy, gap=26, r=15, look=(0, 0), lid=False):
    for s in (-1, 1):
        x = cx + s * gap
        c.circle(x, cy, r + 3, INK)
        c.circle(x, cy, r, WHITE)
        c.circle(x + look[0], cy + look[1], max(4, r // 2), INK)
        c.circle(x + look[0] + 3, cy + look[1] - 3, 3, WHITE)
    if lid:
        c.line(cx - gap - r, cy - r - 4, cx - gap + r, cy - r + 4, 6, INK)
        c.line(cx + gap - r, cy - r + 4, cx + gap + r, cy - r - 4, 6, INK)


def mouth(c, cx, cy, w=22, kind="smile"):
    if kind == "o":
        c.ellipse(cx, cy, 10, 13, INK)
    elif kind == "flat":
        c.line(cx - w, cy, cx + w, cy, 6, INK)
    elif kind == "smirk":
        c.line(cx - w, cy + 4, cx + w, cy - 6, 6, INK)
    else:
        for i in range(21):
            t = i / 20
            a = math.pi * (0.15 + 0.7 * t)
            c.circle(cx + w * math.cos(a), cy + 12 * math.sin(a) - 4, 3, INK)


def pickle(c, cx, cy, rx, ry, look=(0, 0), shades=False):
    c.ellipse(cx, cy, rx + 5, ry + 5, INK)
    c.ellipse(cx, cy, rx, ry, GREEN)
    c.ellipse(cx - rx // 3, cy - ry // 4, rx // 3, ry // 2, LGREEN)
    for dx, dy in ((-14, -30), (12, 8), (-8, 34), (16, -42)):
        c.circle(cx + dx, cy + dy, 4, DGREEN)
    if shades:
        c.rrect(cx - 42, cy - 34, cx - 4, cy - 8, 8, INK)
        c.rrect(cx + 4, cy - 34, cx + 42, cy - 8, 8, INK)
        c.line(cx - 4, cy - 24, cx + 4, cy - 24, 7, INK)
        c.line(cx - 42, cy - 24, cx - rx, cy - 34, 6, INK)
        c.line(cx + 42, cy - 24, cx + rx, cy - 34, 6, INK)
        mouth(c, cx, cy + 16, 20, "smirk")
    else:
        eyes(c, cx, cy - 22, gap=min(24, rx - 8), r=14, look=look)
        mouth(c, cx, cy + 10, 18, "smile")


def card(c, cx, cy, ang, dot):
    ca, sa = math.cos(ang), math.sin(ang)
    pts = []
    for dx, dy in ((-24, -34), (24, -34), (24, 34), (-24, 34)):
        pts.append((cx + dx * ca - dy * sa, cy + dx * sa + dy * ca))
    big = [(cx + (x - cx) * 1.14, cy + (y - cy) * 1.1) for x, y in pts]
    c.polygon(big, INK)
    c.polygon(pts, WHITE)
    c.circle(cx, cy, 8, dot)
    c.circle(cx - 12 * ca, cy - 12 * sa - 14, 5, dot)
    c.circle(cx + 12 * ca, cy + 12 * sa + 14, 5, dot)


def chips(c, cx, cy, col, n=4):
    for i in range(n):
        c.ellipse(cx, cy - i * 9, 24, 9, INK)
        c.ellipse(cx, cy - i * 9 - 2, 22, 8, col)
        c.ellipse(cx, cy - i * 9 - 2, 9, 4, WHITE)


def render(path):
    c = Canvas(W, H, NIGHT)
    # kitchen wall / floor
    c.rect(0, 0, 1023, 900, NIGHT)
    c.rect(0, 900, 1023, 1023, (8, 10, 28))
    for x in range(40, 1024, 120):
        c.line(x, 900, x - 60, 1023, 3, (28, 36, 70))
    # faint wall stars / tiles
    for x, y in ((60, 300), (120, 470), (55, 650), (955, 300), (970, 560), (940, 760)):
        c.circle(x, y, 4, (70, 90, 150))

    # window top-right with crescent moon
    c.rrect(822, 26, 984, 172, 14, INK)
    c.rrect(832, 36, 974, 162, 10, (22, 42, 96))
    c.line(903, 36, 903, 162, 7, INK)
    c.circle(936, 86, 30, YELLOW)
    c.circle(952, 76, 27, (22, 42, 96))
    for x, y in ((855, 62), (878, 120), (850, 140)):
        c.circle(x, y, 4, WHITE)

    # wall clock 3:00 top-left
    c.circle(112, 122, 82, INK)
    c.circle(112, 122, 72, (240, 244, 255))
    for i in range(12):
        a = 2 * math.pi * i / 12
        c.circle(112 + 58 * math.cos(a), 122 + 58 * math.sin(a), 5 if i % 3 == 0 else 3, INK)
    c.line(112, 122, 112, 72, 10, INK)      # minute hand up
    c.line(112, 122, 156, 122, 12, RED)     # hour hand at 3
    c.circle(112, 122, 9, INK)

    # warm halo behind fridge + floor spill
    for rx, ry, a in ((430, 470, 0.07), (380, 430, 0.08), (330, 390, 0.08)):
        c.ellipse(470, 540, rx, ry, WARM, alpha=a)
    c.polygon([(250, 955), (720, 955), (860, 1023), (120, 1023)], WARM, alpha=0.22)

    # open door (right), drawn before body edge overlaps
    c.polygon([(728, 142), (912, 198), (912, 892), (728, 952)], INK)
    c.polygon([(738, 156), (900, 208), (900, 880), (738, 936)], (214, 238, 220))
    c.polygon([(756, 190), (884, 232), (884, 850), (756, 900)], (255, 246, 205))
    # door shelves + bottles with eyes
    door_items = [
        (300, RED, "ketchup"), (520, YELLOW, "mustard"), (730, (150, 70, 180), "jam"),
    ]
    for shelf_y, col, _name in door_items:
        # bottle / jar
        bx = 838
        c.rrect(bx - 34, shelf_y - 92, bx + 34, shelf_y + 18, 16, INK)
        c.rrect(bx - 28, shelf_y - 86, bx + 28, shelf_y + 12, 13, col)
        c.rrect(bx - 14, shelf_y - 118, bx + 14, shelf_y - 84, 6, INK)
        c.rrect(bx - 20, shelf_y - 42, bx + 20, shelf_y + 2, 6, WHITE)
        eyes(c, bx, shelf_y - 62, gap=13, r=9, look=(-3, 2))
        # small jar beside it
        c.rrect(bx - 78, shelf_y - 52, bx - 44, shelf_y + 14, 10, INK)
        c.rrect(bx - 73, shelf_y - 47, bx - 49, shelf_y + 9, 8, LGREEN)
        eyes(c, bx - 61, shelf_y - 24, gap=8, r=6, look=(-2, 1))
        c.polygon([(758, shelf_y + 22), (882, shelf_y + 38), (882, shelf_y + 62), (758, shelf_y + 48)], TEAL)
        c.line(758, shelf_y + 22, 882, shelf_y + 38, 6, INK)

    # fridge body
    c.rrect(178, 112, 742, 968, 34, INK)
    c.rrect(188, 122, 732, 958, 28, (150, 205, 198))
    c.rrect(210, 144, 710, 936, 22, INK)
    c.rrect(218, 152, 702, 928, 18, CREAM)
    # interior warm gradient bands + bulb glow
    for i in range(9):
        c.rect(218, 152 + i * 86, 702, 152 + (i + 1) * 86, (255, 238 - i * 4, 190 - i * 6))
    for r, a in ((250, 0.10), (180, 0.12), (115, 0.14), (62, 0.18)):
        c.circle(460, 205, r, YELLOW, alpha=a)
    c.circle(460, 178, 26, INK)
    c.circle(460, 178, 20, (255, 240, 150))
    c.circle(453, 171, 6, WHITE)
    for a_deg in (-50, -25, 0, 25, 50):
        a = math.radians(a_deg + 90)
        c.line(460 + 34 * math.cos(a), 178 + 34 * math.sin(a),
               460 + 52 * math.cos(a), 178 + 52 * math.sin(a), 6, WARM)

    # shelf boards
    for sy in (388, 650):
        c.rect(218, sy, 702, sy + 18, INK)
        c.rect(218, sy, 702, sy + 12, WHITE)
        c.rect(218, sy + 12, 702, sy + 18, MINT)

    # ---- TOP SHELF: milk guard + flashlight, eggs peeking ----
    # flashlight beam first (under eggs, over bg)
    c.polygon([(402, 292), (640, 232), (664, 354)], (255, 190, 40), alpha=0.55)
    c.polygon([(402, 292), (620, 258), (632, 334)], (255, 226, 110), alpha=0.55)
    # milk carton
    c.polygon([(268, 252), (312, 196), (356, 252)], INK)
    c.polygon([(276, 248), (312, 206), (348, 248)], BLUE)
    c.rrect(258, 244, 366, 388, 10, INK)
    c.rrect(266, 252, 358, 380, 8, WHITE)
    c.rect(266, 330, 358, 380, BLUE)
    c.circle(312, 356, 16, WHITE)
    eyes(c, 312, 292, gap=24, r=15, look=(6, 0), lid=True)
    mouth(c, 312, 322, 16, "flat")
    # guard arm + flashlight
    c.line(358, 312, 398, 296, 14, INK)
    c.polygon([(390, 282), (420, 288), (420, 308), (390, 310)], INK)
    c.polygon([(416, 286), (434, 292), (434, 304), (416, 308)], YELLOW)
    c.line(266, 318, 238, 352, 14, INK)  # other arm akimbo
    c.line(238, 352, 262, 366, 12, INK)
    # eggs in carton
    for i, ex in enumerate((492, 552, 612)):
        c.ellipse(ex, 322, 34, 44, INK)
        c.ellipse(ex, 322, 29, 39, (255, 248, 230))
    eyes(c, 492, 316, gap=13, r=9, look=(-4, -2))
    eyes(c, 612, 316, gap=13, r=9, look=(-4, 3))
    mouth(c, 552, 330, 10, "o")
    c.polygon([(448, 344), (656, 344), (640, 388), (464, 388)], INK)
    c.polygon([(456, 350), (648, 350), (634, 382), (470, 382)], (196, 150, 96))
    for ex in (500, 552, 604):
        c.line(ex, 352, ex, 380, 5, BROWN)

    # ---- MIDDLE SHELF: pickle poker (focal) ----
    # back pickles
    pickle(c, 362, 486, 40, 66, look=(4, 4))
    pickle(c, 558, 486, 40, 66, look=(-4, 4))
    # plate table
    c.ellipse(460, 586, 205, 66, INK)
    c.ellipse(460, 580, 198, 60, WHITE)
    c.ellipse(460, 578, 168, 48, DGREEN)
    c.ellipse(460, 574, 158, 43, (44, 140, 78))
    # cards + chips on felt
    card(c, 398, 566, -0.35, RED)
    card(c, 520, 560, 0.3, INK)
    card(c, 460, 592, 0.05, RED)
    chips(c, 330, 596, RED, 4)
    chips(c, 592, 596, BLUE, 5)
    chips(c, 460, 540, YELLOW, 3)
    # side pickles (left regular, right sunglasses)
    pickle(c, 272, 540, 44, 78, look=(6, 3))
    pickle(c, 650, 540, 44, 78, shades=True)
    # arms reaching to table / holding cards
    c.line(308, 552, 362, 572, 13, DGREEN)
    c.line(614, 552, 556, 566, 13, DGREEN)
    c.line(386, 520, 420, 552, 11, DGREEN)
    c.line(534, 520, 504, 548, 11, DGREEN)
    card(c, 640, 596, 0.45, RED)   # shades pickle's hidden hand
    card(c, 282, 606, -0.4, INK)

    # ---- BOTTOM SHELF: guilty cake + escaping noodles ----
    # cake body with bite missing on right
    c.rrect(252, 736, 492, 900, 18, INK)
    c.rrect(260, 744, 484, 892, 14, (255, 226, 190))
    c.rect(260, 800, 484, 828, PINK)
    c.rect(260, 856, 484, 892, BROWN)
    # icing drips on top
    c.rrect(252, 720, 492, 772, 20, INK)
    c.rrect(260, 728, 484, 764, 16, PINK)
    for dx in (292, 348, 404, 452):
        c.ellipse(dx, 768, 17, 24, PINK)
    for dx in (300, 372, 440):
        c.circle(dx, 724, 17, INK)
        c.circle(dx, 724, 13, RED)
        c.circle(dx - 4, 719, 4, WHITE)
    # bite: scallops punched into right edge, filled with exact shelf bg
    for bx, by, br, col in (
        (498, 768, 36, (255, 210, 148)),
        (504, 814, 40, (255, 210, 148)),
        (496, 858, 34, (255, 206, 142)),
    ):
        c.circle(bx, by, br, col)
        # dark arc only on the cake side of the scallop
        for i in range(25):
            a = math.pi * (0.55 + 0.9 * i / 24)
            c.circle(bx + br * math.cos(a), by + br * math.sin(a), 4, INK)
    eyes(c, 360, 812, gap=30, r=17, look=(8, 2), lid=True)
    mouth(c, 360, 848, 18, "flat")
    # crumbs trail escaping right
    for bx, by, br in ((522, 884, 9), (552, 896, 7), (584, 886, 6), (612, 900, 5), (500, 902, 6)):
        c.circle(bx, by, br, BROWN)
    # leftover container, lid ajar, noodles escaping
    c.polygon([(548, 742), (692, 714), (704, 744), (560, 772)], INK)
    c.polygon([(556, 744), (688, 718), (696, 740), (564, 766)], MINT)
    c.rrect(546, 782, 694, 900, 14, INK)
    c.rrect(554, 790, 686, 892, 10, (205, 240, 228))
    c.rect(554, 790, 686, 824, (255, 214, 120))  # noodle surface
    # noodle strands climbing out
    for sx, sway in ((590, -12), (620, 10), (650, -8)):
        pts = [(sx + sway * math.sin(t * 5.0), 800 - t * 92) for t in
               [i / 24 for i in range(25)]]
        for i in range(len(pts) - 1):
            c.line(pts[i][0], pts[i][1], pts[i + 1][0], pts[i + 1][1], 9, (255, 196, 84))
    c.circle(620, 700, 20, INK)
    c.circle(620, 700, 16, (255, 214, 120))
    eyes(c, 620, 698, gap=9, r=7, look=(3, -2))
    eyes(c, 620, 856, gap=24, r=13, look=(-6, -3))
    mouth(c, 620, 880, 14, "o")

    # fridge feet + handle hint
    c.rect(240, 958, 300, 982, INK)
    c.rect(620, 958, 680, 982, INK)
    c.line(714, 300, 714, 470, 12, INK)

    write_png(path, c.buf, W, H)


def main():
    os.makedirs("/output", exist_ok=True)
    render("/output/entry.png")


if __name__ == "__main__":
    main()
