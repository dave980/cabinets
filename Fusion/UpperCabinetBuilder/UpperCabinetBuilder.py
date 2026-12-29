"""
Upper Cabinet Builder for Autodesk Fusion
==========================================
Builds a parametric wall (upper) cabinet: frameless box with full-overlay
doors, Blum-style hinges, adjustable shelves and confirmat joinery - the same
construction as BaseCabinetBuilder.

How to use
----------
1. In Fusion: Utilities > Scripts and Add-Ins > "+" > "Link an existing
   script", choose this UpperCabinetBuilder folder, then Run.
2. You'll be asked for the width and the height in inches. Depth is preset to
   the standard 12". Standard heights are 30", 36" and 42"; with the usual
   18" gap over a 36" counter the cabinet bottom sits 54" off the floor.
3. A new design is created. Everything is driven by User Parameters, so you
   can still change width, height, depth, ply thickness, hinge and shelf-pin
   specs afterwards (Modify > Change Parameters). Re-run the script to change
   the number of doors or shelves.

What it builds
--------------
  - Sides, top and bottom (between the sides), back (between the sides,
    behind the top and bottom), top and bottom hanging rails in front of the
    back - screw through the rails into the studs.
  - One full-overlay door, or two once the cabinet is wider than
    DOOR_SPLIT_WIDTH. Blum-style: 35 mm cups in the door backs, mounting plate
    pilot holes in the sides 37 mm from the front, 32 mm apart.
  - Adjustable shelves on 5 mm pins: one shelf, or two when the inside is
    32" or taller. Two rows of pin holes (32 mm spacing) in each side.
  - Confirmat (7 x 50 mm) holes: through the sides into the top, bottom,
    back and both rails, and through the back into the rear edges of the top
    and bottom. Countersunk clearance holes and pilots, as in the base script.

Layout: X = width (left side at X=0), Y = depth (front at Y=0, wall at +Y),
Z = height (cabinet bottom at Z=0). Doors sit in front of Y=0.
"""
import math
import adsk.core, adsk.fusion

CSK_TAPER = '-45 deg'          # 90 degree countersink: narrows going into the panel
PROMPT = True                  # ask for width/height when run from Fusion
WIDTH = 30                     # inches
HEIGHT = 30                    # inches; standard 30, 36 or 42
DEPTH = 12                     # standard upper cabinet depth, front to wall
DOOR_SPLIT_WIDTH = 21          # wider than this (inches) gets two doors
HINGE_SIDE = 'left'            # hinge side for a single door, looking at the front
BLIND = None                   # blind corner: None, or 'left'/'right' = the side hidden by the next cabinet
BLIND_DOOR_WIDTH = 15          # blind corner: width of the one door, on the open side (inches)
MATERIAL = 'plywood'           # carcass and doors: 'plywood' or 'melamine'
PLY = '3/4'                    # carcass and doors: 3/4, 5/8, or measured (0.71, 18 mm)
BOX_PLY = '5/8'                # shelves
THIN_PLY = '1/4'               # not used here (drawer bottoms on base cabinets)
BACK_PLY = '1/8'               # back panel: 1/8 hardboard in a groove (no fasteners); 1/2 or more is confirmat-screwed
HINGES = 'generic'            # 'generic' (Chibery: screws in the box) or 'blum' (Euro screws, 45/9.5 cup holes)
DADO = True                    # sit the top and bottom in rabbets at the ends of each side

A = '50 in'                    # sketch anchor offset (keeps dimensions positive)
A_CM = 127.0

NEW = adsk.fusion.FeatureOperations.NewBodyFeatureOperation
CUT = adsk.fusion.FeatureOperations.CutFeatureOperation
HORIZ = adsk.fusion.DimensionOrientations.HorizontalDimensionOrientation
VERT = adsk.fusion.DimensionOrientations.VerticalDimensionOrientation


def vi(expr):
    return adsk.core.ValueInput.createByString(expr)


def mp(kind, u, v):
    if kind == 'XY':
        return adsk.core.Point3D.create(u, v, 0)
    if kind == 'XZ':
        return adsk.core.Point3D.create(u, 0, v)
    return adsk.core.Point3D.create(0, u, v)          # YZ plane: u = Y, v = Z


