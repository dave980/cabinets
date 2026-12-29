"""
Open corner cabinets (not blind): called from CornerCabinetBuilder.

  L-shaped:  fills the corner along both walls. Two doors, one on each face,
             hinged at the outer ends; open both to reach the corner. Inside:
             a fixed L-shaped shelf, or (base) a full-round lazy susan.
  Diagonal:  45 degree front with one door, hung on a hinge panel inside the
             carcass. Walls must be equal. Inside: a fixed shelf, or (base) a
             full-round lazy susan.

Plan view (looking down), wall A along the back, wall B along the left:

      wall A (back)  x -->
    +-----------------------+
    |B                      | side A
    |a        L: front      |
    |c    +----------------+     diagonal: front runs from the
    |k    |                      end of side B to the end of side A
    |B    |                      at 45 degrees
    +-----+  side B
    y=0

All panels are flat, so they cut on the CNC like the other cabinets; the
diagonal door, hinge panel, front rail and kick are turned 45 degrees in the
model, and the exporter reads them flat.
Joinery is confirmat throughout; the backs are full carcass thickness, which
is what holds the corner square, and are screwed to the studs.
Sizes are worked out when the script runs (not live parameters): change a
size by running it again.
"""
import math

import adsk.core
import adsk.fusion

SQ2 = math.sqrt(2)
INCH = 2.54
HINGES = 'generic'                # 'generic' (Chibery: screws in the box) or 'blum' (Euro screws, 45/9.5 cup holes)
SUSAN_SIZES = (32, 28, 24, 20, 18)        # standard full-round lazy susan diameters, inches

STD = {'base': {'w1': 36, 'w2': 36, 'depth': 24, 'height': 36},
       'upper': {'w1': 24, 'w2': 24, 'depth': 12, 'height': 30}}


def s(v):
    """Inches -> expression."""
    return f'{v:.5f} in'


def spread(a, b, inset=2.0, sp=8.0):
    """Confirmat positions (inches) along a span, same rule as the other cabinets."""
    L = b - a
    if L < 3:
        return [(a + b) / 2]
    if L < 2 * inset + 2:
        return [a + L / 4, a + 3 * L / 4]
    n = max(2, math.ceil((L - 2 * inset) / sp - 1e-9) + 1)
    return [a + inset + (L - 2 * inset) * k / (n - 1) for k in range(n)]


