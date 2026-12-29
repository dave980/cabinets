"""
Sheet layout and DXF writing for the cabinet CNC export.

Pure Python (no Fusion), so it can be tested on its own. CabinetExport.py reads
the panels out of the Fusion design and hands them here as Part objects.

Coordinates
-----------
Everything here is in millimetres.

Part-local:  x across the part, y along it, origin at one corner, seen from
             above the face that will be up on the machine.
Sheet:       u = distance from the fence (machine X0), v = distance from the
             sheet's rear edge (work Y0). Written to the DXF as X = -u, Y = -v,
             which matches the VCarve job datum at the top-right corner.

The machine rules come from docs/machine-reference.md and docs/bit-catalogue.md
in dave980/cnc-control-files (read 2026-12-13):
  - 19.1 mm between parts (1/4" bit cutting outside the line);
  - tile seams at sheet Y -813 and -1626: no detail within 10 mm of a seam,
    plain straight edges may cross;
  - hole H for the tiling pin, and insert R under it, kept clear;
  - bed X 0 to -1220, Y travel 1200 (flip-run parts must fit without tiling).
"""
import math

GAP = 19.1                  # mm between parts
EDGE_MARGIN = 12.7          # mm from the sheet edges to a part's outline
SEAMS = (813.0, 1626.0)     # sheet v of the tile seams
SEAM_CLEAR = 10.0           # details at least this far from a seam
HOLE_SEAM_CLEAR = 1.5       # a hole or countersink is drilled whole, in one tile: it only has to stay off the seam
BAND_MIN = 60.0             # a straight pocket longer than this (a dado or rabbet) may cross a seam;
                            # only its ends must clear it, like a plain straight edge
EDGE_RUNOUT = 3.0           # pockets that run out of a part's edge are drawn this far past it
PIN_U = 25.8                # pin (insert R) distance from the fence
# Hole H is drilled at machine Y -1100 (sheet v 1085.5) at the end of tile 1, and
# again one tile later (sheet v 1898.5): those spots must be waste, clear of parts.
H_V = (1085.5, 1898.5)
H_HALF = 25.0               # mm half-size of the square kept clear round each H
# Insert R (brass) sits under sheet v 272.5, 1085.5 and 1898.5 as the sheet moves.
# A part may cover it, but no through cut (outline) within 15 mm + the bit radius.
R_V = (272.5, 1085.5, 1898.5)
R_CLEAR = 18.2
FLIP_MAX_V = 1185.0         # a flip-run part must fit Y travel without tiling
BED_U = 1220.0
GRAIN_WORDS = ('side', 'door', 'front', 'back', 'blind', 'panel')


class Feature:
    """One machining feature on a part, in part-local mm.

    kind: 'hole' (dia, depth or None for through), 'csk' (dia at the face, depth),
          'pocket' (poly = closed list of (x, y, bulge), depth)
    """

    def __init__(self, kind, depth=None, x=0.0, y=0.0, dia=0.0, poly=None):
        self.kind, self.depth, self.x, self.y, self.dia, self.poly = kind, depth, x, y, dia, poly

    def layer(self, thick):
        if self.kind == 'hole':
            if self.depth is None or self.depth >= thick - 0.05:
                return f'HOLE_D{self.dia:.1f}_THRU'
            return f'HOLE_D{self.dia:.1f}_Z{self.depth:.1f}'
        if self.kind == 'csk':
            return f'CSK90_D{self.dia:.1f}_Z{self.depth:.1f}'
        return f'POCKET_Z{self.depth:.2f}'

    def is_band(self):
        """A straight-sided rectangular pocket (dado, rabbet, groove)."""
        if self.kind != 'pocket' or len(self.poly) != 4 or any(abs(p[2]) > 1e-9 for p in self.poly):
            return False
        xs = sorted({round(p[0], 2) for p in self.poly})
        ys = sorted({round(p[1], 2) for p in self.poly})
        return len(xs) == 2 and len(ys) == 2

    def extent(self):
        """(xmin, ymin, xmax, ymax) in part-local mm."""
        if self.kind == 'pocket':
            xs = [p[0] for p in self.poly]
            ys = [p[1] for p in self.poly]
            return min(xs), min(ys), max(xs), max(ys)
        r = self.dia / 2
        return self.x - r, self.y - r, self.x + r, self.y + r


