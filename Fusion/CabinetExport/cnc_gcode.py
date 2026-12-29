"""
G-code for cabinet sheets, straight from the part layout: no VCarve.

Writes finished tile files for Dave's FluidNC router, following
docs/machine-reference.md and docs/bit-catalogue.md in dave980/cnc-control-files
(read 2026-12-15). The rules that matter here:

- Work offset: X0 at the fence, Y0 at the sheet's rear edge on tile 1 (machine
  Y -14.48), Z0 the sheet top touched off at machine X -400 Y -575 on tile 1.
  A part-layout point (u from the fence, v from the rear edge) is work X -u, Y -v.
- Sheets are 2440 long: three tiles at 813 mm pitch. Tile k is written with Y
  shifted by +813 k. Hole H (programmed 10.45, depth sheet + 1.5) is drilled at
  machine X -25.8 (insert R) or -690 (hole R2), Y -1100 at the end of tiles 1 and 2.
- Height map (CabinetExport/data/spoilboard_heightmap.csv, copied from
  dave980/morbic12_build cnc/spoilboard_heightmap.csv, 2026-12-05): blind cuts
  follow the local sheet top; through cuts end 0.5 mm into the spoilboard, held
  to 0.3 mm within 15 mm of insert R. Without the map, depths are from Z0.
- Clearance Z10 over the local top. Feeds set before the first G1. G53 only
  with G0. Comments in ( ) on their own line, under 72 characters, plain
  letters, digits and . , : / + - _ only. G21, plain ASCII.
- Tools (cabinet loadout): T1 1/4 downcut, T2 1/8 downcut, T4 1/4 compression
  (melamine outlines), T5 Freud 90 deg V (countersinks). 18000 rpm.
- ATC mode: one file per tile with M6 at each tool change; after M6 the first
  move is XY, then the spindle starts (the macro returns at machine Z0 with the
  spindle stopped). Full-width mode: one file per bit per tile, no T or M6.

Every file is checked by lint() (the same rules as tools/check_gcode.py in
dave980/cnc-control-files) and by bounds(): X 0 to -1220, Y 0 to -1200 machine.
"""
import csv
import math
import os

HERE = os.path.dirname(os.path.abspath(__file__))

# ---------------------------------------------------------------- machine
YOFF = -14.48                 # machine Y = work Y + YOFF
PITCH, TILES = 813.0, 3
REF = (-400.0, -575.0)        # machine XY of the Z0 touch-off
R_INSERT = (-25.25, -287.0)
RZONE, RLIMIT = 15.0, 0.3
STOP = (-350.0, -8.0, 6.48)   # end stop centre and radius, tile 1 only
H_Y = -1100.0
H_PROG, H_EXTRA = 10.45, 1.5
INTO = 0.5                    # through cuts this far into the spoilboard
SEG = 10.0                    # mm steps along a cut when following the height map
X_MIN, Y_MIN, Z_MIN = -1220.0, -1200.0, -115.0
RPM = 18000
BORE_EXTRA = 0.2              # holes cut about 0.22 under size: program them this much bigger

TOOLS = {
    1: dict(name='T1 1/4 IN DOWNCUT SPETOOL W04019', dia=6.35, feed=2500, plunge=600, doc=3.0),
    2: dict(name='T2 1/8 IN DOWNCUT SPETOOL W04018', dia=3.175, feed=1200, plunge=400, doc=1.5),
    4: dict(name='T4 1/4 IN COMPRESSION SPETOOL W02003', dia=6.35, feed=1500, plunge=500, doc=6.35),
    5: dict(name='T5 FREUD 20-104 90 DEG V 1/2 IN', dia=12.7, feed=1000, plunge=300, doc=6.35),
}
HELIX_PITCH = 1.0             # mm per turn (machine reference: 1 mm per helix turn)
STEPOVER = 0.4                # of the tool diameter, pockets and cups
TAB_H, TAB_L = 2.0, 10.0      # tab height above the spoilboard and length along the edge


def fmt(v):
    s = '%.3f' % v
    return '0.000' if s in ('-0.000',) else s


# ---------------------------------------------------------------- height map
class Surface:
    """Bilinear spoilboard surface from the probe grid (machine X, Y -> Z)."""

    def __init__(self, path):
        pts = {}
        with open(path) as f:
            for r in csv.DictReader(f):
                pts[(float(r['x']), float(r['y']))] = float(r['surface_z'])
        self.xs = sorted({k[0] for k in pts}, reverse=True)
        self.ys = sorted({k[1] for k in pts}, reverse=True)
        self.p = pts

    @staticmethod
    def _br(v, axis):
        v = min(max(v, axis[-1]), axis[0])
        for i in range(len(axis) - 1):
            if axis[i] >= v >= axis[i + 1]:
                return axis[i], axis[i + 1], (axis[i] - v) / (axis[i] - axis[i + 1])
        return axis[0], axis[1], 0.0

    def z(self, x, y):
        x0, x1, tx = self._br(x, self.xs)
        y0, y1, ty = self._br(y, self.ys)
        p = self.p
        a = p[(x0, y0)] * (1 - tx) + p[(x1, y0)] * tx
        b = p[(x0, y1)] * (1 - tx) + p[(x1, y1)] * tx
        return a * (1 - ty) + b * ty


