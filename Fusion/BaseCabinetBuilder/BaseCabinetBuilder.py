"""
Base Cabinet Builder for Autodesk Fusion
=========================================
Builds a parametric base cabinet with any mix of drawers and door sections.

How to use
----------
1. In Fusion: Utilities > Scripts and Add-Ins > "+" > "Link an existing
   script", choose this BaseCabinetBuilder folder, then Run.
2. You'll be asked for:
     - the sections, TOP to BOTTOM, comma separated. A number is a drawer,
       "door" is a door section:
         5, 6, 8, 10      four drawers, sized in proportion 5:6:8:10
         6, door          a 6" drawer opening over a door that fills the rest
         door             an all-door cabinet
         4, 4, door       two 4" drawers over a door
       With a plain "door" in the list, numbers are drawer openings in inches
       and the door section(s) share whatever is left. Without one, all
       numbers are proportions of the drawer zone ("door 20" gives a door
       section a share too).
     - the width in inches
     - whether to include a top (Yes/No)
     - the height, with the standard filled in: 36" floor to top surface
       with a top (the box is 36" less the top's thickness, so the top lands
       at counter height), or 34 1/2" box height without one (room for a
       1 1/2" countertop)
     - the depth, standard 24" filled in
     - whether to include a back panel (Yes/No). Without one the rear mount
       rails sit flush with the back edge and the drawers get that depth.
3. A new design is created. Everything is driven by User Parameters, so you
   can still change width, CabinetHeight, BaseDepth, ply thickness, slide,
   hinge and shelf-pin specs afterwards (Modify > Change Parameters). To change
   the number or kind of sections, or add/remove the top or back, run the
   script again.

Door sections: one full-overlay door, or two once the cabinet is wider than
DOOR_SPLIT_WIDTH (decided when the script runs). Blum-style hinges: 35 mm cups
in the door backs, mounting plate pilot holes in the carcass side 37 mm from
the front, 32 mm apart. An adjustable shelf sits on 5 mm pins with two rows of
pin holes (32 mm spacing) in each side.

The carcass is drilled for 7 x 50 mm confirmat screws: countersunk clearance
holes through the sides (and the floor) and pilot holes into the mating edges.
See the Confirmat... parameters.

Layout: X = width (left side at X=0), Y = depth (carcass front at Y=0, back at
+Y), Z = height (floor at Z=0). Doors sit in front of Y=0.
"""
import math
import adsk.core, adsk.fusion

CSK_TAPER = '-45 deg'          # 90 degree countersink: narrows going into the panel
PROMPT = True                  # ask for sections/width when run from Fusion
SECTIONS = '5, 6, 8, 10'       # top to bottom, see above
WIDTH = 24                     # inches
DEPTH = 23.5                   # standard base cabinet depth, front of carcass to back (4 sides fit a sheet)
TOP = False                    # build the top panel (standard: top rails, for a countertop)
BACK = True                    # build the back panel
STD_HEIGHT_TOP = 36            # standard: floor to top surface, with a top
STD_HEIGHT_NO_TOP = 34.5       # standard box height under a 1 1/2" countertop
HEIGHT = STD_HEIGHT_TOP        # with a top: floor to top surface; without: box height
DOOR_SPLIT_WIDTH = 21          # wider than this (inches) gets two doors
HINGE_SIDE = 'left'            # hinge side for a single door, looking at the front
MIN_DOOR_OPENING = 8           # inches
MIN_FALSE_OPENING = 3          # inches
SHELF = True                   # adjustable shelf in door sections
BLIND = None                   # blind corner: None, or 'left'/'right' = the side hidden by the next cabinet
BLIND_DOOR_WIDTH = 18          # blind corner: width of the one door, on the open side (inches)
NAME = None                    # cabinet name for the hardware list title (set by the sink/corner scripts)
MATERIAL = 'plywood'           # carcass, doors and fronts: 'plywood', 'melamine' or 'mdf' (painted)
LEGS = False                   # True: adjustable legs under the bottom instead of a kick plate
TOP_OVERHANG = 1.0             # inches the top sticks out past the box (front, sides, back)
FLOOR = False                  # True: no kick and no legs; the bottom sits on the floor (e.g. under a machine)
PLY = '3/4'                    # carcass, doors and fronts: 3/4, 5/8, or measured (0.71, 18 mm)
BOX_PLY = '1/2'                # drawer boxes (shelves are carcass ply)
THIN_PLY = '1/4'               # drawer bottoms (1/4 ply or hardboard)
BACK_PLY = '1/8'               # back panel: 1/8 hardboard in a groove (no fasteners); 1/2 or more is confirmat-screwed
SYSTEM32 = True                # sides drilled on the 32 mm system: the same holes take slides, hinge plates and
                               # shelf pins, so every side of one height and depth is the same part
GRID_START = 16.0             # mm from the top of the bottom panel to the lowest row of 32 mm holes
HINGES = 'generic'            # 'generic' (Chibery: screws in the box) or 'blum' (Euro screws, 45/9.5 cup holes)
BOTTOM_PLY = None              # drawer bottoms if not THIN_PLY (tool chest: 1/2)
SLIDES = 'vevor'               # 'vevor' (VEVOR 4605S2.500, 100 lb: the stocked slide), 'standard' (FCOUMY 100 lb) or 'heavy' 200 lb (3/4" per side, 53 mm tall)
BOX_TOP_CLEAR = 1.0            # inches, drawer box top to the opening above
BOX_BOTTOM_CLEAR = 0.5         # inches, opening bottom to drawer box bottom
BOTTOM_UP = 0.5                # inches, drawer box lower edge to the bottom groove (tool chest: 1/4)
# carcass / drawer: screw holes, mm from the front end of the cabinet member / drawer member.
# FCOUMY: measured on the slides. VEVOR: the maker's hole chart, 500 mm row (A 64, B 224, C 320, E 192, F 384),
# confirmed with a tape on Dave's slides 2027-01-01 (drawer member: the upright slots, for height adjustment).
FCOUMY_HOLES = dict(carcass=(35, 260, 440), drawer=(27, 230, 395))
SLIDE_SPECS = {
    'vevor': dict(width='0.5 in', height='45 mm', key='slide_pair_vevor', screw='slide_screw',
                  name='VEVOR drawer slides, side mount, full extension, 100 lb',
                  carcass=(35, 259, 355), drawer=(48, 240, 432)),
    'standard': dict(width='0.5 in', height='45 mm', key='slide_pair', screw='slide_screw', **FCOUMY_HOLES,
                     name='Drawer slides, side mount, full extension, 100 lb'),
    'heavy': dict(width='0.75 in', height='2.09 in', key='slide_pair_heavy', screw='slide_screw_heavy', **FCOUMY_HOLES,
                  name='Heavy-duty drawer slides, side mount, full extension, 200 lb'),
}
DADO = True                    # sit the bottom in a dado in each side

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


def parse_sections(text):
    """'false 6, door' -> [('false', 6.0), ('door', None)]
    A number is a drawer, 'door' a door section, 'false N' a fixed false front
    (no drawer box - e.g. over a sink)."""
    out = []
    for tok in text.replace(';', ',').split(','):
        t = tok.strip().lower()
        if not t:
            continue
        if t.startswith('door'):
            rest = t[4:].strip()
            out.append(('door', float(rest) if rest else None))
        elif t.startswith('false'):
            rest = t[5:].strip()
            out.append(('false', float(rest) if rest else 6.0))
        else:
            out.append(('drawer', float(t)))
    return out


