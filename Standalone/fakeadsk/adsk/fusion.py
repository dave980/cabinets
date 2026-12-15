"""adsk.fusion stand-in: designs, parameters, components, sketches and extrudes.

Geometry is recorded, not solved: see Body, Prism and Standalone/flatten.py.
"""
import math
import re

from . import core


class _Enum:
    def __init__(self, **kw):
        self.__dict__.update(kw)


DesignTypes = _Enum(DirectDesignType=0, ParametricDesignType=1)
FeatureOperations = _Enum(JoinFeatureOperation=0, CutFeatureOperation=1, IntersectFeatureOperation=2,
                          NewBodyFeatureOperation=3, NewComponentFeatureOperation=4)
ExtentDirections = _Enum(PositiveExtentDirection=0, NegativeExtentDirection=1, SymmetricExtentDirection=2)
DimensionOrientations = _Enum(AlignedDimensionOrientation=0, HorizontalDimensionOrientation=1,
                              VerticalDimensionOrientation=2)
FeatureHealthStates = _Enum(HealthyFeatureHealthState=0, WarningFeatureHealthState=1,
                            ErrorFeatureHealthState=2, UnknownFeatureHealthState=3)

NEW = FeatureOperations.NewBodyFeatureOperation
CUT = FeatureOperations.CutFeatureOperation

# ---------------------------------------------------------------- expressions

UNITS = {'in': (2.54, 'L'), 'inch': (2.54, 'L'), 'mm': (0.1, 'L'), 'cm': (1.0, 'L'), 'm': (100.0, 'L'),
         'ft': (30.48, 'L'), 'deg': (math.pi / 180, 'A'), 'rad': (1.0, 'A')}
_TOK = re.compile(r'\s*(?:(\d+\.?\d*(?:[eE][-+]?\d+)?|\.\d+(?:[eE][-+]?\d+)?)|([A-Za-z_][A-Za-z0-9_]*)|(.))')


class Expr:
    """Fusion-style expressions: numbers with units, parameter names, + - * / ^ and brackets.
    A value is (number in internal units, kind) with kind '' (plain number), 'L' (length, cm)
    or 'A' (angle, radians)."""

    def __init__(self, params):
        self.params = params

    def evaluate(self, text):
        self.toks = []
        for num, name, op in _TOK.findall(str(text)):
            if num:
                self.toks.append(('n', float(num)))
            elif name:
                self.toks.append(('i', name))
            elif op.strip():
                self.toks.append(('o', op))
        self.i = 0
        v = self._sum()
        if self.i != len(self.toks):
            raise ValueError(f'Cannot read expression: {text!r}')
        return v

    def _peek(self):
        return self.toks[self.i] if self.i < len(self.toks) else (None, None)

    def _sum(self):
        v, k = self._prod()
        while self._peek() in (('o', '+'), ('o', '-')):
            op = self.toks[self.i][1]
            self.i += 1
            w, j = self._prod()
            k = k or j
            v = v + w if op == '+' else v - w
        return v, k

    def _prod(self):
        v, k = self._pow()
        while self._peek() in (('o', '*'), ('o', '/')):
            op = self.toks[self.i][1]
            self.i += 1
            w, j = self._pow()
            if op == '*':
                v, k = v * w, (k or j)
            else:
                v, k = v / w, ('' if k == j else (k or ''))
        return v, k

    def _pow(self):
        v, k = self._unary()
        if self._peek() == ('o', '^'):
            self.i += 1
            w, _ = self._unary()
            v = v ** w
        return v, k

    def _unary(self):
        if self._peek() == ('o', '-'):
            self.i += 1
            v, k = self._unary()
            return -v, k
        if self._peek() == ('o', '+'):
            self.i += 1
            return self._unary()
        return self._atom()

    def _atom(self):
        t, val = self._peek()
        if t == 'n':
            self.i += 1
            t2, u = self._peek()
            if t2 == 'i' and u in UNITS:
                self.i += 1
                f, kind = UNITS[u]
                return val * f, kind
            return val, ''
        if t == 'i':
            self.i += 1
            if val in UNITS:
                f, kind = UNITS[val]
                return f, kind
            if val in self.params:
                p = self.params[val]
                return p.value, p.kind
            raise ValueError(f'Unknown parameter {val!r}')
        if (t, val) == ('o', '('):
            self.i += 1
            v = self._sum()
            if self._peek() != ('o', ')'):
                raise ValueError('Missing )')
            self.i += 1
            return v
        raise ValueError(f'Unexpected {val!r}')