def run_out(poly, w, h, d=EDGE_RUNOUT, tol=0.05):
    """Push pocket vertices that lie on the part's bounding edges d mm outward,
    so a pocket that runs out of an edge is cut cleanly through it."""
    out = []
    for x, y, b in poly:
        x = x - d if abs(x) < tol else x + d if abs(x - w) < tol else x
        y = y - d if abs(y) < tol else y + d if abs(y - h) < tol else y
        out.append((x, y, b))
    return out


class Part:
    """A flat panel. outline: closed list of (x, y, bulge) in part-local mm,
    seen from the up face. up / down: features opening on each face; through
    holes are in `up`. pilots: edge holes the CNC can't drill."""

    def __init__(self, name, thick, w, h, outline, up, down, pilots=0):
        self.name, self.thick, self.w, self.h = name, thick, w, h
        self.outline, self.up, self.down, self.pilots = outline, up, down, pilots
        self.grain = any(k in name.lower() for k in GRAIN_WORDS)

    def area(self):
        return self.w * self.h


# ---------------------------------------------------------------- transforms

def _rot(x, y, w, h, rot):
    """Part-local point to placed offset for rotation 0, 90, 180 or 270 (counter-clockwise
    seen from above, in u/v terms). The general layout uses 0 and 90; the standard sheet
    turns sides 180 and 270 to put their back edges on the factory edges."""
    if rot == 0:
        return x, y
    if rot == 90:
        return h - y, x
    if rot == 180:
        return w - x, h - y
    return y, w - x


def _size(p, rot):
    return (p.w, p.h) if rot in (0, 180) else (p.h, p.w)


class Placement:
    def __init__(self, part, sheet, u, v, rot):
        self.part, self.sheet, self.u, self.v, self.rot = part, sheet, u, v, rot

    def size(self):
        return _size(self.part, self.rot)

    def to_sheet(self, x, y):
        a, b = _rot(x, y, self.part.w, self.part.h, self.rot)
        return self.u + a, self.v + b

    def rect(self):
        w, h = self.size()
        return self.u, self.v, self.u + w, self.v + h


# ---------------------------------------------------------------- layout rules

def _details_v(part, rot, v0):
    """Sheet-v intervals of everything that must stay clear of a tile seam:
    each feature, each outline vertex and each curved outline segment."""
    out = []
    for f in part.up:
        x0, y0, x1, y1 = f.extent()
        pts = [_rot(x0, y0, part.w, part.h, rot), _rot(x1, y1, part.w, part.h, rot)]
        a, b = v0 + min(p[1] for p in pts), v0 + max(p[1] for p in pts)
        if f.is_band() and b - a > BAND_MIN:
            out += [(a, a, SEAM_CLEAR), (b, b, SEAM_CLEAR)]   # long straight dado/rabbet: only the ends count
        else:
            out.append((a, b, HOLE_SEAM_CLEAR if f.kind in ('hole', 'csk') else SEAM_CLEAR))
    n = len(part.outline)
    for i, (x, y, bulge) in enumerate(part.outline):
        a = v0 + _rot(x, y, part.w, part.h, rot)[1]
        out.append((a, a, SEAM_CLEAR))
        if abs(bulge) > 1e-9:
            x2, y2, _ = part.outline[(i + 1) % n]
            b = v0 + _rot(x2, y2, part.w, part.h, rot)[1]
            out.append((min(a, b) - 1, max(a, b) + 1, SEAM_CLEAR))
    return out


def seam_ok(part, rot, v0):
    for s in SEAMS:
        for a, b, clear in _details_v(part, rot, v0):
            if not (b < s - clear or a > s + clear):
                return False
    return True


def _overlap(a, b, gap=0.0):
    return not (a[2] + gap <= b[0] or b[2] + gap <= a[0] or a[3] + gap <= b[1] or b[3] + gap <= a[1])


def keepouts():
    return [(PIN_U - H_HALF, v - H_HALF, PIN_U + H_HALF, v + H_HALF) for v in H_V]