class Flat:
    """No height map: the bed is taken as flat."""

    def z(self, x, y):
        return 0.0


# ---------------------------------------------------------------- geometry helpers
def area(poly):
    return sum(poly[i - 1][0] * poly[i][1] - poly[i][0] * poly[i - 1][1] for i in range(len(poly))) / 2


def offset_out(poly, d):
    """Polygon offset outward by d (mitred corners, limited at sharp ones)."""
    pts = [p for i, p in enumerate(poly) if math.dist(p, poly[i - 1]) > 1e-6]
    if area(pts) < 0:
        pts = pts[::-1]                      # counter-clockwise: outward is to the right of each edge
    n = len(pts)
    lines = []
    for i in range(n):
        (x1, y1), (x2, y2) = pts[i], pts[(i + 1) % n]
        L = math.hypot(x2 - x1, y2 - y1)
        nx, ny = (y2 - y1) / L, -(x2 - x1) / L
        lines.append(((x1 + nx * d, y1 + ny * d), (x2 + nx * d, y2 + ny * d)))
    out = []
    for i in range(n):
        (a1, a2), (b1, b2) = lines[i - 1], lines[i]
        dax, day = a2[0] - a1[0], a2[1] - a1[1]
        dbx, dby = b2[0] - b1[0], b2[1] - b1[1]
        den = dax * dby - day * dbx
        if abs(den) < 1e-9:
            out.append(b1)
            continue
        t = ((b1[0] - a1[0]) * dby - (b1[1] - a1[1]) * dbx) / den
        p = (a1[0] + dax * t, a1[1] + day * t)
        if math.dist(p, pts[i]) > 3 * abs(d):     # very sharp corner: bevel it
            out += [a2, b1]
        else:
            out.append(p)
    return out


def _cw(poly):
    return poly if area(poly) < 0 else poly[::-1]


def _start_at_longest(poly):
    """Rotate the ring so it starts mid-way along its longest edge (plunge away from corners)."""
    n = len(poly)
    i = max(range(n), key=lambda k: math.dist(poly[k], poly[(k + 1) % n]))
    a, b = poly[i], poly[(i + 1) % n]
    m = ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
    return [m] + poly[i + 1:] + poly[:i + 1] + [m]


def circle_pts(cx, cy, r, n=None):
    n = n or max(12, min(72, int(2 * math.pi * r / 0.8)))
    return [(cx + r * math.cos(2 * math.pi * k / n), cy + r * math.sin(2 * math.pi * k / n)) for k in range(n)]


# ---------------------------------------------------------------- operations
class Run:
    """One continuous cut: points (x, y, depth) in work XY (mm), depth > 0 down
    from the sheet top. thru: the deepest points go through the sheet.
    retract: lift to just above the sheet before plunging (pecks)."""

    def __init__(self, pts, retract=False):
        self.pts, self.retract = pts, retract


class Op:
    def __init__(self, tool, label, runs):
        self.tool, self.label, self.runs = tool, label, runs


def clip_runs(runs, xmin, xmax):
    """Runs cut back to xmin <= x <= xmax (work X): the standard sheet's factory edges are not cut,
    so the outline path stops at the fence side and at the far edge of the machine's travel."""
    out = []
    for run in runs:
        cur = []
        pts = run.pts
        def inside(p):
            return xmin - 1e-9 <= p[0] <= xmax + 1e-9
        for i, p in enumerate(pts):
            if i:
                q = pts[i - 1]
                if inside(q) != inside(p):                   # crossing: add the boundary point
                    xb = xmax if (q[0] > xmax or p[0] > xmax) else xmin
                    t = (xb - q[0]) / (p[0] - q[0])
                    b = (xb, q[1] + (p[1] - q[1]) * t, q[2] + (p[2] - q[2]) * t)
                    if inside(p):
                        cur = [b]
                    else:
                        cur.append(b)
                        if len(cur) > 1:
                            out.append(Run(cur, run.retract))
                        cur = []
            if inside(p):
                cur.append(p)
        if len(cur) > 1:
            out.append(Run(cur, run.retract))
    return out


def depths(total, doc):
    n = max(1, math.ceil(total / doc - 1e-9))
    return [total * k / n for k in range(1, n + 1)]


