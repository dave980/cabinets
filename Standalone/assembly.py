"""
Assembly instructions as a PDF, one per cabinet, written with the export.

Page 1: the finished cabinet, its size and the hardware list. Then the parts list, then the
steps, four to a page in a 2 x 2 grid. Each step has a drawing: the parts already in place in
light tan, the parts that go on in that step in orange.

Plain Python (no libraries), so it runs in the web app's container and on the laptop.
"""
import math
import re

PAGE_W, PAGE_H = 612.0, 792.0          # US Letter, points
M = 36.0                                # page margin
ACCENT = (0.85, 0.47, 0.17)
DONE = (0.86, 0.78, 0.64)
INK = (0.17, 0.15, 0.13)
MUTE = (0.45, 0.42, 0.40)


# ---------------------------------------------------------------- a small PDF writer
def _esc(t):
    t = str(t).replace('\u2019', "'").replace('\u2018', "'").replace('\u201c', '"').replace('\u201d', '"')
    t = t.replace('\u2013', '-').replace('\u2014', '-').replace('\u00d7', 'x').replace('\u2026', '...')
    t = t.encode('latin-1', 'replace').decode('latin-1')
    return t.replace('\\', '\\\\').replace('(', '\\(').replace(')', '\\)')


def text_w(t, size, bold=False):
    """Rough Helvetica width: good enough to wrap lines."""
    w = 0.0
    for ch in str(t):
        if ch in 'il.,:;|!\'`':
            w += 0.26
        elif ch in 'fjrt()[]-" ':
            w += 0.33
        elif ch in 'mwMW@':
            w += 0.85
        elif ch.isupper() or ch.isdigit() or ch in '#$%&?':
            w += 0.64
        else:
            w += 0.54
    return w * size * (1.05 if bold else 1.0)


def wrap(t, size, width, bold=False):
    out = []
    for para in str(t).split('\n'):
        line = ''
        for word in para.split(' '):
            cand = (line + ' ' + word) if line else word
            if text_w(cand, size, bold) <= width or not line:
                line = cand
            else:
                out.append(line)
                line = word
        out.append(line)
    return out


class Page:
    def __init__(self):
        self.ops = []

    def text(self, x, y, t, size=10, bold=False, color=INK):
        self.ops.append('%.3f %.3f %.3f rg BT /%s %.1f Tf %.2f %.2f Td (%s) Tj ET'
                        % (color + ('F2' if bold else 'F1', size, x, y, _esc(t))))

    def para(self, x, y, t, size, width, bold=False, color=INK, lead=1.25):
        """Wrapped text from the top line's baseline down; returns the y under it."""
        for line in wrap(t, size, width, bold):
            self.text(x, y, line, size, bold, color)
            y -= size * lead
        return y

    def line(self, x0, y0, x1, y1, w=0.5, color=MUTE):
        self.ops.append('%.3f %.3f %.3f RG %.2f w %.2f %.2f m %.2f %.2f l S' % (color + (w, x0, y0, x1, y1)))

    def rect(self, x, y, w, h, fill=None, stroke=None, lw=0.5):
        s = []
        if fill:
            s.append('%.3f %.3f %.3f rg' % fill)
        if stroke:
            s.append('%.3f %.3f %.3f RG %.2f w' % (stroke + (lw,)))
        s.append('%.2f %.2f %.2f %.2f re %s' % (x, y, w, h, 'B' if fill and stroke else 'f' if fill else 'S'))
        self.ops.append(' '.join(s))

    def poly(self, pts, fill, stroke=(0.24, 0.18, 0.12), lw=0.4):
        if len(pts) < 3:
            return
        path = ' '.join(('%.2f %.2f %s' % (x, y, 'm' if k == 0 else 'l')) for k, (x, y) in enumerate(pts))
        self.ops.append('%.3f %.3f %.3f rg %.3f %.3f %.3f RG %.2f w 1 j %s h B'
                        % (fill + stroke + (lw, path)))


