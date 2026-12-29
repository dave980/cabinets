"""
Export for CNC
==============
Lays the panels of the open cabinet design out on plywood sheets and writes
files for VCarve:

    sheet_<thickness>_<n>.dxf   one per sheet, VCarve datum top-right (X = -u, Y = -v)
    flip_<part>.dxf             second run for parts with work on the face-down side
    cutlist.csv                 every part, where it went, and what's left for the flip run
    summary.txt                 the same in words, with anything that needs a look

DXF layers (apply a saved toolpath template per layer in VCarve):
    PROFILE_THRU                part outlines: cut outside, through (T4 compression)
    HOLE_D<dia>_THRU            through holes (helix with T1 or T2)
    HOLE_D<dia>_Z<depth>        blind holes / hinge cups
    POCKET_Z<depth>             dados, rabbets, recesses
    CSK90_D<dia>_Z<depth>       90 degree countersinks (T5 V-bit plunge)
    LABEL, SHEET_EDGE, TILE_SEAM, KEEP_CLEAR, OUTLINE_REF   reference only, don't cut

Rules come from docs/machine-reference.md and docs/bit-catalogue.md in
dave980/cnc-control-files; see cnc_layout.py for the numbers.

Edge holes (confirmat pilots into panel edges) can't be drilled on a flatbed.
They are counted in the cut list and drilled through the face hole at assembly
with the 7 x 50 step drill.
"""
import csv
import datetime
import importlib.util
import os
import traceback

import adsk.core
import adsk.fusion

HERE = os.path.dirname(os.path.abspath(__file__))
TITLE = 'Export for CNC'
PROMPT = True
MODE = 'rip'                # 'rip' = sheet ripped narrower, ATC on; 'full' = full width, ATC off
RIP_WIDTH = 1150.0          # mm, pending a measurement of the ATC magazine's inner edge
FULL_WIDTH = 1219.0         # mm
SHEET_LENGTH = 2440.0       # mm
OUT_DIR = None              # None = Documents/Cabinet CNC/<design> <time>
TOL = 0.05                  # mm


def _load_layout():
    spec = importlib.util.spec_from_file_location('cnc_layout', os.path.join(HERE, 'cnc_layout.py'))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


L = _load_layout()


# ---------------------------------------------------------------- reading the design

def _c(p, k):
    return (p.x, p.y, p.z)[k] * 10.0          # cm -> mm


def _vc(v, k):
    return (v.x, v.y, v.z)[k]


class Frame:
    """Maps model points to part-local x, y seen from the up face."""

    def __init__(self, k, up_top, bb):
        i, j = (k + 1) % 3, (k + 2) % 3        # e_i x e_j = e_k
        self.a, self.b = (i, j) if up_top else (j, i)
        self.a0, self.b0 = _c(bb.minPoint, self.a), _c(bb.minPoint, self.b)

    def xy(self, p):
        return _c(p, self.a) - self.a0, _c(p, self.b) - self.b0


def _loop_poly(loop, fr):
    """Closed (x, y, bulge) list for a BRep loop, in the frame. None if the loop
    is a single closed curve."""
    pts = []
    for ce in loop.coEdges:
        e = ce.edge
        if e.startVertex is None or e.startVertex == e.endVertex:
            return None
        s, t = (e.endVertex, e.startVertex) if ce.isOpposedToEdge else (e.startVertex, e.endVertex)
        p0, p1 = fr.xy(s.geometry), fr.xy(t.geometry)
        bulge = 0.0
        if e.geometry.curveType != adsk.core.Curve3DTypes.Line3DCurveType:
            ok, t0, t1 = e.evaluator.getParameterExtents()
            ok, pm = e.evaluator.getPointAtParameter((t0 + t1) / 2)
            m = fr.xy(pm)
            dx, dy = p1[0] - p0[0], p1[1] - p0[1]
            c = (dx * dx + dy * dy) ** 0.5
            if c > 1e-6:
                cross = dx * (m[1] - p0[1]) - dy * (m[0] - p0[0])
                h = abs(cross) / c                      # sagitta
                bulge = (2 * h / c) * (1 if cross < 0 else -1)
        pts.append((p0[0], p0[1], bulge))
    return pts