def profile_op(tool, poly, thick, label, tabs=0, seam_ok=None):
    """Outside cut round a part outline (work XY), climb (clockwise), through the sheet."""
    t = TOOLS[tool]
    path = _start_at_longest(_cw(offset_out(poly, t['dia'] / 2)))
    thru = thick + 1.0          # marker: anything at or below thick is 'through'
    tab_spans = _tab_spans(path, tabs, seam_ok) if tabs else []
    runs = []
    levels = depths(thick, t['doc'])
    for d in levels[:-1]:
        runs.append(Run([(x, y, d) for x, y in path]))
    # last pass: through, rising over the tabs
    last = []
    if tab_spans:
        pts = _split_at(path, [s for span in tab_spans for s in span])
        for (x, y, s) in pts:
            up = any(a <= s <= b for a, b in tab_spans)
            last.append((x, y, (thick - TAB_H) if up else thru))
        # make the climbs over each tab end vertical: duplicate the point at both heights
        fixed = [last[0]]
        for p in last[1:]:
            if p[2] != fixed[-1][2]:
                fixed.append((p[0], p[1], fixed[-1][2]) if p[2] < fixed[-1][2] else (fixed[-1][0], fixed[-1][1], p[2]))
            fixed.append(p)
        last = fixed
    else:
        last = [(x, y, thru) for x, y in path]
    runs.append(Run(last))
    return Op(tool, label, runs)


def _tab_spans(path, n, ok):
    """n tab spans (start, end distance along the path), spread round it, avoiding bad spots."""
    segs = [math.dist(path[i], path[i + 1]) for i in range(len(path) - 1)]
    total = sum(segs)
    width = TAB_L + TOOLS[1]['dia']
    spans = []
    for k in range(n):
        s0 = total * (k + 0.5) / n
        for shift in (0, 40, -40, 80, -80, 120, -120):
            c = s0 + shift
            x, y = _point_at(path, segs, c)
            if ok is None or ok(x, y):
                spans.append((c - width / 2, c + width / 2))
                break
    return spans


def _point_at(path, segs, s):
    for i, L in enumerate(segs):
        if s <= L or i == len(segs) - 1:
            t = 0 if L == 0 else max(0, min(1, s / L))
            (x1, y1), (x2, y2) = path[i], path[i + 1]
            return x1 + (x2 - x1) * t, y1 + (y2 - y1) * t
        s -= L
    return path[-1]


def _split_at(path, marks):
    """Path points with their distance along it, plus extra points at each mark."""
    out = []
    s = 0.0
    marks = sorted(marks)
    for i in range(len(path) - 1):
        (x1, y1), (x2, y2) = path[i], path[i + 1]
        L = math.dist(path[i], path[i + 1])
        out.append((x1, y1, s))
        for m in marks:
            if s < m < s + L:
                t = (m - s) / L
                out.append((x1 + (x2 - x1) * t, y1 + (y2 - y1) * t, m))
        s += L
    out.append((path[-1][0], path[-1][1], s))
    return out


def pocket_op(tool, rect, depth, thick, label):
    """Rectangular pocket (x0, y0, x1, y1 work mm): zigzag along its length, then the edge."""
    t = TOOLS[tool]
    r = t['dia'] / 2
    x0, y0, x1, y1 = rect
    ix0, iy0, ix1, iy1 = x0 + r, y0 + r, x1 - r, y1 - r
    if ix1 < ix0 - 1e-6 or iy1 < iy0 - 1e-6:
        return None
    ix1, iy1 = max(ix1, ix0), max(iy1, iy0)
    along_x = (ix1 - ix0) >= (iy1 - iy0)
    step = t['dia'] * STEPOVER
    zig = []
    if along_x:
        n = max(1, math.ceil((iy1 - iy0) / step))
        for k in range(n + 1):
            y = iy0 + (iy1 - iy0) * k / n
            zig += [(ix0, y), (ix1, y)] if k % 2 == 0 else [(ix1, y), (ix0, y)]
    else:
        n = max(1, math.ceil((ix1 - ix0) / step))
        for k in range(n + 1):
            x = ix0 + (ix1 - ix0) * k / n
            zig += [(x, iy0), (x, iy1)] if k % 2 == 0 else [(x, iy1), (x, iy0)]
    edge = [(ix0, iy0), (ix1, iy0), (ix1, iy1), (ix0, iy1), (ix0, iy0)]
    d_full = thick + 1.0 if depth >= thick - 1e-6 else depth
    runs = []
    for d in depths(min(depth, thick), t['doc']):
        dd = d_full if d >= depth - 1e-6 else d
        runs.append(Run([(x, y, dd) for x, y in zig]))
        runs.append(Run([(x, y, dd) for x, y in edge]))
    return Op(tool, label, runs)