class Corner:
    def __init__(self, m, cfg):
        self.m, self.c = m, cfg
        app = adsk.core.Application.get()
        app.documents.add(adsk.core.DocumentTypes.FusionDesignDocumentType)
        self.design = adsk.fusion.Design.cast(app.activeProduct)
        self.design.designType = adsk.fusion.DesignTypes.ParametricDesignType
        self.root = self.design.rootComponent
        m.MATERIAL = cfg['material']
        self.b = m.Builder(self.design)
        self.moves = []          # (occurrence, angle, (x, y)) applied at the end
        self.screws = 0
        self.edge_in = 0.0       # exposed edges for melamine banding
        self.notes = []

    # ------------------------------------------------------------ geometry
    def local(self, x, y):
        """World (in) -> diagonal frame (in). Origin at the front end of side B,
        lx along the front towards side A, ly into the cabinet."""
        dx, dy = x - self.PB[0], y - self.PB[1]
        return (dx + dy) / SQ2, (-dx + dy) / SQ2

    def world(self, lx, ly):
        return self.PB[0] + (lx - ly) / SQ2, self.PB[1] + (lx + ly) / SQ2

    # ------------------------------------------------------------ parts
    def box(self, name, x0, dx, y0, dy, z0, dz):
        """Axis-aligned part; numbers in inches, or a parameter name for one size."""
        e = lambda v: v if isinstance(v, str) else s(v)
        return self.b.part(self.root, name, e(x0), e(dx), e(y0), e(dy), e(z0), e(dz))

    def poly(self, name, pts, z0, dz, carcass=True):
        """Flat part from a polygon (world inches) extruded from z0 by dz."""
        occ = self.root.occurrences.addNewComponent(adsk.core.Matrix3D.create())
        comp = occ.component
        comp.name = name
        sk, anc, uo, vo, sg = self.b.setup_sketch(comp, 'XY', name)
        sk.isComputeDeferred = True
        P = [sk.modelToSketchSpace(adsk.core.Point3D.create(x * INCH, y * INCH, 0)) for x, y in pts]
        lines = sk.sketchCurves.sketchLines
        first = prev = lines.addByTwoPoints(P[0], P[1])
        for p in P[2:]:
            prev = lines.addByTwoPoints(prev.endSketchPoint, p)
        lines.addByTwoPoints(prev.endSketchPoint, first.startSketchPoint)
        sk.isComputeDeferred = False
        body = self.b.extrude(comp, sk, sg, s(z0), dz if isinstance(dz, str) else s(dz),
                              self.m.NEW).bodies.item(0)
        body.name = name
        if carcass and self.c['material'] in ('melamine', 'mdf'):
            body.attributes.add('CabinetTools', 'material', self.c['material'])
        return comp, body

    def turned(self, name, lx0, dlx, ly0, dly, z0, dz):
        """Part built flat in the diagonal frame, turned 45 degrees at the end."""
        comp, body = self.box(name, lx0, dlx, ly0, dly, z0, dz)
        occ = self.root.occurrences.item(self.root.occurrences.count - 1)
        self.moves.append(occ)
        return comp, body

    def place_turned(self):
        for occ in self.moves:
            t = adsk.core.Matrix3D.create()
            t.setToRotation(math.pi / 4, adsk.core.Vector3D.create(0, 0, 1), adsk.core.Point3D.create(0, 0, 0))
            t.translation = adsk.core.Vector3D.create(self.PB[0] * INCH, self.PB[1] * INCH, 0)
            occ.transform2 = t
        if self.moves:
            self.design.snapshots.add()

    # ------------------------------------------------------------ joints
    def cm(self, face, edge, kind, name, centres, outer, adir, face_t='BasePlyThick'):
        """Confirmat between two axis-aligned parts (centres in inches)."""
        c = [(s(u), s(v)) for u, v in centres]
        self.screws += self.b.confirmat(face, edge, kind, name, c, s(outer), adir, face_t)

    def cm_turned(self, face, edge, name, world_pts, outer, adir):
        """Vertical confirmat from an axis-aligned panel (top, bottom) into the edge of a
        turned part: the pilot goes in the turned part's own (local) position."""
        b, m = self.b, self.m
        fc, fb = face
        ec, eb = edge
        T = 'BasePlyThick'
        cw = [(s(x), s(y)) for x, y in world_pts]
        sk, sg = b.circles(fc, 'XY', f'{name} clearance', cw, 'ConfirmatShankHole')
        a = f'{s(outer)} - 1 mm' if adir > 0 else f'{s(outer)} - {T} - 1 mm'
        b.extrude(fc, sk, sg, a, f'{T} + 2 mm', m.CUT, [fb])
        sk, sg = b.circles(fc, 'XY', f'{name} countersink', cw, 'ConfirmatHeadDia')
        b.extrude(fc, sk, sg, s(outer), '( ConfirmatHeadDia - ConfirmatShankHole ) / 2', m.CUT, [fb],
                  axis_dir=adir, taper=m.CSK_TAPER)
        cl = [(s(lx), s(ly)) for lx, ly in (self.local(x, y) for x, y in world_pts)]
        sk, sg = b.circles(ec, 'XY', f'{name} pilot', cl, 'ConfirmatPilot')
        iface = f'{s(outer)} + {T}' if adir > 0 else f'{s(outer)} - {T}'
        a = f'{iface} - 1 mm' if adir > 0 else f'{iface} - ( ConfirmatLength - {T} + 2 mm )'
        b.extrude(ec, sk, sg, a, f'ConfirmatLength - {T} + 3 mm', m.CUT, [eb])
        self.screws += len(world_pts)

    def panel_joints(self, part, z_mid, a_span, b_span, backA_span, backB_span):
        """Screw a horizontal panel (bottom, top, shelf) at height z_mid through side A,
        side B and both backs into its edges. Spans are (start, end) in inches along
        each edge, or None where it doesn't touch."""
        W1, W2, T = self.W1, self.W2, self.T
        nm = part[0].name
        if a_span:
            self.cm(self.sideA, part, 'YZ', f'A {nm}', [(y, z_mid) for y in spread(*a_span)], W1, -1)
        if b_span:
            self.cm(self.sideB, part, 'XZ', f'B {nm}', [(x, z_mid) for x in spread(*b_span)], 0, 1)
        if backA_span:
            self.cm(self.backA, part, 'XZ', f'Back A {nm}', [(x, z_mid) for x in spread(*backA_span)], W2, -1)
        if backB_span:
            self.cm(self.backB, part, 'YZ', f'Back B {nm}', [(y, z_mid) for y in spread(*backB_span)], 0, 1)

    # ------------------------------------------------------------ hinges
    def hinge_z(self, dz0, dh):
        z = [dz0 + 3.5, dz0 + dh - 3.5]
        if dh > 40:
            z.insert(1, dz0 + dh / 2)
        return z

    def plate_holes(self, comp, body, kind, name, setback_u, zs, w0, dw):
        pts = []
        for z in zs:
            pts += [(setback_u, f'{s(z)} + HingePlateHoleSpacing / 2'), (setback_u, f'{s(z)} - HingePlateHoleSpacing / 2')]
        self.b.bore(comp, body, kind, name, pts, 'HingePlateHoleDia', w0, dw)

    # ------------------------------------------------------------ build
    def build(self):
        c, b = self.c, self.b
        P = b.param
        base = c['kind'] == 'base'
        self.T = T = self.m.ply_inches(c['ply'])
        self.TB = TB = T                    # shelves: carcass ply (stiffer than the drawer-box stock)
        self.W1, self.W2, self.D = W1, W2, D = c['w1'], c['w2'], c['depth']
        g = 0.125
        P('BasePlyThick', s(T), comment='Carcass, backs, doors')
        P('BoxPlyThick', s(TB), comment='Shelf')
        P('DoorGap', s(g))
        P('ConfirmatLength', '50 mm')
        P('ConfirmatShankHole', '7 mm')
        P('ConfirmatPilot', '5 mm')
        P('ConfirmatHeadDia', '10 mm')
        P('ConfirmatEdgeInset', '2 in')
        P('ConfirmatMaxSpacing', '8 in')
        P('HingeCupDia', '35 mm')
        P('HingeCupDepth', '12.5 mm')
        P('HingeCupInset', '22.5 mm', comment='Door hinge edge to cup centre')
        P('HingeCupScrewOffset', '9.5 mm', comment='Cup screws: Blum 45/9.5 pattern, this far in from the cup centre')
        P('HingeCupScrewSpacing', '45 mm', comment='Cup screws: apart, along the door edge')
        P('HingeCupScrewDepth', '11 mm', comment='Cup screw holes: 5 mm for Euro screws')
        P('HingePlateSetback', '37 mm', comment='Front edge of the hinge side to mounting plate screws')
        P('HingePlateHoleSpacing', '32 mm')
        P('HingePlateHoleDia', '5 mm' if HINGES == 'blum' else '1/8 in', comment='Plate holes: 5 mm for Euro screws (Blum), 1/8" pilots for the screws that come with generic hinges')
        P('HingePlateHoleDepth', '12 mm')
        if base:
            K, KD, FR, R, OH = 4.0, 4.0, 2.0, 3.0, 1.0
            BH = c['height'] - T if c['top'] else c['height']       # box height (tops of the sides)
            zb0 = K                                                    # backs start at the floor of the box
            bot_z = K                                                  # bottom panel z
            dz0, dz1 = K + T + g / 2, BH - FR - g / 2                  # door, lined up with the base cabinets
        else:
            K = KD = FR = R = OH = 0.0
            BH = c['height']
            zb0, bot_z = 0.0, 0.0
            dz0, dz1 = g / 2, BH - g / 2
        self.BH = BH
        dh = dz1 - dz0
        hz = self.hinge_z(dz0, dh)
        inch = 1.0

        # sanity
        problems = []
        if D < 9 or min(W1, W2) < D + 9:
            problems.append(f'Each wall needs at least {D + 9:g}" for a {D:g}" deep corner cabinet')
        if c['style'] == 'diagonal' and abs(W1 - W2) > 1e-6:
            problems.append('A diagonal corner needs the same length on both walls')
        if problems:
            adsk.core.Application.get().activeDocument.close(False)
            raise ValueError('Cannot build:\n' + '\n'.join(problems))

        start = b.tl.count
        # ---------- sides and backs (both styles) ----------
        legs = self.legs = base and bool(c.get('legs'))
        self.n_legs = (6 if c['style'] == 'L' else 5) if legs else 0
        z0 = K if legs else 0                                          # with legs the sides stop at the bottom
        self.sideA = self.box('Side A', W1 - T, 'BasePlyThick', W2 - D, D, z0, BH - z0)
        self.sideB = self.box('Side B', 0, D, 0, 'BasePlyThick', z0, BH - z0)
        if base and not legs:
            b.cut(*self.sideA, 'Kick notch', s(W1 - T - 1), s(T + 2), s(W2 - D - 1), s(KD + 1), s(-1), s(K + 1))
            b.cut(*self.sideB, 'Kick notch', s(D - KD), s(KD + 1), s(-1), s(T + 2), s(-1), s(K + 1))
        self.backA = self.box('Back A', T, W1 - 2 * T, W2 - T, 'BasePlyThick', zb0, BH - zb0)
        self.backB = self.box('Back B', 0, 'BasePlyThick', T, W2 - T, zb0, BH - zb0)
        self.edge_in += 2 * BH                                        # front edges of the two sides

        if c['style'] == 'L':
            self.build_L(base, T, TB, W1, W2, D, BH, K, KD, FR, R, OH, g, dz0, dh, hz, bot_z)
        else:
            self.PB = (D, 0.0)
            self.build_diag(base, T, TB, W1, D, BH, K, KD, FR, OH, g, dz0, dh, hz, bot_z)
        b.group(start, 'Carcass')

        # corner joints between the backs and sides
        start = b.tl.count
        zs = spread(zb0, BH)
        self.cm(self.backB, self.backA, 'YZ', 'Backs', [(W2 - T / 2, z) for z in zs], 0, 1)
        self.cm(self.sideA, self.backA, 'YZ', 'A back', [(W2 - T / 2, z) for z in zs], W1, -1)
        self.cm(self.sideB, self.backB, 'XZ', 'B back', [(T / 2, z) for z in zs], 0, 1)
        b.group(start, 'Back joints')
        self.place_turned()
        adsk.core.Application.get().activeViewport.fit()
        return self.report(base, hz)

    # ------------------------------------------------------------ L-shaped
    def build_L(self, base, T, TB, W1, W2, D, BH, K, KD, FR, R, OH, g, dz0, dh, hz, bot_z):
        c, b = self.c, self.b
        susan = base and c['inside'] == 'susan'
        bottom_pts = [(T, T), (D, T), (D, W2 - D), (W1 - T, W2 - D), (W1 - T, W2 - T), (T, W2 - T)]
        bottom = self.poly('Bottom', bottom_pts, bot_z, 'BasePlyThick')
        zm = bot_z + T / 2
        self.panel_joints(bottom, zm, (W2 - D, W2 - T), (T, D), (T, W1 - T), (T, W2 - T))
        self.edge_in += (W1 - D) + (W2 - D)

        if base and not self.legs:
            kA = self.box('Kick A', D - KD - T, W1 - T - (D - KD - T), W2 - D + KD, 'BasePlyThick', 0, K)
            kB = self.box('Kick B', D - KD - T, 'BasePlyThick', T, W2 - D + KD - T, 0, K)
            self.cm(self.sideA, kA, 'YZ', 'A kick', [(W2 - D + KD + T / 2, z) for z in spread(0, K)], W1, -1)
            self.cm(self.sideB, kB, 'XZ', 'B kick', [(D - KD - T / 2, z) for z in spread(0, K)], 0, 1)
            self.cm(bottom, kA, 'XY', 'Floor to kick A',
                    [(x, W2 - D + KD + T / 2) for x in spread(D - KD - T, W1 - T)], K + T, -1)
            self.cm(bottom, kB, 'XY', 'Floor to kick B',
                    [(D - KD - T / 2, y) for y in spread(T, W2 - D + KD)], K + T, -1)
        if base:
            # vertical front rails (the 2" band under the counter) and what ties the top together
            rA = self.box('Front Rail A', D, W1 - T - D, W2 - D, 'BasePlyThick', BH - FR, FR)
            rB = self.box('Front Rail B', D - T, 'BasePlyThick', T, W2 - D + T - T, BH - FR, FR)
            zr = spread(BH - FR, BH)
            self.cm(self.sideA, rA, 'YZ', 'A rail', [(W2 - D + T / 2, z) for z in zr], W1, -1)
            self.cm(self.sideB, rB, 'XZ', 'B rail', [(D - T / 2, z) for z in zr], 0, 1)
            self.cm(rB, rA, 'YZ', 'Rail corner', [(W2 - D + T / 2, z) for z in zr], D - T, 1)
            if susan:   # a full panel under the counter, for the susan's top bearing
                sub_pts = [(T, T), (D - T, T), (D - T, W2 - D + T), (W1 - T, W2 - D + T), (W1 - T, W2 - T), (T, W2 - T)]
                sub = self.poly('Top Panel', sub_pts, BH - T, 'BasePlyThick')
                self.panel_joints(sub, BH - T / 2, (W2 - D + T, W2 - T), (T, D - T), (T, W1 - T), (T, W2 - T))
            else:       # an L-shaped strip behind the rails
                band = [(D - T - R, T), (D - T, T), (D - T, W2 - D + T), (W1 - T, W2 - D + T),
                        (W1 - T, W2 - D + T + R), (D - T - R, W2 - D + T + R)]
                sub = self.poly('Top Rail', band, BH - T, 'BasePlyThick')
                self.panel_joints(sub, BH - T / 2, (W2 - D + T, W2 - D + T + R), (D - T - R, D - T), None, None)
            if c['top']:
                top_pts = [(0, W2), (W1 + OH, W2), (W1 + OH, W2 - D - OH), (D + OH, W2 - D - OH), (D + OH, -OH), (0, -OH)]
                self.poly('Top', top_pts, BH, 'BasePlyThick')
                self.edge_in += 2 * (W1 + OH) + 2 * (W2 + OH)
        else:
            top = self.poly('Top', bottom_pts, BH - T, 'BasePlyThick')
            self.panel_joints(top, BH - T / 2, (W2 - D, W2 - T), (T, D), (T, W1 - T), (T, W2 - T))
            self.edge_in += (W1 - D) + (W2 - D)

        # doors: A on the back-wall face, hinged at side A; B on the side-wall face, hinged at side B
        xa0, wa = D + T + g / 2, W1 - g / 2 - (D + T + g / 2)
        dA = self.box('Door A', xa0, wa, W2 - D - T, 'BasePlyThick', dz0, dh)
        b.bore(*dA, 'XZ', 'Hinge cups', [(s(W1 - g / 2) + ' - HingeCupInset', s(z)) for z in hz], 'HingeCupDia',
               f'{s(W2 - D)} - HingeCupDepth', 'HingeCupDepth + 1 mm', axis_dir=1)
        HINGES == 'blum' and b.bore(*dA, 'XZ', 'Hinge cup screws', [(s(W1 - g / 2) + ' - HingeCupInset - HingeCupScrewOffset',
                                                f'{s(z)} {pm} HingeCupScrewSpacing / 2') for z in hz for pm in '+-'],
               'HingePlateHoleDia', f'{s(W2 - D)} - HingeCupScrewDepth', 'HingeCupScrewDepth + 1 mm', axis_dir=1)
        self.plate_holes(*self.sideA, 'YZ', 'Hinge plates', f'{s(W2 - D)} + HingePlateSetback', hz,
                         f'{s(W1 - T)} - 1 mm', 'HingePlateHoleDepth + 1 mm')
        yb0, hb = g / 2, W2 - D - g
        dB = self.box('Door B', D, 'BasePlyThick', yb0, hb, dz0, dh)
        b.bore(*dB, 'YZ', 'Hinge cups', [(s(yb0) + ' + HingeCupInset', s(z)) for z in hz], 'HingeCupDia',
               f'{s(D)} - 1 mm', 'HingeCupDepth + 1 mm', axis_dir=1)
        HINGES == 'blum' and b.bore(*dB, 'YZ', 'Hinge cup screws', [(s(yb0) + ' + HingeCupInset + HingeCupScrewOffset',
                                                f'{s(z)} {pm} HingeCupScrewSpacing / 2') for z in hz for pm in '+-'],
               'HingePlateHoleDia', f'{s(D)} - 1 mm', 'HingeCupScrewDepth + 1 mm', axis_dir=1)
        self.plate_holes(*self.sideB, 'XZ', 'Hinge plates', f'{s(D)} - HingePlateSetback', hz,
                         f'{s(T)} - HingePlateHoleDepth', 'HingePlateHoleDepth + 1 mm')
        self.doors = [('A', wa, dh, 'side A end'), ('B', hb, dh, 'side B end')]
        self.edge_in += 2 * (wa + dh) + 2 * (hb + dh)

        # inside
        if susan:
            self.lazy_susan_L(T, W1, W2, D, bot_z, BH)
        else:
            self.fixed_shelves(base, T, TB, dz0, dh, lambda sb: [
                (T, T), (D - sb, T), (D - sb, W2 - D + sb), (W1 - T, W2 - D + sb), (W1 - T, W2 - T), (T, W2 - T)],
                lambda sb: ((W2 - D + sb, W2 - T), (T, D - sb), (T, W1 - T), (T, W2 - T)))

    # ------------------------------------------------------------ diagonal
    def build_diag(self, base, T, TB, W, D, BH, K, KD, FR, OH, g, dz0, dh, hz, bot_z):
        c, b = self.c, self.b
        susan = base and c['inside'] == 'susan'
        Ld = SQ2 * (W - D)                      # front, end of side B to end of side A
        self.Ld = Ld
        HP = 4.0                                # hinge panel depth
        clr = 1 / 25.4                          # 1 mm
        right = c['hinge'] == 'right'
        if right:                               # hinge panel against side A
            hx1 = Ld - SQ2 * T - clr
            hx0 = hx1 - T
            door = (g / 2, hx1)                 # door overlays the hinge panel by one panel thickness
        else:                                   # against side B
            hx0 = SQ2 * T + clr
            hx1 = hx0 + T
            door = (hx0, Ld - g / 2)
        self.hp = (hx0, hx1, HP)

        pent = [(T, T), (D, T), (D, 0), (W, W - D), (W - T, W - D), (W - T, W - T), (T, W - T)]
        bottom = self.poly('Bottom', pent, bot_z, 'BasePlyThick')
        self.panel_joints(bottom, bot_z + T / 2, (W - D, W - T), (T, D), (T, W - T), (T, W - T))
        top_z = BH - T
        top = self.poly('Top Panel' if base else 'Top', pent, top_z, 'BasePlyThick')
        self.panel_joints(top, BH - T / 2, (W - D, W - T), (T, D), (T, W - T), (T, W - T))
        self.edge_in += (Ld + 2 * T) * (1 if base else 2)

        # hinge panel, square to the door, between bottom and top
        hz0, hz1 = bot_z + T, top_z
        hp = self.turned('Hinge Panel', hx0, 'BasePlyThick', 0, HP, hz0, hz1 - hz0)
        mid = (hx0 + hx1) / 2
        pts = [self.world(mid, ly) for ly in spread(0, HP)]
        self.cm_turned(bottom, hp, 'Floor to hinge panel', pts, bot_z, 1)
        self.cm_turned(top, hp, 'Top to hinge panel', pts, BH, -1)
        face = hx0 if right else hx1            # the face that looks at the door opening
        w0 = f'{s(face)} - 1 mm' if right else f'{s(face)} - HingePlateHoleDepth'
        self.plate_holes(*hp, 'YZ', 'Hinge plates', 'HingePlateSetback', hz, w0, 'HingePlateHoleDepth + 1 mm')

        if base:
            # front rail: the 2" band under the counter, between side B and the hinge panel
            r0, r1 = (SQ2 * T + clr, hx0) if right else (hx1, Ld - SQ2 * T - clr)
            rail = self.turned('Front Rail', r0, r1 - r0, 0, 'BasePlyThick', BH - FR, FR - T)
            self.cm_turned(top, rail, 'Top to rail', [self.world(lx, T / 2) for lx in spread(r0, r1)], BH, -1)
            if not self.legs:   # kick, set back by the kick depth
                k0, k1 = SQ2 * T - KD, Ld - SQ2 * T + KD
                kick = self.turned('Kick', k0, k1 - k0, KD, 'BasePlyThick', 0, K)
                self.cm_turned(bottom, kick, 'Floor to kick',
                               [self.world(lx, KD + T / 2) for lx in spread(k0, k1)], K + T, -1)
            if c['top']:
                # outline with OH past side A, side B and the front
                f = -OH
                top_pts = [(0, W), (W + OH, W), (W + OH, W + OH - D + SQ2 * f), (D - OH - SQ2 * f, -OH), (0, -OH)]
                self.poly('Top', top_pts, BH, 'BasePlyThick')
                self.edge_in += 2 * (W + OH) + Ld + 2 * OH * SQ2

        # door
        dl = door[1] - door[0]
        dc, db = self.turned('Door', door[0], dl, '-BasePlyThick', 'BasePlyThick', dz0, dh)
        cx = f'{s(door[1])} - HingeCupInset' if right else f'{s(door[0])} + HingeCupInset'
        b.bore(dc, db, 'XZ', 'Hinge cups', [(cx, s(z)) for z in hz], 'HingeCupDia', '1 mm', 'HingeCupDepth + 1 mm',
               axis_dir=-1)
        sx = f'{cx} - HingeCupScrewOffset' if right else f'{cx} + HingeCupScrewOffset'
        HINGES == 'blum' and b.bore(dc, db, 'XZ', 'Hinge cup screws', [(sx, f'{s(z)} {pm} HingeCupScrewSpacing / 2') for z in hz
                                                  for pm in '+-'], 'HingePlateHoleDia', '1 mm',
               'HingeCupScrewDepth + 1 mm', axis_dir=-1)
        self.doors = [('', dl, dh, 'right' if right else 'left')]
        self.edge_in += 2 * (dl + dh)

        if susan:
            self.lazy_susan_diag(T, W, D, bot_z, BH)
        else:
            def shelf_pts(sb):
                # pentagon set back sb from the front, notched round the hinge panel
                e = 0.125
                yA = lambda ly: W - T - D + SQ2 * ly        # side A inner face at depth ly
                xB = lambda ly: T + D - SQ2 * ly            # side B inner face at depth ly
                if right:
                    n0 = self.world(hx0 - e, sb)
                    n1 = self.world(hx0 - e, HP + e)
                    return [(T, T), (xB(sb), T), n0, n1, (W - T, yA(HP + e)), (W - T, W - T), (T, W - T)]
                n0 = self.world(hx1 + e, HP + e)
                n1 = self.world(hx1 + e, sb)
                return [(T, T), (xB(HP + e), T), n0, n1, (W - T, yA(sb)), (W - T, W - T), (T, W - T)]

            def spans(sb):
                e = 0.125
                ya = (W - T - D + SQ2 * ((HP + e) if right else sb), W - T)
                xb = (T, min(D, T + D - SQ2 * (sb if right else HP + e)))
                return ya, xb, (T, W - T), (T, W - T)
            self.fixed_shelves(base, T, TB, dz0, dh, shelf_pts, spans)

    # ------------------------------------------------------------ inside
    def fixed_shelves(self, base, T, TB, dz0, dh, pts_fn, spans_fn):
        n = 1 if (base or dh < 33) else 2
        sb = 0.25
        self.n_shelves = n
        for k in range(n):
            z = dz0 + dh * (k + 1) / (n + 1) - TB / 2
            sh = self.poly(f'Shelf {k + 1}' if n > 1 else 'Shelf', pts_fn(sb), z, 'BoxPlyThick', carcass=False)
            self.panel_joints(sh, z + TB / 2, *spans_fn(sb))

    def susan_pick(self, fits):
        for d in SUSAN_SIZES:
            if fits(d / 2):
                return d
        return None

    def susan_marks(self, cx, cy, bot_z, BH):
        """Pole centre: a small mark drilled in the bottom (top face) and the top panel (underside)."""
        b, T = self.b, self.T
        bot = [o for o in self.root.occurrences if o.component.name == 'Bottom'][0].component
        topc = [o for o in self.root.occurrences if o.component.name == 'Top Panel'][0].component
        c = [(s(cx), s(cy))]
        b.bore(bot, bot.bRepBodies.item(0), 'XY', 'Susan pole mark', c, '3.2 mm',
               f'{s(bot_z + T)} - 6 mm', '7 mm', axis_dir=1)
        b.bore(topc, topc.bRepBodies.item(0), 'XY', 'Susan pole mark', c, '3.2 mm',
               f'{s(BH - T)} - 1 mm', '7 mm', axis_dir=1)

    def lazy_susan_L(self, T, W1, W2, D, bot_z, BH):
        c = 0.5

        def centre(r):
            return T + c + r, W2 - T - c - r

        def fits(r):
            cx, cy = centre(r)
            # stay clear of the corner of the door opening, and inside the side panels
            return (math.hypot(D - cx, (W2 - D) - cy) >= r + c and cy - r >= T + c and cx + r <= W1 - T - c)
        d = self.susan_pick(fits)
        self.susan = d
        if d:
            self.susan_marks(*centre(d / 2), bot_z, BH)
        else:
            self.notes.append('No standard lazy susan fits this cabinet')

    def lazy_susan_diag(self, T, W, D, bot_z, BH):
        c = 0.5
        hx0, hx1, HP = self.hp

        def centre(r):
            return T + c + r, W - T - c - r

        def fits(r):
            cx, cy = centre(r)
            lx, ly = self.local(cx, cy)
            # behind the door line, and clear of the hinge panel
            if ly < r + c:
                return False
            qx, qy = min(max(lx, hx0), hx1), min(max(ly, 0), HP)
            return math.hypot(lx - qx, ly - qy) >= r + c and cy - r >= T + c and cx + r <= W - T - c
        d = self.susan_pick(fits)
        self.susan = d
        if d:
            self.susan_marks(*centre(d / 2), bot_z, BH)
        else:
            self.notes.append('No standard lazy susan fits this cabinet')

    # ------------------------------------------------------------ report
    def report(self, base, hz):
        c, m = self.c, self.m
        style = 'L-shaped' if c['style'] == 'L' else 'Diagonal'
        lines = [f'{style} corner {c["kind"]}: {self.W1:g}" x {self.W2:g}" along the walls, {self.D:g}" deep, '
                 f'{c["height"]:g}" {"to the top" if base and c["top"] else "high"}.']
        for tag, w, h, hinge in self.doors:
            lines.append(f'Door {tag}'.rstrip() + f': {w:.3f}" x {h:.3f}", hinged on the {hinge}, {len(hz)} hinges')
        if c['style'] == 'L':
            lines.append('The two doors open separately; open both to reach into the corner.')
        else:
            lines.append('The door hangs on a hinge panel inside the cabinet. The end of the other side shows '
                         'beside the door at an angle.')
        susan = getattr(self, 'susan', None)
        if base and c['inside'] == 'susan':
            lines.append(f'Inside: full-round lazy susan, {susan}" diameter, pole centre marked in the bottom and '
                         'top panel.' if susan else 'Inside: no standard lazy susan fits.')
        else:
            n = getattr(self, 'n_shelves', 0)
            lines.append(f'Inside: {n} fixed shelf' + ('s' if n > 1 else '') + ', screwed in at assembly.')
        lines.append(f'{self.screws} confirmat screw holes. Backs are full thickness: screw them to the studs.')
        if c['material'] == 'melamine':
            lines.append('Melamine carcass and doors: band the exposed edges, seal the bottom edges, keep it off a '
                         'wet floor.')
        if c['material'] == 'mdf':
            lines.append(m.MDF_NOTE)
        if base and c.get('legs'):
            lines.append(f'Legs: {self.n_legs} adjustable legs under the bottom, no kick. Put one about 3" in from '
                         'each outside corner of the bottom and the rest near the inside corner and the front '
                         'corners. Set them to 4" and level the cabinet.')
        lines += [f'Note: {n}' for n in self.notes]
        msg = '\n'.join(lines)

        n_doors = len(self.doors)
        n_hinges = n_doors * len(hz)
        rows = [
            (self.screws, 'Confirmat screws, 7 x 50 mm', 'carcass joinery', 'confirmat'),
            *([
                (n_hinges, 'Concealed cup hinges, 35 mm cup, full overlay, screw-on (Blum CLIP top or similar)',
                 f'{n_doors} door{"s" if n_doors > 1 else ""}', 'hinge'),
                (n_hinges, 'Hinge mounting plates, 0 mm (full overlay)', 'one per hinge', 'hinge_plate'),
                (n_hinges * 2, 'Euro screws, 6.3 x 13 mm', 'hinge mounting plates, 2 each', 'slide_screw_euro'),
                (n_hinges * 2, 'Euro screws, 6.3 x 13 mm', 'hinge cups, 2 each (5 mm holes are drilled, Blum 45/9.5)', 'slide_screw_euro'),
            ] if HINGES == 'blum' else [
                (n_hinges, 'Concealed cup hinges, 35 mm cup, frameless full overlay, soft close, with clip-on plates '
                 'and screws (Chibery 110 deg, 20-pack)', f'{n_doors} door{"s" if n_doors > 1 else ""}' + ' - the screws come with them', 'hinge_generic'),
            ]),
            (n_doors, 'Pulls or knobs', 'one per door; holes are not drilled here', 'pull'),
            (4, '#10 x 3" cabinet screws', 'through the backs into the wall studs, 2 per back (estimate)', 'wall_screw'),
        ]
        if base and c['top']:
            rows.append((10, '#8 x 1-1/4" screws', 'up through the top rail or top panel into the top', 'top_screw'))
        if susan and base and c['inside'] == 'susan':
            rows.append((1, f'Full-round lazy susan, {susan}" diameter, 2 shelves, adjustable pole',
                         'pole into the marks in the bottom and top panel', 'lazy_susan'))
        if self.n_legs:
            rows.append((self.n_legs, 'Adjustable cabinet legs, set to 4" (95-137 mm)', 'under the bottom panel', 'leg'))
            rows.append((self.n_legs * 4, 'Euro screws, 6.3 x 13 mm', 'legs to the bottom, 4 each (check the leg plate '
                         'holes pass a 6.3 mm screw)', 'slide_screw_euro'))
        if c['material'] == 'melamine':
            rows.append((math.ceil(self.edge_in * 1.1 / 12), 'Iron-on melamine edge banding, 13/16", feet',
                         'every edge of the doors and the front edges of the carcass', 'edge_band'))
        title = f'{style} corner {c["kind"]} {self.W1:g}x{self.W2:g}x{self.D:g}'
        hw_text, hw_path = m.hardware_list(title, rows)
        return msg + '\n\nHARDWARE\n' + hw_text + (f'\n\nSaved to:\n{hw_path}' if hw_path else '')


def build(m, cfg):
    """m: the loaded BaseCabinetBuilder module. cfg: kind, style ('L' / 'diagonal'),
    w1, w2, depth, height, top (base), inside ('shelves' / 'susan', base), hinge
    ('left' / 'right', diagonal), material, ply, box_ply. Returns the summary text."""
    return Corner(m, cfg).build()