def read_part(body, name):
    """A cnc_layout.Part for a flat panel body, or None (with a reason)."""
    bb = body.boundingBox
    dims = [_c(bb.maxPoint, k) - _c(bb.minPoint, k) for k in range(3)]
    k = dims.index(min(dims))
    if dims[k] > 40 or sorted(dims)[1] < 20:
        return None, f'{name}: not a flat panel ({dims[0]:.0f} x {dims[1]:.0f} x {dims[2]:.0f} mm), skipped'
    t0, t1 = _c(bb.minPoint, k), _c(bb.maxPoint, k)
    thick = t1 - t0
    axis = [adsk.core.Vector3D.create(1, 0, 0), adsk.core.Vector3D.create(0, 1, 0),
            adsk.core.Vector3D.create(0, 0, 1)][k]

    groups = {}            # centre -> list of (kind, radius_mm, zmin, zmax)
    floors = []            # (face, level, side)
    pilots = set()
    plane_faces = []
    edge_grooves = 0
    for f in body.faces:
        g = f.geometry
        st = g.surfaceType
        fb = f.boundingBox
        zmin, zmax = _c(fb.minPoint, k), _c(fb.maxPoint, k)
        if st in (adsk.core.SurfaceTypes.CylinderSurfaceType, adsk.core.SurfaceTypes.ConeSurfaceType):
            ax = g.axis
            ax.normalize()
            if abs(ax.dotProduct(axis)) > 0.999:
                o = g.origin
                key = tuple(round(_c(o, n), 2) for n in range(3) if n != k)
                if st == adsk.core.SurfaceTypes.CylinderSurfaceType:
                    r = g.radius * 10
                else:
                    r = max(_c(fb.maxPoint, n) - _c(fb.minPoint, n) for n in range(3) if n != k) / 2
                groups.setdefault(key, []).append(
                    ('cyl' if st == adsk.core.SurfaceTypes.CylinderSurfaceType else 'cone', r, zmin, zmax))
            elif abs(ax.dotProduct(axis)) < 0.001:
                cx = tuple(round((_c(fb.minPoint, n) + _c(fb.maxPoint, n)) / 2, 0) for n in range(3))
                pilots.add(cx)
        elif st == adsk.core.SurfaceTypes.PlaneSurfaceType:
            n = g.normal
            if abs(n.dotProduct(axis)) > 0.999:
                level = zmin
                if abs(level - t1) < TOL or abs(level - t0) < TOL:
                    plane_faces.append(f)
                else:
                    ok, nn = f.evaluator.getNormalAtPoint(f.pointOnFace)
                    side = 'top' if nn.dotProduct(axis) > 0 else 'bottom'
                    # a pocket floor is open to its face; a face with wood over it is the wall
                    # of a groove in an edge (a shaker panel groove), not something to cut from above
                    p = f.pointOnFace.copy()
                    off = ((t1 - 0.25 - level) if side == 'top' else (t0 + 0.25 - level)) / 10.0   # just under the face
                    c = [p.x, p.y, p.z]
                    c[k] += off
                    probe = adsk.core.Point3D.create(*c)
                    if body.pointContainment(probe) == adsk.fusion.PointContainment.PointInsidePointContainment:
                        edge_grooves += 1
                        continue
                    floors.append((f, level, side))

    # holes and countersinks, by centre. A hole that comes out on a pocket floor
    # (a confirmat hole into a dado) counts as reaching that face.
    top_lv = [t1] + [lv for _, lv, sd in floors if sd == 'top']
    bot_lv = [t0] + [lv for _, lv, sd in floors if sd == 'bottom']

    def at_top(z):
        return any(abs(z - lv) < TOL for lv in top_lv)

    def at_bot(z):
        return any(abs(z - lv) < TOL for lv in bot_lv)

    holes = []             # (side or 'thru', kind, dia, depth, centre key)
    for key, items in groups.items():
        lo = min(i[2] for i in items)
        hi = max(i[3] for i in items)
        g_top, g_bot = at_top(hi), at_bot(lo)
        for kind, r, zmin, zmax in items:
            if kind == 'cone':
                side = 'top' if abs(zmax - t1) < TOL else 'bottom'
                holes.append((side, 'csk', 2 * r, zmax - zmin, key))
            elif g_top and g_bot:
                holes.append(('thru', 'hole', 2 * r, None, key))
            elif g_top:
                holes.append(('top', 'hole', 2 * r, t1 - zmin, key))
            else:
                holes.append(('bottom', 'hole', 2 * r, zmax - t0, key))
    # pocket floors, skipping round ones (hole bottoms)
    pockets = []
    for f, level, side in floors:
        outer = [lp for lp in f.loops if lp.isOuter][0]
        if outer.coEdges.count == 1:
            continue
        pockets.append((side, f, outer, (t1 - level) if side == 'top' else (level - t0)))

    n_top = sum(1 for h in holes if h[0] == 'top') + sum(1 for p in pockets if p[0] == 'top')
    n_bot = sum(1 for h in holes if h[0] == 'bottom') + sum(1 for p in pockets if p[0] == 'bottom')
    p_top = sum(1 for p in pockets if p[0] == 'top')
    p_bot = sum(1 for p in pockets if p[0] == 'bottom')
    up_top = (p_top, n_top) >= (p_bot, n_bot)     # pockets up where possible: a flip run can't run them out
    upside = 'top' if up_top else 'bottom'
    fr = Frame(k, up_top, bb)
    w = dims[fr.a]
    h = dims[fr.b]

    def key_xy(key):
        others = [n for n in range(3) if n != k]
        p = [0.0, 0.0, 0.0]
        for n, val in zip(others, key):
            p[n] = val / 10.0
        return fr.xy(adsk.core.Point3D.create(*p))

    up, down = [], []
    for side, kind, dia, depth, key in holes:
        x, y = key_xy(key)
        feat = L.Feature(kind, depth, x, y, dia)
        (up if side in ('thru', upside) else down).append(feat)
    for side, f, outer, depth in pockets:
        poly = _loop_poly(outer, fr)
        if poly:
            poly = L.run_out(poly, w, h)
            (up if side == upside else down).append(L.Feature('pocket', depth, poly=poly))

    # outline: the outer loop of the bigger face at either surface
    best = None
    for f in plane_faces:
        outer = [lp for lp in f.loops if lp.isOuter][0]
        a = outer.boundingBox
        area = 1.0
        for n in range(3):
            if n != k:
                area *= _c(a.maxPoint, n) - _c(a.minPoint, n)
        if best is None or area > best[0]:
            best = (area, outer)
    outline = _loop_poly(best[1], fr) if best else None
    if outline and len(outline) == 4 and all(abs(q[2]) < 1e-9 for q in outline):
        # a plain rectangle that falls short of the part: the rest is wood below the
        # face (a stub tenon on a shaker rail), so the part's outline is its full box
        xs, ys = [q[0] for q in outline], [q[1] for q in outline]
        if min(xs) > TOL or min(ys) > TOL or max(xs) < w - TOL or max(ys) < h - TOL:
            outline = [(0.0, 0.0, 0.0), (w, 0.0, 0.0), (w, h, 0.0), (0.0, h, 0.0)]
    if not outline:
        return None, f'{name}: could not read its outline, skipped'
    part = L.Part(name, thick, w, h, outline, up, down, len(pilots))
    if edge_grooves:
        part.notes = [f'{name}: groove in the edge for the panel - cut it on the router table or table saw']
    attr = (body.nativeObject or body).attributes.itemByName('CabinetTools', 'material')   # tags live on the component's body
    part.material = attr.value if attr else 'plywood'
    return part, None


