"""
Stand-alone cabinet builder: the engine behind CabinetBuilder.pyw, without Fusion.

It runs the same builder scripts as the Fusion add-in, against a small stand-in
for the Fusion API (fakeadsk), so both always make the same parts. Then:
  build(values)        one cabinet from the Build Cabinet settings -> Built
  interference(built)  parts that overlap, as a check
  export(builts, ...)  sheets, DXF files and cut list for VCarve (CabinetExport)
  boxes(built)         simple 3D shapes for the preview

Run from a command line to build and export without the window:
    python cabinet_app.py base width=24 sections="6, 6, door" job=G-101
"""
import importlib.util
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.join(os.path.dirname(HERE), 'Fusion')   # the Fusion builder code, run unchanged
sys.path.insert(0, os.path.join(HERE, 'fakeadsk'))
sys.path.insert(0, HERE)

import adsk.core      # noqa: E402  (the stand-in)
import adsk.fusion    # noqa: E402
import flatten        # noqa: E402

adsk.fusion.Design.reader = staticmethod(flatten.read_design)


def _load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def front():
    """CabinetTools/cabinet_front.py: the settings list, checks and build()."""
    return _load(os.path.join(REPO, 'CabinetTools', 'cabinet_front.py'), 'app_front')


def exporter():
    m = _load(os.path.join(REPO, 'CabinetExport', 'CabinetExport.py'), 'app_export')
    m.PROMPT = False
    return m


class Built:
    """One cabinet: its settings, summary text and the recorded design."""

    def __init__(self, values, summary, design):
        self.values, self.summary, self.design = values, summary, design
        job = values.get('job') or ''
        t = dict(front().TYPES).get(values['type'], values['type'])
        self.label = (f'{job} - ' if job else '') + t.split(' (')[0] + \
            (f' {values["width"]:g}"' if values['type'] not in ('l', 'diagonal') else f' {values["wall1"]:g}"')
        self.parts, self.notes = flatten.read_design(design)
        design.parentDocument.name = self.label      # names it in the export summary


def build(values):
    """Build one cabinet. values: Build Cabinet settings (missing ones take the defaults)."""
    f = front()
    v = dict(f.DEFAULTS)
    v.update(values)
    app = adsk.core.Application.get()
    summary = f.build(v)
    return Built(v, summary, app.activeProduct)


def problems(values):
    f = front()
    v = dict(f.DEFAULTS)
    v.update(values)
    return f.problems(v)


# ---------------------------------------------------------------- geometry for checks and the preview

def _bodies(design):
    out = []
    for occ in design.rootComponent.allOccurrences:
        for b in occ.bRepBodies:
            out.append((occ, b))
    return out


def _corners(body, to_world):
    lo, hi = body.base.bbox()
    return [to_world(x, y, z) for x in (lo[0], hi[0]) for y in (lo[1], hi[1]) for z in (lo[2], hi[2])]


def _inverse(occ):
    """World -> component, for the transforms the builders use (rotation and translation)."""
    chain = []
    o = occ
    while o is not None:
        chain.append(o.transform2.m)
        o = o.parentOccurrence

    def inv(x, y, z):
        for m in reversed(chain):
            x, y, z = x - m[0][3], y - m[1][3], z - m[2][3]
            x, y, z = (m[0][0] * x + m[1][0] * y + m[2][0] * z,
                       m[0][1] * x + m[1][1] * y + m[2][1] * z,
                       m[0][2] * x + m[1][2] * y + m[2][2] * z)
        return x, y, z
    return inv