def _to_internal(value, kind, unit):
    """A plain number takes the given unit."""
    if kind == '' and unit in UNITS:
        f, k = UNITS[unit]
        return value * f, k
    return value, kind


class Parameter:
    def __init__(self, name, expression, unit, comment, value, kind):
        self.name, self._expr, self.unit, self.comment = name, expression, unit, comment
        self.value, self.kind = value, kind

    @property
    def expression(self):
        return self._expr

    @expression.setter
    def expression(self, e):
        self._expr = e


class UserParameters:
    def __init__(self, design):
        self.design = design
        self._p = {}

    def add(self, name, vi, unit, comment=''):
        expr = vi.expression if vi.expression is not None else str(vi.realValue)
        v, k = Expr(self._p).evaluate(expr)
        v, k = _to_internal(v, k, unit)
        p = Parameter(name, expr, unit, comment, v, k)
        self._p[name] = p
        return p

    def itemByName(self, name):
        return self._p.get(name)

    @property
    def count(self):
        return len(self._p)

    def item(self, i):
        return list(self._p.values())[i]

    def __iter__(self):
        return iter(list(self._p.values()))


class UnitsManager:
    def __init__(self, design):
        self.design = design
        self.defaultLengthUnits = 'in'

    def evaluateExpression(self, expr, units='cm'):
        v, k = Expr(self.design.userParameters._p).evaluate(expr)
        return _to_internal(v, k, units)[0]

    def formatInternalValue(self, v, units='in', *a):
        return f'{v / UNITS.get(units, (1, ""))[0]:.4f} {units}'


# ---------------------------------------------------------------- timeline, attributes

class _TimelineItem:
    isGroup = False
    healthState = FeatureHealthStates.HealthyFeatureHealthState
    errorOrWarningMessage = ''

    def __init__(self, name):
        self.name = name


class _Group:
    isGroup = True
    healthState = FeatureHealthStates.HealthyFeatureHealthState

    def __init__(self, a, b):
        self.name, self.start, self.end = '', a, b


class _Groups(list):
    def __init__(self, tl):
        super().__init__()
        self.tl = tl

    def add(self, a, b):
        g = _Group(a, b)
        self.append(g)
        return g


class Timeline:
    def __init__(self):
        self._items = []
        self.timelineGroups = _Groups(self)

    def _add(self, name):
        self._items.append(_TimelineItem(name))

    @property
    def count(self):
        return len(self._items)

    def item(self, i):
        return self._items[i]


class Attribute:
    def __init__(self, group, name, value):
        self.groupName, self.name, self.value = group, name, value


class Attributes:
    def __init__(self):
        self._a = {}

    def add(self, group, name, value):
        a = Attribute(group, name, value)
        self._a[(group, name)] = a
        return a

    def itemByName(self, group, name):
        return self._a.get((group, name))


class _Snapshots:
    def add(self):
        return True


# ---------------------------------------------------------------- sketches

PLANES = {  # sketch u, v axes and the normal (axis index, sign): normal = u x v
    'XY': ((0, 1), (2, 1)),
    'XZ': ((0, 2), (1, -1)),
    'YZ': ((1, 2), (0, 1)),
}


class SketchPoint:
    def __init__(self, p):
        self.geometry = core.Point3D(p.x, p.y, 0)
        self.isFixed = False


class SketchLine:
    def __init__(self, a, b):
        self.startSketchPoint, self.endSketchPoint = a, b


class SketchCircle:
    def __init__(self, c, r):
        self.centerSketchPoint, self.radius = c, r


class _Param:
    def __init__(self):
        self.expression = ''


class _Dim:
    def __init__(self):
        self.parameter = _Param()


class _Dims:
    def addDistanceDimension(self, *a):
        return _Dim()

    def addDiameterDimension(self, *a):
        return _Dim()

    def addRadialDimension(self, *a):
        return _Dim()


class _Constraints:
    def __getattr__(self, name):
        return lambda *a, **k: None


def _sp(sk, p):
    return p if isinstance(p, SketchPoint) else sk._point(p)


