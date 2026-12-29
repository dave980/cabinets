"""
Drawer Front / Cabinet Door Builder for Autodesk Fusion
========================================================
Builds one or more drawer fronts or cabinet doors in a new design.

Styles
------
  slab    - one flat panel
  shaker  - 5-piece frame and panel: 2 stiles, 2 rails with stub tenons,
            panel floating in a groove
  cnc     - one-piece "shaker look": slab with a pocketed recess on the face
            (corners of the recess come out at your bit radius when cut)

Holes
-----
  Pull holes (through). Drawer fronts: centred, horizontal pull.
  Doors: vertical pull on the handle side, PullFromTop down from the top.
  For a single knob hole, change the PullCC line below from '3 in' to
  '0 in' before running.
  Doors also get 35 mm cup hinge bores in the back face on the hinge side.

How to use
----------
Utilities > Scripts and Add-Ins > "+" > link this DoorBuilder folder > Run.
You'll be asked for: drawer or door, style, width, the height(s) and, for
doors, the hinge side. Several heights build several fronts side by side,
e.g. the four drawer fronts for one cabinet.

Each piece is its own component so it shows up in a cut list. Sizes are User
Parameters (FrontWidth, Front1Height, StileWidth, PullCC, ...) and can be
changed afterwards in Modify > Change Parameters.

Fronts lie flat, face up, the way they sit on the CNC:
X = width, Y = height (bottom edge at Y=0), Z = thickness (face at the top).

Matching BaseCabinetBuilder: drawer front width = BaseWidth, height =
SectionNOpening - DoorGap (both shown in that design's parameters).
Two-door sections: width = BaseWidth / 2 - DoorGap / 2.
"""
import math
import adsk.core, adsk.fusion

PROMPT = True
KIND = 'drawer'                   # 'drawer' or 'door'
STYLE = 'shaker'                  # 'slab', 'shaker' or 'cnc'
WIDTH = 24.0                      # inches
HEIGHTS = [4.825, 5.815, 7.795, 9.775]   # inches, one front per height
                                  # (default BaseCabinetBuilder cabinet: 5, 6, 8, 10)
HINGE_SIDE = 'left'               # doors only: 'left' or 'right'
HINGES = 'generic'                # 'generic' (Chibery: screws in the box) or 'blum' (Euro screws, 45/9.5 cup holes)
SPACING = '2 in'                  # gap between fronts in the layout
PLY = '3/4'                       # stock thickness: 3/4, 5/8, or measured (0.71, 18 mm)

A = '50 in'
A_CM = 127.0
NEW = adsk.fusion.FeatureOperations.NewBodyFeatureOperation
CUT = adsk.fusion.FeatureOperations.CutFeatureOperation
HORIZ = adsk.fusion.DimensionOrientations.HorizontalDimensionOrientation
VERT = adsk.fusion.DimensionOrientations.VerticalDimensionOrientation


def vi(expr):
    return adsk.core.ValueInput.createByString(expr)