def read_design(design, prefix=''):
    reader = getattr(design, 'reader', None)      # the stand-alone builder reads its own record
    if reader:
        return reader(design, prefix)
    parts, notes = [], []
    seen = {}
    for occ in design.rootComponent.allOccurrences:
        if not occ.isLightBulbOn:
            continue
        for body in occ.bRepBodies:
            if not body.isSolid or not body.isLightBulbOn:
                continue
            name = occ.component.name
            seen[name] = seen.get(name, 0) + 1
            if seen[name] > 1:
                name = f'{name} {seen[name]}'
            # read the component's own body: a part turned to an angle in the cabinet
            # (a diagonal corner door) is still flat along its component's axes
            p, note = read_part(body.nativeObject or body, f'{prefix}{name}')
            if p:
                parts.append(p)
                notes += getattr(p, 'notes', [])
            if note:
                notes.append(note)
    return parts, notes


# ---------------------------------------------------------------- writing

def job_name(design):
    """The job number or name the Build Cabinet dialog put on the design, or ''."""
    a = design.attributes.itemByName('CabinetTools', 'job')
    return a.value if a else ''


def _label(design):
    job = job_name(design)
    return f'{job} ({design.parentDocument.name})' if job else design.parentDocument.name


def _safe(s):
    return ''.join(ch if ch.isalnum() or ch in ' ._-' else '_' for ch in s).strip()


def _designs_arg(designs):
    """[(label, design)] from one design or a list of them. With more than one,
    labels are A, B, C ... and part names get that letter in front."""
    if not isinstance(designs, (list, tuple)):
        designs = [designs]
    if len(designs) == 1:
        return [('', designs[0])]
    return [(chr(65 + i) if i < 26 else f'Z{i - 25}', d) for i, d in enumerate(designs)]