class Builder:
    def __init__(self, design):
        self.design = design
        self.um = design.unitsManager
        self.up = design.userParameters
        self.tl = design.timeline

    def ev(self, expr):
        return self.um.evaluateExpression(expr, 'cm')

    def param(self, name, expr, unit='in', comment=''):
        self.up.add(name, vi(expr), unit, comment)

    # ---------- sketch helpers ----------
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

    # ---------- part helpers ----------
    def part(self, parent, name, x0, dx, y0, dy, z0, dz):
        occ = parent.occurrences.addNewComponent(adsk.core.Matrix3D.create())
        comp = occ.component
        comp.name = name
        sk, sg = self.rect(comp, 'XY', name, x0, dx, y0, dy)
        body = self.extrude(comp, sk, sg, z0, dz, NEW).bodies.item(0)
        body.name = name
        if MATERIAL in ('melamine', 'mdf') and 'BasePlyThick' in (dx, dy, dz):
            body.attributes.add('CabinetTools', 'material', MATERIAL)   # the CNC export keeps these on their own sheets
        return comp, body

    def cut(self, comp, body, name, x0, dx, y0, dy, z0, dz):
        sk, sg = self.rect(comp, 'XY', name, x0, dx, y0, dy)
        self.extrude(comp, sk, sg, z0, dz, CUT, [body])

    def circles(self, comp, kind, name, centers, dia):
        """Sketch equal circles at (u, v) centres. A circle that shares a
        coordinate with one already placed is lined up with it rather than
        dimensioned (a second dimension to the same value over-constrains)."""
        sk, anc, uo, vo, sg = self.setup_sketch(comp, kind, name)
        sk.isComputeDeferred = True
        dims = sk.sketchDimensions
        geo = sk.geometricConstraints
        r = self.ev(dia) / 2
        ag = anc.geometry
        placed = []                      # (U, V, sketch point)
        first = None
        # constraint that lines two points up along u (same v) / along v (same u)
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

    def holes(self, comp, body, name, centers, x0, dx, dia='SlidePilotDia'):
        self.bore(comp, body, 'YZ', name, centers, dia, x0, dx)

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

    def confirmat(self, face, edge, kind, name, centers, outer, adir, face_t='BasePlyThick', size=''):
        """Confirmat joint: screw goes in through the outer face of `face`
        (at model coordinate `outer`) travelling in direction adir (+1 / -1)
        along the plane's normal axis, into the edge of `edge`.
        face / edge are (component, body). face_t is the face panel's thickness
        where the screw passes (less than the plywood where the joint is in a dado). size: '' for the
        7 x 50 confirmats, 'Box' for the 5 x 40 ones in drawer boxes thinner than 5/8"."""
        L, SH, HD, PI = (f'Confirmat{size}{k}' for k in ('Length', 'ShankHole', 'HeadDia', 'Pilot'))
        T = f'( {face_t} )'      # bracketed: face_t can be an expression (a side thinned by a dado)
        fc, fb = face
        ec, eb = edge
        # clearance hole through the face panel
        sk, sg = self.circles(fc, kind, f'{name} clearance', centers, SH)
        a = f'{outer} - 1 mm' if adir > 0 else f'{outer} - {T} - 1 mm'
        self.extrude(fc, sk, sg, a, f'{T} + 2 mm', CUT, [fb])
        # 90 degree countersink at the outer face
        sk, sg = self.circles(fc, kind, f'{name} countersink', centers, HD)
        self.extrude(fc, sk, sg, outer, f'( {HD} - {SH} ) / 2', CUT, [fb],
                     axis_dir=adir, taper=CSK_TAPER)
        # pilot into the edge of the mating panel
        sk, sg = self.circles(ec, kind, f'{name} pilot', centers, PI)
        iface = f'{outer} + {T}' if adir > 0 else f'{outer} - {T}'
        a = f'{iface} - 1 mm' if adir > 0 else f'{iface} - ( {L} - {T} + 2 mm )'
        self.extrude(ec, sk, sg, a, f'{L} - {T} + 3 mm', CUT, [eb])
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


MDF_NOTE = ('MDF carcass and fronts, to be painted: seal every edge with a shellac or oil primer first (MDF '
            'edges soak up paint), sand, then two coats of cabinet enamel. Paint or seal the bottom edges too: '
            'MDF swells if it gets wet, so keep it off a damp floor.')


def leg_count(width):
    """4 legs, 6 over 36 in wide (a middle pair)."""
    return 6 if width > 36 else 4


def legs_note(width, depth):
    n = leg_count(width)
    return (f'Legs: {n} adjustable legs under the bottom, no kick plate. Centre each about 3" in from the sides, '
            f'3" back from the front and 3" in from the back' + (', plus a pair at the middle' if n > 4 else '')
            + '. Set them to 4" so the cabinet stands at its full height, then level it.')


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
    """Ask for everything up front. Returns False if the user cancels."""
    global SECTIONS, WIDTH, HEIGHT, DEPTH, TOP, BACK, HINGE_SIDE, PLY, BOX_PLY, THIN_PLY, MATERIAL
    title = 'Base Cabinet Builder'

    def number(msg, default):
        while True:
            v, cancelled = ui.inputBox(msg, title, fmt(default))
            if cancelled:
                return None
            try:
                x = float(v)
                if x > 0:
                    return x
            except ValueError:
                pass
            ui.messageBox(f'"{v}" is not a positive number of inches.', title)

    def yes_no(msg):
        r = ui.messageBox(msg, title, adsk.core.MessageBoxButtonTypes.YesNoCancelButtonType,
                          adsk.core.MessageBoxIconTypes.QuestionIconType)
        if r == adsk.core.DialogResults.DialogCancel:
            return None
        return r == adsk.core.DialogResults.DialogYes

    def left_right(msg, default):
        while True:
            v, cancelled = ui.inputBox(msg, title, default)
            if cancelled:
                return None
            v = v.strip().lower()
            if v in ('left', 'right', 'l', 'r'):
                return 'left' if v.startswith('l') else 'right'
            ui.messageBox('Please type left or right.', title)

    v, cancelled = ui.inputBox('Sections, TOP to BOTTOM, comma separated. A number is a drawer, '
                               '"door" is a door section.\n\n'
                               '   5, 6, 8, 10   four drawers in proportion\n'
                               '   6, door        6" drawer over a door\n'
                               '   door             all door',
                               title, SECTIONS)
    if cancelled:
        return False
    SECTIONS = v

    w = number(f'Cabinet width in inches.\n\nDoor sections get two doors when the width is over '
               f'{DOOR_SPLIT_WIDTH}".', WIDTH)
    if w is None:
        return False
    hinge = HINGE_SIDE
    has_door = any(k == 'door' for k, _ in parse_sections(SECTIONS))
    if has_door and not BLIND and w <= DOOR_SPLIT_WIDTH:     # one door: ask which way it opens
        hinge = left_right('Which side are the hinges on, looking at the front of the cabinet?\n\n'
                   'left  = hinges on the left, door swings open to the left (pull on the right)\n'
                   'right = hinges on the right, door swings open to the right (pull on the left)', HINGE_SIDE)
        if hinge is None:
            return False
    top = yes_no('Include a top panel?\n\nNo = leave it open for a separate countertop.')
    if top is None:
        return False
    if top:
        h = number(f'Height in inches, floor to the top surface.\n\nStandard is {fmt(STD_HEIGHT_TOP)}" '
                   '(counter height). The box is this less the top\'s thickness.', STD_HEIGHT_TOP)
    else:
        h = number(f'Box height in inches, floor to the top of the sides.\n\nStandard is '
                   f'{fmt(STD_HEIGHT_NO_TOP)}", which puts a 1 1/2" countertop at 36".', STD_HEIGHT_NO_TOP)
    if h is None:
        return False
    d = number('Depth in inches, front of the box to the back.\n\nStandard is 24" '
               '(25" with the 1" top overhang).', DEPTH)
    if d is None:
        return False
    back = yes_no('Include a back panel?\n\nNo = open back; the rear mount rails still hold the '
                  'cabinet square and fasten it to the wall.')
    if back is None:
        return False
    mat = ask_material(ui, title, MATERIAL)
    if mat is None:
        return False
    plies = ask_plies(ui, title, (PLY, BOX_PLY, THIN_PLY))
    if plies is None:
        return False
    WIDTH, TOP, HEIGHT, DEPTH, BACK, HINGE_SIDE, MATERIAL = w, top, h, d, back, hinge, mat
    PLY, BOX_PLY, THIN_PLY = plies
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


PLY_PROMPT = ('Plywood thickness for the carcass, doors and drawer fronts?\n\n'
              '3/4 or 5/8 for nominal sheets, or type the measured thickness, e.g. 0.71 or 18 mm.\n'
              'Nominal plywood is usually a little thinner than its name, so measure once you have it.')


BOX_PROMPT = ('Thickness for the drawer boxes?\n\n'
              '1/2 (5 x 40 confirmats at the corners); 5/8 or more uses the 7 x 50 ones. Shelves are carcass ply.')
