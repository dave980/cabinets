"""
One dialog for every cabinet builder in this repo.

CabinetTools loads this file fresh on every click of "Build Cabinet", so a
`git pull` is picked up straight away. Pick the cabinet type at the top; the
list below shows only the settings that type uses, filled with its standard
sizes. Sizes are in inches (type mm to convert, e.g. 600 mm).

build(values) does the work without the dialog, so the same settings can be
run from a script:  build({'type': 'base', 'width': 30, 'sections': '6, door'})
"""
import csv
import importlib.util
import json
import os
import traceback

import adsk.core
import adsk.fusion

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
LAST_FILE = os.path.join(os.path.expanduser('~'), '.cabinet_tools_last.json')
CMD_TITLE = 'Build Cabinet'

TYPES = [
    ('base', 'Base cabinet (drawers and doors)'),
    ('chest', 'Tool chest (all drawers)'),
    ('sink', 'Sink base'),
    ('upper', 'Upper cabinet'),
    ('blind', 'Corner - blind'),
    ('l', 'Corner - L-shaped'),
    ('diagonal', 'Corner - diagonal'),
    ('fronts', 'Doors / drawer fronts only'),
]
CORNERS = ('blind', 'l', 'diagonal')
CABINETS = ('base', 'chest', 'sink', 'upper') + CORNERS

CHEST_LAYOUT = {'standard': '3, 3, 3, 4, 4, 5, 6.5', 'vevor': '3, 3, 3, 4, 4, 5, 6.5', 'heavy': '3.5, 3.5, 4, 4, 5.5, 8'}


def standard_sizes(t, kind='base', top=True):
    """Standard sizes (inches) for a type; kind is base/upper for the corners."""
    h_base = 36 if top else 34.5
    if t == 'base':
        return dict(width=24, height=h_base, depth=23.5)
    if t == 'chest':
        return dict(width=24, height=h_base, depth=23.5)
    if t == 'sink':
        return dict(width=36, height=h_base, depth=23.5, false_front=6)
    if t == 'upper':
        return dict(width=30, height=30, depth=12)
    if t == 'blind':
        return (dict(width=36, door_width=18, height=h_base, depth=23.5) if kind == 'base'
                else dict(width=30, door_width=15, height=30, depth=12))
    if t in ('l', 'diagonal'):
        return (dict(wall1=36, wall2=36, height=h_base, depth=23.5) if kind == 'base'
                else dict(wall1=24, wall2=24, height=30, depth=12))
    return dict(width=24)                                      # fronts


DEFAULTS = dict(
    job='', type='base', corner_kind='base', sections='5, 6, 8, 10', slides='vevor',
    openings=CHEST_LAYOUT['standard'], heights='4.825, 5.815, 7.795, 9.775', front_kind='drawer',
    front_style='shaker', hinge='left', blind_side='left', inside='shelves', top=False, back=True,
    shelf=True, support='kick plate', material='plywood', ply='3/4', box_ply='1/2', thin_ply='1/4', back_ply='1/8', bottom_ply='1/2',
    width=24, height=34.5, depth=23.5, overhang=1, false_front=6, door_width=18, wall1=36, wall2=36,
)