class Builder:
    """Same sketch/extrude helpers as BaseCabinetBuilder."""

    def __init__(self, design):
        self.design = design
        self.um = design.unitsManager
        self.up = design.userParameters
        self.tl = design.timeline

    def ev(self, expr):
        return self.um.evaluateExpression(expr, 'cm')

    def param(self, name, expr, unit='in', comment=''):
        self.up.add(name, vi(expr), unit, comment)

    def setup_sketch(self, comp, kind, name):
        plane = {'XY': comp.xYConstructionPlane, 'XZ': comp.xZConstructionPlane,
                 'YZ': comp.yZConstructionPlane}[kind]
        sk = comp.sketches.add(plane)
        sk.name = name
        o = sk.modelToSketchSpace(mp(kind, 0, 0))
        pu = sk.modelToSketchSpace(mp(kind, 1, 0))
        u_is_x = abs(pu.x - o.x) > abs(pu.y - o.y)
        uo, vo = (HORIZ, VERT) if u_is_x else (VERT, HORIZ)
        anc = sk.sketchPoints.add(sk.modelToSketchSpace(mp(kind, -A_CM, -A_CM)))
        anc.isFixed = True
        n = sk.xDirection.crossProduct(sk.yDirection)
        s = {'XY': n.z, 'XZ': n.y, 'YZ': n.x}[kind]
        return sk, anc, uo, vo, (1 if s > 0 else -1)

    @staticmethod
    def tp(a, b):
        return adsk.core.Point3D.create((a.x + b.x) / 2 + 0.7, (a.y + b.y) / 2 + 0.7, 0)

    def rect(self, comp, kind, name, u0, du, v0, dv):
        sk, anc, uo, vo, sg = self.setup_sketch(comp, kind, name)
        sk.isComputeDeferred = True
        U0, DU, V0, DV = self.ev(u0), self.ev(du), self.ev(v0), self.ev(dv)
        s = sk.modelToSketchSpace
        p00, p10 = s(mp(kind, U0, V0)), s(mp(kind, U0 + DU, V0))
        p01, p11 = s(mp(kind, U0, V0 + DV)), s(mp(kind, U0 + DU, V0 + DV))
        lines = sk.sketchCurves.sketchLines.addTwoPointRectangle(p00, p11)
        pts = []
        for ln in lines:
            pts += [ln.startSketchPoint, ln.endSketchPoint]

        def near(p):
            return min(pts, key=lambda q: q.geometry.distanceTo(p))
        P00, P10, P01 = near(p00), near(p10), near(p01)
        dims = sk.sketchDimensions
        ag = anc.geometry
        dims.addDistanceDimension(anc, P00, uo, self.tp(ag, p00)).parameter.expression = f'( {u0} ) + {A}'
        dims.addDistanceDimension(anc, P00, vo, self.tp(ag, p01)).parameter.expression = f'( {v0} ) + {A}'
        dims.addDistanceDimension(P00, P10, uo, self.tp(p00, p10)).parameter.expression = du
        dims.addDistanceDimension(P00, P01, vo, self.tp(p00, p01)).parameter.expression = dv
        sk.isComputeDeferred = False
        return sk, sg

    def extrude(self, comp, sk, sg, w0, dw, op, bodies=None, axis_dir=1, taper=None):
        """Extrude from model coordinate w0 (along the plane normal axis) by dw,
        towards +axis (axis_dir=1) or -axis (axis_dir=-1)."""
        profs = adsk.core.ObjectCollection.create()
        for p in sk.profiles:
            profs.add(p)
        ext = comp.features.extrudeFeatures
        inp = ext.createInput(profs, op)
        if abs(self.ev(w0)) > 1e-9:
            inp.startExtent = adsk.fusion.OffsetStartDefinition.create(
                vi(w0 if sg > 0 else f'-( {w0} )'))
        d = (adsk.fusion.ExtentDirections.PositiveExtentDirection if sg * axis_dir > 0
             else adsk.fusion.ExtentDirections.NegativeExtentDirection)
        dist = adsk.fusion.DistanceExtentDefinition.create(vi(dw))
        if taper:
            inp.setOneSideExtent(dist, d, vi(taper))
        else:
            inp.setOneSideExtent(dist, d)
        if bodies:
            inp.participantBodies = bodies
        return ext.add(inp)

    def part(self, parent, name, x0, dx, y0, dy, z0, dz):
        occ = parent.occurrences.addNewComponent(adsk.core.Matrix3D.create())
        comp = occ.component
        comp.name = name
        sk, sg = self.rect(comp, 'XY', name, x0, dx, y0, dy)
        body = self.extrude(comp, sk, sg, z0, dz, NEW).bodies.item(0)
        body.name = name
        if MATERIAL in ('melamine', 'mdf') and 'PlyThick' in (dx, dy, dz):
            body.attributes.add('CabinetTools', 'material', MATERIAL)   # the CNC export keeps these on their own sheets
        return comp, body

    def cut(self, comp, body, name, x0, dx, y0, dy, z0, dz):
        sk, sg = self.rect(comp, 'XY', name, x0, dx, y0, dy)
        self.extrude(comp, sk, sg, z0, dz, CUT, [body])

    def circles(self, comp, kind, name, centers, dia):
        """Equal circles at (u, v) centres; a circle sharing a coordinate with
        one already placed is lined up with it instead of dimensioned."""
        sk, anc, uo, vo, sg = self.setup_sketch(comp, kind, name)
        sk.isComputeDeferred = True
        dims = sk.sketchDimensions
        geo = sk.geometricConstraints
        r = self.ev(dia) / 2
        ag = anc.geometry
        placed = []
        first = None
        same_v = geo.addHorizontalPoints if vo == VERT else geo.addVerticalPoints
        same_u = geo.addVerticalPoints if uo == HORIZ else geo.addHorizontalPoints
        for ue, ve in centers:
            U, V = self.ev(ue), self.ev(ve)
            c = sk.sketchCurves.sketchCircles.addByCenterRadius(sk.modelToSketchSpace(mp(kind, U, V)), r)
            cp = c.centerSketchPoint
            tpt = self.tp(ag, cp.geometry)
            pv = next((p for (pu_, pv_, p) in placed if abs(pv_ - V) < 1e-6), None)
            pu = next((p for (pu_, pv_, p) in placed if abs(pu_ - U) < 1e-6), None)
            if pv:
                same_v(pv, cp)
            else:
                dims.addDistanceDimension(anc, cp, vo, tpt).parameter.expression = f'( {ve} ) + {A}'
            if pu:
                same_u(pu, cp)
            else:
                dims.addDistanceDimension(anc, cp, uo, tpt).parameter.expression = f'( {ue} ) + {A}'
            if first is None:
                dims.addDiameterDimension(c, self.tp(cp.geometry, cp.geometry)).parameter.expression = dia
                first = c
            else:
                geo.addEqual(first, c)
            placed.append((U, V, cp))
        sk.isComputeDeferred = False
        return sk, sg

    def bore(self, comp, body, kind, name, centers, dia, w0, dw, axis_dir=1):
        sk, sg = self.circles(comp, kind, name, centers, dia)
        self.extrude(comp, sk, sg, w0, dw, CUT, [body], axis_dir)

    def spread(self, s, e):
        """Confirmat positions along a span from s to e (model expressions)."""
        s, e = f'( {s} )', f'( {e} )'
        L = self.ev(e) - self.ev(s)
        inch = 2.54
        inset, sp = self.ev('ConfirmatEdgeInset'), self.ev('ConfirmatMaxSpacing')
        if L < 3 * inch:
            return [f'( {s} + {e} ) / 2']
        if L < 2 * inset + 2 * inch:
            return [f'{s} + ( {e} - {s} ) / 4', f'{s} + ( {e} - {s} ) * 3 / 4']
        n = max(2, math.ceil((L - 2 * inset) / sp - 1e-9) + 1)
        return [f'{s} + ConfirmatEdgeInset + ( {e} - {s} - 2 * ConfirmatEdgeInset ) * {k} / {n - 1}'
                for k in range(n)]

    def confirmat(self, face, edge, kind, name, centers, outer, adir, face_t='PlyThick'):
        """Screw goes in through the outer face of `face` (at model coordinate
        `outer`, panel thickness face_t), travelling adir (+1 / -1) along the
        plane's normal axis, into the edge of `edge`. face/edge = (comp, body)."""
        T = f'( {face_t} )'      # bracketed: face_t can be an expression (a side thinned by a dado)
        fc, fb = face
        ec, eb = edge
        sk, sg = self.circles(fc, kind, f'{name} clearance', centers, 'ConfirmatShankHole')
        a = f'{outer} - 1 mm' if adir > 0 else f'{outer} - {T} - 1 mm'
        self.extrude(fc, sk, sg, a, f'{T} + 2 mm', CUT, [fb])
        sk, sg = self.circles(fc, kind, f'{name} countersink', centers, 'ConfirmatHeadDia')
        self.extrude(fc, sk, sg, outer, '( ConfirmatHeadDia - ConfirmatShankHole ) / 2', CUT, [fb],
                     axis_dir=adir, taper=CSK_TAPER)
        sk, sg = self.circles(ec, kind, f'{name} pilot', centers, 'ConfirmatPilot')
        iface = f'{outer} + {T}' if adir > 0 else f'{outer} - {T}'
        a = f'{iface} - 1 mm' if adir > 0 else f'{iface} - ( ConfirmatLength - {T} + 2 mm )'
        self.extrude(ec, sk, sg, a, f'ConfirmatLength - {T} + 3 mm', CUT, [eb])
        return len(centers)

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