def interference(built, step=0.2, min_cc=0.01):
    """[(part, part, overlap cm3 estimate)] for parts that share material.
    Samples points on a grid (step cm) where the two parts' boxes overlap."""
    items = []
    for occ, b in _bodies(built.design):
        w = occ.world()
        pts = _corners(b, w)
        lo = tuple(min(p[n] for p in pts) for n in range(3))
        hi = tuple(max(p[n] for p in pts) for n in range(3))
        items.append((occ.component.name, b, w, _inverse(occ), lo, hi))
    out = []
    for a in range(len(items)):
        na, ba, wa, ia, la, ha = items[a]
        for c in range(a + 1, len(items)):
            nc, bc, wc, ic, lc, hc = items[c]
            lo = [max(la[n], lc[n]) + 0.005 for n in range(3)]
            hi = [min(ha[n], hc[n]) - 0.005 for n in range(3)]
            if any(hi[n] <= lo[n] for n in range(3)):
                continue
            counts = [max(1, min(40, int(math.ceil((hi[n] - lo[n]) / step)))) for n in range(3)]
            cell = [(hi[n] - lo[n]) / counts[n] for n in range(3)]
            hits = 0
            for i in range(counts[0]):
                x = lo[0] + (i + 0.5) * cell[0]
                for j in range(counts[1]):
                    y = lo[1] + (j + 0.5) * cell[1]
                    for k in range(counts[2]):
                        z = lo[2] + (k + 0.5) * cell[2]
                        if ba.contains(ia(x, y, z)) and bc.contains(ic(x, y, z)):
                            hits += 1
            vol = hits * cell[0] * cell[1] * cell[2]
            if hits and vol >= min_cc:
                out.append((na, nc, vol))
    return out


def _panel_faces(body, world):
    """Faces of a box-shaped panel with through cuts that open onto its edge taken out
    (kick notches and the like), so the preview shows them. None when the body isn't a plain
    box or nothing is cut away."""
    p = body.base
    if p.shape[0] != 'poly':
        return None
    ring = p.shape[1]
    if len(ring) != 4 or len({round(q[0], 5) for q in ring}) != 2 or len({round(q[1], 5) for q in ring}) != 2:
        return None
    lo, hi = p.bbox()
    dims = [hi[n] - lo[n] for n in range(3)]
    t = dims.index(min(dims))                          # thickness direction
    i, j = (t + 1) % 3, (t + 2) % 3
    base = (lo[i], lo[j], hi[i], hi[j])
    rects = []
    for c in body.cuts:
        if c.shape[0] != 'poly':
            continue
        clo, chi = c.bbox()
        if clo[t] > lo[t] + 1e-6 or chi[t] < hi[t] - 1e-6:
            continue                                   # not through the panel
        r = (max(clo[i], base[0]), max(clo[j], base[1]), min(chi[i], base[2]), min(chi[j], base[3]))
        if r[2] - r[0] > 1e-6 and r[3] - r[1] > 1e-6:
            on_edge = r[0] <= base[0] + 1e-6 or r[1] <= base[1] + 1e-6 or r[2] >= base[2] - 1e-6 \
                or r[3] >= base[3] - 1e-6
            if on_edge:
                rects.append(r)
    if not rects:
        return None
    import flatten
    loop, _ = flatten._rect_union_outline(base, rects)
    if not loop:
        return None

    def pt(a, b, c):
        v = [0.0, 0.0, 0.0]
        v[i], v[j], v[t] = a, b, c
        x, y, z = world(*v)
        return x / 2.54, y / 2.54, z / 2.54
    bot = [pt(a, b, lo[t]) for a, b in loop]
    top = [pt(a, b, hi[t]) for a, b in loop]
    faces = [bot[::-1], top]
    for k in range(len(loop)):
        faces.append([bot[k], bot[(k + 1) % len(loop)], top[(k + 1) % len(loop)], top[k]])
    return faces


def boxes(built):
    """[(name, kind, [8 world corners in inches] or polygon prism)] for the preview.
    Each entry: (name, colour key, faces) with faces = lists of (x, y, z) in inches."""
    out = []
    for occ, b in _bodies(built.design):
        w = occ.world()
        p = b.base
        if p.shape[0] == 'poly':
            ring = p.shape[1]
        else:
            cu, cv, r = p.shape[1]
            ring = [(cu + r * math.cos(t * math.pi / 8), cv + r * math.sin(t * math.pi / 8)) for t in range(16)]

        def pt(u, v, wv):
            c = [0.0, 0.0, 0.0]
            c[p.iu], c[p.iv], c[p.k] = u, v, wv
            x, y, z = w(*c)
            return x / 2.54, y / 2.54, z / 2.54
        bot = [pt(u, v, p.lo) for u, v in ring]
        top = [pt(u, v, p.hi) for u, v in ring]
        faces = [bot[::-1], top]
        n = len(ring)
        for i in range(n):
            faces.append([bot[i], bot[(i + 1) % n], top[(i + 1) % n], top[i]])
        faces = _panel_faces(b, w) or faces
        name = occ.component.name
        low = name.lower()
        kind = ('front' if any(k in low for k in ('door', 'front', 'blind panel')) and 'rail' not in low
                else 'box' if any(k in low for k in (' left', ' right', ' back', ' bottom')) and low[:1] in 'ds'
                and len(low.split()[0]) <= 3 else 'thin' if b.base.bbox()[1][p.k] - b.base.bbox()[0][p.k] < 1.0
                and min(abs(a - c) for a, c in zip(*b.base.bbox())) < 1.0 else 'carcass')
        out.append((name, kind, faces))
    return out


