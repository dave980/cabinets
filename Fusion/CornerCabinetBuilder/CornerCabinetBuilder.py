"""
Corner Cabinet Builder for Autodesk Fusion
===========================================
Builds a corner cabinet, base or upper, in one of three styles:

  blind     a box that runs into the corner, described below
  L         L-shaped, fills the corner along both walls, two doors
  diagonal  45 degree front with one door

The L and diagonal styles are built by open_corner.py in this folder; see the
notes at the top of that file. They can have fixed shelves or (base) a
full-round lazy susan.

Blind corner:

A blind corner cabinet is a normal box that runs into the corner. The next
cabinet on the other wall butts against its face and hides one end of it
(the "blind" side). The open side gets one door; the blind side gets a fixed
blind panel in line with the door. Shelves run the full width, so the space
behind the blind panel is still usable.

  Base:  standard widths 36"-45", door 15"-18".
  Upper: standard widths 24"-36", door 12"-15".

Fit a 2"-3" filler strip on the cabinet that meets the blind panel so the
door and pulls clear it when they open.

This script uses BaseCabinetBuilder / UpperCabinetBuilder from the same repo
for all the building, so construction, holes and the hardware list match
those cabinets. Keep it in the repo next to them.

How to use: Utilities > Scripts and Add-Ins > "+" > link this
CornerCabinetBuilder folder, then Run (or use the Cabinets toolbar button).
"""
import importlib.util
import os

import adsk.core

PROMPT = True
TITLE = 'Corner Cabinet Builder'
REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# defaults when PROMPT is False
STYLE = 'blind'        # 'blind', 'L' or 'diagonal'
KIND = 'base'          # 'base' or 'upper'
INSIDE = 'shelves'     # L / diagonal base: 'shelves' or 'susan'
HINGE = 'right'        # diagonal: which end of the door the hinges are on, looking at it
WIDTH2 = None          # L: length along the second wall
BLIND = 'left'         # side hidden by the next cabinet, looking at the front
WIDTH = None           # None = standard for the kind
DOOR_WIDTH = None
TOP = True             # base only
HEIGHT = None
DEPTH = None
BACK = True            # base only
LEGS = False           # base only: adjustable legs instead of the kick
MATERIAL = 'plywood'   # carcass and fronts: 'plywood' or 'melamine'
PLY = '3/4'            # carcass and doors: 3/4, 5/8, or measured
BOX_PLY = '5/8'        # drawer boxes and shelves
THIN_PLY = '1/4'       # back panel
BACK_PLY = '1/8'      # back panel: 1/8 hardboard in a groove (1/2 or more: confirmats)

STD = {'base': {'width': 36, 'door': 18, 'depth': 24},
       'upper': {'width': 30, 'door': 15, 'depth': 12, 'height': 30}}


