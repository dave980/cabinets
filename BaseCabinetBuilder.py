"""
Base Cabinet Builder for Autodesk Fusion
=========================================
Builds a parametric base cabinet with any number of drawers at any heights.

How to use
----------
1. In Fusion: Utilities > Add-Ins > Scripts and Add-Ins > "+" (Create) or
   "Link an existing script", point it at the folder holding this file, then Run.
2. You'll be asked for:
     - the drawer list, TOP to BOTTOM, e.g.  5, 6, 8, 10
       Numbers are proportions of the drawer zone. If you type inches that
       add up to the zone height (29.355" for a 36" cabinet with the default
       kick, bottom and front rail), you get exactly those inches.
     - width, depth, height in inches, e.g.  24, 24, 36
3. A new design is created. Everything is driven by User Parameters, so you
   can still change width, depth, height, ply thickness, slide specs and each
   DrawerNWeight afterwards (Modify > Change Parameters). To change the NUMBER
   of drawers, run the script again.

Layout: X = width (left side at X=0), Y = depth (carcass front at Y=0, back at
+Y), Z = height (floor at Z=0). Doors sit in front of Y=0.
"""
import adsk.core, adsk.fusion

PROMPT = True                 # ask for drawers/size when run from Fusion
DRAWERS = [5, 6, 8, 10]       # top to bottom, proportions of drawer zone
SIZE = (24, 24, 36)           # width, depth, height (inches)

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

    def extrude(self, comp, sk, sg, w0, dw, op, bodies=None):
        profs = adsk.core.ObjectCollection.create()
        for p in sk.profiles:
            profs.add(p)
        ext = comp.features.extrudeFeatures
        inp = ext.createInput(profs, op)
        if abs(self.ev(w0)) > 1e-9:
            inp.startExtent = adsk.fusion.OffsetStartDefinition.create(
                vi(w0 if sg > 0 else f'-( {w0} )'))
        d = (adsk.fusion.ExtentDirections.PositiveExtentDirection if sg > 0
             else adsk.fusion.ExtentDirections.NegativeExtentDirection)
        inp.setOneSideExtent(adsk.fusion.DistanceExtentDefinition.create(vi(dw)), d)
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

    def holes(self, comp, body, name, centers, x0, dx):
        sk, anc, uo, vo, sg = self.setup_sketch(comp, 'YZ', name)
        sk.isComputeDeferred = True
        dims = sk.sketchDimensions
        geo = sk.geometricConstraints
        r = self.ev('SlidePilotDia') / 2
        ag = anc.geometry
        first = None
        # all holes in one sketch share the same height (ve): dimension the first,
        # line the others up with it (a second height dimension over-constrains)
        for ue, ve in centers:
            c = sk.sketchCurves.sketchCircles.addByCenterRadius(
                sk.modelToSketchSpace(mp('YZ', self.ev(ue), self.ev(ve))), r)
            cp = c.centerSketchPoint
            dims.addDistanceDimension(anc, cp, uo, self.tp(ag, cp.geometry)).parameter.expression = f'( {ue} ) + {A}'
            if first is None:
                dims.addDistanceDimension(anc, cp, vo, self.tp(ag, cp.geometry)).parameter.expression = f'( {ve} ) + {A}'
                dims.addDiameterDimension(c, self.tp(cp.geometry, cp.geometry)).parameter.expression = 'SlidePilotDia'
                first = c
            else:
                if vo == HORIZ:
                    geo.addVerticalPoints(first.centerSketchPoint, cp)
                else:
                    geo.addHorizontalPoints(first.centerSketchPoint, cp)
                geo.addEqual(first, c)
        sk.isComputeDeferred = False
        self.extrude(comp, sk, sg, x0, dx, CUT, [body])

    def group(self, start, name):
        g = self.tl.timelineGroups.add(start, self.tl.count - 1)
        g.name = name