class SketchLines:
    def __init__(self, sk):
        self.sk = sk
        self._chain = []

    def addTwoPointRectangle(self, p0, p1):
        sk = self.sk
        a, b = (p0.geometry if isinstance(p0, SketchPoint) else p0), (p1.geometry if isinstance(p1, SketchPoint) else p1)
        q = [sk._point(core.Point3D(a.x, a.y)), sk._point(core.Point3D(b.x, a.y)),
             sk._point(core.Point3D(b.x, b.y)), sk._point(core.Point3D(a.x, b.y))]
        sk.shapes.append(('poly', [(min(a.x, b.x), min(a.y, b.y)), (max(a.x, b.x), min(a.y, b.y)),
                                   (max(a.x, b.x), max(a.y, b.y)), (min(a.x, b.x), max(a.y, b.y))]))
        return [SketchLine(q[i], q[(i + 1) % 4]) for i in range(4)]

    def addByTwoPoints(self, p0, p1):
        sk = self.sk
        a, b = _sp(sk, p0), _sp(sk, p1)
        ln = SketchLine(a, b)
        if self._chain and self._chain[-1].endSketchPoint is not a:
            self._chain = []
        self._chain.append(ln)
        first = self._chain[0].startSketchPoint
        if len(self._chain) > 2 and (b is first or b.geometry.distanceTo(first.geometry) < 1e-9):
            sk.shapes.append(('poly', [(l.startSketchPoint.geometry.x, l.startSketchPoint.geometry.y)
                                       for l in self._chain]))
            self._chain = []
        return ln


class SketchCircles:
    def __init__(self, sk):
        self.sk = sk

    def addByCenterRadius(self, p, r):
        c = SketchCircle(_sp(self.sk, p), float(r))
        g = c.centerSketchPoint.geometry
        self.sk.shapes.append(('circle', (g.x, g.y, float(r))))
        return c


class _Curves:
    def __init__(self, sk):
        self.sketchLines = SketchLines(sk)
        self.sketchCircles = SketchCircles(sk)


class _Points:
    def __init__(self, sk):
        self.sk = sk

    def add(self, p):
        return self.sk._point(p)


class Profile:
    def __init__(self, sketch, shape):
        self.parentSketch, self.shape = sketch, shape


class Sketch:
    def __init__(self, comp, plane):
        self.comp, self.plane, self.name = comp, plane, ''
        (iu, iv), (self.nk, self.ns) = PLANES[plane]
        self.iu, self.iv = iu, iv
        e = [core.Vector3D(1, 0, 0), core.Vector3D(0, 1, 0), core.Vector3D(0, 0, 1)]
        self.xDirection, self.yDirection = e[iu], e[iv]
        self.isComputeDeferred = False
        self.shapes = []
        self.sketchCurves = _Curves(self)
        self.sketchPoints = _Points(self)
        self.sketchDimensions = _Dims()
        self.geometricConstraints = _Constraints()

    def _point(self, p):
        return SketchPoint(p)

    def modelToSketchSpace(self, p):
        c = (p.x, p.y, p.z)
        return core.Point3D(c[self.iu], c[self.iv], 0)

    def sketchToModelSpace(self, p):
        c = [0.0, 0.0, 0.0]
        c[self.iu], c[self.iv] = p.x, p.y
        return core.Point3D(*c)

    @property
    def profiles(self):
        return [Profile(self, s) for s in self.shapes]


class Sketches:
    def __init__(self, comp):
        self.comp = comp
        self._s = []

    def add(self, plane):
        sk = Sketch(self.comp, plane)
        self._s.append(sk)
        self.comp.design.timeline._add('Sketch')
        return sk


# ---------------------------------------------------------------- bodies

