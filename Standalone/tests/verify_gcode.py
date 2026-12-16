"""
Check the generated tile files against the DXF drawing of the same sheet, by
simulating the cut.

Every G1 move of every tile is put back at its place on the sheet (Y less the
tile shift), turned into a depth below the local sheet top (the files follow the
spoilboard height map), and swept with the bit's shape on a 0.5 mm grid. Then,
part by part, from the DXF:
  - outline: just outside each part the cut must go right through (tabs aside);
  - inside each part nothing may be cut deeper than a drawn hole, countersink or
    pocket allows (0.3 mm tolerance, 0.6 mm round each feature's edge);
  - every hole, countersink and pocket must be cut to its depth.

python verify_gcode.py EXPORT_FOLDER [sheet_stem ...]     needs numpy and matplotlib
"""
import math
import os
import re
import sys

import numpy as np
from matplotlib.path import Path

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(HERE)), 'Fusion', 'CabinetExport'))
import cnc_gcode as G  # noqa: E402

RES = 0.5               # mm grid


def read_dxf(path):
    """{'polys': [(layer, [(x, y)])], 'circles': [(layer, x, y, r)]} from the export's DXF."""
    lines = [l.strip() for l in open(path)]
    pairs = list(zip(lines[0::2], lines[1::2]))
    polys, circles = [], []
    i = 0
    while i < len(pairs):
        code, val = pairs[i]
        if code == '0' and val == 'POLYLINE':
            layer, pts = None, []
            i += 1
            while not (pairs[i][0] == '0' and pairs[i][1] in ('VERTEX', 'SEQEND')):
                if pairs[i][0] == '8':
                    layer = pairs[i][1]
                i += 1
            while pairs[i][1] == 'VERTEX':
                i += 1
                v = {}
                while pairs[i][0] != '0':
                    v[pairs[i][0]] = pairs[i][1]
                    i += 1
                pts.append((float(v['10']), float(v['20'])))
            polys.append((layer, pts))
        elif code == '0' and val == 'CIRCLE':
            v = {}
            i += 1
            while pairs[i][0] != '0':
                v[pairs[i][0]] = pairs[i][1]
                i += 1
            circles.append((v['8'], float(v['10']), float(v['20']), float(v['40'])))
            continue
        i += 1
    return polys, circles


def read_tiles(folder, stem):
    """[(tool, (x, y, z), (x, y, z), tile)] for every G1 move, in sheet (design) coordinates."""
    moves = []
    files = sorted(f for f in os.listdir(folder) if f.endswith('.nc') and (f == stem + '.nc' or f.startswith(stem + '_')))
    for fn in files:
        m = re.search(r'_tile(\d)', fn)
        k = int(m.group(1)) - 1 if m else 0
        mt = re.search(r'_T(\d)', fn)
        tool = int(mt.group(1)) if mt else None
        pos = [0.0, 0.0, 50.0]
        mode = 0
        for line in open(os.path.join(folder, fn)):
            line = line.strip()
            if not line or line.startswith('('):
                continue
            mt6 = re.match(r'M6 T(\d)', line)
            if mt6:
                tool = int(mt6.group(1))
                continue
            if 'G53' in line:
                continue
            g = re.findall(r'G(\d+)', line)
            if '0' in g:
                mode = 0
            if '1' in g:
                mode = 1
            w = dict(re.findall(r'([XYZ])([-+]?\d*\.?\d+)', line))
            if not w:
                continue
            new = [float(w.get(a, pos[n])) for n, a in enumerate('XYZ')]
            if mode == 1:
                moves.append((tool, tuple(pos), tuple(new), k))
            pos = new
    return moves, files


