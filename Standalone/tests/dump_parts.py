"""Write the flat parts of a design (as the CNC export reads them) to JSON, so
the stand-alone builder can be checked against Fusion part by part.

In Fusion:      dump_parts.fusion_case(values, out_json)   builds with the real API
Stand-alone:    dump_parts.standalone_case(values, out_json)
Compare:        python compare_parts.py fusion.json standalone.json
"""
import importlib.util
import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.join(os.path.dirname(os.path.dirname(HERE)), 'Fusion')

CASES = {
    'base_24': {'type': 'base', 'width': 24, 'sections': '6, 6, door'},
    'base_18_legs_mdf': {'type': 'base', 'width': 18, 'sections': '6, door', 'hinge': 'right', 'support': 'legs',
                         'material': 'mdf'},
    'chest_30': {'type': 'chest', 'width': 30},
    'sink_36': {'type': 'sink', 'width': 36, 'top': False, 'back': False, 'height': 34.5},
    'upper_30': {'type': 'upper', 'width': 30, 'height': 30, 'depth': 12},
    'blind_base': {'type': 'blind', 'corner_kind': 'base', 'width': 36, 'door_width': 18, 'height': 36, 'depth': 24},
    'l_base_susan': {'type': 'l', 'corner_kind': 'base', 'wall1': 36, 'wall2': 33, 'height': 36, 'depth': 24,
                     'inside': 'susan'},
    'diag_base_legs': {'type': 'diagonal', 'corner_kind': 'base', 'wall1': 36, 'height': 36, 'depth': 24,
                       'support': 'legs'},
    'diag_upper': {'type': 'diagonal', 'corner_kind': 'upper', 'wall1': 24, 'height': 30, 'depth': 12, 'hinge': 'left'},
    'shaker_door': {'type': 'fronts', 'front_kind': 'door', 'front_style': 'shaker', 'width': 15, 'heights': '30'},
    'cnc_fronts': {'type': 'fronts', 'front_kind': 'drawer', 'front_style': 'cnc', 'width': 24, 'heights': '6, 8'},
}


def _load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def part_dict(p):
    feats = lambda fs: [dict(kind=f.kind, depth=f.depth, x=f.x, y=f.y, dia=f.dia,
                             poly=[list(q) for q in f.poly] if f.poly else None) for f in fs]
    return dict(name=p.name, thick=p.thick, w=p.w, h=p.h, material=getattr(p, 'material', 'plywood'),
                pilots=p.pilots, outline=[list(q) for q in p.outline], up=feats(p.up), down=feats(p.down))


def dump(parts, notes, out):
    with open(out, 'w') as f:
        json.dump(dict(parts=[part_dict(p) for p in parts], notes=notes), f, indent=1)


def fusion_case(key, out):
    import adsk.core
    import adsk.fusion
    front = _load(os.path.join(REPO, 'CabinetTools', 'cabinet_front.py'), 'cmp_front')
    front.build(CASES[key])
    design = adsk.fusion.Design.cast(adsk.core.Application.get().activeProduct)
    ex = _load(os.path.join(REPO, 'CabinetExport', 'CabinetExport.py'), 'cmp_export')
    parts, notes = ex.read_design(design)
    dump(parts, notes, out)
    return design


def standalone_case(key, out):
    import sys
    sys.path.insert(0, os.path.dirname(HERE))
    import cabinet_app
    b = cabinet_app.build(CASES[key])
    dump(b.parts, b.notes, out)
    return b