class Prism:
    """A sketch shape on a principal plane, swept along the plane's normal axis
    from lo to hi (model cm). shape: ('poly', [(u, v), ...]) or ('circle', (cu, cv, r)).
    A circle with r_hi set is a cone: radius r at `start`, r_hi at the other end."""

    def __init__(self, plane, shape, lo, hi, cone=None):
        (self.iu, self.iv), (self.k, _) = PLANES[plane]
        self.plane, self.shape, self.lo, self.hi = plane, shape, lo, hi
        self.cone = cone          # (z_at_r, r, z_at_r2, r2) for a tapered circle

    def bbox(self):
        """((xmin, ymin, zmin), (xmax, ymax, zmax)) in cm."""
        kind, s = self.shape
        if kind == 'circle':
            cu, cv, r = s
            if self.cone:
                r = max(self.cone[1], self.cone[3])
            us, vs = (cu - r, cu + r), (cv - r, cv + r)
        else:
            us, vs = [p[0] for p in s], [p[1] for p in s]
        lo, hi = [0.0] * 3, [0.0] * 3
        lo[self.iu], hi[self.iu] = min(us), max(us)
        lo[self.iv], hi[self.iv] = min(vs), max(vs)
        lo[self.k], hi[self.k] = self.lo, self.hi
        return tuple(lo), tuple(hi)

    def contains(self, p, tol=1e-7):
        """Point (model cm) inside the prism?"""
        w = p[self.k]
        if w < self.lo - tol or w > self.hi + tol:
            return False
        u, v = p[self.iu], p[self.iv]
        kind, s = self.shape
        if kind == 'circle':
            cu, cv, r = s
            if self.cone:
                z0, r0, z1, r1 = self.cone
                r = r0 + (r1 - r0) * ((w - z0) / (z1 - z0) if z1 != z0 else 0)
            return (u - cu) ** 2 + (v - cv) ** 2 <= (r + tol) ** 2
        return _in_poly(u, v, s, tol)


def _in_poly(x, y, pts, tol=1e-7):
    inside = False
    n = len(pts)
    for i in range(n):
        x1, y1 = pts[i]
        x2, y2 = pts[(i + 1) % n]
        # on an edge counts as inside
        if min(x1, x2) - tol <= x <= max(x1, x2) + tol and min(y1, y2) - tol <= y <= max(y1, y2) + tol:
            cross = (x2 - x1) * (y - y1) - (y2 - y1) * (x - x1)
            if abs(cross) <= tol * max(1.0, math.hypot(x2 - x1, y2 - y1)):
                return True
        if (y1 > y) != (y2 > y):
            xi = x1 + (y - y1) * (x2 - x1) / (y2 - y1)
            if x < xi:
                inside = not inside
    return inside


class _BoundingBox:
    def __init__(self, lo, hi):
        self.minPoint, self.maxPoint = core.Point3D(*lo), core.Point3D(*hi)


class Body:
    def __init__(self, comp, base):
        self.parentComponent, self.base = comp, base
        self.cuts = []
        self.name = ''
        self.attributes = Attributes()
        self.isSolid = True
        self.isLightBulbOn = True
        self.isVisible = True
        self.nativeObject = None

    @property
    def boundingBox(self):
        return _BoundingBox(*self.base.bbox())

    @property
    def volume(self):
        lo, hi = self.base.bbox()
        return (hi[0] - lo[0]) * (hi[1] - lo[1]) * (hi[2] - lo[2])

    def contains(self, p):
        return self.base.contains(p) and not any(c.contains(p, -1e-7) for c in self.cuts)


class Bodies(list):
    @property
    def count(self):
        return len(self)

    def item(self, i):
        return self[i]

    def itemByName(self, name):
        return next((b for b in self if b.name == name), None)


# ---------------------------------------------------------------- extrudes

class OffsetStartDefinition:
    def __init__(self, vi):
        self.offset = vi

    @staticmethod
    def create(vi):
        return OffsetStartDefinition(vi)


class DistanceExtentDefinition:
    def __init__(self, vi):
        self.distance = vi

    @staticmethod
    def create(vi):
        return DistanceExtentDefinition(vi)


class ExtrudeInput:
    def __init__(self, profiles, op):
        self.profiles, self.operation = profiles, op
        self.startExtent = None
        self.participantBodies = None
        self._ext = None

    def setOneSideExtent(self, extent, direction, taper=None):
        self._ext = (extent, direction, taper)
        return True

    def setDistanceExtent(self, symmetric, distance):
        self._ext = (DistanceExtentDefinition(distance), ExtentDirections.PositiveExtentDirection, None)
        return True


class ExtrudeFeature:
    def __init__(self, bodies):
        self.bodies = Bodies(bodies)
        self.name = 'Extrude'
        self.healthState = FeatureHealthStates.HealthyFeatureHealthState