def ask(ui):
    global WIDTH, HEIGHT, HINGE_SIDE, PLY, BOX_PLY, BACK_PLY, MATERIAL
    title = 'Upper Cabinet Builder'
    v, cancelled = ui.inputBox(f'Cabinet width in inches.\nDoors: one up to {DOOR_SPLIT_WIDTH}", two above that.',
                               title, fmt(WIDTH))
    if cancelled:
        return False
    WIDTH = float(v)
    if not BLIND and WIDTH <= DOOR_SPLIT_WIDTH:            # one door: ask which way it opens
        while True:
            v, cancelled = ui.inputBox('Which side are the hinges on, looking at the front of the cabinet?\n\n'
                   'left  = hinges on the left, door swings open to the left (pull on the right)\n'
                   'right = hinges on the right, door swings open to the right (pull on the left)', title, HINGE_SIDE)
            if cancelled:
                return False
            v = v.strip().lower()
            if v in ('left', 'right', 'l', 'r'):
                HINGE_SIDE = 'left' if v.startswith('l') else 'right'
                break
            ui.messageBox('Please type left or right.', title)
    v, cancelled = ui.inputBox(f'Cabinet height in inches (standard 30, 36 or 42).\n'
                               f'Depth is preset to the standard {DEPTH}"; change CabinetDepth in '
                               'Change Parameters if you need to.',
                               'Upper Cabinet Builder', fmt(HEIGHT))
    if cancelled:
        return False
    HEIGHT = float(v)
    while True:
        v, cancelled = ui.inputBox('Carcass and door material: plywood, melamine or mdf?\n\n'
                                   'Melamine: the shelves and back stay plywood, and the exposed edges need '
                                   'iron-on edge banding.\nMDF: painted afterwards; shelves and back stay plywood.',
                                   title, MATERIAL)
        if cancelled:
            return False
        v = v.strip().lower()
        if v[:1] in ('p', 'm'):
            MATERIAL = 'plywood' if v.startswith('p') else 'mdf' if v.startswith('md') else 'melamine'
            break
        ui.messageBox('Please type plywood, melamine or mdf.', title)
    plies = []
    for d, prompt in ((PLY, PLY_PROMPT), (BOX_PLY, SHELF_PROMPT), (BACK_PLY, THIN_PROMPT)):
        v = ask_ply(ui, title, d, prompt)
        if v is None:
            return False
        plies.append(v)
    PLY, BOX_PLY, BACK_PLY = plies
    return True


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
    return v if 0.1 <= v < 1.5 else None