class Builder:
    def __init__(self, design):
        self.um = design.unitsManager
        self.up = design.userParameters
        self.tl = design.timeline

    def ev(self, expr):
        return self.um.evaluateExpression(expr, 'cm')

    def param(self, name, expr, unit='in', comment=''):
        self.up.add(name, vi(expr), unit, comment)

    def sketch(self, comp, name):
        sk = comp.sketches.add(comp.xYConstructionPlane)
        sk.name = name
        o = sk.modelToSketchSpace(adsk.core.Point3D.create(0, 0, 0))
        px = sk.modelToSketchSpace(adsk.core.Point3D.create(1, 0, 0))
        x_is_x = abs(px.x - o.x) > abs(px.y - o.y)
        uo, vo = (HORIZ, VERT) if x_is_x else (VERT, HORIZ)
        anc = sk.sketchPoints.add(sk.modelToSketchSpace(adsk.core.Point3D.create(-A_CM, -A_CM, 0)))
        anc.isFixed = True
        n = sk.xDirection.crossProduct(sk.yDirection)
        return sk, anc, uo, vo, (1 if n.z > 0 else -1)

    @staticmethod
    def tp(a, b):
        return adsk.core.Point3D.create((a.x + b.x) / 2 + 0.7, (a.y + b.y) / 2 + 0.7, 0)

    def rect(self, comp, name, x0, dx, y0, dy):
        sk, anc, uo, vo, sg = self.sketch(comp, name)
        sk.isComputeDeferred = True
        X0, DX, Y0, DY = self.ev(x0), self.ev(dx), self.ev(y0), self.ev(dy)
        s = sk.modelToSketchSpace
        P = adsk.core.Point3D.create
        p00, p10, p01, p11 = s(P(X0, Y0, 0)), s(P(X0 + DX, Y0, 0)), s(P(X0, Y0 + DY, 0)), s(P(X0 + DX, Y0 + DY, 0))
        lines = sk.sketchCurves.sketchLines.addTwoPointRectangle(p00, p11)
        pts = []
        for ln in lines:
            pts += [ln.startSketchPoint, ln.endSketchPoint]

        def near(p):
            return min(pts, key=lambda q: q.geometry.distanceTo(p))
        q00, q10, q01 = near(p00), near(p10), near(p01)
        dims = sk.sketchDimensions
        ag = anc.geometry
        dims.addDistanceDimension(anc, q00, uo, self.tp(ag, p00)).parameter.expression = f'( {x0} ) + {A}'
        dims.addDistanceDimension(anc, q00, vo, self.tp(ag, p01)).parameter.expression = f'( {y0} ) + {A}'
        dims.addDistanceDimension(q00, q10, uo, self.tp(p00, p10)).parameter.expression = dx
        dims.addDistanceDimension(q00, q01, vo, self.tp(p00, p01)).parameter.expression = dy
        sk.isComputeDeferred = False
        return sk, sg

    def circle(self, comp, name, cx, cy, dia):
        sk, anc, uo, vo, sg = self.sketch(comp, name)
        sk.isComputeDeferred = True
        c = sk.sketchCurves.sketchCircles.addByCenterRadius(
            sk.modelToSketchSpace(adsk.core.Point3D.create(self.ev(cx), self.ev(cy), 0)), self.ev(dia) / 2)
        cp = c.centerSketchPoint
        dims = sk.sketchDimensions
        ag = anc.geometry
        dims.addDistanceDimension(anc, cp, uo, self.tp(ag, cp.geometry)).parameter.expression = f'( {cx} ) + {A}'
        dims.addDistanceDimension(anc, cp, vo, self.tp(ag, cp.geometry)).parameter.expression = f'( {cy} ) + {A}'
        dims.addDiameterDimension(c, self.tp(cp.geometry, cp.geometry)).parameter.expression = dia
        sk.isComputeDeferred = False
        return sk, sg

    def extrude(self, comp, sk, sg, z0, dz, op, bodies=None):
        profs = adsk.core.ObjectCollection.create()
        for p in sk.profiles:
            profs.add(p)
        ext = comp.features.extrudeFeatures
        inp = ext.createInput(profs, op)
        if abs(self.ev(z0)) > 1e-9:
            inp.startExtent = adsk.fusion.OffsetStartDefinition.create(vi(z0 if sg > 0 else f'-( {z0} )'))
        d = (adsk.fusion.ExtentDirections.PositiveExtentDirection if sg > 0
             else adsk.fusion.ExtentDirections.NegativeExtentDirection)
        inp.setOneSideExtent(adsk.fusion.DistanceExtentDefinition.create(vi(dz)), d)
        if bodies:
            inp.participantBodies = bodies
        return ext.add(inp)

    def part(self, parent, name, x0, dx, y0, dy, z0, dz):
        occ = parent.occurrences.addNewComponent(adsk.core.Matrix3D.create())
        comp = occ.component
        comp.name = name
        sk, sg = self.rect(comp, name, x0, dx, y0, dy)
        body = self.extrude(comp, sk, sg, z0, dz, NEW).bodies.item(0)
        body.name = name
        box = (self.ev(x0), self.ev(x0) + self.ev(dx), self.ev(y0), self.ev(y0) + self.ev(dy))
        return comp, body, box

    def cut(self, comp, body, name, x0, dx, y0, dy, z0, dz):
        sk, sg = self.rect(comp, name, x0, dx, y0, dy)
        self.extrude(comp, sk, sg, z0, dz, CUT, [body])

    def hole(self, pieces, name, cx, cy, dia, z0, dz):
        """Cut a round hole in whichever piece holds its centre."""
        x, y = self.ev(cx), self.ev(cy)
        for comp, body, (x0, x1, y0, y1) in pieces:
            if x0 < x < x1 and y0 < y < y1:
                sk, sg = self.circle(comp, name, cx, cy, dia)
                self.extrude(comp, sk, sg, z0, dz, CUT, [body])
                return
        raise ValueError(f'{name} at ({x / 2.54:.2f}", {y / 2.54:.2f}") does not land on any piece')

    def group(self, start, name):
        g = self.tl.timelineGroups.add(start, self.tl.count - 1)
        g.name = name