def simulate(moves, thick, surf, width, length):
    sref = surf.z(*G.REF)
    nx, ny = int(width / RES) + 1, int(length / RES) + 1
    depth = np.zeros((ny, nx), np.float32)      # cut depth below the sheet top, mm
    discs = {}

    def stamp(tool, x, y, d):
        D = G.TOOLS[tool]['dia']
        key = (tool, round(d, 1) if tool == 5 else 0)
        if key not in discs:
            r = (min(D / 2, d) if tool == 5 else D / 2) / RES
            n = int(math.ceil(r))
            yy, xx = np.mgrid[-n:n + 1, -n:n + 1]
            rho = np.hypot(xx, yy)
            mask = rho <= r + 1e-9
            off = (rho * RES) if tool == 5 else np.zeros_like(rho)    # 90 deg V: shallower by the distance out
            discs[key] = (yy[mask], xx[mask], off[mask].astype(np.float32))
        dy, dx, off = discs[key]
        cx, cy = int(round(-x / RES)), int(round(-y / RES))
        ix, iy = cx + dx, cy + dy
        ok = (ix >= 0) & (ix < nx) & (iy >= 0) & (iy < ny)
        np.maximum.at(depth, (iy[ok], ix[ok]), d - off[ok])

    for tool, a, b, k in moves:
        L = math.hypot(b[0] - a[0], b[1] - a[1])
        n = max(1, int(math.ceil(L / (RES * 0.8))))
        for i in range(n + 1):
            t = i / n
            x, y, z = (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t, a[2] + (b[2] - a[2]) * t)
            top = surf.z(x, y + G.YOFF) - sref                   # where the sheet sits in this tile
            d = top - z
            if d > 0.01:
                stamp(tool, x, y - G.PITCH * k, d)
    return depth


def grid_mask(depth, ring):
    ny, nx = depth.shape
    xs = [-p[0] / RES for p in ring]
    ys = [-p[1] / RES for p in ring]
    x0, x1 = max(0, int(min(xs)) - 2), min(nx, int(max(xs)) + 3)
    y0, y1 = max(0, int(min(ys)) - 2), min(ny, int(max(ys)) + 3)
    yy, xx = np.mgrid[y0:y1, x0:x1]
    m = Path(list(zip(xs, ys))).contains_points(np.c_[xx.ravel(), yy.ravel()]).reshape(xx.shape)
    full = np.zeros_like(depth, bool)
    full[y0:y1, x0:x1] = m
    return full


def offset_ring(ring, d):
    """Grow (d > 0) or shrink (d < 0) a ring."""
    return G.offset_out(ring, d)