# input id: (label, kind, types it shows for, tooltip)
#   kind: 'len' = length in inches, 'text', 'bool', or a list of dropdown choices
FIELDS = [
    ('job', 'Job number or name', 'text', CABINETS + ('fronts',),
     'Optional. Goes on the design, the parts list and cost files, and the CNC export folder.'),
    ('corner_kind', 'Base or upper', ['base', 'upper'], CORNERS, 'Corner cabinets come as a base or an upper.'),
    ('sections', 'Sections, top to bottom', 'text', ('base',),
     'Comma separated. A number is a drawer opening in inches, "door" is a door section.\n'
     '5, 6, 8, 10 = four drawers.  6, door = a drawer over doors.  door = all doors.'),
    ('slides', 'Drawer slides', ['vevor', 'standard', 'heavy'], ('base', 'chest'),
     'vevor = VEVOR 100 lb (4605S2.500), the stocked slide.  standard = FCOUMY 100 lb, using up what is left.  heavy = 200 lb, 3/4" a side, tool chests only.'),
    ('openings', 'Drawer openings, top to bottom', 'text', ('chest',),
     'Inches, comma separated. Scaled to fill the drawer zone if they do not add up.'),
    ('front_kind', 'Doors or drawer fronts', ['drawer', 'door'], ('fronts',), ''),
    ('front_style', 'Style', ['shaker', 'slab', 'cnc'], ('fronts',),
     'shaker = 5-piece, slab = plain, cnc = one piece with a routed recess.'),
    ('width', 'Width', 'len', ('base', 'chest', 'sink', 'upper', 'blind', 'fronts'),
     'Door sections get two doors over 21".'),
    ('wall1', 'Length along the back wall', 'len', ('l', 'diagonal'),
     'Corner to the end of the cabinet. A diagonal corner uses the same length on both walls.'),
    ('wall2', 'Length along the side wall', 'len', ('l',), ''),
    ('door_width', 'Door width', 'len', ('blind',), 'The one door, on the open side.'),
    ('heights', 'Heights, one front per height', 'text', ('fronts',), 'Inches, comma separated.'),
    ('height', 'Height', 'len', CABINETS,
     'With a top: floor to the top surface (36" standard).\n'
     'Without a top: floor to the top of the sides (34 1/2" leaves room for a 1 1/2" countertop).'),
    ('depth', 'Depth', 'len', CABINETS, 'Front of the box to the wall.'),
    ('false_front', 'False front height', 'len', ('sink',), 'The opening above the doors. Check it clears the bowl.'),
    ('support', 'Stands on', ['kick plate', 'legs', 'floor'], ('base', 'chest', 'sink', 'blind', 'l', 'diagonal'),
     'kick plate = the sides go to the floor with a recessed kick, as before.<br>'
     'legs = 4" adjustable plastic legs under the bottom, no kick plate: the wood stays off the floor.<br>'
     'floor = no kick and no legs: the bottom sits on the floor, for a low cabinet such as under a machine.'),
    ('top', 'Top panel', 'bool', ('base', 'chest', 'sink', 'blind', 'l', 'diagonal'),
     'Off = leave it open for a separate countertop.'),
    ('overhang', 'Top overhang', 'len', ('base', 'chest', 'sink', 'blind'),
     'How far the top panel sticks out past the box, front, sides and back. 0 = flush, '
     'for cabinets set side by side or in a tight space.'),
    ('back', 'Back panel', 'bool', ('base', 'chest', 'sink', 'blind'),
     'Off = open back; the rear rails still hold it square and fix it to the wall.'),
    ('shelf', 'Adjustable shelf in door sections', 'bool', ('base',), ''),
    ('inside', 'Inside', ['shelves', 'susan'], ('l', 'diagonal'), 'Fixed shelf or a full-round lazy susan.'),
    ('blind_side', 'Blind side (looking at the front)', ['left', 'right'], ('blind',),
     'The side hidden behind the cabinet on the other wall. The door goes on the other side.'),
    ('hinge', 'Hinge side', ['left', 'right'], ('base', 'sink', 'upper', 'diagonal', 'fronts'),
     'Looking at the front. Only used for a single door (21" wide or less) or the diagonal door.'),
    ('material', 'Carcass and fronts', ['plywood', 'melamine', 'mdf'], CABINETS,
     'Melamine: drawer boxes, shelves and backs stay plywood; exposed edges need edge banding.<br>'
     'MDF: to be painted. Boxes, shelves and backs stay plywood; the cost includes primer and paint.'),
    ('ply', 'Carcass, doors and fronts', 'text', CABINETS + ('fronts',),
     '3/4 or 5/8, or the measured thickness: 0.71 or 18 mm.'),
    ('box_ply', 'Drawer boxes', 'text', CABINETS, '1/2 (5 x 40 confirmats at the corners); 5/8 or more uses the 7 x 50 ones. Shelves are cut from the carcass ply.'),
    ('thin_ply', 'Drawer bottoms', 'text', CABINETS, '1/4 ply or hardboard.'),
    ('back_ply', 'Back panel', 'text', CABINETS, '1/8 hardboard slides into grooves, no fasteners. '
     '1/2 or more is screwed on with confirmats.'),
    ('bottom_ply', 'Drawer bottoms', 'text', ('chest',), '1/2 is stiff enough for heavy tools.'),
]
GROUPS = [('g_job', 'Job', ['job']),
          ('g_layout', 'Layout', ['corner_kind', 'sections', 'slides', 'openings', 'front_kind', 'front_style']),
          ('g_size', 'Size (inches)', ['width', 'wall1', 'wall2', 'door_width', 'heights', 'height', 'depth',
                                       'false_front']),
          ('g_opts', 'Options', ['support', 'top', 'overhang', 'back', 'shelf', 'inside', 'blind_side', 'hinge']),
          ('g_mat', 'Material and thicknesses', ['material', 'ply', 'box_ply', 'thin_ply', 'back_ply', 'bottom_ply'])]