def fmt(x):
    return ('%.4f' % x).rstrip('0').rstrip('.')


def frac(inches, denom=16):
    """19.625 -> '19 5/8"'"""
    n = round(inches * denom)
    whole, rem = divmod(n, denom)
    if rem == 0:
        return f'{whole}"'
    g = math.gcd(rem, denom)
    return (f'{whole} ' if whole else '') + f'{rem // g}/{denom // g}"'


def hardware_list(title, rows):
    """rows: (qty, item, note[, catalog key]). Looks each key up in
    hardware_catalog.json at the top of the repo for the part code, supplier and
    pack size, saves a CSV to Documents/Cabinet Hardware Lists and returns
    (text for the message box, path or None)."""
    import csv, datetime, json, os, re
    catalog = {}
    try:
        cat_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'hardware_catalog.json')
        with open(cat_path, encoding='utf-8') as f:
            catalog = json.load(f)
    except (OSError, ValueError):
        pass
    merged = {}                      # one line per item: add up the quantities, join the uses
    for r in rows:
        if not r[0]:
            continue
        k = r[1]
        if k in merged:
            m = merged[k]
            note = m[2] + '; ' + r[2] if r[2] and r[2] not in m[2] else m[2]
            merged[k] = (m[0] + r[0], m[1], note) + tuple(m[3:])
        else:
            merged[k] = tuple(r)
    out = []
    for r in merged.values():
        qty, item, note = r[0], r[1], r[2]
        if not qty:
            continue
        c = catalog.get(r[3], {}) if len(r) > 3 else {}
        pack = c.get('pack') or 0
        packs = math.ceil(qty / pack) if pack > 1 else (qty if pack == 1 else '')
        out.append([qty, item, c.get('code', ''), c.get('supplier', ''), pack or '', packs, note, c.get('check', ''),
                    r[3] if len(r) > 3 else ''])
    lines = []
    for qty, item, code, sup, pack, packs, note, check, _key in out:
        line = f'{qty:>5}  {item}'
        if code:
            line += f'  [{code}' + (f', {packs} pack{"s" if packs != 1 else ""} of {pack}' if pack and pack > 1 else '') + ']'
        if note:
            line += f'   - {note}'
        lines.append(line)
    checks = [f'* {item}: {check}' for qty, item, code, sup, pack, packs, note, check, _key in out if check]
    text = '\n'.join(lines) + ('\n\nCHECK\n' + '\n'.join(checks) if checks else '')
    path = None
    try:
        folder = os.path.join(os.path.expanduser('~'), 'Documents', 'Cabinet Hardware Lists')
        os.makedirs(folder, exist_ok=True)
        safe = re.sub(r'[^A-Za-z0-9 ._-]+', ' ', title)
        safe = re.sub(r'\s+', ' ', safe).strip()
        path = os.path.join(folder, f'{safe} {datetime.datetime.now():%Y-%m-%d %H%M}.csv')
        with open(path, 'w', newline='', encoding='utf-8') as f:
            w = csv.writer(f)
            w.writerow([title])
            w.writerow(['Qty', 'Item', 'Part code', 'Where to buy', 'Pack size', 'Packs to order', 'Notes', 'Check',
                        'Catalog key'])
            w.writerows(out)
    except OSError:
        path = None
    return text, path