def clear_of_insert(r):
    """True if no edge of rectangle r passes within R_CLEAR of insert R."""
    for v in R_V:
        outside = (PIN_U < r[0] - R_CLEAR or PIN_U > r[2] + R_CLEAR or v < r[1] - R_CLEAR or v > r[3] + R_CLEAR)
        inside = (r[0] + R_CLEAR < PIN_U < r[2] - R_CLEAR and r[1] + R_CLEAR < v < r[3] - R_CLEAR)
        if not (outside or inside):
            return False
    return True


ORDERS = (lambda p: (-p.area(), p.name),
          lambda p: (-max(p.w, p.h), p.name),
          lambda p: (-min(p.w, p.h), p.name),
          lambda p: (not p.grain, -p.area(), p.name))


def layout(parts, sheet_w, sheet_l):
    """Try a few part orders and keep the one that uses the fewest sheets
    (then the least length on the last sheet)."""
    best = None
    for order in ORDERS:
        pl, n, prob = _layout(parts, sheet_w, sheet_l, order)
        last = max((q.rect()[3] for q in pl if q.sheet == n - 1), default=0)
        score = (len(prob), n, last)
        if best is None or score < best[0]:
            best = (score, pl, n, prob)
    return best[1], best[2], best[3]


def _layout(parts, sheet_w, sheet_l, order):
    """Place every part on as few sheets as it takes. Returns (placements, sheets, problems)."""
    problems = []
    todo = sorted(parts, key=order)
    sheets = []          # list of lists of Placement
    placements = []
    umax, vmax = sheet_w - EDGE_MARGIN, sheet_l - EDGE_MARGIN
    kos = keepouts()

    def fits(sheet, part, rot, u, v):
        w, h = _size(part, rot)
        r = (u, v, u + w, v + h)
        if r[0] < EDGE_MARGIN - 1e-6 or r[1] < EDGE_MARGIN - 1e-6 or r[2] > umax + 1e-6 or r[3] > vmax + 1e-6:
            return False
        if any(_overlap(r, k) for k in kos) or not clear_of_insert(r):
            return False
        if any(_overlap(r, q.rect(), GAP - 1e-6) for q in sheet):
            return False
        return True

    def try_sheet(sheet, idx, part):
        us = {EDGE_MARGIN, PIN_U + R_CLEAR + 0.1} | {q.rect()[2] + GAP for q in sheet} | {k[2] + GAP for k in kos}
        vs = {EDGE_MARGIN} | {q.rect()[3] + GAP for q in sheet} | {k[3] + GAP for k in kos} | \
            {v + R_CLEAR + 0.1 for v in R_V}
        rots = (0,) if part.grain and part.h >= part.w else (90,) if part.grain else (0, 90)
        for v in sorted(vs):
            for u in sorted(us):
                for rot in rots:
                    if not fits(sheet, part, rot, u, v):
                        continue
                    # nudge toward the front until no detail sits on a seam
                    for k in range(0, 200):
                        vv = v + k * 1.0
                        if not fits(sheet, part, rot, u, vv):
                            break
                        if seam_ok(part, rot, vv):
                            return Placement(part, idx, u, vv, rot)
        return None

    for part in todo:
        if min(part.w, part.h) > sheet_w - 2 * EDGE_MARGIN or max(part.w, part.h) > sheet_l - 2 * EDGE_MARGIN:
            problems.append(f'{part.name} ({part.w:.0f} x {part.h:.0f} mm) is bigger than the sheet')
            continue
        pl = None
        for i, s in enumerate(sheets):
            pl = try_sheet(s, i, part)
            if pl:
                break
        if pl is None:
            sheets.append([])
            pl = try_sheet(sheets[-1], len(sheets) - 1, part)
        if pl is None:
            problems.append(f'{part.name}: no place on a sheet keeps its details off the tile seams')
            continue
        sheets[pl.sheet].append(pl)
        placements.append(pl)
    return placements, len(sheets), problems


# ---------------------------------------------------------------- DXF (R12)

