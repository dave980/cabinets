"""adsk.core stand-in: points, vectors, matrices, value inputs, the application."""
import math


class _Enum:
    def __init__(self, **kw):
        self.__dict__.update(kw)


DocumentTypes = _Enum(FusionDesignDocumentType=0)
DialogResults = _Enum(DialogOK=0, DialogCancel=1, DialogYes=2, DialogNo=3)
MessageBoxButtonTypes = _Enum(OKButtonType=0, YesNoButtonType=3, YesNoCancelButtonType=4)
MessageBoxIconTypes = _Enum(NoIconIconType=0, QuestionIconType=1, InformationIconType=2, WarningIconType=3)


class Point3D:
    def __init__(self, x=0.0, y=0.0, z=0.0):
        self.x, self.y, self.z = float(x), float(y), float(z)

    @staticmethod
    def create(x=0.0, y=0.0, z=0.0):
        return Point3D(x, y, z)

    def distanceTo(self, o):
        return math.sqrt((self.x - o.x) ** 2 + (self.y - o.y) ** 2 + (self.z - o.z) ** 2)

    def copy(self):
        return Point3D(self.x, self.y, self.z)

    def asArray(self):
        return [self.x, self.y, self.z]

    def __repr__(self):
        return f'Point3D({self.x:.4f}, {self.y:.4f}, {self.z:.4f})'


class Vector3D(Point3D):
    @staticmethod
    def create(x=0.0, y=0.0, z=0.0):
        return Vector3D(x, y, z)

    def crossProduct(self, o):
        return Vector3D(self.y * o.z - self.z * o.y, self.z * o.x - self.x * o.z, self.x * o.y - self.y * o.x)

    def dotProduct(self, o):
        return self.x * o.x + self.y * o.y + self.z * o.z

    @property
    def length(self):
        return math.sqrt(self.dotProduct(self))

    def normalize(self):
        n = self.length or 1.0
        self.x, self.y, self.z = self.x / n, self.y / n, self.z / n
        return True


class Matrix3D:
    """4x4 rigid transform, row-major, acting on column vectors."""

    def __init__(self):
        self.m = [[1.0 if i == j else 0.0 for j in range(4)] for i in range(4)]

    @staticmethod
    def create():
        return Matrix3D()

    def setToRotation(self, angle, axis, origin):
        x, y, z = axis.x, axis.y, axis.z
        n = math.sqrt(x * x + y * y + z * z) or 1.0
        x, y, z = x / n, y / n, z / n
        c, s, t = math.cos(angle), math.sin(angle), 1 - math.cos(angle)
        r = [[t * x * x + c, t * x * y - s * z, t * x * z + s * y],
             [t * x * y + s * z, t * y * y + c, t * y * z - s * x],
             [t * x * z - s * y, t * y * z + s * x, t * z * z + c]]
        o = (origin.x, origin.y, origin.z)
        for i in range(3):
            for j in range(3):
                self.m[i][j] = r[i][j]
            self.m[i][3] = o[i] - sum(r[i][j] * o[j] for j in range(3))
        return True

    @property
    def translation(self):
        return Vector3D(self.m[0][3], self.m[1][3], self.m[2][3])

    @translation.setter
    def translation(self, v):
        self.m[0][3], self.m[1][3], self.m[2][3] = v.x, v.y, v.z

    def apply(self, x, y, z):
        m = self.m
        return (m[0][0] * x + m[0][1] * y + m[0][2] * z + m[0][3],
                m[1][0] * x + m[1][1] * y + m[1][2] * z + m[1][3],
                m[2][0] * x + m[2][1] * y + m[2][2] * z + m[2][3])

    def copy(self):
        c = Matrix3D()
        c.m = [row[:] for row in self.m]
        return c


class ValueInput:
    def __init__(self, expr=None, real=None):
        self.expression, self.realValue = expr, real

    @staticmethod
    def createByString(s):
        return ValueInput(expr=str(s))

    @staticmethod
    def createByReal(v):
        return ValueInput(real=float(v))


class ObjectCollection(list):
    @staticmethod
    def create():
        return ObjectCollection()

    def add(self, o):
        self.append(o)
        return True

    @property
    def count(self):
        return len(self)

    def item(self, i):
        return self[i]


class Viewport:
    def fit(self):
        return True


class UserInterface:
    """Collects messages instead of showing them; prompts are not supported."""

    def __init__(self):
        self.messages = []

    def messageBox(self, text, title='', *args):
        self.messages.append((title, text))
        return DialogResults.DialogOK

    def inputBox(self, *args):
        raise RuntimeError('No prompts in the stand-alone builder: set the values before calling run().')


class Document:
    def __init__(self, app, n):
        from . import fusion
        self.app = app
        self.name = 'Untitled' if n == 1 else f'Untitled ({n})'
        self.isSaved = False
        self.isModified = True
        self.design = fusion.Design(self)

    def close(self, save=False):
        self.app.documents._close(self)
        return True

    @property
    def products(self):
        return [self.design]


class Documents:
    def __init__(self, app):
        self.app, self._docs, self._n = app, [], 0

    def add(self, doc_type, visible=True):
        self._n += 1
        d = Document(self.app, self._n)
        self._docs.append(d)
        self.app.activeDocument = d
        return d

    def _close(self, d):
        if d in self._docs:
            self._docs.remove(d)
        if self.app.activeDocument is d:
            self.app.activeDocument = self._docs[-1] if self._docs else None

    @property
    def count(self):
        return len(self._docs)

    def item(self, i):
        return self._docs[i]

    def __iter__(self):
        return iter(list(self._docs))


class Application:
    _app = None

    def __init__(self):
        self.documents = Documents(self)
        self.activeDocument = None
        self.activeViewport = Viewport()
        self.userInterface = UserInterface()

    @staticmethod
    def get():
        if Application._app is None:
            Application._app = Application()
        return Application._app

    @property
    def activeProduct(self):
        return self.activeDocument.design if self.activeDocument else None

    def fireCustomEvent(self, *args):
        return True