def check_sheet(folder, stem, surf):
    polys, circles = read_dxf(os.path.join(folder, stem + '.dxf'))
    moves, files = read_tiles(folder, stem)
    edge = [p for l, p in polys if l == 'SHEET_EDGE'][0]
    width, length = -min(p[0] for p in edge), -min(p[1] for p in edge)
    thick = float(re.search(r'sheet_(\d+\.\d)mm', stem).group(1))
    head = open(os.path.join(folder, files[0])).read(600)
    thick = float(re.search(r'SHEET (\d+\.\d+) MM', head).group(1))
    depth = simulate(moves, thick, surf, width, length)
    feats = []        # (mask of the feature, depth expected, label)
    allowed = np.zeros_like(depth)
    for l, x, y, r in circles:
        if l.startswith('HOLE_D') or l.startswith('CSK90'):
            m = re.match(r'(HOLE|CSK90)_D([\d.]+)_(THRU|Z([\d.]+))', l)
            dd = thick + 1.0 if m.group(3) == 'THRU' else float(m.group(4))     # through may go into the board
            cx, cy = int(round(-x / RES)), int(round(-y / RES))
            n = int(r / RES) + 3
            yy, xx = np.mgrid[cy - n:cy + n + 1, cx - n:cx + n + 1]
            rho = np.hypot(xx - cx, yy - cy) * RES
            ok = (yy >= 0) & (yy < depth.shape[0]) & (xx >= 0) & (xx < depth.shape[1])
            if m.group(1) == 'CSK90':                     # 90 deg cone, r across at the face
                exp = np.where(rho <= r + 1.0, (r - rho) + 1.0, 0)
                inner = rho <= r - 0.7
                need = (r - rho) - 0.5
            else:
                exp = np.where(rho <= r + 1.0, dd, 0)
                inner = rho <= r - 0.5
                need = np.full(rho.shape, min(dd, thick))
            np.maximum.at(allowed, (yy[ok], xx[ok]), exp[ok].astype(np.float32))
            feats.append((yy[ok & inner], xx[ok & inner], need[ok & inner], l))
    for l, pts in polys:
        if l.startswith('POCKET_Z'):
            dd = float(l[8:])
            outer = grid_mask(depth, offset_ring(pts, 0.6))
            allowed = np.where(outer, np.maximum(allowed, dd), allowed)
            inner = grid_mask(depth, offset_ring(pts, -0.6))
            iy, ix = np.nonzero(inner)
            feats.append((iy, ix, np.full(iy.shape, dd), l))
    # holes and csks reach through the cut of a hole below them
    report, worst = [], 0.0
    outlines = [pts for l, pts in polys if l == 'PROFILE_THRU']
    for ring in outlines:
        inside = grid_mask(depth, offset_ring(ring, -0.6))
        over = np.where(inside, depth - allowed, 0)
        n_over = int((over > 0.3).sum())
        worst = max(worst, float(over.max()))
        ring_out = grid_mask(depth, offset_ring(ring, 1.5)) & ~grid_mask(depth, offset_ring(ring, 0.5))
        vals = depth[ring_out]
        # through, or a holding tab (left TAB_H thick): anything shallower is a real gap
        frac = float((vals >= thick - G.TAB_H - 0.3).mean()) if vals.size else 0
        if n_over:
            ys, xs = np.nonzero(inside & (over > 0.3))
            report.append(f'  OVERCUT {n_over} cells, worst {over.max():.2f} mm near X {-xs[0] * RES:.0f} '
                          f'Y {-ys[0] * RES:.0f}')
        if frac < 0.97:
            report.append(f'  outline near X {ring[0][0]:.0f} Y {ring[0][1]:.0f}: only {frac:.0%} cut through')
    short = 0
    for iy, ix, need, l in feats:
        got = depth[iy, ix]
        miss = got < need - 0.3
        if miss.sum() > (16 if l.startswith('POCKET') else 4):   # square corners a round bit can't reach
            short += 1
            report.append(f'  {l} near X {-ix[0] * RES:.0f} Y {-iy[0] * RES:.0f}: {int(miss.sum())} cells short, '
                          f'cut {got.min():.2f} of {need.max():.2f}')
    summary = (f'{stem}: {len(files)} files, {len(moves)} cut moves, {len(outlines)} parts, {len(feats)} features, '
               f'worst overcut {max(worst, 0):.2f} mm, {short} features short')
    return summary, report, depth