def ask(ui):
    global DRAWERS, SIZE
    v, cancelled = ui.inputBox('Drawer sizes, TOP to BOTTOM, comma separated.\n'
                               'Proportions, or inches that add up to the drawer zone.',
                               'Base Cabinet Builder', ', '.join(str(d) for d in DRAWERS))
    if cancelled:
        return False
    DRAWERS = [float(x) for x in v.replace(';', ',').split(',') if x.strip()]
    v, cancelled = ui.inputBox('Width, depth, height in inches (height = floor to underside of top)',
                               'Base Cabinet Builder', ', '.join(str(s) for s in SIZE))
    if cancelled:
        return False
    SIZE = tuple(float(x) for x in v.split(','))
    return True


def fmt(x):
    return ('%.4f' % x).rstrip('0').rstrip('.')


def run(_context: str):
    app = adsk.core.Application.get()
    ui = app.userInterface
    if PROMPT and not ask(ui):
        return
    if not DRAWERS or any(d <= 0 for d in DRAWERS) or len(SIZE) != 3:
        raise ValueError('Need at least one positive drawer size and width, depth, height.')

    app.documents.add(adsk.core.DocumentTypes.FusionDesignDocumentType)
    design = adsk.fusion.Design.cast(app.activeProduct)
    design.designType = adsk.fusion.DesignTypes.ParametricDesignType
    root = design.rootComponent
    b = Builder(design)
    P = b.param
    W, D, H = SIZE

    # ---------- parameters ----------
    P('BaseWidth', f'{fmt(W)} in', comment='Side to side, outside of carcass')
    P('BaseDepth', f'{fmt(D)} in', comment='Front of carcass to back')
    P('BaseHeight', f'{fmt(H)} in', comment='Floor to underside of top')
    P('BaseKickHeight', '4 in')
    P('BaseKickDepth', '4 in')
    P('BasePlyThick', '0.645 in', comment='Carcass, drawer boxes, doors')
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
    b.part(root, 'Bottom', inner_x0, inner_w, '0 in', 'BaseDepth', 'BaseKickHeight', 'BasePlyThick')
    b.part(root, 'Kick Plate', inner_x0, inner_w, 'BaseKickDepth', 'BasePlyThick', '0 in', 'BaseKickHeight')
    b.part(root, 'Back', inner_x0, inner_w, 'BaseDepth - BasePlyThin', 'BasePlyThin',
           'BaseKickHeight + BasePlyThick', 'BaseHeight - BaseKickHeight - BasePlyThick')
    b.part(root, 'Bottom Rear Mount Rail', inner_x0, inner_w, rail_y, 'BasePlyThick',
           'BaseKickHeight + BasePlyThick', 'BaseRearUpperMountRailWidth')
    b.part(root, 'Top Rear Mount Rail', inner_x0, inner_w, rail_y, 'BasePlyThick',
           'BaseHeight - BaseRearUpperMountRailWidth', 'BaseRearUpperMountRailWidth')
    b.part(root, 'Front Rail Top', inner_x0, inner_w, '0 in', 'BasePlyThick',
           'BaseHeight - BaseFrontUpperRailWidth', 'BaseFrontUpperRailWidth')
    b.part(root, 'Top Rail Front', inner_x0, inner_w, 'BasePlyThick', 'BaseTopRailWidth',
           'BaseHeight - BasePlyThick', 'BasePlyThick')
    b.part(root, 'Top Rail Rear', inner_x0, inner_w, f'{rail_y} - BaseTopRailWidth', 'BaseTopRailWidth',
           'BaseHeight - BasePlyThick', 'BasePlyThick')
    b.part(root, 'Top', '-TopOverhang', 'BaseWidth + 2 * TopOverhang', '-TopOverhang',
           'BaseDepth + 2 * TopOverhang', 'BaseHeight', 'BasePlyThick')
    b.group(start, 'Carcass')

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
           + '\n'.join(lines))
    print(msg)
    if PROMPT:
        ui.messageBox(msg, 'Base Cabinet Builder')
