"""
Flat parts from the stand-in Fusion record (fakeadsk), for the CNC export.

read_design(design, prefix) returns the same (parts, notes) as
CabinetExport.read_design does from a real Fusion design: cnc_layout.Part
objects with the outline, face features (holes, countersinks, pockets) on the
up and down faces, and the count of edge holes the CNC can't drill.

Each body is a base prism minus cut prisms (see fakeadsk/adsk/fusion.py). For a
flat panel the thin axis is the thickness. A cut along the thickness axis is a
hole or countersink (circle) or, if it is a rectangle through the whole
thickness, part of the outline. A rectangle cut that opens on one face is a
pocket. A circle cut along the panel's plane is an edge hole.
"""
import importlib.util
import os

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.join(os.path.dirname(HERE), 'Fusion')   # the Fusion builder code, run unchanged
TOL = 0.05          # mm


def _load_layout():
    spec = importlib.util.spec_from_file_location('flat_cnc_layout', os.path.join(REPO, 'CabinetExport', 'cnc_layout.py'))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


L = _load_layout()


def _mm(t):
    return tuple(v * 10.0 for v in t)


def _shape_pts(prism, i, j):
    """The prism's sketch polygon as (model axis i, model axis j) points in mm."""
    out = []
    for u, v in prism.shape[1]:
        c = [0.0, 0.0, 0.0]
        c[prism.iu], c[prism.iv] = u * 10, v * 10
        out.append((c[i], c[j]))
    return out


def _centre(prism):
    cu, cv, r = prism.shape[1]
    c = [None, None, None]
    c[prism.iu], c[prism.iv] = cu * 10, cv * 10
    return c, r * 10


def _rect_union_outline(base_rect, holes):
    """Outline of base_rect (x0, y0, x1, y1) minus rectangles `holes` that reach
    its edge, as a list of (x, y). Rectangles inside it are returned separately.
    Works on a grid of the rectangles' edges, then traces the filled cells."""
    bx0, by0, bx1, by1 = base_rect
    xs = sorted({bx0, bx1} | {min(max(v, bx0), bx1) for h in holes for v in (h[0], h[2])})
    ys = sorted({by0, by1} | {min(max(v, by0), by1) for h in holes for v in (h[1], h[3])})
    nx, ny = len(xs) - 1, len(ys) - 1
    filled = [[True] * ny for _ in range(nx)]
    for a in range(nx):
        cx = (xs[a] + xs[a + 1]) / 2
        for b in range(ny):
            cy = (ys[b] + ys[b + 1]) / 2
            if any(h[0] < cx < h[2] and h[1] < cy < h[3] for h in holes):
                filled[a][b] = False
    # directed boundary edges, counter-clockwise round each filled cell
    edges = {}
    for a in range(nx):
        for b in range(ny):
            if not filled[a][b]:
                continue
            x0, x1, y0, y1 = xs[a], xs[a + 1], ys[b], ys[b + 1]
            for p, q, na, nb in (((x0, y0), (x1, y0), a, b - 1), ((x1, y0), (x1, y1), a + 1, b),
                                 ((x1, y1), (x0, y1), a, b + 1), ((x0, y1), (x0, y0), a - 1, b)):
                if 0 <= na < nx and 0 <= nb < ny and filled[na][nb]:
                    continue
                edges[p] = q
    if not edges:
        return [], 0
    loops = []
    while edges:
        start = min(edges)
        loop = [start]
        p = edges.pop(start)
        while p != start:
            loop.append(p)
            p = edges.pop(p)
        loops.append(loop)

    def simplify(loop):
        out = []
        n = len(loop)
        for k in range(n):
            a, b, c = loop[k - 1], loop[k], loop[(k + 1) % n]
            if (b[0] - a[0]) * (c[1] - b[1]) - (b[1] - a[1]) * (c[0] - b[0]) != 0:
                out.append(b)
        return out

    def area(loop):
        return sum(loop[k - 1][0] * loop[k][1] - loop[k][0] * loop[k - 1][1] for k in range(len(loop))) / 2

    outer = [simplify(lp) for lp in loops if area(lp) > 0]
    outer.sort(key=lambda lp: -area(lp))
    return outer[0], len(outer)