def load(name):
    path = os.path.join(REPO, name, name + '.py')
    spec = importlib.util.spec_from_file_location(f'corner_{name}', path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    m.PROMPT = False
    return m


def fmt(x):
    return ('%.4f' % x).rstrip('0').rstrip('.')


class Asker:
    def __init__(self, ui):
        self.ui = ui

    def text(self, msg, default, allowed):
        while True:
            v, cancelled = self.ui.inputBox(msg, TITLE, default)
            if cancelled:
                return None
            v = v.strip().lower()
            if v in allowed:
                return v
            self.ui.messageBox(f'Please type one of: {", ".join(allowed)}', TITLE)

    def number(self, msg, default):
        while True:
            v, cancelled = self.ui.inputBox(msg, TITLE, fmt(default))
            if cancelled:
                return None
            try:
                x = float(v)
                if x > 0:
                    return x
            except ValueError:
                pass
            self.ui.messageBox(f'"{v}" is not a positive number of inches.', TITLE)

    def yes_no(self, msg):
        r = self.ui.messageBox(msg, TITLE, adsk.core.MessageBoxButtonTypes.YesNoCancelButtonType,
                               adsk.core.MessageBoxIconTypes.QuestionIconType)
        if r == adsk.core.DialogResults.DialogCancel:
            return None
        return r == adsk.core.DialogResults.DialogYes


def ask(ui):
    global MATERIAL, BOX_PLY, THIN_PLY, KIND, BLIND, WIDTH, DOOR_WIDTH, TOP, HEIGHT, DEPTH, BACK, PLY
    a = Asker(ui)
    style = a.text('Corner cabinet style?\n\n'
                   'blind = a box that runs into the corner, its end hidden by the next cabinet\n'
                   'L = L-shaped, fills the corner along both walls, a door on each face\n'
                   'diagonal = 45 degree front with one door\n\n(blind / L / diagonal)',
                   STYLE.lower(), ('blind', 'l', 'diagonal'))
    if style is None:
        return False
    kind = a.text('Base or upper corner cabinet?  (base / upper)', KIND, ('base', 'upper'))
    if kind is None:
        return False
    if style != 'blind':
        return ask_open(ui, a, 'L' if style == 'l' else 'diagonal', kind)
    blind = a.text('Which side is blind - hidden behind the cabinet on the other wall?\n'
                   'Looking at the front:  left / right', BLIND, ('left', 'right'))
    if blind is None:
        return False
    std = STD[kind]
    w = a.number(f'Cabinet width in inches.\n\nStandard blind corner {kind}: '
                 + ('36" to 45".' if kind == 'base' else '24" to 36".'), std['width'])
    if w is None:
        return False
    dw = a.number(f'Door width in inches (the door goes on the {"right" if blind == "left" else "left"} side).\n\n'
                  'Standard: ' + ('15" to 18".' if kind == 'base' else '12" to 15".'), std['door'])
    if dw is None:
        return False
    if kind == 'base':
        top = a.yes_no('Include a top panel?\n\nNo = leave it open for a separate countertop.')
        if top is None:
            return False
        h = a.number('Height in inches, floor to the top surface. Standard 36".' if top else
                     'Box height in inches. Standard 34 1/2" (room for a 1 1/2" countertop).', 36 if top else 34.5)
        if h is None:
            return False
        d = a.number('Depth in inches, front of the box to the back. Standard 24".', std['depth'])
        if d is None:
            return False
        back = a.yes_no('Include a back panel?')
        if back is None:
            return False
        TOP, BACK = top, back
    else:
        h = a.number('Cabinet height in inches. Standard 30", 36" or 42".', std['height'])
        if h is None:
            return False
        d = a.number('Depth in inches. Standard 12".', std['depth'])
        if d is None:
            return False
    mat = load('BaseCabinetBuilder').ask_material(ui, TITLE, MATERIAL)
    if mat is None:
        return False
    MATERIAL = mat
    ply = load('BaseCabinetBuilder').ask_plies(ui, TITLE, (PLY, BOX_PLY, THIN_PLY))
    if ply is None:
        return False
    KIND, BLIND, WIDTH, DOOR_WIDTH, HEIGHT, DEPTH = kind, blind, w, dw, h, d
    PLY, BOX_PLY, THIN_PLY = ply
    return True


def ask_open(ui, a, style, kind):
    global STYLE, KIND, WIDTH, WIDTH2, DEPTH, HEIGHT, TOP, INSIDE, HINGE, MATERIAL, PLY, BOX_PLY, THIN_PLY
    std = load_open().STD[kind]
    if style == 'L':
        w1 = a.number('Length along the BACK wall, in inches (corner to the end of the cabinet).\n\n'
                      f'Standard: {std["w1"]}".', std['w1'])
        if w1 is None:
            return False
        w2 = a.number('Length along the SIDE wall, in inches.\n\n'
                      f'Standard: {std["w2"]}".', std['w2'])
        if w2 is None:
            return False
    else:
        w1 = a.number('Length along each wall, in inches (both walls the same for a diagonal corner).\n\n'
                      f'Standard: {std["w1"]}".', std['w1'])
        if w1 is None:
            return False
        w2 = w1
    d = a.number(f'Depth in inches. Standard {std["depth"]}".', std['depth'])
    if d is None:
        return False
    top = False
    inside = 'shelves'
    if kind == 'base':
        top = a.yes_no('Include a top panel?\n\nNo = leave it open for a separate countertop.')
        if top is None:
            return False
        h = a.number('Height in inches, floor to the top surface. Standard 36".' if top else
                     'Box height in inches. Standard 34 1/2" (room for a 1 1/2" countertop).', 36 if top else 34.5)
        if h is None:
            return False
        inside = a.text('Inside: fixed shelf or a full-round lazy susan?  (shelves / susan)', INSIDE,
                        ('shelves', 'susan'))
        if inside is None:
            return False
    else:
        h = a.number(f'Cabinet height in inches. Standard {std["height"]}".', std['height'])
        if h is None:
            return False
    hinge = HINGE
    if style == 'diagonal':
        hinge = a.text('Hinges on which end of the door, looking at it?  (left / right)', HINGE, ('left', 'right'))
        if hinge is None:
            return False
    mat = load('BaseCabinetBuilder').ask_material(ui, TITLE, MATERIAL)
    if mat is None:
        return False
    ply = load('BaseCabinetBuilder').ask_plies(ui, TITLE, (PLY, BOX_PLY, THIN_PLY))
    if ply is None:
        return False
    STYLE, KIND, WIDTH, WIDTH2, DEPTH, HEIGHT, TOP, INSIDE, HINGE, MATERIAL = \
        style, kind, w1, w2, d, h, top, inside, hinge, mat
    PLY, BOX_PLY, THIN_PLY = ply
    return True


def load_open():
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'open_corner.py')
    spec = importlib.util.spec_from_file_location('open_corner', path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def run(_context: str):
    ui = adsk.core.Application.get().userInterface
    if PROMPT and not ask(ui):
        return
    if STYLE != 'blind':
        oc = load_open()
        std = oc.STD[KIND]
        cfg = dict(kind=KIND, style=STYLE, w1=WIDTH or std['w1'], w2=WIDTH2 or WIDTH or std['w2'],
                   depth=DEPTH or std['depth'], height=HEIGHT or (std['height'] if TOP or KIND == 'upper' else 34.5),
                   top=TOP if KIND == 'base' else False, inside=INSIDE if KIND == 'base' else 'shelves',
                   hinge=HINGE, material=MATERIAL, ply=PLY, box_ply=BOX_PLY, legs=LEGS)
        msg = oc.build(load('BaseCabinetBuilder'), cfg)
        print(msg)
        if PROMPT:
            ui.messageBox(msg, TITLE)
        return msg
    std = STD[KIND]
    if KIND == 'base':
        m = load('BaseCabinetBuilder')
        m.SECTIONS = 'door'
        m.TOP, m.BACK = TOP, BACK
        m.HEIGHT = HEIGHT or (36 if TOP else 34.5)
        m.LEGS = LEGS
    else:
        m = load('UpperCabinetBuilder')
        m.HEIGHT = HEIGHT or std['height']
    m.WIDTH = WIDTH or std['width']
    m.DEPTH = DEPTH or std['depth']
    m.BLIND = BLIND
    m.BLIND_DOOR_WIDTH = DOOR_WIDTH or std['door']
    m.PLY, m.BOX_PLY, m.THIN_PLY = PLY, BOX_PLY, THIN_PLY
    m.BACK_PLY = BACK_PLY
    m.MATERIAL = MATERIAL
    msg = m.run('')
    hinge = 'right' if BLIND == 'left' else 'left'
    msg = (f'Blind corner {KIND}, {BLIND} side blind, door hinged on the {hinge} (open) side.\n'
           'Fit a 2"-3" filler on the cabinet that meets the blind panel.\n\n' + (msg or ''))
    print(msg)
    if PROMPT:
        ui.messageBox(msg, TITLE)
    return msg