def write_pdf(path, pages, title):
    objs = []

    def add(b):
        objs.append(b if isinstance(b, bytes) else b.encode('latin-1'))
        return len(objs)
    font1 = add('<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>')
    font2 = add('<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>')
    pages_id = len(objs) + 1 + 2 * len(pages) + 1      # placeholder, fixed below
    kids = []
    content_ids = []
    for pg in pages:
        data = '\n'.join(pg.ops).encode('latin-1')
        content_ids.append(add(b'<< /Length %d >>\nstream\n' % len(data) + data + b'\nendstream'))
    pages_id = len(objs) + len(pages) + 1
    for cid in content_ids:
        kids.append(add('<< /Type /Page /Parent %d 0 R /MediaBox [0 0 %d %d] /Contents %d 0 R '
                        '/Resources << /Font << /F1 %d 0 R /F2 %d 0 R >> >> >>'
                        % (pages_id, PAGE_W, PAGE_H, cid, font1, font2)))
    assert add('<< /Type /Pages /Kids [%s] /Count %d >>' % (' '.join('%d 0 R' % k for k in kids), len(kids))) \
        == pages_id
    info = add('<< /Title (%s) /Producer (Cabinet Builder) >>' % _esc(title))
    catalog = add('<< /Type /Catalog /Pages %d 0 R >>' % pages_id)
    out = bytearray(b'%PDF-1.4\n%\xe2\xe3\xcf\xd3\n')
    offs = []
    for n, b in enumerate(objs, 1):
        offs.append(len(out))
        out += b'%d 0 obj\n' % n + b + b'\nendobj\n'
    xref = len(out)
    out += b'xref\n0 %d\n0000000000 65535 f \n' % (len(objs) + 1)
    for o in offs:
        out += b'%010d 00000 n \n' % o
    out += b'trailer\n<< /Size %d /Root %d 0 R /Info %d 0 R >>\nstartxref\n%d\n%%%%EOF\n' % (
        len(objs) + 1, catalog, info, xref)
    with open(path, 'wb') as f:
        f.write(out)


# ---------------------------------------------------------------- drawing
class View:
    """Isometric view of a cabinet's parts (from cabinet_app.boxes), scaled into a box."""

    def __init__(self, shapes, yaw=-35, pitch=25):
        self.shapes = shapes
        cy, sy = math.cos(math.radians(yaw)), math.sin(math.radians(yaw))
        cp, sp = math.cos(math.radians(pitch)), math.sin(math.radians(pitch))

        def proj(p):
            x1, y1 = p[0] * cy - p[1] * sy, p[0] * sy + p[1] * cy
            return x1, p[2] * cp + y1 * sp, y1 * cp - p[2] * sp
        self.cam = (-cp * sy, -cp * cy, sp)
        self.items = []
        for name, kind, faces in shapes:
            lo, hi = [1e9] * 3, [-1e9] * 3
            pf = []
            for f in faces:
                q = []
                for p in f:
                    for k in range(3):
                        lo[k], hi[k] = min(lo[k], p[k]), max(hi[k], p[k])
                    q.append(proj(p))
                pf.append((q, f))
            pts = [p for q, _ in pf for p in q]
            self.items.append(dict(name=name, kind=kind, faces=pf, lo=lo, hi=hi,
                                   bb=(min(p[0] for p in pts), min(p[1] for p in pts),
                                       max(p[0] for p in pts), max(p[1] for p in pts)),
                                   d=sum(p[2] for p in pts) / len(pts)))
        self.ext = (min(i['bb'][0] for i in self.items), min(i['bb'][1] for i in self.items),
                    max(i['bb'][2] for i in self.items), max(i['bb'][3] for i in self.items))

    def _order(self, items):
        n = len(items)
        after = [set() for _ in range(n)]
        for a in range(n):
            for b in range(a + 1, n):
                A, B = items[a]['bb'], items[b]['bb']
                if A[2] < B[0] or B[2] < A[0] or A[3] < B[1] or B[3] < A[1]:
                    continue
                I, J = items[a], items[b]
                for ax in range(3):
                    if abs(self.cam[ax]) < 1e-6:
                        continue
                    if I['hi'][ax] <= J['lo'][ax] + 1e-3:
                        (after[a] if self.cam[ax] > 0 else after[b]).add(b if self.cam[ax] > 0 else a)
                        break
                    if J['hi'][ax] <= I['lo'][ax] + 1e-3:
                        (after[b] if self.cam[ax] > 0 else after[a]).add(a if self.cam[ax] > 0 else b)
                        break
        indeg = [0] * n
        for s in after:
            for j in s:
                indeg[j] += 1
        done, order = set(), []
        ready = sorted([k for k in range(n) if not indeg[k]], key=lambda k: -items[k]['d'])
        while len(order) < n:
            if not ready:
                rest = [k for k in range(n) if k not in done]
                rest.sort(key=lambda k: (indeg[k], -items[k]['d']))
                ready = [rest[0]]
            k = ready.pop(0)
            if k in done:
                continue
            done.add(k)
            order.append(k)
            for j in after[k]:
                indeg[j] -= 1
                if indeg[j] <= 0 and j not in done:
                    ready.append(j)
            ready.sort(key=lambda k: -items[k]['d'])
        return [items[k] for k in order]

    def draw(self, page, x, y, w, h, show, accent=()):
        """Draw the parts named in `show`, those in `accent` in orange, into box (x, y, w, h)."""
        items = [i for i in self.items if i['name'] in show]
        if not items:
            return
        e = self.ext
        sc = min(w / max(e[2] - e[0], 1e-6), h / max(e[3] - e[1], 1e-6)) * 0.92
        cx, cy = x + w / 2, y + h / 2
        mx, my = (e[0] + e[2]) / 2, (e[1] + e[3]) / 2
        L = (0.3, 0.8, -0.5)
        ln = math.sqrt(sum(c * c for c in L))
        for it in self._order(items):
            base = ACCENT if it['name'] in accent else DONE
            for q, f in sorted(it['faces'], key=lambda qf: -sum(p[2] for p in qf[0]) / len(qf[0])):
                if len(f) < 3:
                    continue
                a = [f[1][k] - f[0][k] for k in range(3)]
                b = [f[2][k] - f[0][k] for k in range(3)]
                nrm = (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])
                nl = math.sqrt(sum(c * c for c in nrm)) or 1
                shade = 0.62 + 0.38 * abs(sum(nrm[k] * L[k] for k in range(3)) / nl / ln)
                col = tuple(min(1.0, c * shade) for c in base)
                page.poly([(cx + (p[0] - mx) * sc, cy + (p[1] - my) * sc) for p in q], col)