def bore_runs(tool, cx, cy, dia, depth, thick):
    """A round hole: peck straight down if it is the bit's size, otherwise helix down
    (1 mm a turn) and, for a cup wider than the bit can clear in one ring, step out
    in rings at each depth of cut."""
    t = TOOLS[tool]
    D = t['dia']
    thru = depth is None or depth >= thick - 1e-6
    real = thick if thru else depth                 # wood to cut
    final = thick + 1.0 if thru else depth          # 'through' marker for the last level

    def lv_depth(lv):
        return final if lv >= real - 1e-6 else lv
    if dia <= D + 0.3:                              # the bit's own size: drill it in pecks
        return [Run([(cx, cy, lv_depth(lv))], retract=k > 0)
                for k, lv in enumerate(depths(real, max(t['doc'], 3.0)))]
    rmax = (dia + BORE_EXTRA - D) / 2
    rin = min(rmax, 0.4 * D)
    rings = [rin]
    while rings[-1] < rmax - 1e-6:
        rings.append(min(rmax, rings[-1] + STEPOVER * D))
    levels = depths(real, t['doc']) if len(rings) > 1 else [real]
    nseg = 24
    pts = [(cx + rin, cy, 0.0)]
    prev = 0.0
    for lv in levels:
        dl = lv_depth(lv)
        turns = max(1, math.ceil((lv - prev) / HELIX_PITCH))
        for k in range(1, turns * nseg + 1):
            a = 2 * math.pi * k / nseg
            d = prev + (lv - prev) * k / (turns * nseg)
            pts.append((cx + rin * math.cos(a), cy + rin * math.sin(a), dl if k == turns * nseg else d))
        for r in rings:                             # a full circle at each ring, the first one included
            pts.append((cx + r, cy, dl))
            for x, y in circle_pts(cx, cy, r)[1:]:
                pts.append((x, y, dl))
            pts.append((cx + r, cy, dl))
        pts.append((cx + rin, cy, dl))
        prev = lv
    pts.append((cx, cy, final))                     # finish in the middle, off the wall
    return [Run(pts)]


def csk_runs(cx, cy, dia):
    """90 degree V-bit plunge: a cone dia across at the face is dia / 2 deep."""
    return [Run([(cx, cy, dia / 2)])]


def rect_pieces(ring, r):
    """Rectangles covering a square-cornered pocket outline. Where two pieces meet
    inside the pocket each is stretched r over the join, so the bit leaves no ridge.
    None if the outline has a sloping side."""
    n = len(ring)
    for i in range(n):
        (x1, y1), (x2, y2) = ring[i - 1], ring[i]
        if abs(x1 - x2) > 1e-6 and abs(y1 - y2) > 1e-6:
            return None
    xs = sorted({round(p[0], 6) for p in ring})
    ys = sorted({round(p[1], 6) for p in ring})
    from math import isclose

    def inside(x, y):
        c = False
        for i in range(n):
            (xa, ya), (xb, yb) = ring[i - 1], ring[i]
            if (ya > y) != (yb > y) and x < xa + (y - ya) * (xb - xa) / (yb - ya):
                c = not c
        return c
    if len(xs) == 2 and len(ys) == 2:
        return [(xs[0], ys[0], xs[1], ys[1])]
    cells = []
    for j in range(len(ys) - 1):
        run = None
        for i in range(len(xs) - 1):
            if inside((xs[i] + xs[i + 1]) / 2, (ys[j] + ys[j + 1]) / 2):
                run = (run[0], xs[i + 1]) if run else (xs[i], xs[i + 1])
            elif run:
                cells.append((run[0], ys[j], run[1], ys[j + 1]))
                run = None
        if run:
            cells.append((run[0], ys[j], run[1], ys[j + 1]))
    out = []
    eps = 1e-3
    for x0, y0, x1, y1 in cells:      # stretch over joins with the rest of the pocket
        mx, my = (x0 + x1) / 2, (y0 + y1) / 2
        if inside(mx, y0 - eps):
            y0 -= r
        if inside(mx, y1 + eps):
            y1 += r
        if inside(x0 - eps, my):
            x0 -= r
        if inside(x1 + eps, my):
            x1 += r
        out.append((x0, y0, x1, y1))
    return out


# ---------------------------------------------------------------- a sheet's operations
def sheet_ops(placements, thick, material, features='up', tabs='small', seam_ok=None, csk=True):
    """Operations for one sheet run, in cutting order."""
    small, big, csks, pockets, outlines = [], [], [], [], []
    problems = []
    for pl in placements:
        p = pl.part
        tag = p.name
        for f in (p.up if features == 'up' else p.down):
            if f.kind == 'pocket':
                pts = [pl.to_sheet(x, y) for x, y, _ in f.poly]
                ring = [(-u, -v) for u, v in pts]
                rects = rect_pieces(ring, TOOLS[1]['dia'] / 2)
                if rects is None:
                    problems.append(f'{tag}: a pocket that is not square-cornered - cut it by hand')
                for rect in rects or []:
                    pockets.append((rect, f.depth, tag))
            else:
                u, v = pl.to_sheet(f.x, f.y)
                x, y = -u, -v
                if f.kind == 'csk':
                    csks.append((x, y, f.dia, tag))
                elif f.dia < TOOLS[1]['dia'] + 0.4:
                    small.append((x, y, f.dia, f.depth, tag))
                else:
                    big.append((x, y, f.dia, f.depth, tag))
        if features == 'up':
            ring = [pl.to_sheet(x, y) for x, y, _ in p.outline]
            outlines.append(([(-u, -v) for u, v in ring], tag, min(p.w, p.h)))
    ops = []
    if small:
        runs = []
        for x, y, dia, depth, tag in sorted(small, key=lambda h: (round(h[1] / 50), h[0])):
            runs += bore_runs(2, x, y, dia, depth, thick)
        ops.append(Op(2, 'SMALL HOLES', runs))
    if csks and csk:
        runs = []
        for x, y, dia, tag in sorted(csks, key=lambda h: (round(h[1] / 50), h[0])):
            runs += csk_runs(x, y, dia)
        ops.append(Op(5, 'COUNTERSINKS', runs))
    if big:
        runs = []
        for x, y, dia, depth, tag in sorted(big, key=lambda h: (round(h[1] / 50), h[0])):
            runs += bore_runs(1, x, y, dia, depth, thick)
        ops.append(Op(1, 'HOLES AND CUPS', runs))
    narrow = []
    for rect, depth, tag in sorted(pockets, key=lambda q: (q[0][1], q[0][0])):
        op = pocket_op(1, rect, depth, thick, f'POCKET {tag}')
        if op:
            ops.append(op)
        elif pocket_op(2, rect, depth, thick, '') is not None:   # too narrow for T1: the 1/8 in bit (back grooves)
            narrow.append((rect, depth, tag))
        else:
            problems.append(f'{tag}: a pocket narrower than the 1/8 in bit - cut it by hand')
    for rect, depth, tag in narrow:
        ops.append(pocket_op(2, rect, depth, thick, f'GROOVE {tag}'))
    out_tool = 4 if material == 'melamine' else 1
    for ring, tag, short in outlines:
        n = 0
        if tabs == 'all' or (tabs == 'small' and short < 300):
            n = 2 if short < 150 else 4
        ops.append(profile_op(out_tool, ring, thick, f'OUTLINE {tag}', n, seam_ok))
    for pr in problems:
        ops.append(Op(None, pr, []))
    return ops


