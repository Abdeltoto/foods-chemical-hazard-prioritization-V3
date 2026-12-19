"""Render the schematic framework animation (assets/framework-overview.gif).

Pure drawing code: no data, no results. Needs `pip install cairocffi` and the Inter font;
the frames are then assembled with ffmpeg (see the command at the end of this docstring).

    python scripts/render_framework_gif.py frames
    ffmpeg -framerate 12 -i frames/f%04d.png -vf "scale=1000:-1:flags=lanczos,split[a][b];[a]palettegen=max_colors=48:stats_mode=full[p];[b][p]paletteuse=dither=none:diff_mode=rectangle" -loop 0 assets/framework-overview.gif
"""
import math, os, subprocess, sys
import cairocffi as cairo

W, H = 1200, 600
FPS = 12
DUR = 10.8
OUT = sys.argv[1] if len(sys.argv) > 1 else "/home/claude/work/frames"
os.makedirs(OUT, exist_ok=True)

BG = (248/255, 245/255, 239/255)
INK = (0.12, 0.12, 0.12)
GREY = (0.45, 0.45, 0.45)
LIGHT = (0.70, 0.70, 0.68)
SAGE = (201/255, 212/255, 187/255)
SAGE_D = (150/255, 165/255, 130/255)
BLUE = (201/255, 211/255, 218/255)
BLUE_D = (141/255, 160/255, 170/255)
CARD = (253/255, 252/255, 249/255)


def clamp(x):
    return max(0.0, min(1.0, x))


def ease(x):
    x = clamp(x)
    return x * x * (3 - 2 * x)


def seg(t, a, b):
    return ease((t - a) / (b - a))


def rrect(c, x, y, w, h, r):
    c.new_sub_path()
    c.arc(x + w - r, y + r, r, -math.pi / 2, 0)
    c.arc(x + w - r, y + h - r, r, 0, math.pi / 2)
    c.arc(x + r, y + h - r, r, math.pi / 2, math.pi)
    c.arc(x + r, y + r, r, math.pi, 3 * math.pi / 2)
    c.close_path()


def text(c, s, x, y, size, color=INK, weight="Regular", align="left", alpha=1.0):
    face = {"Regular": cairo.FONT_WEIGHT_NORMAL, "SemiBold": cairo.FONT_WEIGHT_BOLD}[weight]
    c.select_font_face("Inter", cairo.FONT_SLANT_NORMAL, face)
    c.set_font_size(size)
    ext = c.text_extents(s)
    if align == "center":
        x = x - ext[4] / 2
    c.set_source_rgba(*color, alpha)
    c.move_to(x, y)
    c.show_text(s)


def poly_pts(points, r=18, step=3):
    """Dense point list of a polyline with rounded corners."""
    out = [points[0]]
    for i in range(1, len(points) - 1):
        p0, p1, p2 = points[i - 1], points[i], points[i + 1]
        v1 = (p0[0] - p1[0], p0[1] - p1[1])
        v2 = (p2[0] - p1[0], p2[1] - p1[1])
        l1 = math.hypot(*v1)
        l2 = math.hypot(*v2)
        rr = min(r, l1 / 2, l2 / 2)
        a = (p1[0] + v1[0] / l1 * rr, p1[1] + v1[1] / l1 * rr)
        b = (p1[0] + v2[0] / l2 * rr, p1[1] + v2[1] / l2 * rr)
        out.append(a)
        for k in range(1, 9):
            u = k / 9
            x = (1 - u) ** 2 * a[0] + 2 * u * (1 - u) * p1[0] + u * u * b[0]
            y = (1 - u) ** 2 * a[1] + 2 * u * (1 - u) * p1[1] + u * u * b[1]
            out.append((x, y))
        out.append(b)
    out.append(points[-1])
    # resample by arc length
    dense = [out[0]]
    for i in range(1, len(out)):
        x0, y0 = dense[-1]
        x1, y1 = out[i]
        d = math.hypot(x1 - x0, y1 - y0)
        n = max(1, int(d / step))
        for k in range(1, n + 1):
            dense.append((x0 + (x1 - x0) * k / n, y0 + (y1 - y0) * k / n))
    return dense