# ---------------------------------------------------------------- what goes in each step
def _hardware(summary):
    """HARDWARE lines of the builder's summary: [(count, text)]."""
    out, on = [], False
    for l in summary.splitlines():
        if l.strip() == 'HARDWARE':
            on = True
            continue
        if on:
            if not l.strip() or l.strip() == 'CHECK':
                break
            m = re.match(r'\s*(\d+)\s+(.*)', l)
            if m:
                out.append((int(m.group(1)), m.group(2).strip()))
    return out


def _count(hw, word):
    return sum(n for n, t in hw if word.lower() in t.lower())


def steps_for(built, names):
    """[(title, [part names], instruction text)] for this cabinet, in assembly order."""
    v = built.values
    t = v.get('type', 'base')
    hw = _hardware(built.summary)
    conf = sum(n for n, t in hw if t.lower().startswith('confirmat'))
    mat = v.get('material', 'plywood')
    used = set()

    def pick(*pats):
        got = [n for n in names if n not in used and any(re.fullmatch(p, n) for p in pats)]
        used.update(got)
        return got
    steps = []
    prep = ['Lay the parts out and check them against the parts list; each part has its name on the cut list.',
            'Sand the faces that will show. Break sharp edges lightly.']
    if mat == 'melamine':
        prep.append('Iron edge banding onto the front edges of the sides, rails and shelves and all edges of the '
                    'doors and drawer fronts before assembly.')
    if mat == 'mdf':
        prep.append('MDF: prime the cut edges first (they soak up paint), then prime and paint the parts. '
                    'Wear a dust mask when sanding MDF.')
    if t != 'fronts':
        prep.append('The cut files list any edge holes to drill by hand: drill those now through the face holes '
                    'into the mating edges, 5 mm pilot for the confirmats.')
    else:
        prep.append('Dry-fit each frame first: the rail tenons should slide into the stile grooves with light '
                    'hand pressure.')
    steps.append(('Before you start', [], ' '.join(prep)))

    if t == 'fronts':
        for n in sorted({re.sub(r' .*', '', x) for x in names if x.startswith('F')}):
            parts = pick(n + r' .*')
            steps.append((f'Glue up {n}', parts,
                          'Glue the rail tenons into the stile grooves, slide the panel in dry (it floats), '
                          'clamp, check the diagonals match, and wipe off squeeze-out.'))
        return steps

    sides = pick('Left Side', 'Right Side', 'Side A', 'Side B', 'Bottom')
    side_txt = ('Stand the bottom between the sides, sitting in the dados. Glue the dados. Drive confirmat screws '
                'through the countersunk holes in the sides into the bottom edges, snug but not stripped. '
                'Check the box is square across the diagonals.')
    if t in ('l', 'diagonal'):
        side_txt = ('Fasten the two sides to the corner bottom with confirmat screws through the countersunk '
                    'holes. The angled faces meet the walls; check them against a framing square.')
    steps.append(('Bottom into the sides', sides, side_txt))

    kick = pick('Kick Plate', 'Kick', 'Kick A', 'Kick B')
    sup = v.get('support', 'kick plate')
    if kick:
        steps.append(('Kick plate', kick, 'Fit the kick plate into the notches under the front of the sides, '
                      'set back from the front, and screw down through the bottom into its top edge and through '
                      'the sides into its ends.'))
    elif sup == 'legs' and t != 'upper':
        n_legs = _count(hw, 'leg') or 4
        steps.append(('Legs', [], f'Turn the box over on a blanket. Screw the {n_legs} leg plates to the underside '
                      'of the bottom, about 3" in from the edges, then thread the legs in. Level the cabinet with '
                      'the legs once it is in place.'))

    back = pick('Back', 'Back A', 'Back B')
    thick = {p.name: p.thick for p in built.parts}
    thin_back = bool(back) and thick.get(back[0], 0) < 12
    back_step = None
    if back and thin_back:
        back_step = ('Back', back, 'Stand the box up and square it (measure both diagonals until they match). Slide '
                     'the back down into the grooves in the sides until it sits in the groove in the bottom. It '
                     'needs no nails or screws: the top or the top rails hold it in. A thin bead of glue in the '
                     'grooves first makes the cabinet stiffer (optional). Rough side out, toward the wall.')
    elif back:
        back_step = ('Back', back, 'Lay the cabinet on its front and square it (measure both diagonals until they '
                     'match). Screw the back on with confirmats through its countersunk holes. A square back keeps '
                     'the drawers and doors running true.')
    if thin_back:            # it goes in before the flat top rails or the top close the grooves
        steps.append(back_step)

    rails = pick('Bottom Rear Mount Rail', 'Top Rear Mount Rail', 'Top Rail Front', 'Top Rail Rear', 'Front Rail',
                 r'Front Rail [AB]', 'Top Rail', 'Bottom Hanging Rail', 'Top Hanging Rail', 'Hinge Panel')
    if rails:
        txt = 'Screw the rails in between the sides with confirmats through the side holes.'
        if any('Hanging' in r for r in rails):
            txt += ' The hanging rails sit behind the back, flush with the back edge: the cabinet hangs from them.'
        elif any('Mount' in r for r in rails):
            txt += (' The rear mount rails sit behind the back, flush with the back edge: they screw to the wall '
                    'studs later.' if thin_back else ' The rear mount rails are what screws to the wall studs later.')
        if any(r.startswith('Top Rail') for r in rails):
            txt += ' The top rails also take the countertop screws.'
        steps.append(('Rails', rails, txt))
    if back_step and not thin_back:
        steps.append(back_step)

    top = pick('Top', 'Top Panel')
    if top:
        steps.append(('Top', top, 'Set the top on and screw down through it into the top edges of the sides'
                      + (' and the top rear rail' if 'Top Rear Mount Rail' in names else '')
                      + ' with confirmats through the countersunk holes.'))

    shelves = pick(r'Shelf.*', r'S\d+ Shelf')
    if shelves:
        steps.append(('Shelves', shelves, 'Push 4 shelf pins into the holes at the height you want for each '
                      'shelf and lay the shelf on them.'))

    boxes = pick(r'D\d+ (Left|Right|Front|Back|Bottom)')
    if boxes:
        nd = len({b.split()[0] for b in boxes})
        steps.append(('Drawer boxes', boxes,
                      f'Build the {nd} drawer boxes. Drill the 5 mm pilots into the ends of the front and back '
                      'through the side holes (or before, with the parts clamped in place). Glue the rabbets at each '
                      'end of the sides, fit the front and back, and drive the confirmats through the sides. Slide '
                      'the bottom into its grooves before the last corner closes; it floats, no glue. Check each '
                      'box is square while the glue sets.'))
        heavy = v.get('slides') == 'heavy'
        steps.append(('Drawer slides', [],
                      'Separate each slide (press the release lever). Screw the cabinet members to the sides at '
                      'the pre-drilled 5 mm holes with 6.3 x 13 mm Euro screws, through the larger holes in the slide. '
                      'Screw the drawer members to the box sides at the 1/8 in holes with #8 x 1/2 in pan-head '
                      'screws, through the upright slots: snug them, set the height, then tighten. '
                      'Slide the boxes in and check they run.'
                      + (' Heavy-duty slides: use all the screw holes.' if heavy else '')))

    fronts = pick(r'D\d+ Door', r'F\d+ False Front')
    if fronts:
        steps.append(('Drawer fronts', fronts,
                      'With the drawer box in, hold each front on with double-sided tape or clamps, 1/8" gaps '
                      'all round, lowest first. Open the drawer and screw through the box front into the back of '
                      'the drawer front, 4 #8 x 1-1/4" screws. Pulls: 3" hole centres, drill 3/16" through and bolt on.'))

    doors = pick(r'Door.*', r'S\d+ Door.*', r'S\d+ Blind Panel')
    if doors:
        if 'Euro screws' in ' '.join(t for _, t in hw if 'hinge cups' in t):
            txt = ('Set each hinge in its 35 mm cup and screw it down with 2 Euro screws into the pre-drilled 5 mm '
                   'holes. Screw the mounting plates to the sides at their 5 mm holes with Euro screws too, clip the '
                   'doors on and adjust the hinge screws for even 1/8" gaps.')
        else:
            txt = ('Set each hinge in its 35 mm cup, square to the door edge, and screw it down with the screws '
                   'that came with the hinges (a self-centring bit or an awl marks the holes). Screw the mounting '
                   'plates to the sides at the 1/8" pilot holes, clip the doors on and adjust the hinge screws '
                   'for even 1/8" gaps.')
        if any('Blind' in d for d in doors):
            txt += ' The blind panel screws on from inside the cabinet; it does not open.'
        steps.append(('Doors', doors, txt))

    rest = [n for n in names if n not in used]
    if rest:
        steps.append(('Other parts', rest, 'Fit these parts where the drawing shows them, with the screws listed '
                      'for them in the hardware list.'))

    if t == 'upper':
        inst = ('Mark the stud centres. Hold the cabinet at height on a ledger board, level it, and screw through '
                'the top and bottom hanging rails into every stud with #10 x 3" cabinet screws. Join side-by-side '
                'uppers through the sides before the last screws go in.')
    elif sup == 'floor':
        inst = ('Slide the cabinet into place. Shim under the sides to level it. If it sits against a wall, screw '
                'through the rear rail into a stud.')
    else:
        inst = ('Set the cabinet in place, shim or adjust the legs until it is level both ways, and screw through '
                'the rear mount rails into the wall studs with #10 x 3" cabinet screws. Clamp neighbouring '
                'cabinets flush at the front and screw them together through the sides.')
    steps.append(('Install', [], inst))
    if conf:
        steps[1] = (steps[1][0], steps[1][1], steps[1][2] + f' The cabinet takes {conf} confirmats in all.')
    return steps