THIN_PROMPT = ('Thickness for the drawer bottoms?\n\n'
               '1/4 plywood or hardboard (6 mm, or the measured thickness). The back panel is set separately '
               '(1/8 hardboard in a groove, no fasteners).')


def ask_ply(ui, title, default, prompt=PLY_PROMPT):
    """Ask for a plywood thickness. Returns the text typed, or None if cancelled."""
    while True:
        v, cancelled = ui.inputBox(prompt, title, default)
        if cancelled:
            return None
        if ply_inches(v) is not None:
            return v.strip()
        ui.messageBox(f'"{v}" is not a thickness I can read. Try 3/4, 5/8, 1/4, 0.71 or 18 mm.', title)


MATERIAL_PROMPT = ('Carcass, door and drawer-front material: plywood, melamine or mdf?\n\n'
                   'Melamine: the drawer boxes, bottoms, shelves and back stay plywood. Exposed edges need '
                   'iron-on edge banding, slides go on with Euro screws, and the bottom edges should be '
                   'sealed and kept off a wet floor.\n'
                   'MDF: painted afterwards. Boxes, bottoms, shelves and back stay plywood; slides go on '
                   'with Euro screws.')


def ask_material(ui, title, default):
    """Ask for the carcass material. Returns 'plywood', 'melamine', 'mdf' or None if cancelled."""
    while True:
        v, cancelled = ui.inputBox(MATERIAL_PROMPT, title, default)
        if cancelled:
            return None
        v = v.strip().lower()
        if v.startswith('p'):
            return 'plywood'
        if v.startswith('md'):
            return 'mdf'
        if v.startswith('m'):
            return 'melamine'
        ui.messageBox('Please type plywood, melamine or mdf.', title)


def ask_plies(ui, title, defaults):
    """Carcass, box/shelf and thin thicknesses. Returns a 3-tuple of text, or None if cancelled."""
    out = []
    for d, prompt in zip(defaults, (PLY_PROMPT, BOX_PROMPT, THIN_PROMPT)):
        v = ask_ply(ui, title, d, prompt)
        if v is None:
            return None
        out.append(v)
    return tuple(out)