def draw_path(c, pts, frac, arrow=True, color=INK, lw=2.2):
    if frac <= 0:
        return
    n = max(2, int(len(pts) * clamp(frac)))
    c.set_source_rgb(*color)
    c.set_line_width(lw)
    c.set_line_cap(cairo.LINE_CAP_ROUND)
    c.set_line_join(cairo.LINE_JOIN_ROUND)
    c.move_to(*pts[0])
    for p in pts[1:n]:
        c.line_to(*p)
    c.stroke()
    if arrow and frac >= 0.999:
        x1, y1 = pts[-1]
        x0, y0 = pts[-6]
        a = math.atan2(y1 - y0, x1 - x0)
        s = 9
        c.move_to(x1, y1)
        c.line_to(x1 - s * math.cos(a - 0.45), y1 - s * math.sin(a - 0.45))
        c.line_to(x1 - s * math.cos(a + 0.45), y1 - s * math.sin(a + 0.45))
        c.close_path()
        c.set_source_rgb(*color)
        c.fill()


def at(pts, f):
    i = int((len(pts) - 1) * clamp(f))
    return pts[i]


def box(c, x, y, w, h, alpha):
    rrect(c, x, y, w, h, 12)
    c.set_source_rgba(*CARD, alpha)
    c.fill_preserve()
    c.set_source_rgba(*INK, alpha)
    c.set_line_width(2.2)
    c.stroke()


def page(c, x, y, w, h, alpha=1.0, lines=5, hl=None, hlfrac=1.0):
    c.rectangle(x, y, w, h)
    c.set_source_rgba(*CARD, alpha)
    c.fill_preserve()
    c.set_source_rgba(*INK, alpha)
    c.set_line_width(2)
    c.stroke()
    gap = (h - 24) / lines
    for i in range(lines):
        ly = y + 16 + gap * i
        lw = w - 24 - (14 if i == lines - 1 else 0)
        if hl is not None and i == hl:
            c.rectangle(x + 10, ly - 4, (w - 20) * hlfrac, 8)
            c.set_source_rgba(*SAGE, alpha)
            c.fill()
        c.move_to(x + 12, ly)
        c.line_to(x + 12 + lw, ly)
        c.set_source_rgba(*INK, alpha * 0.85)
        c.set_line_width(1.4)
        c.stroke()


def chip(c, x, y, alpha=1.0):
    rrect(c, x - 17, y - 11, 34, 22, 4)
    c.set_source_rgba(*CARD, alpha)
    c.fill_preserve()
    c.set_source_rgba(*INK, alpha)
    c.set_line_width(1.6)
    c.stroke()
    for i, ww in enumerate((20, 14)):
        c.move_to(x - 10, y - 3 + i * 7)
        c.line_to(x - 10 + ww, y - 3 + i * 7)
        c.set_line_width(1.4)
        c.stroke()
    c.rectangle(x - 10, y - 5, 8, 3)
    c.set_source_rgba(*SAGE_D, alpha)
    c.fill()


CAPTIONS = [
    (0.0, "Open scientific and regulatory documents are parsed, keeping page-level provenance."),
    (1.8, "Two parallel routes: an LLM reads the text, deterministic rules read the tables."),
    (3.8, "Each record keeps its document ID, page, source passage and original units."),
    (5.6, "Deterministic checks reject unsupported values; missing information stays NR."),
    (7.2, "Severity and exposure are combined in a 7 \u00d7 7 ordinal matrix."),
    (8.6, "Experts supervise the process. The output supports prioritization, not absolute risk."),
]

# ---- geometry
DOC = (60, 180)
LLM = (270, 90, 290, 100)
TAB = (270, 290, 290, 100)
VAL = (640, 175, 210, 130)
PRI = (920, 165, 245, 150)
C_DOC = (205, 240)
P_LLM = poly_pts([(210, 240), (245, 240), (245, 140), (266, 140)], 18)
P_TAB = poly_pts([(210, 240), (245, 240), (245, 340), (266, 340)], 18)
O_LLM = poly_pts([(562, 140), (598, 140), (598, 240), (636, 240)], 18)
O_TAB = poly_pts([(562, 340), (598, 340), (598, 240), (636, 240)], 18)
P_VP = poly_pts([(852, 240), (916, 240)], 1)