# ---------------------------------------------------------------- offcut line
SCRIBE = 2.0                  # mm deep: marks the line before the screws go in
SCREW_DIA, CBORE_DIA, CBORE_DEPTH = 6.35, 10.0, 5.0


def offcut_ops(plan, sheet_w, thick, out_tool):
    """(setup ops, final cut op) for an offcut line from cnc_layout.offcut_plan.
    The line runs from in the air past the far edge to 0.1 mm short of the fence."""
    r = TOOLS[out_tool]['dia'] / 2
    y = -plan['v']
    x_far = max(X_MIN, -(sheet_w + r + 2))
    x_near = -(r + 0.1)
    k = plan['tile']
    scribe = Op(1, 'OFFCUT LINE SCRIBED %d MM DEEP' % SCRIBE, [Run([(x_far, y, SCRIBE), (x_near, y, SCRIBE)])])
    runs = []
    for u, v in plan['holes']:
        runs += bore_runs(1, -u, -v, CBORE_DIA, CBORE_DEPTH, thick)
        runs += bore_runs(1, -u, -v, SCREW_DIA, None, thick)
    holes = Op(1, 'SCREW HOLES BY THE OFFCUT LINE', runs)
    cut = []
    levels = depths(thick, TOOLS[out_tool]['doc'])
    for i, d in enumerate(levels):
        d = thick + 1.0 if i == len(levels) - 1 else d
        a, b = (x_far, x_near) if i % 2 == 0 else (x_near, x_far)
        cut.append(Run([(a, y, d), (b, y, d)]))
    final = Op(out_tool, 'OFFCUT LINE CUT THROUGH', cut)
    for op in (scribe, holes, final):
        op.tile = k
    note = ('' if x_far <= -(sheet_w + r) + 1e-6 else
            'the far end of the offcut line stops %.1f mm short of the sheet edge - snap or saw it'
            % (sheet_w + r - (-x_far)))
    return [scribe, holes], final, note