class Dxf:
    def __init__(self):
        self.out = []

    def _g(self, code, value):
        if isinstance(value, float):
            value = f'{value:.4f}'
        self.out.append(f'{code}\n{value}\n')

    def poly(self, layer, pts):
        """Closed polyline; pts = [(X, Y, bulge)] in DXF coordinates."""
        g = self._g
        g(0, 'POLYLINE'); g(8, layer); g(66, 1); g(70, 1); g(10, 0.0); g(20, 0.0); g(30, 0.0)
        for x, y, b in pts:
            g(0, 'VERTEX'); g(8, layer); g(10, float(x)); g(20, float(y)); g(30, 0.0)
            if abs(b) > 1e-9:
                g(42, float(b))
        g(0, 'SEQEND'); g(8, layer)

    def circle(self, layer, x, y, r):
        g = self._g
        g(0, 'CIRCLE'); g(8, layer); g(10, float(x)); g(20, float(y)); g(30, 0.0); g(40, float(r))

    def text(self, layer, x, y, height, s):
        g = self._g
        g(0, 'TEXT'); g(8, layer); g(10, float(x)); g(20, float(y)); g(30, 0.0); g(40, float(height)); g(1, s)

    def save(self, path):
        with open(path, 'w', newline='\n') as f:
            f.write('0\nSECTION\n2\nHEADER\n9\n$ACADVER\n1\nAC1009\n0\nENDSEC\n')
            f.write('0\nSECTION\n2\nENTITIES\n')
            f.write(''.join(self.out))
            f.write('0\nENDSEC\n0\nEOF\n')


def _placed_poly(pl, poly):
    """Part-local polyline -> DXF points for a placement. Rotation keeps the
    turning direction, so bulges carry over unchanged."""
    out = []
    for x, y, b in poly:
        u, v = pl.to_sheet(x, y)
        out.append((-u, -v, b))
    return out


# ---------------------------------------------------------------- offcut line
# Every sheet whose parts leave a useful length free gets a straight cut across the
# sheet just past the last part, so that length comes away as one clean offcut
# (Dave's rule since the Santa tray boards, Dec 2026). The job scribes the line
# 2 mm deep and drills 4 screw holes beside it, pauses for the screws, cuts the
# parts, and cuts the line through last.
BIT_R = 3.175               # 1/4" bit
SCRAP_STOCK = 6.35          # stock between the parts' toolpaths and the line (1/4" rule)
SCRAP_MIN = 150.0           # mm of sheet past the line worth keeping as an offcut
CBORE_R = 5.0               # screw hole counterbore radius (10 mm)
SCREW_CLEAR = 9.8           # stock from a counterbore to the nearest cut
PITCH = 813.0
R_U = 25.25                 # insert R, sheet u (machine X -25.25)


def _dist_rect(u, v, r):
    du = max(r[0] - u, 0.0, u - r[2])
    dv = max(r[1] - v, 0.0, v - r[3])
    return math.hypot(du, dv)