# ---------------------------------------------------------------- export

def export(builts, mode='rip', sheet_w=None, sheet_l=None, out_dir=None, gcode=None):
    """Lay the parts of one or more cabinets out on sheets. Returns (folder, summary)."""
    import datetime
    ex = exporter()
    designs = [b.design for b in builts]
    sheet_w = sheet_w or (ex.RIP_WIDTH if mode == 'rip' else ex.FULL_WIDTH)
    sheet_l = sheet_l or ex.SHEET_LENGTH
    if not out_dir:
        jobs = {b.values.get('job') for b in builts if b.values.get('job')}
        stem = ex._safe(jobs.pop()) if len(jobs) == 1 else (
            ex._safe(builts[0].label) if len(builts) == 1 else f'Batch of {len(builts)}')
        out_dir = os.path.join(os.path.expanduser('~'), 'Documents', 'Cabinet CNC',
                               f'{stem} {datetime.datetime.now():%Y-%m-%d %H%M}')
    folder, msg = ex.export(designs, mode, sheet_w, sheet_l, out_dir, gcode)
    # assembly instructions, one PDF per cabinet
    import assembly
    made, seen = [], {}
    for b in builts:
        name = ex._safe(b.label.replace('"', ' in'))
        seen[name] = seen.get(name, 0) + 1
        if seen[name] > 1 or sum(1 for x in builts if ex._safe(x.label.replace('"', ' in')) == name) > 1:
            name += f' ({seen[name]})'
        try:
            made.append(os.path.basename(assembly.build_pdf(b, boxes(b), os.path.join(folder, f'{name} - assembly.pdf'))))
        except Exception as e:                       # never lose the cut files over the instructions
            msg += f'\nAssembly instructions for {b.label} could not be made: {e}'
    if made:
        msg += '\nAssembly instructions: ' + ', '.join(made)
    return folder, msg


def _parse_args(argv):
    v = {'type': argv[0]} if argv else {}
    for a in argv[1:]:
        k, _, x = a.partition('=')
        try:
            x = float(x)
        except ValueError:
            x = {'yes': True, 'no': False, 'true': True, 'false': False}.get(x.lower(), x)
        v[k] = x
    return v


if __name__ == '__main__':
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(0)
    b = build(_parse_args(sys.argv[1:]))
    print(b.summary)
    bad = interference(b)
    print('\nOverlapping parts:', ', '.join(f'{x} / {y}' for x, y, _ in bad) if bad else 'none')
    folder, msg = export([b])
    print('\n' + msg + f'\nFiles in: {folder}')


def standard_sheet(width=24, out_dir=None, gcode=None):
    """The standard full-width sheet: 2 left and 2 right standard base sides (factory back edges) and
    2 bottoms for a cabinet `width` inches wide. Returns (folder, summary)."""
    import datetime
    f = front()
    v = dict(f.DEFAULTS, type='base', width=width, sections='door', top=False, support='kick plate',
             job=f'Standard sheet {width:g} in')
    b = build(v)
    parts = {p.name: p for p in b.parts if p.name in ('Left Side', 'Right Side', 'Bottom')}
    out_dir = out_dir or os.path.join(os.path.expanduser('~'), 'Documents', 'Cabinet CNC',
                                      f'Standard sheet {width:g} in {datetime.datetime.now():%Y-%m-%d %H%M}')
    return exporter().standard_sheet(parts, out_dir, gcode)