# ---------------------------------------------------------------- tiles and G-code
class Writer:
    def __init__(self, thick, surface, hx=-25.8, tiles=TILES):
        self.thick, self.surf, self.hx, self.tiles = thick, surface, hx, tiles
        self.sref = surface.z(*REF)
        tops = [surface.z(x, y) - self.sref for x in (0, -1220) for y in (0, -1200)]
        self.clear = math.ceil(max(tops) + 10)

    def top(self, xm, ym):
        return self.surf.z(xm, ym) - self.sref

    def zmap(self, xm, ym, d):
        """Work Z for a cut d deep at machine XY."""
        top = self.top(xm, ym)
        if d > self.thick + 1e-6:              # through
            into = RLIMIT if math.hypot(xm - R_INSERT[0], ym - R_INSERT[1]) < RZONE else INTO
            return top - self.thick - into
        return top - d

    def split(self, run, k, single):
        """The pieces of a run inside tile k, shifted into that tile: lists of (x, y, d)."""
        if single:
            return [list(run.pts)]
        hi = -PITCH * k
        lo = -PITCH * (k + 1) if k < self.tiles - 1 else -1e9
        shift = PITCH * k
        pts = run.pts
        if len(pts) == 1:
            x, y, d = pts[0]
            return [[(x, y + shift, d)]] if lo <= y < hi else []
        pieces, cur = [], []
        for a, b in zip(pts, pts[1:]):
            segs = [(a, b)]
            for edge in (lo, hi):
                nxt = []
                for p, q in segs:
                    if (p[1] - edge) * (q[1] - edge) < 0:
                        t = (edge - p[1]) / (q[1] - p[1])
                        m = (p[0] + (q[0] - p[0]) * t, edge, p[2] + (q[2] - p[2]) * t)
                        nxt += [(p, m), (m, q)]
                    else:
                        nxt.append((p, q))
                segs = nxt
            for p, q in segs:
                ym = (p[1] + q[1]) / 2
                if lo <= ym < hi:
                    if cur and cur[-1] == p:
                        cur.append(q)
                    else:
                        if cur:
                            pieces.append(cur)
                        cur = [p, q]
                elif cur:
                    pieces.append(cur)
                    cur = []
        if cur:
            pieces.append(cur)
        return [[(x, y + shift, d) for x, y, d in pc] for pc in pieces]

    def emit_op(self, op, k, single, state, out):
        t = TOOLS[op.tool]
        F, P = t['feed'], t['plunge']
        pin = getattr(op, 'tile', None)
        if pin is not None and pin != k:
            return
        for run in op.runs:
            pieces = ([[(x, y + PITCH * k, d) for x, y, d in run.pts]] if pin is not None
                      else self.split(run, k, single))
            for piece in pieces:
                x0, y0, d0 = piece[0]
                ym0 = y0 + YOFF
                z0 = self.zmap(x0, ym0, d0)
                pos = state.get('pos')
                same = pos is not None and math.dist(pos[:2], (x0, y0)) < 1e-4
                if same and not run.retract and z0 <= pos[2] + 1e-6:
                    out.append('G1 Z%s F%d' % (fmt(z0), P))
                elif same:
                    out.append('G0 Z%s' % fmt(self.top(x0, ym0) + 1))
                    out.append('G1 Z%s F%d' % (fmt(z0), P))
                else:
                    if pos is not None:
                        out.append('G0 Z%d' % self.clear)
                    out.append('G0 X%s Y%s' % (fmt(x0), fmt(y0)))
                    out.append('G0 Z%s' % fmt(self.top(x0, ym0) + 1))
                    out.append('G1 Z%s F%d' % (fmt(z0), P))
                cur = (x0, y0, z0)
                for (xa, ya, da), (xb, yb, db) in zip(piece, piece[1:]):
                    L = math.hypot(xb - xa, yb - ya)
                    n = 1 if L < 1e-9 else max(1, math.ceil(L / SEG))
                    for i in range(1, n + 1):
                        s = i / n
                        x, y = xa + (xb - xa) * s, ya + (yb - ya) * s
                        d = db if (da > self.thick and db > self.thick) else da + (db - da) * s
                        z = self.zmap(x, y + YOFF, d)
                        f = P if (L < 1e-6 and z < cur[2]) else F
                        out.append('G1 X%s Y%s Z%s F%d' % (fmt(x), fmt(y), fmt(z), f))
                        cur = (x, y, z)
                state['pos'] = cur
                state['moves'] = state.get('moves', 0) + 1

    def pin_x(self, k):
        """Machine X of the pin the sheet goes on for the slide after tile k (0 = after tile 1).
        hx is one X for every slide, or one per slide (the standard sheet uses two pins)."""
        return self.hx[min(k, len(self.hx) - 1)] if isinstance(self.hx, (tuple, list)) else self.hx

    def hole_h(self, out, k=0):
        """Hole H for the next slide, with T1: helix, programmed 10.45, sheet + 1.5 deep."""
        xm, ym = self.pin_x(k), H_Y
        x, y = xm, ym - YOFF
        top = self.top(xm, ym)
        r = (H_PROG - TOOLS[1]['dia']) / 2
        depth = self.thick + H_EXTRA
        out += [_comment('HOLE H FOR THE NEXT SLIDE AT MACHINE X%s Y-1100' % fmt(xm)),
                'G0 Z%d' % self.clear, 'G0 X%s Y%s' % (fmt(x + r), fmt(y)), 'G0 Z%s' % fmt(top + 1),
                'G1 Z%s F%d' % (fmt(top), TOOLS[1]['plunge'])]
        turns = math.ceil(depth / HELIX_PITCH)
        nseg = 24
        for k in range(1, turns * nseg + 1):
            a = 2 * math.pi * k / nseg
            out.append('G1 X%s Y%s Z%s F1000' % (fmt(x + r * math.cos(a)), fmt(y + r * math.sin(a)),
                                                 fmt(top - depth * k / (turns * nseg))))
        for k in range(1, nseg + 1):
            a = 2 * math.pi * k / nseg
            out.append('G1 X%s Y%s F1000' % (fmt(x + r * math.cos(a)), fmt(y + r * math.sin(a))))
        out += ['G1 X%s Y%s F1000' % (fmt(x), fmt(y)), 'G0 Z%d' % self.clear]


def _comment(text):
    t = ''.join(c if c.isalnum() or c in ' .,:/+-_' else ' ' for c in text.upper())
    t = ' '.join(t.split())[:68]
    return '(%s)' % t