def export(designs, mode, sheet_w, sheet_l, out_dir, gcode=None):
    """gcode: None, or a dict for cnc_gcode (heightmap True/False, hx, tabs, csk, thick {group: mm}):
    also write finished tile files for the router, no VCarve."""
    designs = _designs_arg(designs)
    parts, notes, cabinets = [], [], []
    for label, design in designs:
        ps, ns = read_design(design, f'{label} ' if label else '')
        parts += ps
        notes += ns
        cabinets.append(f'  {label} = {_label(design)} ({len(ps)} parts)' if label else '')
    if not parts:
        return None, 'No flat panels found in this design.'
    os.makedirs(out_dir, exist_ok=True)
    rows, lines, files = [], [], []
    total_sheets = 0
    gc_results = []
    offcuts = []           # (sheet file, thickness mm, material, width mm, length mm, note)
    by_thick = {}          # same material, and within 0.3 mm of each other: same sheets
    for p in sorted(parts, key=lambda q: q.thick):
        mat = getattr(p, 'material', 'plywood')
        key = next((k for k in by_thick if k[1] == mat and abs(k[0] - p.thick) < 0.3), (round(p.thick, 1), mat))
        by_thick.setdefault(key, []).append(p)
    for (t, mat), group in sorted(by_thick.items()):
        tag = '' if mat == 'plywood' else f'_{mat}'
        placements, n_sheets, problems = L.layout(group, sheet_w, sheet_l)
        notes += problems
        for s in range(n_sheets):
            fn = f'sheet_{t:.1f}mm{tag}_{s + 1}.dxf'
            on_sheet = [q for q in placements if q.sheet == s]
            plan, pnote = L.offcut_plan(on_sheet, sheet_w, sheet_l)
            if plan:
                offcuts.append((fn[:-4], t, mat, plan['offcut'][0], plan['offcut'][1], plan['v'], plan['tile']))
            if pnote:
                notes.append(f'{fn[:-4]}: {pnote}')
            L.write_sheet(os.path.join(out_dir, fn), on_sheet, sheet_w, sheet_l, plan)
            if gcode is not None:
                gc_results += _gcode_sheet(gcode, on_sheet, group, t, mat, mode, out_dir, fn[:-4], plan)
            files.append(fn)
        total_sheets += n_sheets
        used = sum(p.area() for p in group) / (n_sheets * sheet_w * sheet_l) if n_sheets else 0
        lines.append(f'{t:.1f} mm {mat}: {len(group)} parts on {n_sheets} sheet(s), {used:.0%} of the sheet area used')
        for q in placements:
            p = q.part
            flip = ''
            if p.down:
                if not L.bbox_ok_for_flip(p, q.rot):
                    notes.append(f'{p.name}: too long for a flip run without tiling - do its face-down work by hand')
                else:
                    flip = f'flip_{_safe(p.name)}.dxf'
                    L.write_flip(os.path.join(out_dir, flip), p, q.rot)
                    if gcode is not None:
                        gc_results += _gcode_flip(gcode, p, q.rot, mat, mode, out_dir, flip[:-4])
                    files.append(flip)
            w, h = q.size()
            rows.append([p.name, f'{p.thick:.1f}', f'{p.w:.1f}', f'{p.h:.1f}', q.sheet + 1, f'{t:.1f} {mat}',
                         f'{-q.u:.1f}', f'{-q.v:.1f}', q.rot, len(p.up), len(p.down), flip, p.pilots])
    with open(os.path.join(out_dir, 'cutlist.csv'), 'w', newline='') as f:
        wr = csv.writer(f)
        wr.writerow(['Part', 'Thickness mm', 'Width mm', 'Length mm', 'Sheet', 'Sheet thickness',
                     'X (right edge of part box)', 'Y (rear edge of part box)', 'Rotated', 'Features on sheet run',
                     'Features face down', 'Flip file', 'Edge holes by hand'])
        wr.writerows(rows)
    if offcuts:
        with open(os.path.join(out_dir, 'offcuts.csv'), 'w', newline='') as f:
            wr = csv.writer(f)
            wr.writerow(['Sheet', 'Thickness mm', 'Material', 'Width mm', 'Length mm', 'Width in', 'Length in',
                         'Cut line Y mm (work)', 'Cut on tile'])
            for fn, t, mat, w, ln, v, k in offcuts:
                wr.writerow([fn, f'{t:.1f}', mat, f'{w:.0f}', f'{ln:.0f}', f'{w / 25.4:.1f}', f'{ln / 25.4:.1f}',
                             f'{-v:.0f}', k + 1])
    pil = sum(r[-1] for r in rows)
    mode_txt = ('Ripped sheet, ATC on the bed: M6 tool changes allowed' if mode == 'rip'
                else 'Full-width sheet, ATC removed: one file per bit, no M6')
    if len(designs) > 1:
        head = [f'Export for CNC - {len(designs)} cabinets on shared sheets'] + cabinets + \
            ['  (part names start with the cabinet letter)']
    else:
        head = [f'Export for CNC - {_label(designs[0][1])}']
    summary = head + [f'{datetime.datetime.now():%Y-%m-%d %H:%M}', '',
                      f'Mode: {mode_txt}', f'Sheet: {sheet_w:.0f} x {sheet_l:.0f} mm', ''] + lines + [
        f'Sheets to buy: {total_sheets}',
        'Offcuts to keep (add them to the sheet goods inventory once cut):' if offcuts else 'Offcuts to keep: none',
    ] + [f'  {fn}: {w:.0f} x {ln:.0f} mm ({w / 25.4:.1f} x {ln / 25.4:.1f} in), {t:.1f} mm {mat}, '
         f'cut line at Y {-v:.0f} on tile {k + 1}' for fn, t, mat, w, ln, v, k in offcuts] + [
        f'Flip runs: {sum(1 for r in rows if r[11])}',
        f'Edge holes to drill by hand at assembly: {pil} (7 x 50 step drill through the face hole)', '',
        'Checked: 19.1 mm between parts, details 10 mm clear of the tile seams at Y -813 and -1626,',
        'hole H and insert R (X -25.8) kept clear, parts 12.7 mm inside the sheet edges.',
        'In VCarve: datum top-right, mm; apply the toolpath template for each layer.',
        'Then split into tiles with the tile tool and run check_gcode.py',
        '(dave980/cnc-control-files, tools) before cutting.', '']
    if any(k[1] == 'melamine' for k in by_thick):
        notes.append('Melamine sheets: cut them with the compression bit (T4) so both faces stay clean, and measure '
                     'the sheet (often a true 3/4" or 18 mm) before setting the job thickness')
    if any(k[1] == 'mdf' for k in by_thick):
        notes.append('MDF sheets: very fine dust - run the dust shoe and wear a mask. Measure the sheet before '
                     'setting the job thickness')
    if notes:
        summary += ['Needs a look:'] + [f'  - {n}' for n in notes]
    if gcode is not None:
        hand = [(os.path.basename(pth), pr) for pth, pr in gc_results if pr and pr[0].startswith('not written')]
        gc_results = [r for r in gc_results if not (r[1] and r[1][0].startswith('not written'))]
        bad = [(os.path.basename(pth), pr) for pth, pr in gc_results if pr]
        summary += ['', f'G-code: {len(gc_results)} files written, no VCarve needed '
                    f'({"height map depths" if gcode.get("heightmap", True) else "fixed depths"}).']
        summary += [f'  {os.path.basename(pth)}' for pth, pr in gc_results]
        if hand:
            summary += ['Face-down work left for you (no G-code):'] + [f'  {n[:-3]}: {pr[0][13:]}' for n, pr in hand]
        if bad:
            summary += ['G-CODE PROBLEMS - do not run these until fixed:'] + [f'  {n}: {"; ".join(pr[:3])}' for n, pr in bad]
        else:
            summary += ['Every file passed the FluidNC rules and the travel check.',
                        'Dry-run each file with $C before the first cut, and air-cut the first sheet.']
    with open(os.path.join(out_dir, 'summary.txt'), 'w') as f:
        f.write('\n'.join(summary) + '\n')
    return out_dir, '\n'.join(summary)


