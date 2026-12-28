"""
Sink Base Cabinet Builder for Autodesk Fusion
==============================================
Builds a sink base: a fixed false front across the top (no drawer, so the
sink bowl and faucet have room), doors below, no shelf (plumbing), and by
default no top panel (the countertop and sink go on top) and no back panel
(open for the drain and supply lines). The rear mount rails still hold it
square and fasten it to the wall; the bottom rear rail sits at the floor,
clear of the drain.

Standard sink base widths: 30", 33" and 36". Height 34 1/2" box for a
1 1/2" countertop, 24" deep.

This script uses BaseCabinetBuilder from the same repo for all the building,
so construction, holes and the hardware list match the other base cabinets.
Keep it in the repo next to BaseCabinetBuilder.

How to use: Utilities > Scripts and Add-Ins > "+" > link this
SinkCabinetBuilder folder, then Run (or use the Cabinets toolbar button).
"""
import importlib.util
import os

import adsk.core

PROMPT = True
TITLE = 'Sink Cabinet Builder'
REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# defaults (and what the prompts suggest)
WIDTH = 36             # standard 30, 33 or 36
FALSE_FRONT = 6        # false front opening height, inches
TOP = False
BACK = False
HEIGHT = 34.5          # box height without a top; 36 to the top surface with one
DEPTH = 24
HINGE_SIDE = 'left'    # single door (21" wide or less): hinge side, looking at the front
DOOR_SPLIT_WIDTH = 21  # matches BaseCabinetBuilder
LEGS = False           # True: adjustable legs instead of the kick plate
FLOOR = False          # True: no kick and no legs, the bottom sits on the floor
TOP_OVERHANG = 1.0     # inches the top sticks out past the box
MATERIAL = 'plywood'   # carcass and fronts: 'plywood' or 'melamine'
PLY = '3/4'            # carcass and doors: 3/4, 5/8, or measured
BOX_PLY = '5/8'        # drawer boxes and shelves
THIN_PLY = '1/4'       # back panel
BACK_PLY = '1/8'      # back panel: 1/8 hardboard in a groove (1/2 or more: confirmats)


def load(name):
    path = os.path.join(REPO, name, name + '.py')
    spec = importlib.util.spec_from_file_location(f'sink_{name}', path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    m.PROMPT = False
    return m


def fmt(x):
    return ('%.4f' % x).rstrip('0').rstrip('.')


def ask(ui):
    global MATERIAL, BOX_PLY, THIN_PLY, WIDTH, FALSE_FRONT, TOP, BACK, HEIGHT, DEPTH, HINGE_SIDE, PLY

    def number(msg, default):
        while True:
            v, cancelled = ui.inputBox(msg, TITLE, fmt(default))
            if cancelled:
                return None
            try:
                x = float(v)
                if x > 0:
                    return x
            except ValueError:
                pass
            ui.messageBox(f'"{v}" is not a positive number of inches.', TITLE)

    def yes_no(msg):
        r = ui.messageBox(msg, TITLE, adsk.core.MessageBoxButtonTypes.YesNoCancelButtonType,
                          adsk.core.MessageBoxIconTypes.QuestionIconType)
        if r == adsk.core.DialogResults.DialogCancel:
            return None
        return r == adsk.core.DialogResults.DialogYes

    w = number('Sink cabinet width in inches.\n\nStandard: 30", 33" or 36". '
               'Two doors over 21".', WIDTH)
    if w is None:
        return False
    hinge = HINGE_SIDE
    if w <= DOOR_SPLIT_WIDTH:                              # one door: ask which way it opens
        while True:
            v, cancelled = ui.inputBox('Which side are the hinges on, looking at the front of the cabinet?\n\n'
                   'left  = hinges on the left, door swings open to the left (pull on the right)\n'
                   'right = hinges on the right, door swings open to the right (pull on the left)', TITLE, HINGE_SIDE)
            if cancelled:
                return False
            v = v.strip().lower()
            if v in ('left', 'right', 'l', 'r'):
                hinge = 'left' if v.startswith('l') else 'right'
                break
            ui.messageBox('Please type left or right.', TITLE)
    ff = number('False front height in inches (the opening above the doors).\n\n'
                'Typical: 6" to 7" - check it clears your sink bowl.', FALSE_FRONT)
    if ff is None:
        return False
    top = yes_no('Include a top panel?\n\nUsually No for a sink: the countertop and sink go on top.')
    if top is None:
        return False
    h = number('Height in inches, floor to the top surface. Standard 36".' if top else
               'Box height in inches. Standard 34 1/2" (room for a 1 1/2" countertop).', 36 if top else 34.5)
    if h is None:
        return False
    d = number('Depth in inches. Standard 24".', DEPTH)
    if d is None:
        return False
    back = yes_no('Include a back panel?\n\nUsually No for a sink, so the plumbing can come through.')
    if back is None:
        return False
    mat = load('BaseCabinetBuilder').ask_material(ui, TITLE, MATERIAL)
    if mat is None:
        return False
    MATERIAL = mat
    ply = load('BaseCabinetBuilder').ask_plies(ui, TITLE, (PLY, BOX_PLY, THIN_PLY))
    if ply is None:
        return False
    WIDTH, FALSE_FRONT, TOP, HEIGHT, DEPTH, BACK, HINGE_SIDE = w, ff, top, h, d, back, hinge
    PLY, BOX_PLY, THIN_PLY = ply
    return True


def run(_context: str):
    ui = adsk.core.Application.get().userInterface
    if PROMPT and not ask(ui):
        return
    m = load('BaseCabinetBuilder')
    m.SECTIONS = f'false {fmt(FALSE_FRONT)}, door'
    m.WIDTH, m.HEIGHT, m.DEPTH = WIDTH, HEIGHT, DEPTH
    m.TOP, m.BACK = TOP, BACK
    m.SHELF = False
    m.NAME = 'Sink base'
    m.HINGE_SIDE = HINGE_SIDE
    m.PLY, m.BOX_PLY, m.THIN_PLY = PLY, BOX_PLY, THIN_PLY
    m.BACK_PLY = BACK_PLY
    m.MATERIAL = MATERIAL
    m.LEGS = LEGS
    m.FLOOR = FLOOR
    m.TOP_OVERHANG = TOP_OVERHANG
    msg = m.run('')
    msg = 'Sink base: false front over doors, no shelf.\n\n' + (msg or '')
    print(msg)
    if PROMPT:
        ui.messageBox(msg, TITLE)
    return msg