def write_files(ops, out_dir, stem, thick, material, mode, writer, label, single=False, sheet_note='',
                offcut=None):
    """Write the tile files (or one file for a flip run). Returns [(path, report)].
    offcut: (setup ops, final cut op, plan) for the offcut line, or None. On its tile the job
    first scribes the line and drills the screw holes, pauses (M0) for the screws, cuts the
    parts, and cuts the line through last. With one file per bit, the setup and the final
    cut are files of their own."""
    notes = [op.label for op in ops if op.tool is None]
    ops = [op for op in ops if op.tool is not None]
    setup, final, plan = offcut if offcut else ([], None, None)
    tools_used = []
    for op in ops:
        if op.tool not in tools_used:
            tools_used.append(op.tool)
    ntiles = 1 if single else writer.tiles
    used_tiles = [k for k in range(ntiles)
                  if any(writer.split(run, k, single) for op in ops for run in op.runs)]
    if plan:
        used_tiles.append(plan['tile'])
    last = max(used_tiles) if used_tiles else 0
    results = []
    groups = [tools_used] if mode == 'rip' else [[t] for t in tools_used]
    if plan and mode != 'rip':      # files of their own, run first and last on that tile
        groups = [['setup']] + groups + [['final']]

    def header(k, tools, extra=()):
        head = [_comment(f'{label} ' + ('' if single else f'TILE {k + 1} OF {last + 1}')),
                _comment('MADE BY CABINETS CNC_GCODE.PY - NO VCARVE - MM'),
                _comment(f'SHEET {thick:.2f} MM {material} - THROUGH CUTS {INTO} INTO SPOILBOARD'),
                _comment('G54 X0 AT FENCE - Y0 SHEET REAR EDGE ON TILE 1'),
                _comment('Z0 SHEET TOP AT MACHINE X-400 Y-575 '
                         + ('SET ON TILE 1' if mode == 'rip' else '- SET AGAIN AT EACH BIT CHANGE')),
                _comment('TOOLS ' + ' '.join(f'T{t}' for t in tools)),
                _comment(f'CLEARANCE Z{writer.clear}')]
        for t in tools:
            head.append(_comment(TOOLS[t]['name']))
        if sheet_note:
            head.append(_comment(sheet_note))
        if single:
            head.append(_comment('FLIP RUN - PART ON THE FENCE AND THE END STOP'))
        elif k == 0:
            head.append(_comment('TILE 1 - END STOP IN - SHEET ON STOP AND FENCE'))
        else:
            head += [_comment(f'END STOP OUT - SLIDE SHEET {PITCH:.0f} MM TO REAR'),
                     _comment('TIGHT TO FENCE - CLAMP - PIN THROUGH H'),
                     _comment('PIN HOLE AT MACHINE X%s Y-287' % fmt(writer.pin_x(k - 1)))]
        return head + [_comment(e) for e in extra]

    for k in range(last + 1):
        here = plan is not None and plan['tile'] == k
        for tools in groups:
            if tools == ['setup'] or tools == ['final']:
                if not here:
                    continue
                if tools == ['setup']:
                    t_ops, file_tools, tag = setup, [1], '_0_offcut_screws'
                else:
                    t_ops, file_tools, tag = [final], [final.tool], '_9_offcut_cut'
            else:
                t_ops, file_tools, tag = None, tools, ''
            name = stem + ('' if mode == 'rip' else f'_T{file_tools[0]}' if not tag else '') + \
                ('' if single else f'_tile{k + 1}') + tag + ('' if not tag else f'_T{file_tools[0]}') + '.nc'
            extra = []
            if tools == ['setup']:
                extra = ['RUN THIS FIRST ON THIS TILE - THEN PUT IN THE 4 SCREWS']
            elif tools == ['final']:
                extra = ['RUN THIS LAST - CUTS THE OFFCUT LINE THROUGH']
            elif here and mode == 'rip':
                extra = ['STARTS WITH THE OFFCUT LINE AND SCREW HOLES - THEN PAUSES']
            body = ['G21 G90 G17 G94 G54', 'M5', 'G53 G0 Z0']
            state = {}
            loaded = None

            def start_tool(t, cut):
                nonlocal loaded
                start_xy = next(l for l in cut if l.startswith('G0 X'))
                if mode == 'rip' and t != loaded:
                    body.extend([_comment(f'TOOL CHANGE TO T{t}'), f'M6 T{t}'])
                body.extend([start_xy, f'M3 S{RPM}', 'G4 P3', 'G0 Z%d' % writer.clear])
                loaded = t

            def run_ops(t, op_list):
                cut = []
                for op in op_list:
                    before = len(cut)
                    writer.emit_op(op, k, single, state, cut)
                    if len(cut) > before:
                        cut.insert(before, _comment(op.label))
                if not cut:
                    return False
                start_tool(t, cut)
                body.extend(cut)
                body.append('G0 Z%d' % writer.clear)
                state['pos'] = None
                return True

            if t_ops is not None:                       # offcut file of its own
                if not run_ops(file_tools[0], t_ops):
                    continue
                if tools == ['setup']:
                    body += ['M5', 'G53 G0 Z0', _comment('DONE - PUT IN THE 4 SCREWS BY THE LINE'),
                             _comment('THEN RUN THE PART FILES FOR THIS TILE')]
            else:
                if here and mode == 'rip' and setup:
                    run_ops(1, setup)
                    vp = (PITCH * k + plan['v']) / 2
                    body += ['M5', 'G53 G0 Z0',
                             'G0 X%s Y%s' % (fmt(-plan['offcut'][0] / 2), fmt(-vp + PITCH * k)),
                             _comment('PAUSE - PUT IN THE 4 SCREWS BY THE OFFCUT LINE'),
                             _comment('CLAMPS STAY FRONT AND BACK - THEN CYCLE START'), 'M0']
                for t in tools:
                    run_ops(t, [op for op in ops if op.tool == t])
                if here and mode == 'rip' and final is not None:
                    run_ops(final.tool, [final])
            out_tool = tools_used[-1] if tools_used else 1
            if (not single and k < last and t_ops is None
                    and (mode == 'rip' or tools == [out_tool])):
                if mode == 'rip' and loaded not in (1, 4):
                    body += [_comment('TOOL CHANGE TO T1 FOR HOLE H'), 'M6 T1',
                             'G0 X%s Y%s' % (fmt(writer.pin_x(k)), fmt(H_Y - YOFF)), f'M3 S{RPM}', 'G4 P3']
                writer.hole_h(body, k)
            body += ['G53 G0 Z0', 'M5', 'M30', '']
            if len(body) <= 4:
                continue
            path = os.path.join(out_dir, name)
            if t_ops is not None:
                head_tools = file_tools
            else:
                head_tools = ([1] if here and mode == 'rip' and setup and 1 not in tools else []) + list(tools)
            text = '\n'.join(header(k, head_tools, extra) + body)
            with open(path, 'w', newline='\n') as f:
                f.write(text)
            problems = notes + lint(text) + bounds(text, writer, k, single)
            results.append((path, problems))
    return results