def read_part(body, name):
    """A cnc_layout.Part for a flat panel body, or (None, reason)."""
    base = body.base
    lo, hi = _mm(base.bbox()[0]), _mm(base.bbox()[1])
    dims = [hi[n] - lo[n] for n in range(3)]
    k = dims.index(min(dims))
    if dims[k] > 40 or sorted(dims)[1] < 20:
        return None, f'{name}: not a flat panel ({dims[0]:.0f} x {dims[1]:.0f} x {dims[2]:.0f} mm), skipped'
    i, j = (k + 1) % 3, (k + 2) % 3
    t0, t1 = lo[k], hi[k]
    thick = t1 - t0
    notes = []

    # ---- outline in (i, j), before through cuts
    if base.k == k and base.shape[0] == 'poly':
        poly = _shape_pts(base, i, j)
        xs, ys = [p[0] for p in poly], [p[1] for p in poly]
        is_rect = len(poly) == 4 and len({round(x, 4) for x in xs}) == 2 and len({round(y, 4) for y in ys}) == 2
    else:
        poly, is_rect = None, True
    rect = (lo[i], lo[j], hi[i], hi[j])

    # ---- sort the cuts
    thru_rects, pockets, holes, pilots = [], [], [], set()
    edge_grooves = 0
    for c in body.cuts:
        clo, chi = _mm(c.bbox()[0]), _mm(c.bbox()[1])
        if any(chi[n] <= lo[n] + 1e-6 or clo[n] >= hi[n] - 1e-6 for n in range(3)):
            continue                                  # misses the panel
        kr0, kr1 = max(clo[k], t0), min(chi[k], t1)
        if c.shape[0] == 'circle':
            centre, r = _centre(c)
            if c.k == k:
                cone = None
                if c.cone:
                    za, ra, zb, rb = c.cone
                    cone = (za * 10, ra * 10, zb * 10, rb * 10)
                holes.append((centre[i], centre[j], r, kr0, kr1, cone, c))
            else:
                pilots.add(tuple(round((clo[n] + chi[n]) / 2) for n in range(3)))
            continue
        ri = (max(clo[i], lo[i]), max(clo[j], lo[j]), min(chi[i], hi[i]), min(chi[j], hi[j]))
        if ri[2] - ri[0] < 1e-6 or ri[3] - ri[1] < 1e-6:
            continue
        top, bot = kr1 >= t1 - TOL, kr0 <= t0 + TOL
        if top and bot:
            thru_rects.append(ri)
        elif top:
            pockets.append(('top', t1 - kr0, ri))
        elif bot:
            pockets.append(('bottom', kr1 - t0, ri))
        elif ri[0] <= lo[i] + TOL or ri[1] <= lo[j] + TOL or ri[2] >= hi[i] - TOL or ri[3] >= hi[j] - TOL:
            edge_grooves += 1          # a groove in the edge (shaker panel groove): not a face cut
        else:
            notes.append(f'{name}: a cut inside the panel that opens on neither face was left out')

    # ---- holes: material depth at each centre, allowing for pockets over it
    def level(x, y, side):
        d = max([dp for sd, dp, r in pockets if sd == side and r[0] - TOL <= x <= r[2] + TOL
                 and r[1] - TOL <= y <= r[3] + TOL] or [0.0])
        return (t1 - d) if side == 'top' else (t0 + d)

    feats = []          # (side or 'thru', kind, dia, depth, x_i, y_j)
    for x, y, r, h0, h1, cone, c in holes:
        top_lv, bot_lv = level(x, y, 'top'), level(x, y, 'bottom')
        e0, e1 = max(h0, bot_lv), min(h1, top_lv)
        if e1 - e0 < 1e-6:
            continue
        if cone:
            za, ra, zb, rb = cone
            def rad(z):
                return ra + (rb - ra) * ((z - za) / (zb - za) if zb != za else 0)
            if e1 >= t1 - TOL:
                feats.append(('top', 'csk', 2 * rad(t1), e1 - e0, x, y))
            else:
                feats.append(('bottom', 'csk', 2 * rad(t0), e1 - e0, x, y))
            continue
        g_top, g_bot = h1 >= top_lv - TOL, h0 <= bot_lv + TOL
        if g_top and g_bot:
            feats.append(('thru', 'hole', 2 * r, None, x, y))
        elif g_top:
            feats.append(('top', 'hole', 2 * r, t1 - e0, x, y))
        elif g_bot:
            feats.append(('bottom', 'hole', 2 * r, e1 - t0, x, y))

    n_top = sum(1 for f in feats if f[0] == 'top') + sum(1 for p in pockets if p[0] == 'top')
    n_bot = sum(1 for f in feats if f[0] == 'bottom') + sum(1 for p in pockets if p[0] == 'bottom')
    p_top = sum(1 for p in pockets if p[0] == 'top')
    p_bot = sum(1 for p in pockets if p[0] == 'bottom')
    up_top = (p_top, n_top) >= (p_bot, n_bot)     # pockets up where possible: a flip run can't run them out
    upside = 'top' if up_top else 'bottom'
    # frame: x along a, y along b, seen from the up face (as CabinetExport.Frame)
    ia, ib = (i, j) if up_top else (j, i)
    a0, b0 = lo[ia], lo[ib]
    w, h = dims[ia], dims[ib]

    def fxy(pi, pj):
        p = {i: pi, j: pj}
        return p[ia] - a0, p[ib] - b0

    up, down = [], []
    for side, kind, dia, depth, x, y in feats:
        fx, fy = fxy(x, y)
        f = L.Feature(kind, depth, fx, fy, dia)
        (up if side in ('thru', upside) else down).append(f)
    for side, depth, r in pockets:
        pts = [fxy(r[0], r[1]), fxy(r[2], r[1]), fxy(r[2], r[3]), fxy(r[0], r[3])]
        poly_f = L.run_out([(px, py, 0.0) for px, py in pts], w, h)
        (up if side == upside else down).append(L.Feature('pocket', depth, poly=poly_f))

    # ---- outline
    if thru_rects:
        if not is_rect:
            notes.append(f'{name}: through cuts in a shaped panel are not handled - check its outline')
            pts = poly
        else:
            inner = [r for r in thru_rects if r[0] > rect[0] + TOL and r[1] > rect[1] + TOL
                     and r[2] < rect[2] - TOL and r[3] < rect[3] - TOL]
            edge = [r for r in thru_rects if r not in inner]
            pts, n = _rect_union_outline(rect, edge)
            if n > 1:
                notes.append(f'{name}: the cuts split it into {n} pieces - only the biggest is exported')
            for r in inner:      # a window right through the panel: cut as a through pocket
                q = [fxy(r[0], r[1]), fxy(r[2], r[1]), fxy(r[2], r[3]), fxy(r[0], r[3])]
                up.append(L.Feature('pocket', thick, poly=[(px, py, 0.0) for px, py in q]))
    else:
        pts = poly or [(rect[0], rect[1]), (rect[2], rect[1]), (rect[2], rect[3]), (rect[0], rect[3])]
    if edge_grooves:
        notes.append(f'{name}: groove in the edge for the panel - cut it on the router table or table saw')
    if not pts:
        return None, f'{name}: nothing left of it after the cuts, skipped'
    outline = [(*fxy(px, py), 0.0) for px, py in pts]
    part = L.Part(name, thick, w, h, outline, up, down, len(pilots))
    attr = body.attributes.itemByName('CabinetTools', 'material')
    part.material = attr.value if attr else 'plywood'
    part.notes = notes
    return part, None


def read_design(design, prefix=''):
    """(parts, notes) for every visible body, named as CabinetExport names them."""
    parts, notes = [], []
    seen = {}
    for occ in design.rootComponent.allOccurrences:
        if not occ.isLightBulbOn:
            continue
        for body in occ.bRepBodies:
            name = occ.component.name
            seen[name] = seen.get(name, 0) + 1
            if seen[name] > 1:
                name = f'{name} {seen[name]}'
            p, note = read_part(body, f'{prefix}{name}')
            if p:
                parts.append(p)
                notes += p.notes
            if note:
                notes.append(note)
    return parts, notes
