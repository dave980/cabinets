"""
Tool Chest Base Cabinet Builder for Autodesk Fusion
===================================================
A base cabinet laid out like a mechanic's tool chest: all drawers, shallow
ones on top for hand tools and deep ones at the bottom, on the same kick
plate as the other base cabinets so it lines up in the run. The top makes a
work surface.

Two slide choices:
    standard  the same 100 lb, 1/2"-per-side slides as the other cabinets:
              7 drawers, openings 3, 3, 3, 4, 4, 5, 6 1/2"
    heavy     200 lb slides (3/4" per side, 53 mm tall, e.g. Lee Valley
              02K3220 or Knape & Vogt 8820): 6 drawers, openings
              3 1/2, 3 1/2, 4, 4, 5 1/2, 8"
The drawer boxes sit closer to the openings than in the other cabinets
(1/2" above and below), the bottom groove is 1/4" up from the box's lower
edge (1/2" in the other cabinets), and the drawer bottoms default to 1/2"
so a drawer of sockets doesn't sag.

This script uses BaseCabinetBuilder from the same repo for all the building,
so construction, holes, CNC export and the hardware list match the other
base cabinets. Keep it in the repo next to BaseCabinetBuilder.

How to use: Utilities > Scripts and Add-Ins > "+" > link this
ToolChestBuilder folder, then Run (or use the Cabinets toolbar button).
"""
import importlib.util
import os

import adsk.core

PROMPT = True
TITLE = 'Tool Chest Builder'
REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# defaults (and what the prompts suggest)
WIDTH = 24             # inches; 30 or 36 give wider tool drawers
SLIDES = 'vevor'       # 'vevor' (100 lb, stocked), 'standard' (FCOUMY 100 lb) or 'heavy' (200 lb)
LAYOUT = {             # drawer openings top to bottom, inches; they fill the drawer zone in proportion
    'standard': '3, 3, 3, 4, 4, 5, 6.5',
    'vevor': '3, 3, 3, 4, 4, 5, 6.5',
    'heavy': '3.5, 3.5, 4, 4, 5.5, 8',
}
SECTIONS = None        # None = LAYOUT for the slide type
TOP = True             # work surface
HEIGHT = 36            # floor to the top surface
DEPTH = 23.5
BACK = True
LEGS = False           # True: adjustable legs instead of the kick plate
FLOOR = False          # True: no kick and no legs, the bottom sits on the floor
TOP_OVERHANG = 1.0     # inches the top sticks out past the box
MATERIAL = 'plywood'   # carcass and fronts: 'plywood' or 'melamine'
PLY = '3/4'            # carcass and drawer fronts
BOX_PLY = '1/2'        # drawer boxes
THIN_PLY = '1/4'       # back panel
BACK_PLY = '1/8'      # back panel: 1/8 hardboard in a groove (1/2 or more: confirmats)
BOTTOM_PLY = '1/2'     # drawer bottoms
BOX_CLEAR = 0.5        # inches above and below each drawer box
BOTTOM_UP = 0.25       # inches, box lower edge to the bottom groove: more room inside

BOTTOM_PROMPT = ('Thickness for the drawer bottoms?\n\n'
                 '1/2 is stiff enough for heavy tools; 1/4 is fine for light ones.')


def load(name):
    path = os.path.join(REPO, name, name + '.py')
    spec = importlib.util.spec_from_file_location(f'chest_{name}', path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    m.PROMPT = False
    return m


def fmt(x):
    return ('%.4f' % x).rstrip('0').rstrip('.')


def ask(ui):
    global MATERIAL, WIDTH, SLIDES, SECTIONS, TOP, HEIGHT, DEPTH, BACK, PLY, BOX_PLY, THIN_PLY, BOTTOM_PLY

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

    w = number('Cabinet width in inches.\n\n24" matches the other base cabinets; 30" or 36" give wider '
               'tool drawers.', WIDTH)
    if w is None:
        return False
    heavy = yes_no('Heavy-duty 200 lb slides?\n\n'
                   'Yes = 200 lb slides (3/4" per side, 53 mm tall), 6 drawers.\n'
                   'No = the same 100 lb slides as the other cabinets, 7 drawers.')
    if heavy is None:
        return False
    slides = 'heavy' if heavy else 'vevor'
    v, cancelled = ui.inputBox('Drawer openings, TOP to BOTTOM, in inches, comma separated.\n\n'
                               'They are scaled to fill the cabinet if they don\'t add up to its drawer '
                               'zone (28 1/2" at the standard 36" height).', TITLE, LAYOUT[slides])
    if cancelled:
        return False
    sections = v
    top = yes_no('Include a top panel (work surface)?\n\nNo = leave it open for a separate countertop.')
    if top is None:
        return False
    if top:
        h = number('Height in inches, floor to the top surface. Standard is 36".', 36)
    else:
        h = number('Box height in inches, floor to the top of the sides. Standard is 34 1/2".', 34.5)
    if h is None:
        return False
    d = number('Depth in inches. Standard is 24".', DEPTH)
    if d is None:
        return False
    back = yes_no('Include a back panel?')
    if back is None:
        return False
    base = load('BaseCabinetBuilder')
    mat = base.ask_material(ui, TITLE, MATERIAL)
    if mat is None:
        return False
    MATERIAL = mat
    plies = base.ask_plies(ui, TITLE, (PLY, BOX_PLY, THIN_PLY))
    if plies is None:
        return False
    bottom = base.ask_ply(ui, TITLE, BOTTOM_PLY, BOTTOM_PROMPT)
    if bottom is None:
        return False
    WIDTH, SLIDES, SECTIONS, TOP, HEIGHT, DEPTH, BACK = w, slides, sections, top, h, d, back
    PLY, BOX_PLY, THIN_PLY = plies
    BOTTOM_PLY = bottom
    return True


def run(_context: str):
    ui = adsk.core.Application.get().userInterface
    if PROMPT and not ask(ui):
        return
    m = load('BaseCabinetBuilder')
    m.SECTIONS = SECTIONS or LAYOUT[SLIDES]
    m.WIDTH, m.HEIGHT, m.DEPTH = WIDTH, HEIGHT, DEPTH
    m.TOP, m.BACK = TOP, BACK
    m.NAME = 'Tool chest base'
    m.SLIDES = SLIDES
    m.SYSTEM32 = False     # many shallow drawers: slides go where each drawer needs them, not on the 32 mm grid
    m.BOX_TOP_CLEAR = m.BOX_BOTTOM_CLEAR = BOX_CLEAR
    m.BOTTOM_UP = BOTTOM_UP
    m.PLY, m.BOX_PLY, m.THIN_PLY, m.BOTTOM_PLY = PLY, BOX_PLY, THIN_PLY, BOTTOM_PLY
    m.BACK_PLY = BACK_PLY
    m.MATERIAL = MATERIAL
    m.LEGS = LEGS
    m.FLOOR = FLOOR
    m.TOP_OVERHANG = TOP_OVERHANG
    msg = m.run('')
    msg = (f'Tool chest base: all drawers, {SLIDES} slides, '
           f'{BOTTOM_PLY}" drawer bottoms.\n\n' + (msg or ''))
    print(msg)
    if PROMPT:
        ui.messageBox(msg, TITLE)
    return msg