def frame(t):
    s = cairo.ImageSurface(cairo.FORMAT_RGB24, W, H)
    c = cairo.Context(s)
    c.set_antialias(cairo.ANTIALIAS_BEST)
    c.set_source_rgb(*BG)
    c.paint()

    # ---- corpus
    a = seg(t, 0.0, 0.7)
    hl = seg(t, 0.7, 1.4)
    if a > 0:
        dx = (1 - a) * -20
        for k, (ox, oy) in enumerate([(30, -26), (16, -13), (0, 0)]):
            page(c, DOC[0] + ox + dx, DOC[1] + oy, 92, 122, a, 5,
                 hl=3 if k == 2 else None, hlfrac=hl)
        text(c, "Scientific corpus", DOC[0] - 8 + dx, 345, 20, INK, alpha=a)

    # ---- branches + boxes
    b = seg(t, 1.0, 1.8)
    draw_path(c, P_LLM, b)
    draw_path(c, P_TAB, b)
    ba = seg(t, 1.5, 2.1)
    if ba > 0:
        # LLM box
        box(c, *LLM[:2], LLM[2], LLM[3], ba)
        lx, ly = LLM[0] + 18, LLM[1] + 22
        act = seg(t, 2.8, 3.6)
        page(c, lx, ly, 40, 56, ba, 4, hl=1, hlfrac=act)
        c.move_to(lx + 58, ly - 4); c.line_to(lx + 58, ly + 62)
        c.set_source_rgba(*INK, ba); c.set_line_width(1.6); c.stroke()
        text(c, "LLM text", lx + 76, ly + 22, 22, alpha=ba)
        text(c, "extraction", lx + 76, ly + 48, 22, alpha=ba)
        # table box
        box(c, *TAB[:2], TAB[2], TAB[3], ba)
        tx, ty = TAB[0] + 16, TAB[1] + 24
        for r in range(4):
            for q in range(3):
                x0, y0 = tx + q * 18, ty + r * 13
                c.rectangle(x0, y0, 18, 13)
                if r == 0:
                    c.set_source_rgba(*SAGE, ba)
                elif r == 1 and act > 0.4:
                    c.set_source_rgba(*SAGE, ba * clamp((act - 0.4) * 2))
                else:
                    c.set_source_rgba(*CARD, ba)
                c.fill_preserve()
                c.set_source_rgba(*INK, ba)
                c.set_line_width(1.3)
                c.stroke()
        c.move_to(tx + 70, ty - 6); c.line_to(tx + 70, ty + 58)
        c.set_source_rgba(*INK, ba); c.set_line_width(1.6); c.stroke()
        text(c, "Deterministic", tx + 86, ty + 22, 22, alpha=ba)
        text(c, "table extraction", tx + 86, ty + 48, 22, alpha=ba)

    # ---- packets doc -> boxes
    pk = seg(t, 1.9, 3.0)
    if 0 < pk < 1:
        for P in (P_LLM, P_TAB):
            x, y = at(P, pk)
            rrect(c, x - 7, y - 7, 14, 14, 3)
            c.set_source_rgb(*SAGE); c.fill_preserve()
            c.set_source_rgb(*INK); c.set_line_width(1.5); c.stroke()

    # ---- outputs to validation
    m = seg(t, 3.7, 4.4)
    draw_path(c, O_LLM, m)
    draw_path(c, O_TAB, m)
    va = seg(t, 4.1, 4.7)
    chp = seg(t, 4.4, 5.5)
    if 0 < chp < 1:
        for P in (O_LLM, O_TAB):
            x, y = at(P, chp)
            chip(c, x, y)
    if va > 0:
        box(c, *VAL, va)
        for i in range(3):
            yy = VAL[1] + 34 + i * 30
            c.rectangle(VAL[0] + 16, yy - 9, 18, 18)
            c.set_source_rgba(*CARD, va); c.fill_preserve()
            c.set_source_rgba(*INK, va); c.set_line_width(1.6); c.stroke()
            tk = seg(t, 5.7 + i * 0.5, 6.1 + i * 0.5)
            if tk > 0:
                c.rectangle(VAL[0] + 16, yy - 9, 18, 18)
                c.set_source_rgba(*SAGE, tk); c.fill()
                c.move_to(VAL[0] + 20, yy)
                if tk < 0.5:
                    f = tk / 0.5
                    c.line_to(VAL[0] + 20 + 4 * f, yy + 4 * f)
                else:
                    f = (tk - 0.5) / 0.5
                    c.line_to(VAL[0] + 24, yy + 4)
                    c.line_to(VAL[0] + 24 + 8 * f, yy + 4 - 11 * f)
                c.set_source_rgba(*INK, 1); c.set_line_width(2.2)
                c.set_line_cap(cairo.LINE_CAP_ROUND); c.stroke()
            c.move_to(VAL[0] + 42, yy); c.line_to(VAL[0] + 66, yy)
            c.set_source_rgba(*INK, va); c.set_line_width(1.4); c.stroke()
        c.move_to(VAL[0] + 80, VAL[1] + 20); c.line_to(VAL[0] + 80, VAL[1] + VAL[3] - 20)
        c.set_source_rgba(*INK, va); c.set_line_width(1.6); c.stroke()
        text(c, "Evidence", VAL[0] + 94, VAL[1] + 58, 20, alpha=va)
        text(c, "validation", VAL[0] + 94, VAL[1] + 84, 20, alpha=va)

    # ---- to prioritization
    pa = seg(t, 6.9, 7.3)
    draw_path(c, P_VP, pa)
    pb = seg(t, 7.1, 7.6)
    if pb > 0:
        box(c, *PRI, pb)
        gx, gy, cs = PRI[0] + 16, PRI[1] + 26, 13
        sweep = seg(t, 7.4, 8.6) * 13
        for i in range(7):          # row = severity (top = high)
            for j in range(7):      # col = exposure
                x0, y0 = gx + j * cs, gy + i * cs
                score = (6 - i) + j  # 0..12
                reveal = clamp(sweep - (12 - score) * 0.0 - ((6 - i) + (6 - j)) * 0.0 - (12 - score) * 0.0)
                on = sweep >= (12 - score) * 0.9 / 1.0 and score >= 0
                # sweep from top-right (highest) down to low priority
                lvl = clamp((sweep - (12 - score)) / 1.2)
                col = SAGE if score >= 7 else BLUE if score <= 3 else None
                c.rectangle(x0, y0, cs, cs)
                if col is not None and lvl > 0:
                    c.set_source_rgba(*col, pb * lvl)
                    c.fill_preserve()
                elif lvl > 0:
                    c.set_source_rgba(*SAGE, pb * lvl * 0.45)
                    c.fill_preserve()
                else:
                    c.set_source_rgba(*CARD, pb)
                    c.fill_preserve()
                c.set_source_rgba(*INK, pb); c.set_line_width(1.1); c.stroke()
        tx = gx + 7 * cs + 14
        c.move_to(tx - 7, PRI[1] + 24); c.line_to(tx - 7, PRI[1] + PRI[3] - 24)
        c.set_source_rgba(*INK, pb); c.set_line_width(1.6); c.stroke()
        text(c, "Hazard", tx + 2, PRI[1] + 70, 18, alpha=pb)
        text(c, "prioritization", tx + 2, PRI[1] + 93, 18, alpha=pb)
        text(c, "severity", gx, PRI[1] + PRI[3] - 6, 11, GREY, alpha=pb)
        text(c, "\u00d7 exposure", gx + 44, PRI[1] + PRI[3] - 6, 11, GREY, alpha=pb)

    # ---- human supervision
    h = seg(t, 8.6, 9.4)
    if h > 0:
        x0, y0, w, hh = 640, 372, 525, 40
        c.set_dash([4, 5])
        for xx in (VAL[0] + VAL[2] / 2, PRI[0] + PRI[2] / 2):
            yb = VAL[1] + VAL[3] if xx < 900 else PRI[1] + PRI[3]
            c.move_to(xx, yb + 4)
            c.line_to(xx, yb + 4 + (y0 - yb - 4) * h)
            c.set_source_rgba(*BLUE_D, 1); c.set_line_width(1.6); c.stroke()
        rrect(c, x0, y0, w, hh, 10)
        c.set_source_rgba(*BLUE, 0.55 * h); c.fill_preserve()
        c.set_source_rgba(*BLUE_D, h); c.set_line_width(1.8); c.stroke()
        c.set_dash([])
        text(c, "Human supervision", x0 + w / 2, y0 + 26, 20, alpha=h, align="center")

    # ---- caption + progress dots
    idx = max(i for i, (ts, _) in enumerate(CAPTIONS) if t >= ts)
    ts = CAPTIONS[idx][0]
    te = CAPTIONS[idx + 1][0] if idx + 1 < len(CAPTIONS) else 10.4
    ca = min(seg(t, ts, ts + 0.35), 1 - seg(t, te - 0.25, te)) if idx + 1 < len(CAPTIONS) else seg(t, ts, ts + 0.35)
    text(c, CAPTIONS[idx][1], W / 2, 492, 23, (0.22, 0.22, 0.22), alpha=max(ca, 0.0), align="center")
    for i in range(len(CAPTIONS)):
        cx = W / 2 - 5 * 11 + i * 22
        c.arc(cx, 545, 5, 0, 2 * math.pi)
        if i == idx:
            c.set_source_rgb(*SAGE_D)
        else:
            c.set_source_rgb(*LIGHT)
        c.fill()

    # ---- loop fade
    f_in = 1 - seg(t, 0.0, 0.25)
    f_out = seg(t, 10.4, 10.8)
    cover = max(f_in * 0.0, f_out)
    if cover > 0:
        c.set_source_rgba(*BG, cover)
        c.paint()
    return s


n = int(DUR * FPS)
for i in range(n):
    frame(i / FPS).write_to_png(f"{OUT}/f{i:04d}.png")
print(n, "frames")