# ---------------------------------------------------------------- checks
SAFE = set('ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789 .,:/+-_')


def lint(text):
    """The rules of tools/check_gcode.py (dave980/cnc-control-files)."""
    import re
    word = re.compile(r'([A-Z])\s*([-+]?\d*\.?\d+)')
    probs, feed = [], False
    for n, line in enumerate(text.split('\n'), 1):
        if any(ord(c) > 127 for c in line):
            probs.append(f'{n}: non-ASCII')
        if len(line) > 72:
            probs.append(f'{n}: longer than 72')
        code = line
        if '(' in line:
            if not (line.startswith('(') and line.endswith(')') and line.count('(') == 1 and line.count(')') == 1):
                probs.append(f'{n}: comment must be a line of its own')
            elif any(c not in SAFE for c in line[1:-1]):
                probs.append(f'{n}: character not allowed in a comment')
            continue
        if ';' in code:
            probs.append(f'{n}: ;')
        code = code.strip().upper()
        if not code:
            continue
        if word.sub('', code).replace(' ', ''):
            probs.append(f'{n}: not G-code: {code}')
        ws = word.findall(code)
        gs = {float(v) for k, v in ws if k == 'G'}
        if any(k == 'F' for k, _ in ws):
            feed = True
        if 53 in gs and not ({0, 1} & gs):
            probs.append(f'{n}: G53 without G0/G1')
        if {1, 2, 3} & gs and not feed:
            probs.append(f'{n}: G1 before a feed')
    return probs


def bounds(text, writer, k, single):
    """Every work move inside the machine's travel, and nothing cut too deep or near the end stop."""
    import re
    probs = []
    pos = [None, None, None]
    deepest = -(writer.thick + INTO) - 3.6        # height map spread plus margin
    for n, line in enumerate(text.split('\n'), 1):
        if line.startswith('(') or 'G53' in line:
            continue
        w = dict(re.findall(r'([XYZ])([-+]?\d*\.?\d+)', line))
        for i, a in enumerate('XYZ'):
            if a in w:
                pos[i] = float(w[a])
        x, y, z = pos
        if x is not None and not (X_MIN <= x <= 0):
            probs.append(f'{n}: X {x} outside 0 to -1220')
        if y is not None and not (Y_MIN <= y + YOFF <= 0):
            probs.append(f'{n}: machine Y {y + YOFF:.2f} outside 0 to -1200')
        if z is not None and (z < deepest or z > writer.clear + 0.01):
            probs.append(f'{n}: Z {z} outside {deepest:.1f} to {writer.clear}')
        if x is not None and z is not None and z < 0.3 and x + TOOLS[1]['dia'] / 2 > 0.01:
            probs.append(f'{n}: the bit would cut into the fence at X {x}')
        if single and y is not None and z is not None and z < 0.3 and y + TOOLS[1]['dia'] / 2 > 0.01:
            probs.append(f'{n}: the bit would cut toward the end stop at Y {y}')
        if (k == 0 and not single and x is not None and y is not None and z is not None and z < 0
                and math.hypot(x - STOP[0], y + YOFF - STOP[1]) < STOP[2] + 3.175 + 1):
            probs.append(f'{n}: cut at the end stop')
    return probs[:20]