def run(_context: str):
    app = adsk.core.Application.get()
    ui = app.userInterface
    if PROMPT and not ask(ui):
        return
    secs = parse_sections(SECTIONS)
    if not secs or any(v is not None and v <= 0 for _, v in secs) or min(WIDTH, DEPTH, HEIGHT) <= 0:
        raise ValueError('Need at least one section, positive sizes and a positive width.')
    flex = any(k == 'door' and v is None for k, v in secs)       # inches + doors fill the rest

    app.documents.add(adsk.core.DocumentTypes.FusionDesignDocumentType)
    design = adsk.fusion.Design.cast(app.activeProduct)
    design.designType = adsk.fusion.DesignTypes.ParametricDesignType
    root = design.rootComponent
    b = Builder(design)
    P = b.param

    # ---------- parameters ----------
    P('BaseWidth', f'{fmt(WIDTH)} in', comment='Side to side, outside of carcass')
    P('BaseDepth', f'{fmt(DEPTH)} in', comment='Front of carcass to back (standard 24")')
    if TOP:
        P('CabinetHeight', f'{fmt(HEIGHT)} in', comment='Floor to top surface (standard counter height 36")')
    else:
        P('CabinetHeight', f'{fmt(HEIGHT)} in', comment='Floor to top of the sides, no top panel (standard 34 1/2")')
    P('BaseKickHeight', '0 in' if FLOOR else '4 in', comment='Kick height, or with legs: floor to the underside of the bottom')
    P('BaseKickDepth', '4 in')
    P('BasePlyThick', f'{ply_inches(PLY):.4f} in', comment='Carcass, doors, drawer fronts')
    P('BoxPlyThick', f'{ply_inches(BOX_PLY):.4f} in', comment='Drawer boxes')
    if TOP:
        P('BaseHeight', 'CabinetHeight - BasePlyThick', comment='Floor to underside of top (box height)')
    else:
        P('BaseHeight', 'CabinetHeight', comment='Box height (no top panel)')
    P('BasePlyThin', f'{ply_inches(BACK_PLY):.4f} in', comment='Back panel')
    P('DrawerBottomThick', f'{ply_inches(BOTTOM_PLY or THIN_PLY):.4f} in', comment='Drawer box bottoms')
    P('BackThick', 'BasePlyThin' if BACK else '0 in',
      comment='Back panel thickness' if BACK else 'No back panel: rails flush with the back edge')
    P('BaseFrontUpperRailWidth', '2 in')
    P('BaseTopRailWidth', '3 in')
    P('BaseRearUpperMountRailWidth', '4 in')
    P('TopOverhang', f'{fmt(TOP_OVERHANG)} in')
    P('wiggle', '( 1 / 64 ) * 1 in', comment='Glue room in joints')
    P('DoorGap', '0.125 in', comment='Gap between drawer fronts and doors')
    if BLIND:
        P('BlindDoorWidth', f'{fmt(BLIND_DOOR_WIDTH)} in', comment=f'Blind corner: door on the open side ({BLIND} side is blind)')
    P('DrawerSlideLength', '19.625 in')
    P('DrawerSlideHeight', SLIDE_SPECS[SLIDES]['height'], comment=f'{SLIDES} slides')
    P('DadoDepth', 'BasePlyThick / 3' if DADO else '0 in', comment='Dado for the bottom, into each side')
    P('DadoFit', '0.2 mm' if DADO else '0 in', comment='Extra dado width so the panel slides in')
    grooved = BACK and ply_inches(BACK_PLY) < 0.5
    P('BackGrooveDepth', '0.25 in' if grooved else '0 in',
      comment='Thin back: groove depth in the sides and bottom (back slides in, no fasteners)')
    P('BackFit', '0.3 mm', comment='Extra groove width so the back slides in')
    # front face of whatever closes the back of the box (the back panel, or the rails with a thick or no back)
    P('BackFront', 'BaseDepth - BasePlyThick - BackThick - BackFit' if grooved else 'BaseDepth - BackThick - BasePlyThick',
      comment='Inside depth: front face of the back panel (or of the rear rails)')
    P('DrawerSlideWidth', SLIDE_SPECS[SLIDES]['width'], comment=f'Clearance per side for the {SLIDES} slides')
    P('DrawerSlideSetback', '0 in', comment='Slide front back from carcass front')
    # all measured on Dave's black FCOUMY 20" slides: cabinet member 7, 35, 100, 195, 260, 440;
    # drawer member 27, 37, 53, 220, 230, 245, 395 (round holes 27, 230, 395)
    P('SlideBack', '2 mm' if SYSTEM32 else '0 mm', comment='Slide front end behind the front edge: puts its '
      '35 mm hole on the 37 mm column of the 32 mm system. The drawer half moves back the same, so the drawer still closes')
    for k, (c_mm, d_mm) in enumerate(zip(SLIDE_SPECS[SLIDES]['carcass'], SLIDE_SPECS[SLIDES]['drawer']), 1):
        P(f'DrawerSlideCarcassHole{k}', f'{c_mm} mm + SlideBack', comment='Carcass front edge to slide screw hole')
        P(f'DrawerSlideDrawerHole{k}', f'{d_mm} mm + SlideBack', comment='Drawer box front to slide screw hole')
    # the drawer member's holes are only about 4.7 mm wide (Dave's photos, 2027-01-01): a Euro screw doesn't pass
    P('SlidePilotDia', '0.125 in', comment='Slide screw holes in the box sides: 1/8 in pilots for #8 pan-head screws')
    P('SlidePilotDepth', '0.375 in')
    mel = MATERIAL in ('melamine', 'mdf')          # slides go on with Euro screws
    P('CarcassSlidePilotDia', '5 mm',
      comment='Slide holes in the carcass: 5 mm for Euro screws in melamine or MDF')
    P('CarcassSlidePilotDepth', '12 mm')
    P('DrawerRearGap', '0.75 in', comment='Drawer box back to rear mount rail')
    P('DrawerBoxBottomClear', f'{fmt(BOX_BOTTOM_CLEAR)} in', comment='Opening bottom to drawer box bottom')
    P('DrawerBoxTopClear', f'{fmt(BOX_TOP_CLEAR)} in', comment='Drawer box top to opening top')
    P('DrawerBottomUp', f'{fmt(BOTTOM_UP)} in', comment='Drawer box bottom edge to bottom groove')
    P('ConfirmatLength', '50 mm', comment='Confirmat screw length (7 x 50)')
    P('ConfirmatShankHole', '7 mm', comment='Clearance hole through the face panel')
    P('ConfirmatPilot', '5 mm', comment='Pilot hole into the mating edge')
    P('ConfirmatHeadDia', '10 mm', comment='Countersink diameter at the face')
    P('ConfirmatEdgeInset', '2 in', comment='End of a joint to the first screw')
    P('ConfirmatMaxSpacing', '8 in', comment='Most space between screws')
    small_box = ply_inches(BOX_PLY) < 0.6
    P('ConfirmatBoxLength', '40 mm' if small_box else 'ConfirmatLength',
      comment='Drawer box corners: 5 x 40 confirmats in boxes under 5/8"')
    P('ConfirmatBoxShankHole', '5 mm' if small_box else 'ConfirmatShankHole')
    P('ConfirmatBoxPilot', '3.5 mm' if small_box else 'ConfirmatPilot')
    P('ConfirmatBoxHeadDia', '8 mm' if small_box else 'ConfirmatHeadDia')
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
    P('GridPitch', '32 mm', comment='32 mm system: hole spacing, up the side')
    P('GridHoleDia', '5 mm', comment='32 mm system holes: slides, hinge plates and shelf pins')
    P('GridHoleDepth', '12 mm')
    P('GridFirstRow', f'BaseKickHeight + BasePlyThick + {fmt(GRID_START)} mm',
      comment='Lowest row of holes (set so the standard sheet layout clears the tile seams)')
    P('ShelfPinDia', '5 mm')
    P('ShelfPinDepth', '10 mm')
    P('ShelfPinSpacing', '32 mm', comment='Vertical spacing of shelf pin holes')
    P('ShelfPinFromFront', '2 in', comment='Carcass front edge to front row of pin holes')
    P('ShelfPinFromBack', '2 in', comment='Rear mount rail to back row of pin holes')
    P('ShelfPinEndInset', '3 in', comment='Door section top/bottom to first pin hole')
    P('ShelfClear', '( 1 / 32 ) * 1 in', comment='Shelf clearance per side')
    P('ShelfFrontSetback', '0.25 in', comment='Carcass front to shelf front')
    P('ShelfRearClear', '0.25 in', comment='Shelf back to rear mount rail')
    # derived
    P('DrawerZoneBottom', 'BaseKickHeight + BasePlyThick')
    # no front rail: with a top panel the drawers go right up to it; without one they stop
    # under the top rails, which tie the sides together and take the countertop screws
    P('DrawerZoneTop', 'BaseHeight' if TOP else 'BaseHeight - BasePlyThick')
    P('DrawerZoneHeight', 'DrawerZoneTop - DrawerZoneBottom')
    P('DrawerBoxX0', 'BasePlyThick + DrawerSlideWidth')
    P('DrawerBoxWidth', 'BaseWidth - 2 * ( BasePlyThick + DrawerSlideWidth )')
    P('DrawerBoxDepth', 'BackFront - DrawerRearGap - DrawerSlideSetback')
    P('DrawerGrooveDepth', 'BoxPlyThick / 2')
    P('DrawerRabbetDepth', 'BoxPlyThick / 3', comment='Rabbet in each box side for the front and back ends (glued, '
      'plus confirmats through the side)')
    P('RearRailFront', 'BaseDepth - BasePlyThick' if grooved else 'BaseDepth - BackThick - BasePlyThick',
      comment='Front face of the rear mount rails' + (' (behind the back panel, against the wall)' if grooved else ''))

    # ---------- sections (top to bottom) ----------
    n = len(secs)
    if flex:
        fixed = [i for i, (k, v) in enumerate(secs, 1) if v is not None]
        doors = [i for i, (k, v) in enumerate(secs, 1) if v is None]
        for i in fixed:
            P(f'Section{i}Opening', f'{fmt(secs[i - 1][1])} in', comment=f'Section {i} ({secs[i - 1][0]}) opening')
        rest = ' + '.join(f'Section{i}Opening' for i in fixed) or '0 in'
        for i in doors:
            P(f'Section{i}Opening', f'( DrawerZoneHeight - ( {rest} ) ) / {len(doors)}',
              comment=f'Section {i} (door): what is left over')
    else:
        for i, (k, v) in enumerate(secs, 1):
            P(f'Section{i}Weight', fmt(v), '', comment=f'Section {i} ({k}) share of the drawer zone')
        P('SectionWeightTotal', ' + '.join(f'Section{i}Weight' for i in range(1, n + 1)), '')
        for i in range(1, n + 1):
            P(f'Section{i}Opening', f'DrawerZoneHeight * Section{i}Weight / SectionWeightTotal')
    inch_cm = 2.54

    def grid_rows():
        """Heights (cm) of the 32 mm rows, from the first row up to just under the drawer zone top."""
        z, top, pitch = b.ev('GridFirstRow'), b.ev('DrawerZoneTop') - b.ev('GridPitch') / 2, b.ev('GridPitch')
        out = []
        while z <= top + 1e-6:
            out.append(z)
            z += pitch
        return out

    for i, (k, v) in enumerate(secs, 1):
        above = 'DrawerZoneTop' if i == 1 else f'Section{i - 1}Bottom'
        P(f'Section{i}Bottom', f'{above} - Section{i}Opening')
        if k == 'drawer':
            bz_e = f'Section{i}Bottom + DrawerBoxBottomClear'
            bh_e = f'Section{i}Opening - DrawerBoxBottomClear - DrawerBoxTopClear'
            if SYSTEM32:
                # the slide's carcass screws go in the 32 mm holes: put the slide on the row nearest the middle
                # of the box; move it within the box if the box is tall enough, else shorten the box around it
                bz, bh, sh = b.ev(bz_e), b.ev(bh_e), b.ev('DrawerSlideHeight')
                rows = grid_rows()
                mid = bz + bh / 2
                # the box may move into its clearances, down to 1/4" below and 1/2" above
                lo = b.ev(f'Section{i}Bottom') + 0.25 * inch_cm
                hi = b.ev(f'Section{i}Bottom + Section{i}Opening') - 0.5 * inch_cm
                ok = [z for z in rows if lo + sh / 2 <= z <= hi - sh / 2]
                r = min(ok or rows, key=lambda z: abs(z - mid))
                nz = min(bz, r - sh / 2)                       # the slide must sit inside the box side
                nz = max(nz, r + sh / 2 - bh)
                top = nz + bh
                nz, top = max(nz, lo), min(top, hi)            # stay in the opening; shorten if needed
                if abs(nz - bz) > 1e-6 or abs(top - nz - bh) > 1e-6:
                    bz_e, bh_e = f'{fmt(nz)} cm', f'{fmt(top - nz)} cm'
                P(f'Section{i}BoxZ', bz_e)
                P(f'Section{i}BoxHeight', bh_e)
                P(f'Section{i}SlideZ', f'{fmt(r)} cm', comment='Slide centreline, on a 32 mm row')
            else:
                P(f'Section{i}BoxZ', bz_e)
                P(f'Section{i}BoxHeight', bh_e)
                P(f'Section{i}SlideZ', f'Section{i}BoxZ + Section{i}BoxHeight / 2', comment='Slide centreline')

    # ---------- sanity checks before building ----------
    inch = 2.54
    problems = []
    min_box = max(b.ev('DrawerSlideHeight'),
                  b.ev('DrawerBottomUp + DrawerBottomThick + wiggle')) + 0.125 * inch   # 1/8" more than the slide
    for i, (k, v) in enumerate(secs, 1):
        op = b.ev(f'Section{i}Opening')
        if k == 'drawer' and b.ev(f'Section{i}BoxHeight') < min_box:
            problems.append(f'Section {i} (drawer): box would be {b.ev(f"Section{i}BoxHeight") / inch:.2f}" '
                            f'tall, needs at least {min_box / inch:.2f}"'
                            + (' (its slide has to sit on a 32 mm row: make the opening taller)' if SYSTEM32 else ''))
        if k == 'door' and op < MIN_DOOR_OPENING * inch:
            problems.append(f'Section {i} (door): opening would be {op / inch:.2f}", '
                            f'needs at least {MIN_DOOR_OPENING}"')
        if k == 'false' and op < MIN_FALSE_OPENING * inch:
            problems.append(f'Section {i} (false front): opening would be {op / inch:.2f}", '
                            f'needs at least {MIN_FALSE_OPENING}"')
    if BLIND:
        if any(k == 'drawer' for k, _ in secs):
            problems.append('Blind corner cabinets are door-only (a false front is fine)')
        if b.ev('BlindDoorWidth') < 8 * inch or b.ev('BaseWidth - BlindDoorWidth - DoorGap') < 6 * inch:
            problems.append('Blind corner: the door must be at least 8" wide and leave at least 6" of blind panel')
    if b.ev('DrawerBoxDepth') < b.ev('DrawerSlideLength') and any(k == 'drawer' for k, _ in secs):
        problems.append('Cabinet is too shallow for the drawer slides')
    if b.ev('DrawerBoxWidth') < 4 * b.ev('BoxPlyThick'):
        problems.append('Cabinet is too narrow')
    if b.ev('ConfirmatLength - BasePlyThick') < 0.75 * inch:
        problems.append('Confirmat screws are too short for this panel thickness')
    if b.ev('HingeCupDepth') > b.ev('BasePlyThick') - 0.1 * inch and any(k == 'door' for k, _ in secs):
        problems.append('Doors are too thin for the hinge cup depth')
    if problems:
        app.activeDocument.close(False)
        raise ValueError('Cannot build:\n' + '\n'.join(problems))

    # ---------- carcass ----------
    start = b.tl.count
    inner_x0, inner_w = 'BasePlyThick', 'BaseWidth - 2 * BasePlyThick'
    rail_y = 'RearRailFront'
    if LEGS or FLOOR:   # sides stop at the underside of the bottom; legs or the floor carry the box
        left, left_b = b.part(root, 'Left Side', '0 in', 'BasePlyThick', '0 in', 'BaseDepth', 'BaseKickHeight',
                              'BaseHeight - BaseKickHeight')
        right, right_b = b.part(root, 'Right Side', 'BaseWidth - BasePlyThick', 'BasePlyThick', '0 in', 'BaseDepth',
                                'BaseKickHeight', 'BaseHeight - BaseKickHeight')
    else:
        left, left_b = b.part(root, 'Left Side', '0 in', 'BasePlyThick', '0 in', 'BaseDepth', '0 in', 'BaseHeight')
        b.cut(left, left_b, 'Kick notch', '-1 in', 'BasePlyThick + 2 in', '-1 in', 'BaseKickDepth + 1 in',
              '-1 in', 'BaseKickHeight + 1 in')
        right, right_b = b.part(root, 'Right Side', 'BaseWidth - BasePlyThick', 'BasePlyThick', '0 in', 'BaseDepth',
                                '0 in', 'BaseHeight')
        b.cut(right, right_b, 'Kick notch', 'BaseWidth - BasePlyThick - 1 in', 'BasePlyThick + 2 in', '-1 in',
              'BaseKickDepth + 1 in', '-1 in', 'BaseKickHeight + 1 in')
    if DADO:   # bottom dado: through, front to back, in the inner face of each side
        b.cut(left, left_b, 'Bottom dado', 'BasePlyThick - DadoDepth', 'DadoDepth + 1 mm', '-1 in',
              'BaseDepth + 2 in', 'BaseKickHeight', 'BasePlyThick + DadoFit')
        b.cut(right, right_b, 'Bottom dado', 'BaseWidth - BasePlyThick - 1 mm', 'DadoDepth + 1 mm', '-1 in',
              'BaseDepth + 2 in', 'BaseKickHeight', 'BasePlyThick + DadoFit')
    thin_back = BACK and b.ev('BackThick') < 0.5 * inch
    # a thin back slides down into a groove in each side and in the bottom, just in front of the
    # rear mount rails (which sit against the wall). It needs no fasteners.
    bottom_d = 'BaseDepth'
    bottom = b.part(root, 'Bottom', 'BasePlyThick - DadoDepth', 'BaseWidth - 2 * ( BasePlyThick - DadoDepth )',
                    '0 in', bottom_d, 'BaseKickHeight', 'BasePlyThick')
    kick = None if (LEGS or FLOOR) else b.part(root, 'Kick Plate', inner_x0, inner_w, 'BaseKickDepth', 'BasePlyThick', '0 in',
                                    'BaseKickHeight')
    back = None
    if thin_back:
        gy0, gdy = 'BackFront', 'BackThick + BackFit'                 # groove, across the depth
        gz0 = 'BaseKickHeight + BasePlyThick - BackGrooveDepth'        # bottom of the groove in the bottom panel
        for side, sb, x0 in ((left, left_b, 'BasePlyThick - BackGrooveDepth'),
                             (right, right_b, 'BaseWidth - BasePlyThick - 1 mm')):
            b.cut(side, sb, 'Back groove', x0, 'BackGrooveDepth + 1 mm', gy0, gdy, gz0, f'BaseHeight - ( {gz0} ) + 1 in')
        b.cut(bottom[0], bottom[1], 'Back groove', '-1 in', 'BaseWidth + 2 in', gy0, gdy, gz0, 'BackGrooveDepth + 1 mm')
        # up to the underside of the top, or of the flat top rails, which hold it in
        btop = 'BaseHeight - 1 mm' if TOP else 'BaseHeight - BasePlyThick - 1 mm'
        back = b.part(root, 'Back', 'BasePlyThick - BackGrooveDepth + 0.5 mm',
                      'BaseWidth - 2 * ( BasePlyThick - BackGrooveDepth ) - 1 mm',
                      'BackFront + BackFit / 2', 'BackThick', f'{gz0} + 0.5 mm', f'{btop} - ( {gz0} ) - 0.5 mm')
    elif BACK:
        back = b.part(root, 'Back', inner_x0, inner_w, 'BaseDepth - BackThick', 'BackThick',
                      'BaseKickHeight + BasePlyThick', 'BaseHeight - BaseKickHeight - BasePlyThick')
    brr = b.part(root, 'Bottom Rear Mount Rail', inner_x0, inner_w, rail_y, 'BasePlyThick',
                 'BaseKickHeight + BasePlyThick', 'BaseRearUpperMountRailWidth')
    trr = b.part(root, 'Top Rear Mount Rail', inner_x0, inner_w, rail_y, 'BasePlyThick',
                 'BaseHeight - BaseRearUpperMountRailWidth', 'BaseRearUpperMountRailWidth')
    frt = trf = trb = top = None
    if not TOP:   # top rails to hold the sides and take the countertop screws (no front rail)
        trf = b.part(root, 'Top Rail Front', inner_x0, inner_w, '0 in', 'BaseTopRailWidth',
                     'BaseHeight - BasePlyThick', 'BasePlyThick')
        trb = b.part(root, 'Top Rail Rear', inner_x0, inner_w, f'{rail_y} - BaseTopRailWidth', 'BaseTopRailWidth',
                     'BaseHeight - BasePlyThick', 'BasePlyThick')
    else:         # the top is screwed down into the sides and the top rear rail
        top = b.part(root, 'Top', '-TopOverhang', 'BaseWidth + 2 * TopOverhang', '-TopOverhang',
               'BaseDepth + 2 * TopOverhang', 'BaseHeight', 'BasePlyThick')
    b.group(start, 'Carcass')

    # ---------- confirmat screw holes ----------
    # Through each side into the ends of the panels between the sides, and up/down
    # through the bottom into the kick plate, back and bottom rear rail.
    start = b.tl.count
    back_ok = BACK and b.ev('BackThick') >= 0.5 * inch
    mid = '( BaseKickHeight + BasePlyThick / 2 )'
    rail_mid = f'( {rail_y} + BasePlyThick / 2 )'
    side_joints = [  # (name, edge part, centres as (y, z))
        ('Bottom', bottom, [(y, mid) for y in b.spread('0 in', bottom_d)]),
        ('Bottom rail', brr, [(rail_mid, z) for z in b.spread('BaseKickHeight + BasePlyThick',
                                                              'BaseKickHeight + BasePlyThick + BaseRearUpperMountRailWidth')]),
        ('Top rail rear mount', trr, [(rail_mid, z) for z in b.spread('BaseHeight - BaseRearUpperMountRailWidth',
                                                                      'BaseHeight')]),
    ]
    if not TOP:
        side_joints += [
            ('Top rail front', trf, [(y, 'BaseHeight - BasePlyThick / 2')
                                     for y in b.spread('0 in', 'BaseTopRailWidth')]),
            ('Top rail rear', trb, [(y, 'BaseHeight - BasePlyThick / 2')
                                    for y in b.spread(f'{rail_y} - BaseTopRailWidth', rail_y)])]
    if kick:
        side_joints.append(('Kick', kick, [('BaseKickDepth + BasePlyThick / 2', z)
                                           for z in b.spread('0 in', 'BaseKickHeight')]))
    if back_ok:   # between the mount rails, so back and rail screws don't crowd each other
        side_joints.append(('Back', back, [('BaseDepth - BackThick / 2', z) for z in b.spread(
            'BaseKickHeight + BasePlyThick + BaseRearUpperMountRailWidth',
            'BaseHeight - BaseRearUpperMountRailWidth')]))
    screws = 0
    box_screws = 0
    for nm, edge, centres in side_joints:
        ft = 'BasePlyThick - DadoDepth' if nm == 'Bottom' else 'BasePlyThick'
        screws += b.confirmat((left, left_b), edge, 'YZ', f'L {nm}', centres, '0 in', 1, ft)
        screws += b.confirmat((right, right_b), edge, 'YZ', f'R {nm}', centres, 'BaseWidth', -1, ft)
    xs = b.spread('BasePlyThick', 'BaseWidth - BasePlyThick')
    # down through the cabinet floor into the top edge of the kick plate
    if kick:
        screws += b.confirmat(bottom, kick, 'XY', 'Floor to kick',
                              [(x, 'BaseKickDepth + BasePlyThick / 2') for x in xs],
                              'BaseKickHeight + BasePlyThick', -1)
    if top:   # down through the top into the top edges of the sides and the top rear rail
        ys = b.spread('0 in', 'BaseDepth - BackThick')
        screws += b.confirmat(top, (left, left_b), 'XY', 'Top to left side', [('BasePlyThick / 2', y) for y in ys],
                              'CabinetHeight', -1)
        screws += b.confirmat(top, (right, right_b), 'XY', 'Top to right side',
                              [('BaseWidth - BasePlyThick / 2', y) for y in ys], 'CabinetHeight', -1)
        screws += b.confirmat(top, trr, 'XY', 'Top to rear rail', [(x, rail_mid) for x in xs], 'CabinetHeight', -1)
    # up from under the floor into the bottom rear rail and the back
    screws += b.confirmat(bottom, brr, 'XY', 'Floor to rail', [(x, rail_mid) for x in xs], 'BaseKickHeight', 1)
    if back_ok:
        screws += b.confirmat(bottom, back, 'XY', 'Floor to back',
                              [(x, 'BaseDepth - BackThick / 2') for x in xs], 'BaseKickHeight', 1)
    b.group(start, 'Confirmat holes')

    # inner-face bores in the carcass sides: (start, length) so they open just past the inner face
    def side_bore(side, depth):
        if side == 'left':
            return left, left_b, f'BasePlyThick - {depth}', f'{depth} + 1 mm'
        return right, right_b, 'BaseWidth - BasePlyThick - 1 mm', f'{depth} + 1 mm'

    # ---------- 32 mm system holes: the same in every side of this height and depth ----------
    if SYSTEM32:
        cols = []
        # 37: hinge plates, pins, slides; 261: slides; 357: VEVOR slides; 442: FCOUMY slides, pins
        for c in ('37 mm', '261 mm', '357 mm', '442 mm'):
            if b.ev(c) < b.ev('BackFront') - b.ev('GridHoleDia'):
                cols.append(c)
        grid = [(c, f'{fmt(z)} cm') for c in cols for z in grid_rows()]
        for side in ('left', 'right'):
            pc, pb, w0, dw = side_bore(side, 'GridHoleDepth')
            b.bore(pc, pb, 'YZ', f'System 32 holes {side}', grid, 'GridHoleDia', w0, dw)
        grid_note = (f'32 mm system: {len(cols)} columns x {len(grid_rows())} rows of 5 mm holes in each side '
                     f'({len(grid)} a side) for the slides, hinge plates and shelf pins.')

    # ---------- sections ----------
    bx0, bw = 'DrawerBoxX0', 'DrawerBoxWidth'
    by0, bd = 'DrawerSlideSetback', 'DrawerBoxDepth'
    t, gd = 'BoxPlyThick', 'DrawerGrooveDepth'
    summary = [grid_note] if SYSTEM32 else []
    two_doors = WIDTH > DOOR_SPLIT_WIDTH
    n_drawers = n_leaves = n_hinges = n_shelves = n_false = n_blind = 0   # for the hardware list
    edge_cm = 0.0        # exposed carcass and front edges, for melamine edge banding
    open_side = {'left': 'right', 'right': 'left'}.get(BLIND)
    for i, (kind, _) in enumerate(secs, 1):
        start = b.tl.count
        occ = root.occurrences.addNewComponent(adsk.core.Matrix3D.create())
        sc = occ.component
        O, Bt = f'Section{i}Opening', f'Section{i}Bottom'
        # full overlay: the lowest front comes down over the bottom panel's edge, and with no top
        # panel the highest front goes up over the front top rail's edge (on the floor, the lowest
        # front stays clear of the floor)
        fz0 = 'BaseKickHeight + DoorGap / 2' if (i == n and not FLOOR) else f'{Bt} + DoorGap / 2'
        ftop = 'BaseHeight - DoorGap / 2' if (i == 1 and not TOP) else f'{Bt} + {O} - DoorGap / 2'
        fh = f'( {ftop} ) - ( {fz0} )'

        if kind == 'drawer':
            sc.name = f'Drawer {i}'
            tag = f'D{i}'
            bz, bh = f'Section{i}BoxZ', f'Section{i}BoxHeight'
            gz, gh = f'{bz} + DrawerBottomUp', 'DrawerBottomThick + wiggle'
            lc, lb = b.part(sc, f'{tag} Left', bx0, t, by0, bd, bz, bh)
            rc, rb = b.part(sc, f'{tag} Right', f'{bx0} + {bw} - {t}', t, by0, bd, bz, bh)
            # the front and back ends sit in a rabbet across each end of the sides (glued), and
            # confirmats go through the side's thinned end into the end grain of the front and back
            rd = 'DrawerRabbetDepth'
            ex0, ew = f'{bx0} + {t} - {rd}', f'{bw} - 2 * ( {t} - {rd} )'
            fc, fb = b.part(sc, f'{tag} Front', ex0, ew, by0, t, bz, bh)
            kc, kb = b.part(sc, f'{tag} Back', ex0, ew, f'{by0} + {bd} - {t}', t, bz, bh)
            for yy, dy in ((f'{by0} - 1 in', f'{t} + 1 in'), (f'{by0} + {bd} - {t}', f'{t} + 1 in')):
                b.cut(lc, lb, 'End rabbet', ex0, f'{rd} + 1 mm', yy, dy, f'{bz} - 1 in', f'{bh} + 2 in')
                b.cut(rc, rb, 'End rabbet', f'{bx0} + {bw} - {t} - 1 mm', f'{rd} + 1 mm', yy, dy,
                      f'{bz} - 1 in', f'{bh} + 2 in')
            # screws stay above the bottom groove (pilot clear of it by 4 mm)
            z0 = f'{gz} + {gh} + ConfirmatPilot / 2 + 4 mm'
            z1 = f'{bz} + {bh}'
            zs = b.spread(z0, z1)
            if len(zs) < 2 and b.ev(f'{z1} - ( {z0} )') >= b.ev('2 * ConfirmatHeadDia + 12 mm'):
                zs = [f'{z0} + ( {z1} - ( {z0} ) ) / 3', f'{z0} + ( {z1} - ( {z0} ) ) * 2 / 3']
            ft = f'{t} - {rd}'
            for nm, ec, yc in (('front', (fc, fb), f'{by0} + {t} / 2'), ('back', (kc, kb), f'{by0} + {bd} - {t} / 2')):
                cs = [(yc, z) for z in zs]
                box_screws += b.confirmat((lc, lb), ec, 'YZ', f'{tag} L {nm}', cs, bx0, 1, ft, size='Box')
                box_screws += b.confirmat((rc, rb), ec, 'YZ', f'{tag} R {nm}', cs, f'{bx0} + {bw}', -1, ft, size='Box')
            # grooves for the bottom
            b.cut(lc, lb, 'Bottom groove', f'{bx0} + {t} - {gd}', gd, f'{by0} - 1 in', f'{bd} + 2 in', gz, gh)
            b.cut(rc, rb, 'Bottom groove', f'{bx0} + {bw} - {t}', gd, f'{by0} - 1 in', f'{bd} + 2 in', gz, gh)
            b.cut(fc, fb, 'Bottom groove', bx0, bw, f'{by0} + {t} - {gd}', gd, gz, gh)
            b.cut(kc, kb, 'Bottom groove', bx0, bw, f'{by0} + {bd} - {t}', gd, gz, gh)
            b.part(sc, f'{tag} Bottom', f'{bx0} + {t} - {gd} + wiggle', f'{bw} - 2 * {t} + 2 * ( {gd} - wiggle )',
                   f'{by0} + {t} - {gd} + wiggle', f'{bd} - 2 * {t} + 2 * ( {gd} - wiggle )',
                   f'{gz} + wiggle / 2', 'DrawerBottomThick')
            b.part(sc, f'{tag} Door', '0 in', 'BaseWidth', '-BasePlyThick', 'BasePlyThick', fz0, fh)
            # slide screw holes: drawer box sides
            sz = f'Section{i}SlideZ'
            dh = [(f'{by0} + DrawerSlideDrawerHole{k}', sz) for k in (1, 2, 3)]
            # through the box sides, so they're drilled in the same pass as the bottom groove (no flip run)
            b.holes(lc, lb, 'Slide holes', dh, bx0, t)
            b.holes(rc, rb, 'Slide holes', dh, f'{bx0} + {bw} - {t}', t)
            # slide screw holes: carcass sides
            ch = [(f'DrawerSlideCarcassHole{k} + {by0}', sz) for k in (1, 2, 3)]
            if not SYSTEM32:      # with the 32 mm system the slide screws go in the grid holes
                b.holes(left, left_b, f'Slide holes D{i}', ch, 'BasePlyThick - CarcassSlidePilotDepth',
                        'CarcassSlidePilotDepth', 'CarcassSlidePilotDia')
                b.holes(right, right_b, f'Slide holes D{i}', ch, 'BaseWidth - BasePlyThick', 'CarcassSlidePilotDepth',
                        'CarcassSlidePilotDia')
            summary.append(f'{i}: drawer, opening {b.ev(O) / inch:.3f}", box {b.ev(bh) / inch:.3f}" tall')
            edge_cm += 2 * (b.ev('BaseWidth') + b.ev(fh))
            n_drawers += 1
            b.group(start, f'Drawer {i}')
            continue

        if kind == 'false':
            sc.name = f'False Front {i}'
            b.part(sc, f'F{i} False Front', '0 in', 'BaseWidth', '-BasePlyThick', 'BasePlyThick', fz0, fh)
            summary.append(f'{i}: false front, opening {b.ev(O) / inch:.3f}"')
            n_false += 1
            edge_cm += 2 * (b.ev('BaseWidth') + b.ev(fh))
            b.group(start, f'False Front {i}')
            continue

        # ----- door section -----
        sc.name = f'Door Section {i}'
        dz0, dh = f'( {fz0} )', f'( {fh} )'
        if BLIND:
            # one door on the open side, hinged on that side; a fixed blind panel over the rest
            if open_side == 'right':
                leaves = [('', 'BaseWidth - BlindDoorWidth', 'BlindDoorWidth', 'right')]
                bx, bdx = '0 in', 'BaseWidth - BlindDoorWidth - DoorGap'
            else:
                leaves = [('', '0 in', 'BlindDoorWidth', 'left')]
                bx, bdx = 'BlindDoorWidth + DoorGap', 'BaseWidth - BlindDoorWidth - DoorGap'
            b.part(sc, f'S{i} Blind Panel', bx, bdx, '-BasePlyThick', 'BasePlyThick', dz0, dh)
            n_blind += 1
            edge_cm += 2 * (b.ev(bdx) + b.ev(dh))
        elif two_doors:
            leaves = [('L', '0 in', 'BaseWidth / 2 - DoorGap / 2', 'left'),
                      ('R', 'BaseWidth / 2 + DoorGap / 2', 'BaseWidth / 2 - DoorGap / 2', 'right')]
        else:
            leaves = [('', '0 in', 'BaseWidth', HINGE_SIDE)]
        hz = [f'{dz0} + HingeFromEnd', f'{dz0} + {dh} - HingeFromEnd']
        if b.ev(dh) > 40 * inch:
            hz.insert(1, f'{dz0} + {dh} / 2')
        if SYSTEM32:     # each mounting plate's two screws go in two neighbouring rows: the hinge sits between them
            mids = [(a + c) / 2 for a, c in zip(grid_rows(), grid_rows()[1:])]
            hz = [f'{fmt(min(mids, key=lambda m: abs(m - b.ev(z))))} cm' for z in hz]
        n_leaves += len(leaves)
        edge_cm += sum(2 * (b.ev(lv[2]) + b.ev(dh)) for lv in leaves)
        n_hinges += len(leaves) * len(hz)
        for tag, x0, dx, side in leaves:
            name = f'S{i} Door {tag}'.strip()
            dc, db = b.part(sc, name, x0, dx, '-BasePlyThick', 'BasePlyThick', dz0, dh)
            # cup bores in the back of the door (back face at Y = 0, boring towards -Y)
            hx = f'{x0} + HingeCupInset' if side == 'left' else f'{x0} + {dx} - HingeCupInset'
            b.bore(dc, db, 'XZ', 'Hinge cups', [(hx, z) for z in hz], 'HingeCupDia',
                   '1 mm', 'HingeCupDepth + 1 mm', axis_dir=-1)
            # 5 mm holes for the cup's two Euro screws (45/9.5), away from the hinge edge
            sx = f'{hx} + HingeCupScrewOffset' if side == 'left' else f'{hx} - HingeCupScrewOffset'
            HINGES == 'blum' and b.bore(dc, db, 'XZ', 'Hinge cup screws', [(sx, f'{z} {pm} HingeCupScrewSpacing / 2') for z in hz
                                                      for pm in '+-'], 'HingePlateHoleDia',
                   '1 mm', 'HingeCupScrewDepth + 1 mm', axis_dir=-1)
            # mounting plate pilot holes in the carcass side on the hinge side
            pc, pb, w0, dw = side_bore(side, 'HingePlateHoleDepth')
            plate = []
            for z in hz:
                plate += [('HingePlateSetback', f'{z} + HingePlateHoleSpacing / 2'),
                          ('HingePlateSetback', f'{z} - HingePlateHoleSpacing / 2')]
            if not SYSTEM32:
                b.bore(pc, pb, 'YZ', f'Hinge plates S{i} {side}', plate, 'HingePlateHoleDia', w0, dw)

        # adjustable shelf on pins, centred in the section
        shelf = ''
        rows = int((b.ev(O) - 2 * b.ev('ShelfPinEndInset')) // b.ev('ShelfPinSpacing')) + 1
        if SHELF and b.ev(O) >= 12 * inch and rows >= 3:
            centre = f'( {Bt} + {O} / 2 )'
            zs = [f'{centre} + ( {k} - {fmt((rows - 1) / 2)} ) * ShelfPinSpacing' for k in range(rows)]
            if SYSTEM32:          # pins go in the grid holes; the shelf starts on the row nearest the middle
                rz = min(grid_rows(), key=lambda z: abs(z - b.ev(centre)))
                rest_z = f'{fmt(rz)} cm + ShelfPinDia / 2'
            else:
                cols = ['ShelfPinFromFront', 'BackFront - ShelfPinFromBack']
                pins = [(y, z) for y in cols for z in zs]
                for side in ('left', 'right'):
                    pc, pb, w0, dw = side_bore(side, 'ShelfPinDepth')
                    b.bore(pc, pb, 'YZ', f'Shelf pins S{i} {side}', pins, 'ShelfPinDia', w0, dw)
                rest_z = f'{zs[rows // 2]} + ShelfPinDia / 2'          # shelf sits on the middle row of pins
            b.part(sc, f'S{i} Shelf', 'BasePlyThick + ShelfClear', 'BaseWidth - 2 * ( BasePlyThick + ShelfClear )',
                   'ShelfFrontSetback', 'BackFront - ShelfRearClear - ShelfFrontSetback', rest_z, 'BasePlyThick')
            shelf = ', shelf on pins in the 32 mm holes' if SYSTEM32 else f', shelf on {rows} rows of pin holes'
            n_shelves += 1
        swing = f', hinged on the {leaves[0][3]}' if len(leaves) == 1 else ', pair of doors'
        summary.append(f'{i}: {len(leaves)} door{"s" if len(leaves) > 1 else ""}{swing}, '
                       f'opening {b.ev(O) / inch:.3f}", {len(hz)} hinges per door{shelf}')
        b.group(start, f'Door Section {i}')

    app.activeViewport.fit()
    msg = (f'Built {n} section{"s" if n > 1 else ""}. Drawer zone {b.ev("DrawerZoneHeight") / inch:.3f}"\n'
           + '\n'.join(summary)
           + f'\n{screws + box_screws} confirmat screw holes'
           + ('' if back_ok or not BACK else ' (thin back: slides into grooves in the sides and bottom, no fasteners)')
           + f'\nTop: {"yes" if TOP else "no"}.  Back: {"yes" if BACK else "no"}.'
           + ('\nMelamine carcass and fronts: band the exposed edges, seal the bottom edges of the sides '
              'and kick plate, and keep it off a wet floor.' if MATERIAL == 'melamine' else '')
           + ('\n' + MDF_NOTE if MATERIAL == 'mdf' else '')
           + ('\n' + legs_note(WIDTH, DEPTH) if LEGS else '')
           + ('\nOn the floor: no kick plate and no legs; the bottom panel sits on the floor. Shim under the '
              'sides to level it, and seal the bottom edges.' if FLOOR and not LEGS else '')
           + f'\nThicknesses: carcass {PLY} {MATERIAL} ({ply_inches(PLY):.3f}"), drawer boxes {BOX_PLY} '
           f'({ply_inches(BOX_PLY):.3f}"), shelves {PLY}, back {BACK_PLY} ({ply_inches(BACK_PLY):.3f}"), '
           f'drawer bottoms {BOTTOM_PLY or THIN_PLY} ({ply_inches(BOTTOM_PLY or THIN_PLY):.3f}").')

    # ---------- hardware list ----------
    euro = abs(b.ev('HingePlateHoleDia') - 0.5) < 0.01          # 5 mm holes -> Euro screws
    studs = max(1, int(WIDTH // 16) + 1)
    top_rail_screws = 2 * max(2, math.ceil(WIDTH / 8))
    rows = [
        (screws + (0 if small_box else box_screws), 'Confirmat screws, 7 x 50 mm', 'carcass joinery'
         + (' and drawer box corners' if n_drawers and not small_box else ''), 'confirmat'),
        (box_screws if small_box else 0, 'Confirmat screws, 5 x 40 mm', 'drawer box corners, through the sides '
         '(the 1/2" box is too thin for 7 mm ones)', 'confirmat_small'),
        (n_drawers, f'{SLIDE_SPECS[SLIDES]["name"]}, {frac(b.ev("DrawerSlideLength") / inch)} (pair)',
         'one pair per drawer', SLIDE_SPECS[SLIDES]['key']),
        (n_drawers * 6, 'Euro screws, 6.3 x 13 mm', 'drawer slides to the carcass, 6 per drawer (5 mm holes are '
         'drilled)', 'slide_screw_euro'),
        (n_drawers * 6, '#8 x 1/2" pan-head screws', 'drawer slides to the drawer boxes, 6 per drawer, in the upright '
         'slots (1/8" holes are drilled)', 'slide_screw_box'),
        (leg_count(WIDTH) if LEGS else 0, 'Adjustable cabinet legs, set to 4" (95-137 mm)',
         'under the bottom panel, see the leg positions above', 'leg'),
        (leg_count(WIDTH) * 4 if LEGS else 0, 'Euro screws, 6.3 x 13 mm', 'legs to the bottom, 4 each (check the leg '
         'plate holes pass a 6.3 mm screw)', 'slide_screw_euro'),
        *([
            (n_hinges, 'Concealed cup hinges, 35 mm cup, full overlay, screw-on (Blum CLIP top or similar)',
             f'{n_leaves} door{"s" if n_leaves != 1 else ""}', 'hinge'),
            (n_hinges, 'Hinge mounting plates, 0 mm (full overlay)', 'one per hinge', 'hinge_plate'),
            (n_hinges * 2, 'Euro screws, 6.3 x 13 mm', 'hinge mounting plates, 2 each', 'slide_screw_euro'),
            (n_hinges * 2, 'Euro screws, 6.3 x 13 mm', 'hinge cups, 2 each (5 mm holes are drilled, Blum 45/9.5)', 'slide_screw_euro'),
        ] if HINGES == 'blum' else [
            (n_hinges, 'Concealed cup hinges, 35 mm cup, frameless full overlay, soft close, with clip-on plates '
             'and screws (Chibery 110 deg, 20-pack)', f'{n_leaves} door{"s" if n_leaves != 1 else ""}' + ' - the screws come with them', 'hinge_generic'),
            *([(n_hinges * 2, 'Euro screws, 6.3 x 13 mm', 'hinge mounting plates into the 32 mm holes, 2 each '
               '(the screws in the hinge box are too thin for 5 mm holes; check the plate holes pass a 6.3 mm screw)',
               'slide_screw_euro')] if SYSTEM32 else []),
        ]),
        (n_shelves * 4, 'Shelf pins, 5 mm', '4 per shelf', 'shelf_pin'),
        (n_drawers + n_leaves + n_false, 'Pulls or knobs',
         'one per drawer front, false front and door; holes are not drilled here', 'pull'),
        (n_drawers * 4, '#8 x 1-1/4" screws', 'drawer fronts: from inside the box, through the box front into the '
         'back of the front, 4 each', 'top_screw'),
        (n_false * 4, '#8 x 1-1/4" screws', 'false fronts: through a cleat, 4 each', 'top_screw'),
        (n_blind * 4, '#8 x 1-1/4" screws', 'blind panel, from inside through a cleat or the carcass edges', 'top_screw'),
        (0 if TOP else top_rail_screws, '#8 x 1-1/4" screws',
         'up through the top rails into the countertop - check the length suits your countertop', 'top_screw'),
        (2 * studs, '#10 x 3" cabinet screws', f'through the two rear rails into the wall studs ({studs} per rail, estimate)', 'wall_screw'),
    ]
    if MATERIAL == 'melamine':   # front edges of the sides and bottom, every edge of the fronts and the top, plus 10%
        edge_cm += 2 * b.ev('BaseHeight') + b.ev('BaseWidth - 2 * BasePlyThick')
        if TOP:
            edge_cm += 2 * b.ev('BaseWidth + BaseDepth + 4 * TopOverhang')
        rows.append((math.ceil(edge_cm * 1.1 / 30.48), 'Iron-on melamine edge banding, 13/16", feet',
                     'every edge of the drawer fronts and doors, the front edges of the sides and bottom'
                     + (', and the top' if TOP else ''), 'edge_band'))
    if (BACK and not back_ok) or n_drawers:
        rows.append((1, 'Wood glue (PVA), bottle', ('drawer box corners: glue the end rabbets before the confirmats go in '
                     '(the bottom floats in its grooves, no glue)' if n_drawers else '')
                     + ('; ' if n_drawers and BACK and not back_ok else '')
                     + ('back panel: a thin bead in the grooves makes the box stiffer (optional)'
                        if BACK and not back_ok else ''), 'glue'))

    kind_name = NAME or ('Blind corner base' if BLIND else 'Base cabinet')
    title = f'{kind_name} {fmt(WIDTH)}w x {fmt(HEIGHT)}h x {fmt(DEPTH)}d - {SECTIONS}'
    hw_text, hw_path = hardware_list(title, rows)
    msg += '\n\nHARDWARE\n' + hw_text + (f'\n\nSaved to:\n{hw_path}' if hw_path else '')
    print(msg)
    if PROMPT:
        ui.messageBox(msg, 'Base Cabinet Builder')
    return msg