def _gc():
    spec = importlib.util.spec_from_file_location('cab_cnc_gcode', os.path.join(HERE, 'cnc_gcode.py'))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def _gc_writer(G, gcode, thick, flat=False):
    surf = G.Flat() if flat or not gcode.get('heightmap', True) else G.Surface(
        gcode.get('map') or os.path.join(HERE, 'data', 'spoilboard_heightmap.csv'))
    return G.Writer(thick, surf, hx=gcode.get('hx', -25.8))


def _group_thick(gcode, group, t):
    """Sheet thickness for the G-code: a measured value if given, else the parts' own."""
    meas = (gcode.get('thick') or {}).get(round(t, 1))
    return meas or sum(p.thick for p in group) / len(group)


def _gcode_sheet(gcode, placements, group, t, mat, mode, out_dir, stem, plan=None):
    G = _gc()
    thick = _group_thick(gcode, group, t)
    offcut = None
    if plan:
        setup, final, note = G.offcut_ops(plan, plan['offcut'][0], thick, 4 if mat == 'melamine' else 1)
        offcut = (setup, final, plan)

    def seam_ok(x, y):
        return all(abs(-y - s) > 25 for s in L.SEAMS)
    ops = G.sheet_ops(placements, thick, mat, 'up', gcode.get('tabs', 'small'), seam_ok, gcode.get('csk', True))
    w = _gc_writer(G, gcode, thick)
    return G.write_files(ops, out_dir, stem, thick, mat, mode, w, f'{stem} {mat}', offcut=offcut,
                         sheet_note=note if plan else '')


class _FlipPlacement:
    """A part turned over its long edge on the fence and end stop, as write_flip draws it."""

    def __init__(self, part, rot):
        self.part = part
        self.pl = L.Placement(part, 0, 0.0, 0.0, rot)
        self.w = self.pl.size()[0]

    def to_sheet(self, x, y):
        u, v = self.pl.to_sheet(x, y)
        return self.w - u, v


def _gcode_flip(gcode, part, rot, mat, mode, out_dir, stem):
    G = _gc()
    fp = _FlipPlacement(part, rot)
    for f in part.down:          # a pocket running out on the fence or stop edge would cut into them
        if f.kind == 'pocket':
            pts = [fp.to_sheet(x, y) for x, y, _ in f.poly]
            if min(u for u, v in pts) < 0.5 or min(v for u, v in pts) < 0.5:
                return [(os.path.join(out_dir, stem + '.nc'),
                         ['not written: a face-down pocket runs out at the fence or end stop - cut it by hand'])]
    ops = G.sheet_ops([fp], part.thick, mat, 'down', 'none', None, gcode.get('csk', True))
    if not ops:
        return []
    w = _gc_writer(G, gcode, part.thick, flat=True)
    return G.write_files(ops, out_dir, stem, part.thick, mat, mode, w, f'{stem}', single=True,
                         sheet_note='TOUCH OFF Z0 ON THE PART TOP - FACE DOWN SIDE UP')