def ply_inches(text):
    """Plywood thickness from what was typed: 3/4, 5/8, 0.72, 0.72 in or 18.3 mm. None if unreadable."""
    t = str(text).strip().lower().replace('"', '').replace('in', '').strip()
    try:
        if t.endswith('mm'):
            v = float(t[:-2]) / 25.4
        elif '/' in t:
            n, d = t.split('/')
            v = float(n) / float(d)
        else:
            v = float(t)
    except (ValueError, ZeroDivisionError):
        return None
    return v if 0.2 < v < 1.5 else None


PLY_PROMPT = ('Plywood thickness?\n\n'
              '3/4 or 5/8 for nominal sheets, or type the measured thickness, e.g. 0.71 or 18 mm.\n'
              'Nominal plywood is usually a little thinner than its name, so measure once you have it.')


def ask_ply(ui, title, default):
    """Ask for the plywood thickness. Returns the text typed, or None if cancelled."""
    while True:
        v, cancelled = ui.inputBox(PLY_PROMPT, title, default)
        if cancelled:
            return None
        if ply_inches(v) is not None:
            return v.strip()
        ui.messageBox(f'"{v}" is not a thickness I can read. Try 3/4, 5/8, 0.71 or 18 mm.', title)

def ask(ui):
    global KIND, STYLE, WIDTH, HEIGHTS, HINGE_SIDE, PLY

    def box(msg, default):
        v, cancelled = ui.inputBox(msg, 'Door / Drawer Front Builder', default)
        if cancelled:
            raise SystemExit
        return v.strip()
    try:
        KIND = box('Build drawer fronts or doors?  (drawer / door)', KIND).lower()
        STYLE = box('Style?  slab / shaker (5-piece) / cnc (one-piece recessed)', STYLE).lower()
        WIDTH = float(box('Width in inches', fmt(WIDTH)))
        HEIGHTS = [float(x) for x in box('Height(s) in inches, comma separated - one front per height',
                                         ', '.join(fmt(h) for h in HEIGHTS)).split(',') if x.strip()]
        if KIND == 'door':
            HINGE_SIDE = box('Hinge side, looking at the front?  (left / right)', HINGE_SIDE).lower()
        ply = ask_ply(ui, 'Door / Drawer Front Builder', PLY)
        if ply is None:
            raise SystemExit
        PLY = ply
    except SystemExit:
        return False
    return True


