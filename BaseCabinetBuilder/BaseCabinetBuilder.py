"""
Base Cabinet Builder for Autodesk Fusion
=========================================
Builds a parametric base cabinet with any number of drawers at any heights.

How to use
----------
1. In Fusion: Utilities > Scripts and Add-Ins > "+" > "Link an existing
   script", choose this BaseCabinetBuilder folder, then Run.
2. You'll be asked for:
     - the drawer list, TOP to BOTTOM, e.g.  5, 6, 8, 10
       Numbers are proportions of the drawer zone. If you type inches that
       add up to the zone height (28.71" on a standard cabinet with the default
       kick, bottom and front rail), you get exactly those inches.
     - the width in inches, e.g.  24
   Depth and height are preset to the standard base cabinet: 24" deep and
   36" from the floor to the top surface (the box is 36" less the top's
   thickness, so the top lands at counter height).
3. A new design is created. Everything is driven by User Parameters, so you
   can still change width, CabinetHeight, BaseDepth, ply thickness, slide specs and each
   DrawerNWeight afterwards (Modify > Change Parameters). To change the NUMBER
   of drawers, run the script again.

The carcass is drilled for 7 x 50 mm confirmat screws: countersunk clearance
holes through the sides (and the floor) and pilot holes into the mating edges.
See the Confirmat... parameters.

Layout: X = width (left side at X=0), Y = depth (carcass front at Y=0, back at
+Y), Z = height (floor at Z=0). Doors sit in front of Y=0.
"""
import math
import adsk.core, adsk.fusion

CSK_TAPER = '-45 deg'          # 90 degree countersink: narrows going into the panel
PROMPT = True                # ask for drawers/size when run from Fusion
DRAWERS = [5, 6, 8, 10]       # top to bottom, proportions of drawer zone
WIDTH = 24                    # inches
DEPTH = 24                    # standard base cabinet depth, front of carcass to back
HEIGHT = 36                   # standard counter height: floor to top surface