def open_designs(app):
    """Every open Fusion design document, the active one first."""
    out = []
    active = adsk.fusion.Design.cast(app.activeProduct)
    if active:
        out.append(active)
    for doc in app.documents:
        try:
            d = adsk.fusion.Design.cast(doc.products.itemByProductType('DesignProductType'))
        except Exception:
            d = None
        if d and not any(d.parentDocument == o.parentDocument for o in out):
            out.append(d)
    return out


ALL_OPEN = None             # True = every open design, False = active only, None = ask if more than one
GCODE = None                # None = DXFs only; a dict (see export) = also write G-code (asked when PROMPT)


def run(_context: str):
    app = adsk.core.Application.get()
    ui = app.userInterface
    design = adsk.fusion.Design.cast(app.activeProduct)
    if not design:
        ui.messageBox('Open a cabinet design first.', TITLE)
        return
    designs = open_designs(app)
    batch = ALL_OPEN
    if len(designs) > 1 and batch is None:
        if PROMPT:
            names = '\n'.join(f'  {_label(d)}' for d in designs)
            r = ui.messageBox(f'{len(designs)} designs are open:\n{names}\n\nPut all of them on the same sheets?\n\n'
                              'Yes = all open designs together (fewer sheets).\nNo = only the active design.',
                              TITLE, adsk.core.MessageBoxButtonTypes.YesNoCancelButtonType,
                              adsk.core.MessageBoxIconTypes.QuestionIconType)
            if r == adsk.core.DialogResults.DialogCancel:
                return
            batch = r == adsk.core.DialogResults.DialogYes
        else:
            batch = False
    if not batch:
        designs = [design]
    mode, sheet_w, sheet_l = MODE, None, SHEET_LENGTH
    if PROMPT:
        r = ui.messageBox('Cut with the tool changer on the bed?\n\n'
                          'Yes = sheet ripped narrower first, ATC stays on, bits change by themselves (M6).\n'
                          'No = full-width sheet, ATC removed, one file per bit.',
                          TITLE, adsk.core.MessageBoxButtonTypes.YesNoCancelButtonType,
                          adsk.core.MessageBoxIconTypes.QuestionIconType)
        if r == adsk.core.DialogResults.DialogCancel:
            return
        mode = 'rip' if r == adsk.core.DialogResults.DialogYes else 'full'
        d = RIP_WIDTH if mode == 'rip' else FULL_WIDTH
        v, cancelled = ui.inputBox('Sheet width in mm (across the bed, from the fence).', TITLE, f'{d:.0f}')
        if cancelled:
            return
        sheet_w = float(v)
        v, cancelled = ui.inputBox('Sheet length in mm (along Y, tiled).', TITLE, f'{SHEET_LENGTH:.0f}')
        if cancelled:
            return
        sheet_l = float(v)
    if sheet_w is None:
        sheet_w = RIP_WIDTH if mode == 'rip' else FULL_WIDTH
    if sheet_w > L.BED_U:
        ui.messageBox(f'{sheet_w:.0f} mm is wider than the bed (1220 mm).', TITLE)
        return
    gcode = GCODE
    if PROMPT:
        r = ui.messageBox('Also write finished G-code for the router (no VCarve)?\n\n'
                          'Tile files with height-map depths, hole H for insert R, countersinks with T5, tabs on '
                          'small parts. Every file is checked against the machine rules.',
                          TITLE, adsk.core.MessageBoxButtonTypes.YesNoCancelButtonType,
                          adsk.core.MessageBoxIconTypes.QuestionIconType)
        if r == adsk.core.DialogResults.DialogCancel:
            return
        gcode = {} if r == adsk.core.DialogResults.DialogYes else None
    stem = _safe(job_name(design) or design.parentDocument.name) if len(designs) == 1 else f'Batch of {len(designs)}'
    out = OUT_DIR or os.path.join(os.path.expanduser('~'), 'Documents', 'Cabinet CNC',
                                  f'{stem} {datetime.datetime.now():%Y-%m-%d %H%M}')
    folder, msg = export(designs, mode, sheet_w, sheet_l, out, gcode)
    print(msg)
    if PROMPT:
        ui.messageBox(msg + (f'\n\nFiles in:\n{folder}' if folder else ''), TITLE)
    return msg


# ---------------------------------------------------------------- the standard sheet
STD_PINS = (-300.0, -914.0)   # machine X of the two pins (Y -287): tile 2 goes on the first, tile 3 on the second