class ExtrudeFeatures:
    def __init__(self, comp):
        self.comp = comp

    def createInput(self, profiles, op):
        return ExtrudeInput(list(profiles) if not isinstance(profiles, Profile) else [profiles], op)

    def add(self, inp):
        ev = self.comp.design.unitsManager.evaluateExpression
        start = 0.0
        if inp.startExtent is not None:
            start = ev(inp.startExtent.offset.expression)
        ext, direction, taper = inp._ext
        dist = ev(ext.distance.expression)
        ang = ev(taper.expression, 'rad') if taper is not None else 0.0
        out = []
        for prof in inp.profiles:
            sk = prof.parentSketch
            s = sk.ns
            a = s * start
            b = a + (s * dist if direction == ExtentDirections.PositiveExtentDirection else -s * dist)
            kind, shape = prof.shape
            cone = None
            if kind == 'circle' and abs(ang) > 1e-12:
                r = shape[2]
                cone = (a, r, b, r + dist * math.tan(ang))
            prism = Prism(sk.plane, prof.shape, min(a, b), max(a, b), cone)
            if inp.operation == CUT:
                targets = inp.participantBodies or list(self.comp.bRepBodies)
                for body in targets:
                    body.cuts.append(prism)
            else:
                body = Body(self.comp, prism)
                self.comp.bRepBodies.append(body)
                out.append(body)
        self.comp.design.timeline._add('Extrude')
        return ExtrudeFeature(out)


class _Features:
    def __init__(self, comp):
        self.extrudeFeatures = ExtrudeFeatures(comp)


# ---------------------------------------------------------------- components

class Occurrence:
    def __init__(self, parent_occ, comp, matrix):
        self.parentOccurrence = parent_occ
        self.component = comp
        self._t = matrix.copy() if matrix else core.Matrix3D()
        self.isLightBulbOn = True
        self.isVisible = True

    @property
    def name(self):
        return self.component.name + ':1'

    @property
    def transform2(self):
        return self._t

    @transform2.setter
    def transform2(self, m):
        self._t = m.copy()

    transform = transform2

    @property
    def bRepBodies(self):
        return self.component.bRepBodies

    @property
    def childOccurrences(self):
        return self.component.occurrences

    def world(self):
        """Matrix from this occurrence's component to the root."""
        chain = []
        o = self
        while o is not None:
            chain.append(o._t)
            o = o.parentOccurrence
        def apply(x, y, z):
            for m in chain:
                x, y, z = m.apply(x, y, z)
            return x, y, z
        return apply


class Occurrences:
    def __init__(self, comp):
        self.comp = comp
        self._o = []

    def addNewComponent(self, matrix):
        c = Component(self.comp.design, '')
        occ = Occurrence(self.comp._occ, c, matrix)
        c._occ = occ
        self._o.append(occ)
        return occ

    @property
    def count(self):
        return len(self._o)

    def item(self, i):
        return self._o[i]

    def __iter__(self):
        return iter(list(self._o))


class Component:
    def __init__(self, design, name):
        self.design, self.name = design, name
        self._occ = None
        self.occurrences = Occurrences(self)
        self.bRepBodies = Bodies()
        self.sketches = Sketches(self)
        self.features = _Features(self)
        self.xYConstructionPlane, self.xZConstructionPlane, self.yZConstructionPlane = 'XY', 'XZ', 'YZ'
        self.attributes = Attributes()

    @property
    def allOccurrences(self):
        out = []

        def walk(occs):
            for o in occs:
                out.append(o)
                walk(o.component.occurrences)
        walk(self.occurrences)
        return out


class Design:
    reader = None       # set by the stand-alone builder: reader(design, prefix) -> (parts, notes)

    def __init__(self, doc):
        self.parentDocument = doc
        self.designType = DesignTypes.ParametricDesignType
        self.userParameters = UserParameters(self)
        self.unitsManager = UnitsManager(self)
        self.timeline = Timeline()
        self.attributes = Attributes()
        self.snapshots = _Snapshots()
        self.rootComponent = Component(self, '(Unsaved)')

    @staticmethod
    def cast(o):
        return o if isinstance(o, Design) else None

    def bodies(self):
        """[(occurrence, body)] for every body under the root."""
        return [(o, b) for o in self.rootComponent.allOccurrences for b in o.bRepBodies]