A = '50 in'                   # sketch anchor offset (keeps dimensions positive)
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
    return adsk.core.Point3D.create(0, u, v)          # YZ plane: u = Y, v = Z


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
        plane = comp.xYConstructionPlane if kind == 'XY' else comp.yZConstructionPlane
        sk = comp.sketches.add(plane)
        sk.name = name
        o = sk.modelToSketchSpace(mp(kind, 0, 0))
        pu = sk.modelToSketchSpace(mp(kind, 1, 0))
        u_is_x = abs(pu.x - o.x) > abs(pu.y - o.y)
        uo, vo = (HORIZ, VERT) if u_is_x else (VERT, HORIZ)
        anc = sk.sketchPoints.add(sk.modelToSketchSpace(mp(kind, -A_CM, -A_CM)))
        anc.isFixed = True
        n = sk.xDirection.crossProduct(sk.yDirection)
        s = n.z if kind == 'XY' else n.x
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
        return comp, body

    def cut(self, comp, body, name, x0, dx, y0, dy, z0, dz):
        sk, sg = self.rect(comp, 'XY', name, x0, dx, y0, dy)
        self.extrude(comp, sk, sg, z0, dz, CUT, [body])

    def circles(self, comp, kind, name, centers, dia):
        """Sketch equal circles at (u, v) centres. A circle that shares a
        coordinate with the first is lined up with it rather than dimensioned
        (a second dimension to the same value over-constrains the sketch)."""
        sk, anc, uo, vo, sg = self.setup_sketch(comp, kind, name)
        sk.isComputeDeferred = True
        dims = sk.sketchDimensions
        geo = sk.geometricConstraints
        r = self.ev(dia) / 2
        ag = anc.geometry
        first = None
        for ue, ve in centers:
            U, V = self.ev(ue), self.ev(ve)
            c = sk.sketchCurves.sketchCircles.addByCenterRadius(sk.modelToSketchSpace(mp(kind, U, V)), r)
            cp = c.centerSketchPoint
            tpt = self.tp(ag, cp.geometry)
            if first is None:
                dims.addDistanceDimension(anc, cp, uo, tpt).parameter.expression = f'( {ue} ) + {A}'
                dims.addDistanceDimension(anc, cp, vo, tpt).parameter.expression = f'( {ve} ) + {A}'
                dims.addDiameterDimension(c, self.tp(cp.geometry, cp.geometry)).parameter.expression = dia
                first, fU, fV = c, U, V
                continue
            fp = first.centerSketchPoint
            if abs(V - fV) < 1e-6:          # same v: line up across v, dimension u
                (geo.addHorizontalPoints if vo == VERT else geo.addVerticalPoints)(fp, cp)
                dims.addDistanceDimension(anc, cp, uo, tpt).parameter.expression = f'( {ue} ) + {A}'
            elif abs(U - fU) < 1e-6:        # same u: line up across u, dimension v
                (geo.addVerticalPoints if uo == HORIZ else geo.addHorizontalPoints)(fp, cp)
                dims.addDistanceDimension(anc, cp, vo, tpt).parameter.expression = f'( {ve} ) + {A}'
            else:
                dims.addDistanceDimension(anc, cp, uo, tpt).parameter.expression = f'( {ue} ) + {A}'
                dims.addDistanceDimension(anc, cp, vo, tpt).parameter.expression = f'( {ve} ) + {A}'
            geo.addEqual(first, c)
        sk.isComputeDeferred = False
        return sk, sg

    def holes(self, comp, body, name, centers, x0, dx):
        sk, sg = self.circles(comp, 'YZ', name, centers, 'SlidePilotDia')
        self.extrude(comp, sk, sg, x0, dx, CUT, [body])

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

    def confirmat(self, face, edge, kind, name, centers, outer, adir):
        """Confirmat joint: screw goes in through the outer face of `face`
        (at model coordinate `outer`) travelling in direction adir (+1 / -1)
        along the plane's normal axis, into the edge of `edge`.
        face / edge are (component, body)."""
        T = 'BasePlyThick'
        fc, fb = face
        ec, eb = edge
        # clearance hole through the face panel
        sk, sg = self.circles(fc, kind, f'{name} clearance', centers, 'ConfirmatShankHole')
        a = f'{outer} - 1 mm' if adir > 0 else f'{outer} - {T} - 1 mm'
        self.extrude(fc, sk, sg, a, f'{T} + 2 mm', CUT, [fb])
        # 90 degree countersink at the outer face
        sk, sg = self.circles(fc, kind, f'{name} countersink', centers, 'ConfirmatHeadDia')
        self.extrude(fc, sk, sg, outer, '( ConfirmatHeadDia - ConfirmatShankHole ) / 2', CUT, [fb],
                     axis_dir=adir, taper=CSK_TAPER)
        # pilot into the edge of the mating panel
        sk, sg = self.circles(ec, kind, f'{name} pilot', centers, 'ConfirmatPilot')
        iface = f'{outer} + {T}' if adir > 0 else f'{outer} - {T}'
        a = f'{iface} - 1 mm' if adir > 0 else f'{iface} - ( ConfirmatLength - {T} + 2 mm )'
        self.extrude(ec, sk, sg, a, f'ConfirmatLength - {T} + 3 mm', CUT, [eb])
        return len(centers)

    def group(self, start, name):
        g = self.tl.timelineGroups.add(start, self.tl.count - 1)
        g.name = name


def ask(ui):
    global DRAWERS, WIDTH
    v, cancelled = ui.inputBox('Drawer sizes, TOP to BOTTOM, comma separated.\n'
                               'Proportions, or inches that add up to the drawer zone.',
                               'Base Cabinet Builder', ', '.join(str(d) for d in DRAWERS))
    if cancelled:
        return False
    DRAWERS = [float(x) for x in v.replace(';', ',').split(',') if x.strip()]
    v, cancelled = ui.inputBox(f'Cabinet width in inches.\n\nDepth ({DEPTH}") and height ({HEIGHT}" to the top '
                               'surface) are the standard base cabinet sizes. Change them afterwards '
                               'in Change Parameters (BaseDepth, CabinetHeight) if you need to.',
                               'Base Cabinet Builder', fmt(WIDTH))
    if cancelled:
        return False
    WIDTH = float(v)
    return True


def fmt(x):
    return ('%.4f' % x).rstrip('0').rstrip('.')