PLY_PROMPT = ('Plywood thickness for the carcass and doors?\n\n'
              '3/4 or 5/8 for nominal sheets, or type the measured thickness, e.g. 0.71 or 18 mm.\n'
              'Nominal plywood is usually a little thinner than its name, so measure once you have it.')


SHELF_PROMPT = ('Thickness for the shelves?\n\n'
                '5/8 saves plywood; type the same as the carcass to use one sheet type.')
THIN_PROMPT = ('Thickness for the back panel?\n\n'
               '1/8 hardboard (or the measured thickness). It slides down into grooves in the sides and the '
               'bottom, in front of the hanging rails, and needs no fasteners.\n'
               'A back 1/2" or thicker is screwed with confirmats instead.')


def ask_ply(ui, title, default, prompt=PLY_PROMPT):
    """Ask for a plywood thickness. Returns the text typed, or None if cancelled."""
    while True:
        v, cancelled = ui.inputBox(prompt, title, default)
        if cancelled:
            return None
        if ply_inches(v) is not None:
            return v.strip()
        ui.messageBox(f'"{v}" is not a thickness I can read. Try 3/4, 5/8, 1/4, 0.71 or 18 mm.', title)


def run(_context: str):
    app = adsk.core.Application.get()
    ui = app.userInterface
    if PROMPT and not ask(ui):
        return
    if min(WIDTH, HEIGHT, DEPTH) <= 0:
        raise ValueError('Width, height and depth must be positive.')

    app.documents.add(adsk.core.DocumentTypes.FusionDesignDocumentType)
    design = adsk.fusion.Design.cast(app.activeProduct)
    design.designType = adsk.fusion.DesignTypes.ParametricDesignType
    root = design.rootComponent
    b = Builder(design)
    P = b.param

    # ---------- parameters ----------
    P('CabinetWidth', f'{fmt(WIDTH)} in', comment='Side to side, outside of carcass')
    P('CabinetHeight', f'{fmt(HEIGHT)} in', comment='Top to bottom (standard 30, 36 or 42)')
    P('CabinetDepth', f'{fmt(DEPTH)} in', comment='Front of carcass to wall (standard 12")')
    P('PlyThick', f'{ply_inches(PLY):.4f} in', comment='Sides, top, bottom, rails, doors')
    P('ShelfThick', f'{ply_inches(PLY):.4f} in', comment='Shelves: carcass ply (stiffer than thinner stock)')
    P('PlyThin', f'{ply_inches(BACK_PLY):.4f} in', comment='Back panel')
    grooved = ply_inches(BACK_PLY) < 0.5
    P('BackGrooveDepth', '0.25 in' if grooved else '0 in',
      comment='Thin back: groove depth in the sides and bottom (back slides in, no fasteners)')
    P('BackFit', '0.3 mm', comment='Extra groove width so the back slides in')
    P('HangRailWidth', '3.5 in', comment='Top and bottom hanging rails')
    P('DoorGap', '0.125 in', comment='Gap between doors, and split top/bottom')
    if BLIND:
        P('BlindDoorWidth', f'{fmt(BLIND_DOOR_WIDTH)} in', comment=f'Blind corner: door on the open side ({BLIND} side is blind)')
    P('wiggle', '( 1 / 64 ) * 1 in', comment='Glue room in joints')
    P('DadoDepth', 'PlyThick / 3' if DADO else '0 in', comment='Rabbet for the top and bottom, into each side')
    P('DadoFit', '0.2 mm' if DADO else '0 in', comment='Extra rabbet width so the panel slides in')
    P('DadoRunout', '0.125 in' if DADO else '0 in', comment='Rabbet runs past the back of the top/bottom by the bit radius')
    P('ConfirmatLength', '50 mm', comment='Confirmat screw length (7 x 50)')
    P('ConfirmatShankHole', '7 mm', comment='Clearance hole through the face panel')
    P('ConfirmatPilot', '5 mm', comment='Pilot hole into the mating edge')
    P('ConfirmatHeadDia', '10 mm', comment='Countersink diameter at the face')
    P('ConfirmatEdgeInset', '2 in', comment='End of a joint to the first screw')
    P('ConfirmatMaxSpacing', '8 in', comment='Most space between screws')
    P('HingeCupDia', '35 mm', comment='Blum-style cup hinge')
    P('HingeCupDepth', '12.5 mm')
    P('HingeCupInset', '22.5 mm', comment='Door hinge edge to cup centre')
    P('HingeCupScrewOffset', '9.5 mm', comment='Cup screws: Blum 45/9.5 pattern, this far in from the cup centre')
    P('HingeCupScrewSpacing', '45 mm', comment='Cup screws: apart, along the door edge')
    P('HingeCupScrewDepth', '11 mm', comment='Cup screw holes: 5 mm for Euro screws')
    P('HingeFromEnd', '3.5 in', comment='Door top/bottom edge to cup centre')
    P('HingePlateSetback', '37 mm', comment='Carcass front edge to mounting plate screws')
    P('HingePlateHoleSpacing', '32 mm', comment='Mounting plate screws, vertical centres')
    P('HingePlateHoleDia', '5 mm' if HINGES == 'blum' else '1/8 in', comment='Plate holes: 5 mm for Euro screws (Blum), 1/8" pilots for the screws that come with generic hinges')
    P('HingePlateHoleDepth', '12 mm')
    P('ShelfPinDia', '5 mm')
    P('ShelfPinDepth', '10 mm')
    P('ShelfPinSpacing', '32 mm', comment='Vertical spacing of shelf pin holes')
    P('ShelfPinFromFront', '2 in', comment='Carcass front edge to front row of pin holes')
    P('ShelfPinFromBack', '2 in', comment='Hanging rail face to back row of pin holes')
    P('ShelfPinEndInset', '2 in', comment='Inside top/bottom to first pin hole')
    P('ShelfClear', '( 1 / 32 ) * 1 in', comment='Shelf clearance per side')
    P('ShelfFrontSetback', '0.25 in', comment='Carcass front to shelf front')
    P('ShelfRearClear', '0.25 in', comment='Shelf back to hanging rail face')
    # derived
    P('InnerHeight', 'CabinetHeight - 2 * PlyThick', comment='Inside, bottom to top')
    if grooved:   # rails against the wall, the back in grooves just in front of them
        P('PanelDepth', 'CabinetDepth', comment='Top and bottom, full depth')
        P('RailFront', 'CabinetDepth - PlyThick', comment='Front face of the hanging rails (against the wall)')
        P('BackFront', 'RailFront - PlyThin - BackFit', comment='Inside depth: front face of the back panel')
    else:
        P('PanelDepth', 'CabinetDepth - PlyThin', comment='Top and bottom, front to back panel')
        P('RailFront', 'CabinetDepth - PlyThin - PlyThick', comment='Front face of the hanging rails')
        P('BackFront', 'RailFront', comment='Inside depth: front face of the hanging rails')

    # ---------- checks ----------
    inch = 2.54
    problems = []
    if b.ev('InnerHeight') < 10 * inch:
        problems.append('Cabinet is too short')
    if b.ev('CabinetWidth - 2 * PlyThick') < 4 * inch:
        problems.append('Cabinet is too narrow')
    if b.ev('BackFront') < 5 * inch:
        problems.append('Cabinet is too shallow')
    if b.ev('ConfirmatLength - PlyThick') < 0.75 * inch:
        problems.append('Confirmat screws are too short for this panel thickness')
    if b.ev('HingeCupDepth') > b.ev('PlyThick') - 0.1 * inch:
        problems.append('Doors are too thin for the hinge cup depth')
    if BLIND and (b.ev('BlindDoorWidth') < 8 * inch or b.ev('CabinetWidth - BlindDoorWidth - DoorGap') < 6 * inch):
        problems.append('Blind corner: the door must be at least 8" wide and leave at least 6" of blind panel')
    if problems:
        app.activeDocument.close(False)
        raise ValueError('Cannot build:\n' + '\n'.join(problems))

    W, D, H, T, Th = 'CabinetWidth', 'CabinetDepth', 'CabinetHeight', 'PlyThick', 'PlyThin'
    RW = 'HangRailWidth'
    ix0, iw = T, f'{W} - 2 * {T}'
    dx0, dw = f'{T} - DadoDepth', f'{W} - 2 * ( {T} - DadoDepth )'   # top and bottom, into the rabbets

    # ---------- carcass ----------
    start = b.tl.count
    left, left_b = b.part(root, 'Left Side', '0 in', T, '0 in', D, '0 in', H)
    right, right_b = b.part(root, 'Right Side', f'{W} - {T}', T, '0 in', D, '0 in', H)
    if DADO:   # rabbets at the top and bottom ends of each side, stopped at the back panel
        for nm, z0 in (('Top rabbet', f'{H} - {T} - DadoFit'), ('Bottom rabbet', '-1 in')):
            zl = f'{T} + DadoFit + 1 in'
            b.cut(left, left_b, nm, f'{T} - DadoDepth', 'DadoDepth + 1 mm', '-1 in', 'PanelDepth + DadoRunout + 1 in',
                  z0, zl)
            b.cut(right, right_b, nm, f'{W} - {T} - 1 mm', 'DadoDepth + 1 mm', '-1 in',
                  'PanelDepth + DadoRunout + 1 in', z0, zl)
    top = b.part(root, 'Top', dx0, dw, '0 in', 'PanelDepth', f'{H} - {T}', T)
    bottom = b.part(root, 'Bottom', dx0, dw, '0 in', 'PanelDepth', '0 in', T)
    thin_back = b.ev('PlyThin') < 0.5 * inch
    if thin_back:   # slides down grooves in the sides into a groove in the bottom; the top holds it in
        gy0, gdy, gz0 = 'BackFront', f'{Th} + BackFit', f'{T} - BackGrooveDepth'
        for side, sb, x0 in ((left, left_b, f'{T} - BackGrooveDepth'), (right, right_b, f'{W} - {T} - 1 mm')):
            b.cut(side, sb, 'Back groove', x0, 'BackGrooveDepth + 1 mm', gy0, gdy, '-1 in', f'{H} + 2 in')
        b.cut(bottom[0], bottom[1], 'Back groove', '-1 in', f'{W} + 2 in', gy0, gdy, gz0, 'BackGrooveDepth + 1 mm')
        back = b.part(root, 'Back', f'{T} - BackGrooveDepth + 0.5 mm', f'{W} - 2 * ( {T} - BackGrooveDepth ) - 1 mm',
                      'BackFront + BackFit / 2', Th, f'{gz0} + 0.5 mm', f'{H} - {T} - 1 mm - ( {gz0} ) - 0.5 mm')
    else:
        back = b.part(root, 'Back', ix0, iw, 'PanelDepth', Th, '0 in', H)
    trail = b.part(root, 'Top Hanging Rail', ix0, iw, 'RailFront', T, f'{H} - {T} - {RW}', RW)
    brail = b.part(root, 'Bottom Hanging Rail', ix0, iw, 'RailFront', T, T, RW)
    b.group(start, 'Carcass')

    # ---------- confirmat screw holes ----------
    start = b.tl.count
    back_ok = b.ev('PlyThin') >= 0.5 * inch
    rail_mid = f'( RailFront + {T} / 2 )'
    side_joints = [  # (name, edge part, centres as (y, z))
        ('Top', top, [(y, f'{H} - {T} / 2') for y in b.spread('0 in', 'PanelDepth')]),
        ('Bottom', bottom, [(y, f'{T} / 2') for y in b.spread('0 in', 'PanelDepth')]),
        ('Top rail', trail, [(rail_mid, z) for z in b.spread(f'{H} - {T} - {RW}', f'{H} - {T}')]),
        ('Bottom rail', brail, [(rail_mid, z) for z in b.spread(T, f'{T} + {RW}')]),
    ]
    if back_ok:   # between the rails, so back and rail screws don't crowd each other
        side_joints.append(('Back', back, [(f'{D} - {Th} / 2', z)
                                           for z in b.spread(f'{T} + {RW}', f'{H} - {T} - {RW}')]))
    screws = 0
    for nm, edge, centres in side_joints:
        ft = f'{T} - DadoDepth' if nm in ('Top', 'Bottom') else T
        screws += b.confirmat((left, left_b), edge, 'YZ', f'L {nm}', centres, '0 in', 1, ft)
        screws += b.confirmat((right, right_b), edge, 'YZ', f'R {nm}', centres, W, -1, ft)
    if back_ok:   # through the back into the rear edges of the top and bottom
        xs = b.spread(T, f'{W} - {T}')
        screws += b.confirmat(back, top, 'XZ', 'Back to top', [(x, f'{H} - {T} / 2') for x in xs], D, -1, Th)
        screws += b.confirmat(back, bottom, 'XZ', 'Back to bottom', [(x, f'{T} / 2') for x in xs], D, -1, Th)
    b.group(start, 'Confirmat holes')

    def side_bore(side, depth):
        if side == 'left':
            return left, left_b, f'{T} - {depth}', f'{depth} + 1 mm'
        return right, right_b, f'{W} - {T} - 1 mm', f'{depth} + 1 mm'

    # ---------- doors and hinges ----------
    start = b.tl.count
    occ = root.occurrences.addNewComponent(adsk.core.Matrix3D.create())
    dcomp = occ.component
    dcomp.name = 'Doors'
    dz0, dh = '( DoorGap / 2 )', f'( {H} - DoorGap )'
    n_blind = 0
    if BLIND:
        # one door on the open side, hinged on that side; a fixed blind panel over the rest
        if BLIND == 'left':
            leaves = [('', f'{W} - BlindDoorWidth', 'BlindDoorWidth', 'right')]
            bx, bdx = '0 in', f'{W} - BlindDoorWidth - DoorGap'
        else:
            leaves = [('', '0 in', 'BlindDoorWidth', 'left')]
            bx, bdx = 'BlindDoorWidth + DoorGap', f'{W} - BlindDoorWidth - DoorGap'
        b.part(dcomp, 'Blind Panel', bx, bdx, f'-{T}', T, dz0, dh)
        n_blind = 1
    elif WIDTH > DOOR_SPLIT_WIDTH:
        leaves = [('L', '0 in', f'{W} / 2 - DoorGap / 2', 'left'),
                  ('R', f'{W} / 2 + DoorGap / 2', f'{W} / 2 - DoorGap / 2', 'right')]
    else:
        leaves = [('', '0 in', W, HINGE_SIDE)]
    hz = [f'{dz0} + HingeFromEnd', f'{dz0} + {dh} - HingeFromEnd']
    if b.ev(dh) > 40 * inch:
        hz.insert(1, f'{dz0} + {dh} / 2')
    for tag, x0, dx, side in leaves:
        name = f'Door {tag}'.strip()
        dc, db = b.part(dcomp, name, x0, dx, f'-{T}', T, dz0, dh)
        hx = f'{x0} + HingeCupInset' if side == 'left' else f'{x0} + {dx} - HingeCupInset'
        b.bore(dc, db, 'XZ', 'Hinge cups', [(hx, z) for z in hz], 'HingeCupDia',
               '1 mm', 'HingeCupDepth + 1 mm', axis_dir=-1)
        sx = f'{hx} + HingeCupScrewOffset' if side == 'left' else f'{hx} - HingeCupScrewOffset'
        HINGES == 'blum' and b.bore(dc, db, 'XZ', 'Hinge cup screws', [(sx, f'{z} {pm} HingeCupScrewSpacing / 2') for z in hz
                                                  for pm in '+-'], 'HingePlateHoleDia',
               '1 mm', 'HingeCupScrewDepth + 1 mm', axis_dir=-1)
        pc, pb, w0, dw = side_bore(side, 'HingePlateHoleDepth')
        plate = []
        for z in hz:
            plate += [('HingePlateSetback', f'{z} + HingePlateHoleSpacing / 2'),
                      ('HingePlateSetback', f'{z} - HingePlateHoleSpacing / 2')]
        b.bore(pc, pb, 'YZ', f'Hinge plates {side}', plate, 'HingePlateHoleDia', w0, dw)
    b.group(start, 'Doors')

    # ---------- adjustable shelves ----------
    start = b.tl.count
    rows = int((b.ev('InnerHeight') - 2 * b.ev('ShelfPinEndInset')) // b.ev('ShelfPinSpacing')) + 1
    nshelves = 2 if b.ev('InnerHeight') >= 32 * inch else 1
    shelf_note = 'no shelf (too short for pin holes)'
    n_shelves = 0
    if rows >= 3:
        n_shelves = nshelves
        occ = root.occurrences.addNewComponent(adsk.core.Matrix3D.create())
        scomp = occ.component
        scomp.name = 'Shelves'
        centre = f'( {H} / 2 )'
        zs = [f'{centre} + ( {k} - {fmt((rows - 1) / 2)} ) * ShelfPinSpacing' for k in range(rows)]
        cols = ['ShelfPinFromFront', 'BackFront - ShelfPinFromBack']
        pins = [(y, z) for y in cols for z in zs]
        for side in ('left', 'right'):
            pc, pb, w0, dw = side_bore(side, 'ShelfPinDepth')
            b.bore(pc, pb, 'YZ', f'Shelf pins {side}', pins, 'ShelfPinDia', w0, dw)
        for j in range(1, nshelves + 1):
            row = round(rows * j / (nshelves + 1)) if nshelves > 1 else rows // 2
            row = min(max(row, 0), rows - 1)
            b.part(scomp, f'Shelf {j}', f'{T} + ShelfClear', f'{W} - 2 * ( {T} + ShelfClear )',
                   'ShelfFrontSetback', 'BackFront - ShelfRearClear - ShelfFrontSetback',
                   f'{zs[row]} + ShelfPinDia / 2', 'ShelfThick')
        shelf_note = f'{nshelves} {"shelf" if nshelves == 1 else "shelves"} on {rows} rows of pin holes'
        b.group(start, 'Shelves')

    app.activeViewport.fit()
    msg = (f'Built a {fmt(WIDTH)}" x {fmt(HEIGHT)}" upper cabinet, {b.ev(D) / inch:.3g}" deep.\n'
           f'Thicknesses: carcass {PLY} {MATERIAL} ({ply_inches(PLY):.3f}"), shelves {PLY} ({ply_inches(PLY):.3f}"), '
           f'back {BACK_PLY} ({ply_inches(BACK_PLY):.3f}").\n'
           f'{len(leaves)} door{"s" if len(leaves) > 1 else ""}'
           + (f' hinged on the {leaves[0][3]}' if len(leaves) == 1 else '')
           + f', {len(hz)} hinges per door, {shelf_note}.\n'
           f'{screws} confirmat screw holes'
           + ('' if back_ok else ' (thin back: slides into grooves in the sides and bottom, no fasteners)')
           + ('\nMDF carcass and doors, to be painted: seal every edge with a shellac or oil primer first, '
              'sand, then two coats of cabinet enamel.' if MATERIAL == 'mdf' else ''))

    # ---------- hardware list ----------
    n_leaves = len(leaves)
    n_hinges = n_leaves * len(hz)
    euro = abs(b.ev('HingePlateHoleDia') - 0.5) < 0.01          # 5 mm holes -> Euro screws
    studs = max(1, int(WIDTH // 16) + 1)
    hw = [
        (screws, 'Confirmat screws, 7 x 50 mm', 'carcass joinery', 'confirmat'),
        *([
            (n_hinges, 'Concealed cup hinges, 35 mm cup, full overlay, screw-on (Blum CLIP top or similar)',
             f'{n_leaves} door{"s" if n_leaves != 1 else ""}', 'hinge'),
            (n_hinges, 'Hinge mounting plates, 0 mm (full overlay)', 'one per hinge', 'hinge_plate'),
            (n_hinges * 2, 'Euro screws, 6.3 x 13 mm', 'hinge mounting plates, 2 each', 'slide_screw_euro'),
            (n_hinges * 2, 'Euro screws, 6.3 x 13 mm', 'hinge cups, 2 each (5 mm holes are drilled, Blum 45/9.5)', 'slide_screw_euro'),
        ] if HINGES == 'blum' else [
            (n_hinges, 'Concealed cup hinges, 35 mm cup, frameless full overlay, soft close, with clip-on plates '
             'and screws (Chibery 110 deg, 20-pack)', f'{n_leaves} door{"s" if n_leaves != 1 else ""}' + ' - the screws come with them', 'hinge_generic'),
        ]),
        (n_shelves * 4, 'Shelf pins, 5 mm', '4 per shelf', 'shelf_pin'),
        (n_leaves, 'Pulls or knobs', 'one per door; holes are not drilled here', 'pull'),
        (n_blind * 4, '#8 x 1-1/4" screws', 'blind panel, from inside through a cleat or the carcass edges', 'top_screw'),
        (2 * studs, '#10 x 3" cabinet screws', f'through the two hanging rails into the wall studs ({studs} per rail, estimate)', 'wall_screw'),
    ]
    if MATERIAL == 'melamine':   # every door and blind panel edge, front edges of sides, top and bottom, plus 10%
        edge_in = 2 * HEIGHT + 2 * (WIDTH - 2 * b.ev(T) / inch)
        edge_in += sum(2 * (b.ev(dx) + b.ev(dh)) / inch for _, _, dx, _ in leaves)
        if BLIND:
            edge_in += 2 * (b.ev(bdx) + b.ev(dh)) / inch
        hw.append((math.ceil(edge_in * 1.1 / 12), 'Iron-on melamine edge banding, 13/16", feet',
                   'every edge of the doors, and the front edges of the sides, top and bottom', 'edge_band'))
    if not back_ok:
        hw.append((1, 'Wood glue (PVA), bottle', 'back panel: a thin bead in the grooves makes the box stiffer (optional)',
                   'glue'))
    title = f'{"Blind corner upper" if BLIND else "Upper cabinet"} {fmt(WIDTH)}w x {fmt(HEIGHT)}h x {fmt(DEPTH)}d'
    hw_text, hw_path = hardware_list(title, hw)
    msg += '\n\nHARDWARE\n' + hw_text + (f'\n\nSaved to:\n{hw_path}' if hw_path else '')
    print(msg)
    if PROMPT:
        ui.messageBox(msg, 'Upper Cabinet Builder')
    return msg