def check_flip(folder, stem):
    """A flip run: one file (or one per bit), Z0 on the part top, no height map."""
    polys, circles = read_dxf(os.path.join(folder, stem + '.dxf'))
    moves, files = read_tiles(folder, stem)
    if not files:
        return f'{stem}: NO G-CODE FILE', [f'  {stem}: missing'], None
    head = open(os.path.join(folder, files[0])).read(600)
    thick = float(re.search(r'SHEET (\d+\.\d+) MM', head).group(1))
    ring = [p for l, p in polys if l == 'OUTLINE_REF'][0]
    xs, ys = [p[0] for p in ring], [p[1] for p in ring]
    # shift so the part sits in the grid (DXF Y can be positive here)
    ox, oy = max(xs) + 5, max(ys) + 5
    mv = [(t, (a[0] - ox, a[1] - oy, a[2]), (b[0] - ox, b[1] - oy, b[2]), 0) for t, a, b, k in moves]

    class Zero:
        def z(self, x, y):
            return 0.0
    depth = simulate(mv, thick, Zero(), ox - min(xs) + 10, oy - min(ys) + 10)
    shift = lambda pts: [(x - ox, y - oy) for x, y in pts]
    circles = [(l, x - ox, y - oy, r) for l, x, y, r in circles]
    polys = [(l, shift(p)) for l, p in polys]
    allowed = np.zeros_like(depth)
    feats = []
    for l, x, y, r in circles:
        m = re.match(r'(HOLE|CSK90)_D([\d.]+)_(THRU|Z([\d.]+))', l)
        if not m:
            continue
        dd = thick + 1.0 if m.group(3) == 'THRU' else float(m.group(4))
        cx, cy = int(round(-x / RES)), int(round(-y / RES))
        n = int(r / RES) + 3
        yy, xx = np.mgrid[cy - n:cy + n + 1, cx - n:cx + n + 1]
        rho = np.hypot(xx - cx, yy - cy) * RES
        ok = (yy >= 0) & (yy < depth.shape[0]) & (xx >= 0) & (xx < depth.shape[1])
        if m.group(1) == 'CSK90':
            exp, inner, need = np.where(rho <= r + 1.0, (r - rho) + 1.0, 0), rho <= r - 0.7, (r - rho) - 0.5
        else:
            exp, inner, need = np.where(rho <= r + 1.0, dd, 0), rho <= r - 0.5, np.full(rho.shape, min(dd, thick))
        np.maximum.at(allowed, (yy[ok], xx[ok]), exp[ok].astype(np.float32))
        feats.append((yy[ok & inner], xx[ok & inner], need[ok & inner], l))
    for l, pts in polys:
        if l.startswith('POCKET_Z'):
            dd = float(l[8:])
            allowed = np.where(grid_mask(depth, offset_ring(pts, 1.0)), np.maximum(allowed, dd), allowed)
            iy, ix = np.nonzero(grid_mask(depth, offset_ring(pts, -0.6)))
            feats.append((iy, ix, np.full(iy.shape, dd), l))
    ring = [p for l, p in polys if l == 'OUTLINE_REF'][0]
    inside = grid_mask(depth, offset_ring(ring, -0.6))
    over = np.where(inside, depth - allowed, 0)
    rep = []
    if (over > 0.3).sum():
        rep.append(f'  OVERCUT {(over > 0.3).sum()} cells, worst {over.max():.2f}')
    outside = ~grid_mask(depth, offset_ring(ring, 0.5)) & (depth > 0.3)
    if outside.sum():
        rep.append(f'  cut outside the part: {int(outside.sum())} cells')
    short = 0
    for iy, ix, need, l in feats:
        if (depth[iy, ix] < need - 0.3).sum() > (16 if l.startswith('POCKET') else 4):
            short += 1
            rep.append(f'  {l}: short')
    return (f'{stem}: {len(files)} files, {len(moves)} cut moves, {len(feats)} features, '
            f'worst overcut {max(0, float(over.max())):.2f} mm, {short} short'), rep, depth


if __name__ == '__main__':
    folder = sys.argv[1]
    surf = G.Surface(os.path.join(os.path.dirname(G.__file__), 'data', 'spoilboard_heightmap.csv'))
    stems = sys.argv[2:] or sorted({f[:-4] for f in os.listdir(folder) if f.startswith('sheet_') and f.endswith('.dxf')})
    bad = 0
    for st in sorted({f[:-4] for f in os.listdir(folder) if f.startswith('flip_') and f.endswith('.dxf')}):
        s, rep, _ = check_flip(folder, st)
        print(s)
        for r in rep[:8]:
            print(r)
        bad += len(rep)
    for st in stems:
        s, rep, _ = check_sheet(folder, st, surf)
        print(s)
        for r in rep[:15]:
            print(r)
        bad += len(rep)
    print('OK' if not bad else f'{bad} problems')