FIELD = {f[0]: f for f in FIELDS}
SIZE_IDS = ('width', 'wall1', 'wall2', 'door_width', 'height', 'depth', 'false_front')


def load(name, folder=None):
    folder = folder or name
    path = os.path.join(REPO, folder, name + '.py')
    spec = importlib.util.spec_from_file_location(f'front_{name}', path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    m.PROMPT = False
    return m


def fmt(x):
    return ('%.4f' % x).rstrip('0').rstrip('.')


def numbers(text):
    return [float(x) for x in str(text).split(',') if x.strip()]


# ---------------------------------------------------------------- checks and build

def problems(v):
    """List of things wrong with a set of values (empty = good to build)."""
    t = v['type']
    base = load('BaseCabinetBuilder')
    out = []
    for fid in SIZE_IDS:
        if t in FIELD[fid][3] and (not v[fid] or v[fid] <= 0):
            out.append(f'{FIELD[fid][1]} must be more than 0.')
    if t == 'base':
        try:
            secs = base.parse_sections(v['sections']) if v['sections'].strip() else []
        except ValueError:
            secs = []
        if not secs or any(n is not None and n <= 0 for _, n in secs):
            out.append('Sections: use numbers and "door", e.g. 6, 6, door.')
        if v.get('slides') == 'heavy':
            out.append('Heavy slides are for tool chests: pick standard or vevor here.')
    if t == 'chest':
        try:
            if not numbers(v['openings']) or min(numbers(v['openings'])) <= 0:
                raise ValueError
        except ValueError:
            out.append('Drawer openings: numbers in inches, e.g. 3, 4, 6.')
    if v.get('support') == 'floor' and t in CORNERS:
        out.append('Stands on "floor" is for base, tool chest and sink cabinets; corners use a kick plate or legs.')
    if t == 'fronts':
        try:
            if not numbers(v['heights']) or min(numbers(v['heights'])) <= 0:
                raise ValueError
        except ValueError:
            out.append('Heights: numbers in inches, e.g. 5, 7, 9.')
    plies = ['ply'] + (['box_ply', 'thin_ply', 'back_ply'] if t in CABINETS else []) + (['bottom_ply'] if t == 'chest' else [])
    for fid in plies:
        if base.ply_inches(v[fid]) is None:
            out.append(f'{FIELD[fid][1]}: "{v[fid]}" is not a thickness. Try 3/4, 5/8, 0.71 or 18 mm.')
    if t == 'blind' and v['door_width'] >= v['width'] - 6:
        out.append('Door width leaves too little of the cabinet for the blind side.')
    if t == 'sink' and v['false_front'] >= v['height'] - 10:
        out.append('False front is too tall for the cabinet height.')
    return out


def build(values):
    """Build one cabinet from a dict of settings (missing ones take the defaults), name it for
    the job and add the cost estimate. Returns the summary."""
    v = dict(DEFAULTS)
    v.update(values)
    msg = _build(v) or ''
    return finish(v, msg)


def finish(v, msg):
    """Tag the new design with the job, rename the parts list for it, and add the cost."""
    import re
    app = adsk.core.Application.get()
    design = adsk.fusion.Design.cast(app.activeProduct)
    job = str(v.get('job') or '').strip()
    hw = re.search(r'Saved to:\n(.+?\.csv)', msg)
    hw_path = hw.group(1).strip() if hw else None
    if job and design:
        design.attributes.add('CabinetTools', 'job', job)
        try:
            design.rootComponent.name = job
        except Exception:
            pass
        if hw_path and os.path.isfile(hw_path):
            safe = re.sub(r'[^A-Za-z0-9 ._-]+', ' ', job).strip()
            new = os.path.join(os.path.dirname(hw_path), f'{safe} - {os.path.basename(hw_path)}')
            try:
                with open(hw_path, newline='', encoding='utf-8') as f:
                    rows = list(csv.reader(f))
                if rows:
                    rows[0] = [f'Job {job}: {rows[0][0]}'] + rows[0][1:]
                with open(new, 'w', newline='', encoding='utf-8') as f:
                    csv.writer(f).writerows(rows)
                os.remove(hw_path)
                msg = msg.replace(hw_path, new)
                hw_path = new
            except OSError:
                pass
    cost_text = ''
    if design:
        try:
            cost = _load_file('cabinet_cost.py', 'front_cost')
            cost_text, cost_path = cost.report(design, hw_path, job)
            if cost_path:
                cost_text += f'\n  Saved to: {cost_path}'
        except Exception as e:
            cost_text = f'Cost estimate failed: {e}'
    head = f'JOB: {job}\n\n' if job else ''
    return head + (cost_text + '\n\n' if cost_text else '') + msg


def _load_file(fname, modname):
    spec = importlib.util.spec_from_file_location(modname, os.path.join(HERE, fname))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def _build(v):
    t = v['type']
    bad = problems(v)
    if bad:
        raise ValueError('\n'.join(bad))
    plies = dict(PLY=v['ply'], BOX_PLY=v['box_ply'], THIN_PLY=v['thin_ply'],
                 BACK_PLY=v.get('back_ply', '1/8'), MATERIAL=v['material'])
    if 'grid_start' in v:              # testing other 32 mm grid starts
        plies['GRID_START'] = float(v['grid_start'])
    if t == 'base':
        m = load('BaseCabinetBuilder')
        m.SECTIONS, m.SHELF = v['sections'], v['shelf']
        m.SLIDES = v.get('slides') or 'vevor'
        m.WIDTH, m.HEIGHT, m.DEPTH, m.TOP, m.BACK = v['width'], v['height'], v['depth'], v['top'], v['back']
        m.HINGE_SIDE = v['hinge']
    elif t == 'chest':
        m = load('ToolChestBuilder')
        m.SLIDES, m.SECTIONS, m.BOTTOM_PLY = v['slides'], v['openings'], v['bottom_ply']
        m.WIDTH, m.HEIGHT, m.DEPTH, m.TOP, m.BACK = v['width'], v['height'], v['depth'], v['top'], v['back']
    elif t == 'sink':
        m = load('SinkCabinetBuilder')
        m.FALSE_FRONT = v['false_front']
        m.WIDTH, m.HEIGHT, m.DEPTH, m.TOP, m.BACK = v['width'], v['height'], v['depth'], v['top'], v['back']
        m.HINGE_SIDE = v['hinge']
    elif t == 'upper':
        m = load('UpperCabinetBuilder')
        m.WIDTH, m.HEIGHT, m.DEPTH, m.HINGE_SIDE = v['width'], v['height'], v['depth'], v['hinge']
    elif t in CORNERS:
        m = load('CornerCabinetBuilder')
        m.STYLE = {'blind': 'blind', 'l': 'L', 'diagonal': 'diagonal'}[t]
        m.KIND = v['corner_kind']
        base_kind = m.KIND == 'base'
        m.TOP = v['top'] and base_kind
        m.BACK = v['back']
        m.HEIGHT, m.DEPTH = v['height'], v['depth']
        if t == 'blind':
            m.WIDTH, m.DOOR_WIDTH, m.BLIND = v['width'], v['door_width'], v['blind_side']
        else:
            m.WIDTH = v['wall1']
            m.WIDTH2 = v['wall2'] if t == 'l' else v['wall1']
            m.INSIDE, m.HINGE = v['inside'], v['hinge']
    else:
        m = load('DoorBuilder')
        m.KIND, m.STYLE = v['front_kind'], v['front_style']
        m.WIDTH, m.HEIGHTS, m.HINGE_SIDE, m.PLY = v['width'], numbers(v['heights']), v['hinge'], v['ply']
        return m.run('')
    for k, x in plies.items():
        setattr(m, k, x)
    m.LEGS = v['support'] == 'legs' and t != 'upper'
    m.FLOOR = v['support'] == 'floor' and t != 'upper'
    m.TOP_OVERHANG = float(v.get('overhang', 1) or 0)
    return m.run('')


# ---------------------------------------------------------------- dialog

def _last():
    v = dict(DEFAULTS)
    try:
        with open(LAST_FILE) as f:
            v.update({k: x for k, x in json.load(f).items() if k in DEFAULTS})
    except (OSError, ValueError):
        pass
    return v


def _save_last(v):
    try:
        with open(LAST_FILE, 'w') as f:
            json.dump(v, f, indent=1)
    except OSError:
        pass


class Dialog:
    """Builds the command inputs and reads them back."""

    def __init__(self, cmd):
        self.cmd = cmd
        self.inputs = cmd.commandInputs
        self.base = load('BaseCabinetBuilder')
        v = _last()
        cmd.okButtonText = 'Build'
        cmd.setDialogInitialSize(420, 640)
        ins = self.inputs
        dd = ins.addDropDownCommandInput('type', 'Cabinet', adsk.core.DropDownStyles.TextListDropDownStyle)
        for key, name in TYPES:
            dd.listItems.add(name, key == v['type'])
        self.w = {'type': dd}
        for gid, gname, ids in GROUPS:
            g = ins.addGroupCommandInput(gid, gname)
            g.isExpanded = True
            for fid in ids:
                self.w[fid] = self._add(g.children, fid, v[fid])
        self.status = ins.addTextBoxCommandInput('status', '', '', 3, True)
        self.status.isFullWidth = True
        self.show()

    def _add(self, ins, fid, val):
        _, label, kind, _, tip = FIELD[fid]
        if kind == 'len':
            w = ins.addValueInput(fid, label, 'in', adsk.core.ValueInput.createByString(f'{fmt(val)} in'))
        elif kind == 'text':
            w = ins.addStringValueInput(fid, label, str(val))
        elif kind == 'bool':
            w = ins.addBoolValueInput(fid, label, True, '', bool(val))
        else:
            w = ins.addDropDownCommandInput(fid, label, adsk.core.DropDownStyles.TextListDropDownStyle)
            for c in kind:
                w.listItems.add(c, c == val)
        if tip:
            w.tooltip = label
            w.tooltipDescription = tip.replace('\n', '<br>')
        return w

    def type(self):
        name = self.w['type'].selectedItem.name
        return next(k for k, n in TYPES if n == name)

    def get(self, fid):
        w, kind = self.w[fid], FIELD[fid][2]
        if kind == 'len':
            return round(w.value / 2.54, 4) if w.isValidExpression else 0
        if kind == 'text':
            return w.value.strip()
        if kind == 'bool':
            return w.value
        return w.selectedItem.name if w.selectedItem else kind[0]

    def set(self, fid, val):
        w, kind = self.w[fid], FIELD[fid][2]
        if kind == 'len':
            w.value = val * 2.54
        elif kind == 'text':
            w.value = str(val)
        elif kind == 'bool':
            w.value = bool(val)
        else:
            for i in range(w.listItems.count):
                w.listItems.item(i).isSelected = w.listItems.item(i).name == val

    def values(self):
        v = {fid: self.get(fid) for fid in FIELD}
        v['type'] = self.type()
        return v

    def show(self):
        """Show only the fields the chosen type uses."""
        t = self.type()
        upper_corner = t in CORNERS and self.get('corner_kind') == 'upper'
        for fid, (_, _, _, types, _) in FIELD.items():
            vis = t in types
            if upper_corner and fid in ('top', 'back', 'inside', 'support'):
                vis = False
            self.w[fid].isVisible = vis
        for gid, _, ids in GROUPS:
            self.inputs.itemById(gid).isVisible = any(self.w[f].isVisible for f in ids)

    def standard(self):
        """Fill the size fields with the standard sizes for the chosen type."""
        t = self.type()
        if t in ('sink',):
            self.set('top', False)
            self.set('back', False)
        elif t in ('base', 'chest', 'blind', 'l', 'diagonal'):
            self.set('top', True)
            self.set('back', True)
        for fid, val in standard_sizes(t, self.get('corner_kind'), self.get('top')).items():
            self.set(fid, val)
        if t == 'chest':
            self.set('openings', CHEST_LAYOUT[self.get('slides')])

    def changed(self, fid):
        if fid in ('type', 'corner_kind'):
            self.standard()
        elif fid == 'top':
            h = self.get('height')
            if self.get('top') and abs(h - 34.5) < 1e-6:
                self.set('height', 36)
            elif not self.get('top') and abs(h - 36) < 1e-6:
                self.set('height', 34.5)
        elif fid == 'slides':
            if self.get('openings') in CHEST_LAYOUT.values():
                self.set('openings', CHEST_LAYOUT[self.get('slides')])
        self.show()

    def check(self):
        bad = problems(self.values())
        self.status.formattedText = '<span style="color:#c00">' + '<br>'.join(bad) + '</span>' if bad else ''
        return not bad


def attach(cmd, on_build, keep):
    """Set up the dialog on a command. on_build(values) is called after OK."""
    dlg = Dialog(cmd)

    class Changed(adsk.core.InputChangedEventHandler):
        def notify(self, args):
            try:
                dlg.changed(args.input.id)
            except Exception:
                adsk.core.Application.get().userInterface.messageBox(traceback.format_exc(), CMD_TITLE)

    class Validate(adsk.core.ValidateInputsEventHandler):
        def notify(self, args):
            try:
                args.areInputsValid = dlg.check()
            except Exception:
                args.areInputsValid = False

    class Execute(adsk.core.CommandEventHandler):
        def notify(self, args):
            v = dlg.values()
            _save_last(v)
            on_build(v)

    for event, h in ((cmd.inputChanged, Changed()), (cmd.validateInputs, Validate()), (cmd.execute, Execute())):
        event.add(h)
        keep.append(h)
    return dlg


def run_built(values):
    """Called outside the command (so the builder can open a new design): build and show the summary."""
    ui = adsk.core.Application.get().userInterface
    try:
        msg = build(values)
        if msg:
            ui.messageBox(msg, CMD_TITLE)
    except ValueError as e:
        ui.messageBox(str(e), CMD_TITLE)