def offcut_plan(placements, sheet_w, sheet_l, tiles=3):
    """(plan, note). plan: dict(v = line centre in sheet v, tile = tile index it is cut on,
    holes = [(u, v)], offcut = (width, length) in mm, note), or None if too little is left."""
    if not placements:
        return None, ''
    vmax = max(q.rect()[3] for q in placements)
    v_c = float(math.ceil(vmax + 3 * BIT_R + SCRAP_STOCK))
    left = sheet_l - v_c - BIT_R
    if left < SCRAP_MIN:
        return None, f'no offcut line: only {left:.0f} mm of sheet is left past the parts'
    k = min(tiles - 1, int((vmax + 2 * BIT_R) // PITCH))
    rects = [(r[0] - 2 * BIT_R, r[1] - 2 * BIT_R, r[2] + 2 * BIT_R, r[3] + 2 * BIT_R)
             for r in (q.rect() for q in placements)]
    need = CBORE_R + SCREW_CLEAR
    avoid = [(R_U, 272.52 + PITCH * k)] + [(PIN_U, v) for v in H_V[:k]]

    def ok(u, v):
        if not (20 <= u <= sheet_w - 20 and 20 <= v <= sheet_l - 20):
            return False
        if not (PITCH * k + 10 <= v <= PITCH * k + 1170):      # reachable on this tile
            return False
        if abs(v - v_c) < BIT_R + need:
            return False
        if any(math.hypot(u - a, v - b) < 25 for a, b in avoid):
            return False
        return all(_dist_rect(u, v, r) >= need for r in rects)

    holes, notes = [], []
    for side, vs in (('parts', [v_c - BIT_R - need - 0.5 - 2 * i for i in range(150)]),
                     ('offcut', [v_c + BIT_R + need + 7 + 2 * i for i in range(40)])):
        for target, step in ((45.0, 5.0), (sheet_w - 45.0, -5.0)):
            spot = None
            for v in vs:
                for j in range(80):
                    u = target + step * j
                    if ok(u, v):
                        spot = (u, v)
                        break
                if spot:
                    break
            if spot:
                holes.append(spot)
            else:
                notes.append(f'no clear spot for a screw on the {side} side near X -{target:.0f} - clamp there')
    plan = dict(v=v_c, tile=k, holes=holes, offcut=(sheet_w, left),
                note='; '.join(notes))
    return plan, plan['note']


def write_sheet(path, placements, sheet_w, sheet_l, plan=None):
    d = Dxf()
    d.poly('SHEET_EDGE', [(0, 0, 0), (-sheet_w, 0, 0), (-sheet_w, -sheet_l, 0), (0, -sheet_l, 0)])
    for s in SEAMS:
        if s < sheet_l:
            d.poly('TILE_SEAM', [(0, -s, 0), (-sheet_w, -s, 0), (-sheet_w, -s - 0.01, 0), (0, -s - 0.01, 0)])
    for v in R_V:
        d.circle('INSERT_R', -PIN_U, -v, 15.0)
    for k in keepouts():
        d.poly('KEEP_CLEAR', [(-k[0], -k[1], 0), (-k[2], -k[1], 0), (-k[2], -k[3], 0), (-k[0], -k[3], 0)])
    for pl in placements:
        p = pl.part
        d.poly('PROFILE_THRU', _placed_poly(pl, p.outline))
        for f in p.up:
            if f.kind == 'pocket':
                d.poly(f.layer(p.thick), _placed_poly(pl, f.poly))
            else:
                u, v = pl.to_sheet(f.x, f.y)
                d.circle(f.layer(p.thick), -u, -v, f.dia / 2)
        w, h = pl.size()
        tag = p.name + (' (FLIP)' if p.down else '')
        d.text('LABEL', -(pl.u + w - 10), -(pl.v + 30), 12, tag)
    if plan:
        v = plan['v']
        d.poly('OFFCUT_LINE', [(0, -v, 0), (-sheet_w, -v, 0), (-sheet_w, -v - 0.01, 0), (0, -v - 0.01, 0)])
        for u, hv in plan['holes']:
            d.circle('SCREW_HOLE_6.35_CB10X5', -u, -hv, 3.175)
        w, ln = plan['offcut']
        d.text('LABEL', -(sheet_w - 10), -(v + 60), 14, f'OFFCUT {w:.0f} x {ln:.0f} MM - KEEP')
    d.save(path)


def write_flip(path, part, rot):
    """Second run for one part: turned over on its long edge, set against the
    fence (X0) and the end stop (sheet Y0). Only the face-down features."""
    w, h = _size(part, rot)
    pl = Placement(part, 0, 0.0, 0.0, rot)
    # the part is turned over its long (v) edge, so u mirrors across the placed width
    d = Dxf()
    outline = _placed_poly(pl, part.outline)
    d.poly('OUTLINE_REF', [(-(w + x), y, -b) for x, y, b in outline])
    for f in part.down:
        if f.kind == 'pocket':
            pts = _placed_poly(pl, f.poly)
            d.poly(f.layer(part.thick), [(-(w + x), y, -b) for x, y, b in pts])
        else:
            u, v = pl.to_sheet(f.x, f.y)
            d.circle(f.layer(part.thick), -(w - u), -v, f.dia / 2)
    d.text('LABEL', -(w - 10), -30, 12, part.name + ' face down side')
    d.save(path)
    return w, h


def bbox_ok_for_flip(part, rot):
    w, h = _size(part, rot)
    return h <= FLIP_MAX_V and w <= BED_U