def run(_context: str):
    app = adsk.core.Application.get()
    ui = app.userInterface
    if PROMPT and not ask(ui):
        return
    if not DRAWERS or any(d <= 0 for d in DRAWERS) or min(WIDTH, DEPTH, HEIGHT) <= 0:
        raise ValueError('Need at least one positive drawer size and a positive width.')

    app.documents.add(adsk.core.DocumentTypes.FusionDesignDocumentType)
    design = adsk.fusion.Design.cast(app.activeProduct)
    design.designType = adsk.fusion.DesignTypes.ParametricDesignType
    root = design.rootComponent
    b = Builder(design)
    P = b.param
    # ---------- parameters ----------
    P('BaseWidth', f'{fmt(WIDTH)} in', comment='Side to side, outside of carcass')
    P('BaseDepth', f'{fmt(DEPTH)} in', comment='Front of carcass to back (standard 24")')
    P('CabinetHeight', f'{fmt(HEIGHT)} in', comment='Floor to top surface (standard counter height 36")')
    P('BaseKickHeight', '4 in')
    P('BaseKickDepth', '4 in')
    P('BasePlyThick', '0.645 in', comment='Carcass, drawer boxes, doors')
    P('BaseHeight', 'CabinetHeight - BasePlyThick', comment='Floor to underside of top (box height)')
    P('BasePlyThin', '0.645 in', comment='Back panel and drawer bottoms')
    P('BaseFrontUpperRailWidth', '2 in')
    P('BaseTopRailWidth', '3 in')
    P('BaseRearUpperMountRailWidth', '4 in')
    P('TopOverhang', '1 in')
    P('wiggle', '( 1 / 64 ) * 1 in', comment='Glue room in joints')
    P('DoorGap', '0.125 in', comment='Gap between drawer fronts')
    P('DrawerSlideLength', '19.625 in')
    P('DrawerSlideHeight', '1.375 in')
    P('DrawerSlideWidth', '0.4375 in', comment='Clearance per side for the slide')
    P('DrawerSlideSetback', '0 in', comment='Slide front back from carcass front')
    P('DrawerSlideCarcassHole1', '1.9375 in')
    P('DrawerSlideCarcassHole2', '4.5 in')
    P('DrawerSlideCarcassHole3', '14.125 in')
    P('DrawerSlideDrawerHole1', '52 mm')
    P('DrawerSlideDrawerHole2', '257 mm')
    P('DrawerSlideDrawerHole3', '460.5 mm')
    P('SlidePilotDia', '0.125 in', comment='Pilot holes for slide screws')
    P('SlidePilotDepth', '0.375 in')
    P('DrawerRearGap', '0.75 in', comment='Drawer box back to rear mount rail')
    P('DrawerBoxBottomClear', '0.5 in', comment='Opening bottom to drawer box bottom')
    P('DrawerBoxTopClear', '1 in', comment='Drawer box top to opening top')
    P('DrawerBottomUp', '0.5 in', comment='Drawer box bottom edge to bottom groove')
    P('ConfirmatLength', '50 mm', comment='Confirmat screw length (7 x 50)')
    P('ConfirmatShankHole', '7 mm', comment='Clearance hole through the face panel')
    P('ConfirmatPilot', '5 mm', comment='Pilot hole into the mating edge')
    P('ConfirmatHeadDia', '10 mm', comment='Countersink diameter at the face')
    P('ConfirmatEdgeInset', '2 in', comment='End of a joint to the first screw')
    P('ConfirmatMaxSpacing', '8 in', comment='Most space between screws')
    # derived
    P('DrawerZoneBottom', 'BaseKickHeight + BasePlyThick')
    P('DrawerZoneTop', 'BaseHeight - BaseFrontUpperRailWidth')
    P('DrawerZoneHeight', 'DrawerZoneTop - DrawerZoneBottom')
    P('DrawerBoxX0', 'BasePlyThick + DrawerSlideWidth')
    P('DrawerBoxWidth', 'BaseWidth - 2 * ( BasePlyThick + DrawerSlideWidth )')
    P('DrawerBoxDepth', 'BaseDepth - BasePlyThin - BasePlyThick - DrawerRearGap - DrawerSlideSetback')
    P('DrawerGrooveDepth', 'BasePlyThick / 2')
    n = len(DRAWERS)
    for i, w in enumerate(DRAWERS, 1):
        P(f'Drawer{i}Weight', fmt(w), '', comment=f'Drawer {i} (from top) share of drawer zone')
    P('DrawerWeightTotal', ' + '.join(f'Drawer{i}Weight' for i in range(1, n + 1)), '')
    for i in range(1, n + 1):
        P(f'Drawer{i}Opening', f'DrawerZoneHeight * Drawer{i}Weight / DrawerWeightTotal')
        above = 'DrawerZoneTop' if i == 1 else f'Drawer{i - 1}Bottom'
        P(f'Drawer{i}Bottom', f'{above} - Drawer{i}Opening')
        P(f'Drawer{i}BoxZ', f'Drawer{i}Bottom + DrawerBoxBottomClear')
        P(f'Drawer{i}BoxHeight', f'Drawer{i}Opening - DrawerBoxBottomClear - DrawerBoxTopClear')
        P(f'Drawer{i}SlideZ', f'Drawer{i}BoxZ + Drawer{i}BoxHeight / 2', comment='Slide centreline')

    # ---------- sanity checks before building ----------
    inch = 2.54
    problems = []
    min_box = max(b.ev('DrawerSlideHeight'),
                  b.ev('DrawerBottomUp + BasePlyThin + wiggle')) + 0.25 * inch
    for i in range(1, n + 1):
        bh = b.ev(f'Drawer{i}BoxHeight')
        if bh < min_box:
            problems.append(f'Drawer {i}: box would be {bh / inch:.2f}" tall, needs at least {min_box / inch:.2f}"')
    if b.ev('DrawerBoxDepth') < b.ev('DrawerSlideLength'):
        problems.append('Cabinet is too shallow for the drawer slides')
    if b.ev('DrawerBoxWidth') < 4 * b.ev('BasePlyThick'):
        problems.append('Cabinet is too narrow')
    if b.ev('ConfirmatLength - BasePlyThick') < 0.75 * inch:
        problems.append('Confirmat screws are too short for this panel thickness')
    if problems:
        app.activeDocument.close(False)
        raise ValueError('Cannot build:\n' + '\n'.join(problems))

    # ---------- carcass ----------
    start = b.tl.count
    inner_x0, inner_w = 'BasePlyThick', 'BaseWidth - 2 * BasePlyThick'
    rail_y = 'BaseDepth - BasePlyThin - BasePlyThick'
    left, left_b = b.part(root, 'Left Side', '0 in', 'BasePlyThick', '0 in', 'BaseDepth', '0 in', 'BaseHeight')
    b.cut(left, left_b, 'Kick notch', '-1 in', 'BasePlyThick + 2 in', '-1 in', 'BaseKickDepth + 1 in',
          '-1 in', 'BaseKickHeight + 1 in')
    right, right_b = b.part(root, 'Right Side', 'BaseWidth - BasePlyThick', 'BasePlyThick', '0 in', 'BaseDepth',
                            '0 in', 'BaseHeight')
    b.cut(right, right_b, 'Kick notch', 'BaseWidth - BasePlyThick - 1 in', 'BasePlyThick + 2 in', '-1 in',
          'BaseKickDepth + 1 in', '-1 in', 'BaseKickHeight + 1 in')
    bottom = b.part(root, 'Bottom', inner_x0, inner_w, '0 in', 'BaseDepth', 'BaseKickHeight', 'BasePlyThick')
    kick = b.part(root, 'Kick Plate', inner_x0, inner_w, 'BaseKickDepth', 'BasePlyThick', '0 in', 'BaseKickHeight')
    back = b.part(root, 'Back', inner_x0, inner_w, 'BaseDepth - BasePlyThin', 'BasePlyThin',
                  'BaseKickHeight + BasePlyThick', 'BaseHeight - BaseKickHeight - BasePlyThick')
    brr = b.part(root, 'Bottom Rear Mount Rail', inner_x0, inner_w, rail_y, 'BasePlyThick',
                 'BaseKickHeight + BasePlyThick', 'BaseRearUpperMountRailWidth')
    trr = b.part(root, 'Top Rear Mount Rail', inner_x0, inner_w, rail_y, 'BasePlyThick',
                 'BaseHeight - BaseRearUpperMountRailWidth', 'BaseRearUpperMountRailWidth')
    frt = b.part(root, 'Front Rail Top', inner_x0, inner_w, '0 in', 'BasePlyThick',
                 'BaseHeight - BaseFrontUpperRailWidth', 'BaseFrontUpperRailWidth')
    trf = b.part(root, 'Top Rail Front', inner_x0, inner_w, 'BasePlyThick', 'BaseTopRailWidth',
                 'BaseHeight - BasePlyThick', 'BasePlyThick')
    trb = b.part(root, 'Top Rail Rear', inner_x0, inner_w, f'{rail_y} - BaseTopRailWidth', 'BaseTopRailWidth',
                 'BaseHeight - BasePlyThick', 'BasePlyThick')
    b.part(root, 'Top', '-TopOverhang', 'BaseWidth + 2 * TopOverhang', '-TopOverhang',
           'BaseDepth + 2 * TopOverhang', 'BaseHeight', 'BasePlyThick')
    b.group(start, 'Carcass')

    # ---------- confirmat screw holes ----------
    # Through each side into the ends of the panels between the sides, and up/down
    # through the bottom into the kick plate, back and bottom rear rail.
    start = b.tl.count
    back_ok = b.ev('BasePlyThin') >= 0.5 * inch
    mid = '( BaseKickHeight + BasePlyThick / 2 )'
    rail_mid = f'( {rail_y} + BasePlyThick / 2 )'
    side_joints = [  # (name, edge part, centres as (y, z))
        ('Bottom', bottom, [(y, mid) for y in b.spread('0 in', 'BaseDepth')]),
        ('Kick', kick, [('BaseKickDepth + BasePlyThick / 2', z) for z in b.spread('0 in', 'BaseKickHeight')]),
        ('Bottom rail', brr, [(rail_mid, z) for z in b.spread('BaseKickHeight + BasePlyThick',
                                                              'BaseKickHeight + BasePlyThick + BaseRearUpperMountRailWidth')]),
        ('Top rail rear mount', trr, [(rail_mid, z) for z in b.spread('BaseHeight - BaseRearUpperMountRailWidth',
                                                                      'BaseHeight')]),
        ('Front rail', frt, [('BasePlyThick / 2', z) for z in b.spread('BaseHeight - BaseFrontUpperRailWidth',
                                                                     'BaseHeight')]),
        ('Top rail front', trf, [(y, 'BaseHeight - BasePlyThick / 2')
                                 for y in b.spread('BasePlyThick', 'BasePlyThick + BaseTopRailWidth')]),
        ('Top rail rear', trb, [(y, 'BaseHeight - BasePlyThick / 2')
                                for y in b.spread(f'{rail_y} - BaseTopRailWidth', rail_y)]),
    ]
    if back_ok:   # between the mount rails, so back and rail screws don't crowd each other
        side_joints.append(('Back', back, [('BaseDepth - BasePlyThin / 2', z) for z in b.spread(
            'BaseKickHeight + BasePlyThick + BaseRearUpperMountRailWidth',
            'BaseHeight - BaseRearUpperMountRailWidth')]))
    screws = 0
    for nm, edge, centres in side_joints:
        screws += b.confirmat((left, left_b), edge, 'YZ', f'L {nm}', centres, '0 in', 1)
        screws += b.confirmat((right, right_b), edge, 'YZ', f'R {nm}', centres, 'BaseWidth', -1)
    xs = b.spread('BasePlyThick', 'BaseWidth - BasePlyThick')
    # down through the cabinet floor into the top edge of the kick plate
    screws += b.confirmat(bottom, kick, 'XY', 'Floor to kick',
                          [(x, 'BaseKickDepth + BasePlyThick / 2') for x in xs],
                          'BaseKickHeight + BasePlyThick', -1)
    # up from under the floor into the bottom rear rail and the back
    screws += b.confirmat(bottom, brr, 'XY', 'Floor to rail', [(x, rail_mid) for x in xs], 'BaseKickHeight', 1)
    if back_ok:
        screws += b.confirmat(bottom, back, 'XY', 'Floor to back',
                              [(x, 'BaseDepth - BasePlyThin / 2') for x in xs], 'BaseKickHeight', 1)
    b.group(start, 'Confirmat holes')

    # ---------- drawers ----------
    bx0, bw = 'DrawerBoxX0', 'DrawerBoxWidth'
    by0, bd = 'DrawerSlideSetback', 'DrawerBoxDepth'
    t, gd = 'BasePlyThick', 'DrawerGrooveDepth'
    for i in range(1, n + 1):
        start = b.tl.count
        occ = root.occurrences.addNewComponent(adsk.core.Matrix3D.create())
        dc = occ.component
        dc.name = f'Drawer {i}'
        bz, bh = f'Drawer{i}BoxZ', f'Drawer{i}BoxHeight'
        gz, gh = f'{bz} + DrawerBottomUp', 'BasePlyThin + wiggle'
        lc, lb = b.part(dc, f'D{i} Left', bx0, t, by0, bd, bz, bh)
        rc, rb = b.part(dc, f'D{i} Right', f'{bx0} + {bw} - {t}', t, by0, bd, bz, bh)
        fc, fb = b.part(dc, f'D{i} Front', f'{bx0} + {t}', f'{bw} - 2 * {t}', by0, t, bz, bh)
        kc, kb = b.part(dc, f'D{i} Back', f'{bx0} + {t}', f'{bw} - 2 * {t}', f'{by0} + {bd} - {t}', t, bz, bh)
        # grooves for the bottom
        b.cut(lc, lb, 'Bottom groove', f'{bx0} + {t} - {gd}', gd, f'{by0} - 1 in', f'{bd} + 2 in', gz, gh)
        b.cut(rc, rb, 'Bottom groove', f'{bx0} + {bw} - {t}', gd, f'{by0} - 1 in', f'{bd} + 2 in', gz, gh)
        b.cut(fc, fb, 'Bottom groove', bx0, bw, f'{by0} + {t} - {gd}', gd, gz, gh)
        b.cut(kc, kb, 'Bottom groove', bx0, bw, f'{by0} + {bd} - {t}', gd, gz, gh)
        b.part(dc, f'D{i} Bottom', f'{bx0} + {t} - {gd} + wiggle', f'{bw} - 2 * {t} + 2 * ( {gd} - wiggle )',
               f'{by0} + {t} - {gd} + wiggle', f'{bd} - 2 * {t} + 2 * ( {gd} - wiggle )',
               f'{gz} + wiggle / 2', 'BasePlyThin')
        b.part(dc, f'D{i} Door', '0 in', 'BaseWidth', '-BasePlyThick', 'BasePlyThick',
               f'Drawer{i}Bottom + DoorGap / 2', f'Drawer{i}Opening - DoorGap')
        # slide screw holes: drawer box sides
        sz = f'Drawer{i}SlideZ'
        dh = [(f'{by0} + DrawerSlideDrawerHole{k}', sz) for k in (1, 2, 3)]
        b.holes(lc, lb, 'Slide holes', dh, bx0, 'SlidePilotDepth')
        b.holes(rc, rb, 'Slide holes', dh, f'{bx0} + {bw} - SlidePilotDepth', 'SlidePilotDepth')
        # slide screw holes: carcass sides
        ch = [(f'DrawerSlideCarcassHole{k} + {by0}', sz) for k in (1, 2, 3)]
        b.holes(left, left_b, f'Slide holes D{i}', ch, 'BasePlyThick - SlidePilotDepth', 'SlidePilotDepth')
        b.holes(right, right_b, f'Slide holes D{i}', ch, 'BaseWidth - BasePlyThick', 'SlidePilotDepth')
        b.group(start, f'Drawer {i}')

    app.activeViewport.fit()
    lines = [f'Drawer {i}: opening {b.ev(f"Drawer{i}Opening") / inch:.3f}", '
             f'box {b.ev(f"Drawer{i}BoxHeight") / inch:.3f}" tall' for i in range(1, n + 1)]
    msg = (f'Built {n} drawers. Drawer zone {b.ev("DrawerZoneHeight") / inch:.3f}", '
           f'box {b.ev("DrawerBoxWidth") / inch:.3f}" wide x {b.ev("DrawerBoxDepth") / inch:.3f}" deep\n'
           + '\n'.join(lines)
           + f'\n{screws} confirmat screw holes'
           + ('' if back_ok else ' (back is too thin for confirmats - fasten it with screws or nails)'))
    print(msg)
    if PROMPT:
        ui.messageBox(msg, 'Base Cabinet Builder')