# ---------------------------------------------------------------- the document
def _part_rows(built, keep_numbers=False):
    rows = {}
    for p in built.parts:
        key = p.name
        dims = sorted([p.w, p.h])
        k = (key, round(dims[0], 1), round(dims[1], 1), round(p.thick, 1), p.material)
        rows[k] = rows.get(k, 0) + 1
    out = []
    def order(kv):
        m = re.match(r'D(\d+) ', kv[0][0])
        return (1, int(m.group(1)), kv[0][0]) if m else (0, 0, kv[0][0])
    for (name, a, b, t, mat), n in sorted(rows.items(), key=order):
        nice = name if keep_numbers else re.sub(r'^D(\d+) (\w+)', lambda m: f'Drawer {m.group(1)} {m.group(2).lower()}',
                                                re.sub(r'^[SF]\d+ ', '', name))
        out.append((nice, n,
                    f'{a / 25.4:.2f} x {b / 25.4:.2f} in', f'{a:.0f} x {b:.0f} mm', f'{t:.1f} mm {mat}'))
    return out


def build_pdf(built, shapes, path):
    """Write the assembly PDF for one Built (cabinet_app.Built). shapes = cabinet_app.boxes(built)."""
    v = built.values
    names = [s[0] for s in shapes]
    view = View(shapes)
    steps = steps_for(built, names)
    pages = []
    title = built.label

    def header(pg, sub):
        pg.text(M, PAGE_H - M - 4, title, 15, True)
        pg.text(M, PAGE_H - M - 22, sub, 10, False, MUTE)
        pg.line(M, PAGE_H - M - 30, PAGE_W - M, PAGE_H - M - 30, 0.8, ACCENT)

    # ---- cover: finished cabinet, sizes, hardware
    pg = Page()
    pages.append(pg)
    header(pg, 'Assembly instructions' + (f'  -  job {v["job"]}' if v.get('job') else ''))
    view.draw(pg, M, PAGE_H / 2 - 40, PAGE_W - 2 * M, PAGE_H / 2 - 90, set(names))
    y = PAGE_H / 2 - 64
    t = v.get('type')
    if t == 'fronts':
        size = f'{len([p for p in built.parts if p.name.endswith(" Panel") or "Front" in p.name or "Door" in p.name])} fronts, {v.get("width", "")}" wide'
    elif t in ('l', 'diagonal'):
        size = f'walls {v.get("wall1")}" and {v.get("wall2")}", height {v.get("height")}", depth {v.get("depth")}"'
    else:
        size = ', '.join(f'{k} {v[k]}"' for k in ('width', 'height', 'depth') if k in v and v.get(k))
    pg.text(M, y, 'Size: ' + size + (f'   Material: {v.get("material", "plywood")}'), 10, True)
    y -= 22
    pg.text(M, y, 'Hardware', 12, True)
    y -= 16
    for n, t in _hardware(built.summary):
        line = re.sub(r'\s+\[.*?\]', '', t)
        pg.text(M, y, str(n), 9, True)
        y = pg.para(M + 30, y, line, 9, PAGE_W - 2 * M - 30) - 3
        if y < M + 20:
            break
    pg.text(M, M - 12, 'Made by Cabinet Builder. Steps and counts come from this cabinet\'s design; check '
            'the parts before you glue.', 7.5, False, MUTE)

    # ---- parts list
    rows = _part_rows(built, v.get('type') == 'fronts')
    while rows:
        pg = Page()
        pages.append(pg)
        header(pg, 'Parts')
        y = PAGE_H - M - 52
        cols = (M, M + 190, M + 225, M + 330, M + 425)
        for c, h in zip(cols, ('Part', 'Qty', 'Size (in)', 'Size (mm)', 'Thickness')):
            pg.text(c, y, h, 9, True, MUTE)
        y -= 6
        pg.line(M, y, PAGE_W - M, y)
        y -= 13
        while rows and y > M + 10:
            r = rows.pop(0)
            for c, val in zip(cols, r):
                pg.text(c, y, val, 9)
            y -= 14

    # ---- steps, four to a page
    gw, gh = (PAGE_W - 2 * M - 18) / 2, (PAGE_H - 2 * M - 46 - 18) / 2
    shown = set()
    for k, (stitle, parts, txt) in enumerate(steps):
        if k % 4 == 0:
            pg = Page()
            pages.append(pg)
            header(pg, f'Steps {k + 1} to {min(k + 4, len(steps))} of {len(steps)}')
        col, row = k % 2, (k % 4) // 2
        x = M + col * (gw + 18)
        top = PAGE_H - M - 46 - row * (gh + 18)
        pg.rect(x, top - gh, gw, gh, None, (0.85, 0.82, 0.78), 0.6)
        pg.rect(x + 8, top - 28, 20, 20, ACCENT)
        pg.text(x + 18 - text_w(str(k + 1), 11, True) / 2, top - 22, str(k + 1), 11, True, (1, 1, 1))
        pg.text(x + 36, top - 22, stitle, 12, True)
        shown.update(parts)
        draw_h = gh * 0.56
        if shown:
            view.draw(pg, x + 6, top - 34 - draw_h, gw - 12, draw_h, set(shown), set(parts))
        ty = top - 44 - (draw_h if shown else 0)
        ty = pg.para(x + 10, ty, txt, 8.8, gw - 20)
    write_pdf(path, pages, title + ' - assembly')
    return path