def run(_context: str):
    app = adsk.core.Application.get()
    ui = app.userInterface
    if PROMPT and not ask(ui):
        return
    if KIND not in ('drawer', 'door') or STYLE not in ('slab', 'shaker', 'cnc') \
            or HINGE_SIDE not in ('left', 'right') or WIDTH <= 0 or not HEIGHTS or min(HEIGHTS) <= 0:
        raise ValueError('Check the inputs: drawer/door, slab/shaker/cnc, left/right, positive sizes.')

    app.documents.add(adsk.core.DocumentTypes.FusionDesignDocumentType)
    design = adsk.fusion.Design.cast(app.activeProduct)
    design.designType = adsk.fusion.DesignTypes.ParametricDesignType
    root = design.rootComponent
    b = Builder(design)
    P = b.param

    P('FrontWidth', f'{fmt(WIDTH)} in', comment='Width of every front')
    P('FrontThick', f'{ply_inches(PLY):.4f} in', comment='Stock thickness')
    P('wiggle', '( 1 / 64 ) * 1 in', comment='Glue room in joints')
    P('FrontSpacing', SPACING, comment='Gap between fronts in this layout')
    P('StileWidth', '2.25 in', comment='Shaker: vertical frame pieces')
    P('RailWidth', '2.25 in', comment='Shaker: horizontal frame pieces')
    P('GrooveDepth', '0.375 in', comment='Shaker: panel groove and stub tenon length')
    P('PanelThick', '0.25 in', comment='Shaker: centre panel')
    P('PanelClear', '0.0625 in', comment='Shaker: panel float in groove, per side')
    P('RecessBorder', '2.25 in', comment='CNC style: frame width around the recess')
    P('RecessDepth', '0.25 in', comment='CNC style: recess depth')
    P('PullCC', '3 in', comment='Pull screw centres (0 = single knob hole)')
    P('PullHoleDia', '0.1875 in', comment='Pull screw clearance hole')
    P('PullFromTop', '3 in', comment='Doors: top edge to top pull hole')
    P('PullFromSide', 'StileWidth / 2' if STYLE == 'shaker' else '1.25 in',
      comment='Doors: handle edge to pull holes')
    P('HingeCupDia', '35 mm')
    P('HingeCupDepth', '12.5 mm')
    P('HingeCupInset', '22.5 mm', comment='Hinge edge to cup centre')
    P('HingeCupScrewOffset', '9.5 mm', comment='Cup screws: Blum 45/9.5 pattern, this far in from the cup centre')
    P('HingeCupScrewSpacing', '45 mm', comment='Cup screws: apart, along the door edge')
    P('HingeCupScrewDepth', '11 mm', comment='Cup screw holes: 5 mm for Euro screws')
    P('HingePlateHoleDia', '5 mm' if HINGES == 'blum' else '1/8 in', comment='Plate holes: 5 mm for Euro screws (Blum), 1/8" pilots for the screws that come with generic hinges')
    P('HingeFromEnd', '3.5 in', comment='Top/bottom edge to hinge cup centre')

    inch = 2.54
    knob = b.ev('PullCC') < 1e-6
    notes = []
    n = len(HEIGHTS)
    for i, h in enumerate(HEIGHTS, 1):
        P(f'Front{i}Height', f'{fmt(h)} in')
        P(f'Front{i}X', '0 in' if i == 1 else f'Front{i - 1}X + FrontWidth + FrontSpacing',
          comment='Layout position only')

    # ---------- checks ----------
    if b.ev('HingeCupDepth') > b.ev('FrontThick') - 0.1 * inch and KIND == 'door':
        raise ValueError('Fronts are too thin for the hinge cup depth')
    if STYLE == 'cnc' and b.ev('RecessDepth') > b.ev('FrontThick') - 0.25 * inch:
        raise ValueError('Recess is too deep for the stock')

    W, T = 'FrontWidth', 'FrontThick'
    n_hinges = 0                                              # for the hardware list
    SW, RW, GD, PT = 'StileWidth', 'RailWidth', 'GrooveDepth', 'PanelThick'
    for i in range(1, n + 1):
        X, H = f'Front{i}X', f'Front{i}Height'
        label = f'{"Drawer Front" if KIND == "drawer" else "Door"} {i}'
        style = STYLE
        if style == 'shaker' and (b.ev(H) < b.ev(f'2 * {RW} + 1 in') or b.ev(W) < b.ev(f'2 * {SW} + 1 in')):
            style = 'slab'
            notes.append(f'{label} ({HEIGHTS[i - 1]:g}") is too small for a shaker frame - built as a slab')
        if style == 'cnc' and (b.ev(H) < b.ev('2 * RecessBorder + 1 in') or b.ev(W) < b.ev('2 * RecessBorder + 1 in')):
            style = 'slab'
            notes.append(f'{label} ({HEIGHTS[i - 1]:g}") is too small for the recess - built as a slab')

        start = b.tl.count
        occ = root.occurrences.addNewComponent(adsk.core.Matrix3D.create())
        fc = occ.component
        fc.name = label
        pieces = []
        tag = f'F{i}' if KIND == 'drawer' else f'Door{i}'

        if style in ('slab', 'cnc'):
            c, bd, bx = b.part(fc, f'{tag} Panel' if style == 'slab' else f'{tag} Front', X, W, '0 in', H, '0 in', T)
            pieces.append((c, bd, bx))
            if style == 'cnc':
                b.cut(c, bd, 'Recess', f'{X} + RecessBorder', f'{W} - 2 * RecessBorder',
                      'RecessBorder', f'{H} - 2 * RecessBorder', f'{T} - RecessDepth', 'RecessDepth + 1 in')
        else:
            zg, dzg = f'( {T} - {PT} - wiggle ) / 2', f'{PT} + wiggle'     # groove
            zt = f'( {T} - {PT} ) / 2'                                     # tongue / panel bottom
            ls = b.part(fc, f'{tag} Stile L', X, SW, '0 in', H, '0 in', T)
            rs = b.part(fc, f'{tag} Stile R', f'{X} + {W} - {SW}', SW, '0 in', H, '0 in', T)
            b.cut(ls[0], ls[1], 'Groove', f'{X} + {SW} - {GD}', GD, '-1 in', f'{H} + 2 in', zg, dzg)
            b.cut(rs[0], rs[1], 'Groove', f'{X} + {W} - {SW}', GD, '-1 in', f'{H} + 2 in', zg, dzg)
            rx0, rdx = f'{X} + {SW} - {GD} + wiggle', f'{W} - 2 * {SW} + 2 * ( {GD} - wiggle )'
            br = b.part(fc, f'{tag} Rail Bottom', rx0, rdx, '0 in', RW, '0 in', T)
            tr = b.part(fc, f'{tag} Rail Top', rx0, rdx, f'{H} - {RW}', RW, '0 in', T)
            b.cut(br[0], br[1], 'Groove', f'{X} - 1 in', f'{W} + 2 in', f'{RW} - {GD}', GD, zg, dzg)
            b.cut(tr[0], tr[1], 'Groove', f'{X} - 1 in', f'{W} + 2 in', f'{H} - {RW}', GD, zg, dzg)
            # stub tenons: remove the shoulders above and below the tongue at both ends
            for rail, ry0 in ((br, '0 in'), (tr, f'{H} - {RW}')):
                for ex0 in (f'{X} + {SW} - {GD} - 1 in', f'{X} + {W} - {SW}'):
                    b.cut(rail[0], rail[1], 'Shoulder', ex0, f'{GD} + 1 in', f'{ry0} - 1 in', f'{RW} + 2 in',
                          '-1 in', f'{zt} + 1 in')
                    b.cut(rail[0], rail[1], 'Shoulder', ex0, f'{GD} + 1 in', f'{ry0} - 1 in', f'{RW} + 2 in',
                          f'{zt} + {PT}', f'{T} - {zt} - {PT} + 1 in')
            pn = b.part(fc, f'{tag} Panel', f'{X} + {SW} - {GD} + PanelClear',
                        f'{W} - 2 * {SW} + 2 * ( {GD} - PanelClear )',
                        f'{RW} - {GD} + PanelClear', f'{H} - 2 * {RW} + 2 * ( {GD} - PanelClear )', zt, PT)
            pieces += [ls, rs, br, tr, pn]

        # ---------- pull holes ----------
        thru = ('-1 in', f'{T} + 2 in')
        if KIND == 'drawer':
            cy = f'{H} / 2'
            if knob:
                b.hole(pieces, 'Knob hole', f'{X} + {W} / 2', cy, 'PullHoleDia', *thru)
            else:
                b.hole(pieces, 'Pull hole', f'{X} + {W} / 2 - PullCC / 2', cy, 'PullHoleDia', *thru)
                b.hole(pieces, 'Pull hole', f'{X} + {W} / 2 + PullCC / 2', cy, 'PullHoleDia', *thru)
        else:
            px = f'{X} + {W} - PullFromSide' if HINGE_SIDE == 'left' else f'{X} + PullFromSide'
            b.hole(pieces, 'Pull hole', px, f'{H} - PullFromTop', 'PullHoleDia', *thru)
            if not knob:
                b.hole(pieces, 'Pull hole', px, f'{H} - PullFromTop - PullCC', 'PullHoleDia', *thru)
            # ---------- hinge cups (back face, Z = 0) ----------
            hx = f'{X} + HingeCupInset' if HINGE_SIDE == 'left' else f'{X} + {W} - HingeCupInset'
            ys = ['HingeFromEnd', f'{H} - HingeFromEnd']
            hh = HEIGHTS[i - 1]
            if hh > 40:
                ys.append(f'{H} / 2')
            if hh > 60:
                ys[-1] = f'{H} / 3'
                ys.append(f'{H} * 2 / 3')
            for y in ys:
                b.hole(pieces, 'Hinge cup', hx, y, 'HingeCupDia', '-1 in', '1 in + HingeCupDepth')
                sx = f'{hx} + HingeCupScrewOffset' if HINGE_SIDE == 'left' else f'{hx} - HingeCupScrewOffset'
                for pm in ('+-' if HINGES == 'blum' else ''):      # Blum 45/9.5 holes for Euro screws
                    b.hole(pieces, 'Hinge cup screw', sx, f'{y} {pm} HingeCupScrewSpacing / 2', 'HingePlateHoleDia',
                           '-1 in', '1 in + HingeCupScrewDepth')
            n_hinges += len(ys)
        b.group(start, label)

    app.activeViewport.fit()
    msg = f'Built {n} {"drawer front" if KIND == "drawer" else "door"}{"s" if n > 1 else ""} ({STYLE}).'
    if notes:
        msg += '\n' + '\n'.join(notes)

    # ---------- hardware list ----------
    thick = b.ev('FrontThick') / inch
    screw_len = math.ceil((thick + 0.3) * 4) / 4                # through the front plus ~3/8" into the pull
    what = 'drawer front' if KIND == 'drawer' else 'door'
    hw = [
        (n, 'Knobs' if knob else f'Pulls, {fmt(round(b.ev("PullCC") * 10, 1))} mm ({frac(b.ev("PullCC") / inch)}) centres',
         f'one per {what}', 'pull'),
        (n * (1 if knob else 2), f'#8-32 x {frac(screw_len)} machine screws',
         'pull screws - often included with the pulls; check the length', 'pull_screw'),
    ]
    if KIND == 'door':
        hw += [
            *([
                (n_hinges, 'Concealed cup hinges, 35 mm cup, full overlay, screw-on (Blum CLIP top or similar)',
                 f'{n} door{"s" if n != 1 else ""}', 'hinge'),
                (n_hinges, 'Hinge mounting plates, 0 mm (full overlay)', 'one per hinge', 'hinge_plate'),
                (n_hinges * 2, 'Euro screws, 6.3 x 13 mm', 'hinge mounting plates, 2 each', 'slide_screw_euro'),
                (n_hinges * 2, 'Euro screws, 6.3 x 13 mm', 'hinge cups, 2 each (5 mm holes are drilled, Blum 45/9.5)', 'slide_screw_euro'),
            ] if HINGES == 'blum' else [
                (n_hinges, 'Concealed cup hinges, 35 mm cup, frameless full overlay, soft close, with clip-on plates '
                 'and screws (Chibery 110 deg, 20-pack)', f'{n} door{"s" if n != 1 else ""}' + ' - the screws come with them', 'hinge_generic'),
            ]),
        ]
    title = (f'{"Drawer fronts" if KIND == "drawer" else "Doors"} {STYLE} {fmt(WIDTH)}w - '
             + ', '.join(fmt(h) for h in HEIGHTS) + ' high')
    hw_text, hw_path = hardware_list(title, hw)
    msg += '\n\nHARDWARE\n' + hw_text + (f'\n\nSaved to:\n{hw_path}' if hw_path else '')
    print(msg)
    if PROMPT:
        ui.messageBox(msg, 'Door / Drawer Front Builder')
    return msg