def standard_sheet(parts, out_dir, gcode=None, sheet_w=FULL_WIDTH, sheet_l=SHEET_LENGTH):
    """The standard full-width sheet: two left and two right sides with their back edges on the two long
    factory edges (not cut), and two bottoms. Hole H for each slide goes through a bottom, where a
    10 mm hole does no harm, so tile 2 uses the pin at X -300 and tile 3 the pin at X -914.
    parts: {'Left Side', 'Right Side', 'Bottom'} Part objects of one standard cabinet.
    Returns (folder, summary text)."""
    import copy
    os.makedirs(out_dir, exist_ok=True)
    left, right, bottom = parts['Left Side'], parts['Right Side'], parts['Bottom']
    G, E, GAP = L.Placement, L.EDGE_MARGIN, L.GAP
    hv = [L.H_V[0], L.H_V[1]]                       # sheet v of hole H after tiles 1 and 2
    pin_u = [-x for x in STD_PINS]

    # which turn puts each side's back edge (local x = w for the left side, y = h for the right) where
    def back_u(part, rot):
        pl = G(part, 0, 0.0, 0.0, rot)
        if part is left:
            return pl.to_sheet(part.w, part.h / 2)[0]
        return pl.to_sheet(part.w / 2, part.h)[0]
    def rot_for(part, at_fence):
        for rot in (0, 90, 180, 270):
            w, h = L._size(part, rot)
            if h < w:
                continue                               # grain: the side's height runs along the sheet
            bu = back_u(part, rot)
            if (at_fence and bu < 1) or (not at_fence and bu > w - 1):
                return rot
        raise ValueError('cannot turn the side to put its back edge on the factory edge')

    cols = {'A': [], 'B': []}                          # A: back edges on the fence, B: on the far edge
    for col, at_fence in (('A', True), ('B', False)):
        for part in (left, right):
            rot = rot_for(part, at_fence)
            w, h = L._size(part, rot)
            cols[col].append((copy.copy(part), rot, 0.0 if at_fence else sheet_w - w))
    col_room = sheet_w / 2 - GAP / 2 - E          # a bottom must fit across half the sheet
    brot = min((0, 90), key=lambda r: L._size(bottom, r)[0])
    bw, bh = L._size(bottom, brot)
    with_bottoms = bw <= col_room
    # rows: column A side, bottom, side (its bottom takes hole H after tile 1);
    #       column B side, side, bottom (its bottom takes hole H after tile 2).
    # Bottoms too wide for half the sheet: sides only, with hole H in the gap between two sides.
    if with_bottoms:
        plan = {'A': [cols['A'][0], 'bottom', cols['A'][1]], 'B': [cols['B'][0], cols['B'][1], 'bottom']}
    else:
        plan = {'A': [cols['A'][0], cols['A'][1]], 'B': [cols['B'][0], cols['B'][1]]}

    def size(item):
        return (bw, bh) if item == 'bottom' else L._size(item[0], item[1])

    def search(col):
        """v of each item in the column: details clear of the tile seams, hole H inside the bottom."""
        items = plan[col]
        h_need = hv[0] if col == 'A' else hv[1]
        best = None
        def rec(i, v, acc):
            nonlocal best
            if best is not None:
                return
            if i == len(items):
                best = list(acc)
                return
            it = items[i]
            w, h = size(it)
            for k in range(0, 1200 if not with_bottoms else 120):
                vv = v + k * 0.5
                if vv + h > sheet_l - E + 1e-6:
                    break
                if it == 'bottom':
                    if not (vv + 30 <= h_need <= vv + h - 30):
                        continue
                    ok = L.seam_ok(bottom, brot, vv)
                else:
                    ok = L.seam_ok(it[0], it[1], vv)
                    if not with_bottoms and vv - 25 < h_need < vv + h + 25:
                        ok = False                     # hole H must land in the gap, clear of the side
                if ok:
                    rec(i + 1, vv + h + GAP, acc + [vv])
                    if best is not None:
                        return
        rec(0, E, [])
        if best is None:
            raise ValueError(f'column {col}: no spot clear of the tile seams')
        return best

    placements, rows = [], []
    for col in ('A', 'B'):
        vs = search(col)
        for it, v in zip(plan[col], vs):
            if it == 'bottom':
                p = copy.copy(bottom)
                u = E if col == 'A' else sheet_w - E - bw
                placements.append(G(p, 0, u, v, brot))
            else:
                part, rot, u = it
                placements.append(G(part, 0, u, v, rot))
    for i, q in enumerate(placements):
        q.part.name = f'{"AB"[i // 3]}{i % 3 + 1} {q.part.name}'
    # checks: no overlaps (gap), hole H well inside the bottoms
    for i, a in enumerate(placements):
        for b in placements[i + 1:]:
            if L._overlap(a.rect(), b.rect(), GAP - 0.01):
                raise ValueError(f'{a.part.name} and {b.part.name} are closer than {GAP} mm')
    for k, (u, v) in enumerate(zip(pin_u, hv)):
        r = (u - 25, v - 25, u + 25, v + 25)
        inside = [q for q in placements if q.rect()[0] + 30 <= u <= q.rect()[2] - 30
                  and q.rect()[1] + 30 <= v <= q.rect()[3] - 30 and 'Bottom' in q.part.name]
        touching = [q for q in placements if L._overlap(r, q.rect())]
        if not inside and touching:
            raise ValueError(f'hole H {k + 1} at u {u:.0f}, v {v:.0f} would go through {touching[0].part.name}')
    fn = 'standard_sheet.dxf'
    L.write_sheet(os.path.join(out_dir, fn), placements, sheet_w, sheet_l)
    files, gc_results = [fn], []
    if gcode is not None:
        Gc = _gc()
        thick = (gcode.get('thick') or {}).get(round(left.thick, 1)) or left.thick
        ops = Gc.sheet_ops(placements, thick, getattr(left, 'material', 'plywood'), 'up',
                           gcode.get('tabs', 'small'), lambda x, y: all(abs(-y - s) > 25 for s in L.SEAMS),
                           gcode.get('csk', True))
        r = max(t['dia'] for t in Gc.TOOLS.values() if t['dia'] < 10) / 2
        for op in ops:                       # the factory edges are not cut: keep off the fence, inside travel
            if op.runs:                      # (outlines, and grooves that run out at the back edge)
                op.runs = Gc.clip_runs(op.runs, -1220.0, -(r + 0.5))
        w = _gc_writer(Gc, dict(gcode, hx=STD_PINS), thick)
        gc_results += Gc.write_files(ops, out_dir, 'standard_sheet', thick, getattr(left, 'material', 'plywood'),
                                     'full', w, 'STANDARD SHEET',
                                     sheet_note='FULL WIDTH - FACTORY EDGES ON FENCE AND FAR SIDE')
        for part in (left, right):           # face-down work: one standard flip file for each hand
            if part.down:
                gc_results += _gcode_flip(gcode, part, 0, getattr(part, 'material', 'plywood'), 'full', out_dir,
                                          f'flip_standard_{_safe(part.name)}')
    used = sum(q.part.w * q.part.h for q in placements) / (sheet_w * sheet_l)
    lines = [f'Standard sheet - {len(placements)} parts on one full-width sheet ({sheet_w:.0f} x {sheet_l:.0f} mm), '
             f'{used:.0%} of it used',
             f'{datetime.datetime.now():%Y-%m-%d %H:%M}', '',
             'Full-width mode: tool changer off, one file per bit per tile.',
             'Factory edges: the sides\' back edges are the sheet\'s two long edges and are not cut. Use a sheet',
             'with clean, straight long edges, square at the rear corner; check it is 1219 mm (48") wide.',
             f'Hole H after tile 1 is for the pin P1 at X {STD_PINS[0]:.0f}, Y -287; after tile 2 for P2 at '
             f'X {STD_PINS[1]:.0f}, Y -287.',
             ('Both go through the two bottoms, where a 10 mm hole does no harm.' if with_bottoms else
              'Sides only: these bottoms are too big for half the sheet (bottoms fit cabinets up to 24" wide), '
              'so hole H goes in the waste between the sides.'), '',
             f'{left.thick:.1f} mm {getattr(left, "material", "plywood")}: {len(placements)} parts on 1 sheet(s), '
             f'{used:.0%} of the sheet area used', '', 'Parts:']
    with open(os.path.join(out_dir, 'cutlist.csv'), 'w', newline='') as f:
        wr = csv.writer(f)
        wr.writerow(['Part', 'Thickness mm', 'Width mm', 'Length mm', 'Sheet', 'Sheet thickness',
                     'X (right edge of part box)', 'Y (rear edge of part box)', 'Rotated', 'Features on sheet run',
                     'Features face down', 'Flip file', 'Edge holes by hand'])
        for q in placements:
            p = q.part
            flip = f'flip_standard_{_safe(p.name.split(" ", 1)[1])}' if p.down else ''
            wr.writerow([p.name, f'{p.thick:.1f}', f'{p.w:.1f}', f'{p.h:.1f}', 1, f'{left.thick:.1f}',
                         f'{-q.u:.1f}', f'{-q.v:.1f}', q.rot, len(p.up), len(p.down), flip, p.pilots])
    for q in placements:
        w, h = q.size()
        lines.append(f'  {q.part.name}: {q.part.w:.0f} x {q.part.h:.0f} mm at u {q.u:.0f}, v {q.v:.0f}, turned {q.rot}')
    if gcode is not None:
        bad = [(os.path.basename(p), pr) for p, pr in gc_results if pr]
        lines += ['', f'G-code: {len(gc_results)} files.'] + [f'  {os.path.basename(p)}' for p, _ in gc_results]
        lines += (['G-CODE PROBLEMS - do not run these until fixed:'] + [f'  {n}: {"; ".join(pr[:3])}' for n, pr in bad]
                  if bad else ['Every file passed the FluidNC rules and the travel check.'])
    with open(os.path.join(out_dir, 'summary.txt'), 'w') as f:
        f.write('\n'.join(lines) + '\n')
    return out_dir, '\n'.join(lines)
