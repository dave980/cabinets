"""
Cost estimate for the cabinet in the active design.

Sheet goods: every flat part is read the same way the CNC export reads it,
grouped by material and thickness, and priced two ways:
  share  = part area / sheet area, plus WASTE for kerfs, edges and offcuts
           (what the cabinet costs when it is one of several on shared sheets)
  alone  = whole sheets, from the same nesting the export uses
Hardware: from the hardware list CSV the builder saved, priced per item from the
pack prices in hardware_catalog.json (share) and as whole packs (alone).

Prices live in hardware_catalog.json ("price" on each item, "_sheets" for sheet
goods). They are estimates in CAD before tax. The web app overrides them with the
prices and the scrap allowance in the stock inventory (dave980/cnc-control-files,
docs/hardware-inventory.md), passed in a JSON file named by CABINET_PRICES.
"""
import csv
import importlib.util
import json
import math
import os

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
WASTE = 0.20                 # scrap allowance: added to the area share (the inventory's value wins)
SHEET_W, SHEET_L = 1219.0, 2440.0
SHOP_KEYS = {'glue'}         # shop supplies: covered by the shop supplies percentage, not priced one by one
# Shop, machine and labour settings. The stock inventory's Costing table overrides these (web app).
COSTING = dict(
    shop=0.03,               # shop supplies (glue, sandpaper, finish, bits wearing) as a share of the materials
    labour_rate=20.0,        # $ an hour
    machine_labour=0.25,     # share of the labour rate charged while the machine cuts on its own
    kw=2.5,                  # spindle, steppers and dust collection while cutting
    kwh_price=0.15,          # $ a kWh
    wear=1.0,                # $ an hour of cutting for bits, spoilboard and upkeep
    time_factor=1.0,         # times the G-code estimate (set from the Job Timer's real times)
    setup_min=20.0,          # minutes a job: home, check the bits in the tool changer, load the files, dry run
    handling_min=10.0,       # minutes a sheet: load, square, zero, height map, unload
    tool_change_min=1.5,     # minutes a tool change (dust shoe off and on)
    pause_min=3.0,           # minutes a pause (offcut screws)
    asm_cabinet=1.0,         # hours of assembly: the carcass, back, install prep
    asm_drawer=0.5,          # hours a drawer: box, slides, front, pull
    asm_door=0.25,           # hours a door: hinges, plates, hanging, adjusting
    asm_front=0.25,          # hours a front made on its own (doors and drawer fronts type)
    edge_hole_min=0.5,       # minutes an edge hole drilled by hand
)
NOMINAL = {'3/4': 19.05, '5/8': 15.875, '1/2': 12.7, '1/4': 6.35, '1/8': 3.175}


def _catalog():
    with open(os.path.join(REPO, 'hardware_catalog.json'), encoding='utf-8') as f:
        cat = json.load(f)
    src = 'hardware_catalog.json'
    path = os.environ.get('CABINET_PRICES', '')
    if path and os.path.isfile(path):          # prices from the stock inventory win
        try:
            with open(path, encoding='utf-8') as f:
                inv = json.load(f)
            for k, v in (inv.get('sheets') or {}).items():
                cat.setdefault('_sheets', {})[k] = dict(cat['_sheets'].get(k, {}), price=v)
            for k, v in (inv.get('hw') or {}).items():
                cat[k] = dict(cat.get(k, {}), **v)
            if inv.get('scrap') is not None:
                cat['_scrap'] = inv['scrap']
            if inv.get('hst') is not None:
                cat['_hst'] = inv['hst']
            cat['_costing'] = dict(COSTING, **{k: v for k, v in (inv.get('costing') or {}).items() if k in COSTING})
            src = 'the stock inventory'
        except (OSError, ValueError):
            pass
    cat['_source'] = src
    cat.setdefault('_costing', dict(COSTING))
    return cat


def _export():
    path = os.path.join(REPO, 'CabinetExport', 'CabinetExport.py')
    spec = importlib.util.spec_from_file_location('cost_export', path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    m.PROMPT = False
    return m


def nominal(mm):
    return min(NOMINAL, key=lambda k: abs(NOMINAL[k] - mm))


def money(x):
    return f'${x:,.2f}'


def sheet_goods(design, cat):
    """[(label, parts, share sheets, whole sheets, price, share cost, alone cost, note)]"""
    ex = _export()
    parts, _ = ex.read_design(design)
    sheets = cat.get('_sheets', {})
    waste = cat.get('_scrap', WASTE)
    groups = {}
    for p in parts:
        mat = getattr(p, 'material', 'plywood')
        groups.setdefault((mat, nominal(p.thick)), []).append(p)
    out = []
    for (mat, nom), group in sorted(groups.items(), key=lambda g: -NOMINAL[g[0][1]]):
        area = sum(p.area() for p in group)
        share = area / (SHEET_W * SHEET_L) * (1 + waste)
        try:
            _, whole, _ = ex.L.layout(group, ex.RIP_WIDTH if ex.MODE == 'rip' else ex.FULL_WIDTH, ex.SHEET_LENGTH)
        except Exception:
            whole = math.ceil(share)
        entry = (sheets.get(f'{mat} {nom}') or sheets.get(f'hardboard {nom}' if nom == '1/8' else '')
                 or sheets.get(f'plywood {nom}') or {})
        price = entry.get('price')
        note = '' if entry.get('price') is not None else 'no price in hardware_catalog.json'
        out.append((f'{nom}" ' + ('hardboard' if nom == '1/8' and not entry.get('note', '').startswith(mat) and
                                  f'{mat} {nom}' not in sheets else mat), len(group), share, whole, price,
                    share * price if price else 0.0, whole * price if price else 0.0, note))
    return out


def paint(design, cat):
    """[(item, gallons, share cost, alone cost, buy text)] for the MDF parts, or []."""
    spec = cat.get('_paint') or {}
    ex = _export()
    parts, _ = ex.read_design(design)
    mm2 = sum(p.area() for p in parts if getattr(p, 'material', '') == 'mdf')
    if not mm2 or not spec:
        return []
    sqft = mm2 * 2 * 1.10 / 92903.04          # both faces, plus 10% for the edges
    out = []
    for key in ('primer', 'paint'):
        c = spec.get(key)
        if not c:
            continue
        gal = sqft * c.get('coats', 1) / c.get('coverage_sqft', 350)
        quarts = math.ceil(gal * 4)
        alone = min(math.ceil(gal) * c['gallon'], (quarts // 4) * c['gallon'] + (quarts % 4) * c['quart'])
        n_g, n_q = (quarts // 4, quarts % 4) if alone < math.ceil(gal) * c['gallon'] else (math.ceil(gal), 0)
        buy = ' + '.join(t for t in (f'{n_g} gallon{"s" if n_g != 1 else ""}' if n_g else '',
                                     f'{n_q} quart{"s" if n_q != 1 else ""}' if n_q else '') if t)
        out.append((c['item'], gal, gal * c['gallon'], alone, buy, sqft))
    return out


def hardware(csv_path, cat):
    """[(qty, item, pack, pack price, share cost, packs, alone cost, note)] from the builder's CSV."""
    out = []
    if not csv_path or not os.path.isfile(csv_path):
        return out
    with open(csv_path, newline='', encoding='utf-8') as f:
        rows = list(csv.reader(f))
    if len(rows) < 2:
        return out
    head = rows[1]
    ki = head.index('Catalog key') if 'Catalog key' in head else None
    for r in rows[2:]:
        if not r or not r[0].strip():
            continue
        qty = float(r[0])
        key = r[ki] if ki is not None and ki < len(r) else ''
        c = cat.get(key, {}) if key else {}
        if key in SHOP_KEYS:
            out.append((qty, r[1], 0, 0.0, 0.0, 0, 0.0, 'shop supplies'))
            continue
        price, pack = c.get('price'), c.get('pack') or 0
        if price is None:
            out.append((qty, r[1], pack, None, 0.0, 0, 0.0, 'no price'))
            continue
        if pack == 0 or price == 0:
            out.append((qty, r[1], pack, 0.0, 0.0, 0, 0.0, 'included'))
            continue
        each = price / pack if pack > 1 else price
        packs = math.ceil(qty / pack) if pack > 1 else int(math.ceil(qty))
        out.append((qty, r[1], pack, price, qty * each, packs, packs * price, ''))
    return out


GCODE = dict(heightmap=True, csk=True, hx=-25.8, tabs='small', thick={})


def machine(design):
    """Machine time for this cabinet on its own sheets, from G-code written to a scratch folder:
    {'cut' s, 'tool_changes', 'pauses', 'sheets', 'edge_holes', 'drawers', 'doors', 'fronts', 'carcass'} or None."""
    import re
    import shutil
    import tempfile
    ex = _export()
    parts, _ = ex.read_design(design)
    names = [p.name for p in parts]
    info = dict(edge_holes=sum(getattr(p, 'pilots', 0) or 0 for p in parts),
                drawers=sum(1 for n in names if re.fullmatch(r'D\d+ Bottom', n)),
                doors=sum(1 for n in names if 'Door' in n and not re.match(r'D\d+ ', n)),
                fronts=len({n.split()[0] for n in names if re.match(r'F\d+ ', n)}),
                carcass=any(re.search(r'Side|Bottom$|Back', n) for n in names if not re.match(r'[DF]\d+ ', n)))
    tmp = tempfile.mkdtemp(prefix='cabcost_')
    try:
        width = ex.RIP_WIDTH if ex.MODE == 'rip' else ex.FULL_WIDTH
        ex.export(design, ex.MODE, width, ex.SHEET_LENGTH, tmp, dict(GCODE))
        spec = importlib.util.spec_from_file_location('cost_nc_time', os.path.join(REPO, 'CabinetExport', 'nc_time.py'))
        nt = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(nt)
        ncs = [os.path.join(tmp, f) for f in os.listdir(tmp) if f.endswith('.nc')]
        t = nt.estimate(ncs)
        sheets = len([f for f in os.listdir(tmp) if re.match(r'sheet_.*\.dxf$', f)])
        flips = len([f for f in os.listdir(tmp) if re.match(r'flip_.*\.nc$', f)])
        info.update(cut=t['cut'] + t['dwell'], tool_changes=t['tool_changes'], pauses=t['pauses'], sheets=sheets,
                    flips=flips)
    except Exception as e:
        info.update(cut=None, error=str(e))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return info


def labour(info, c):
    """Machine and labour costs from machine() info and the costing settings c.
    {'machine_h', 'attended_h', 'assembly_h', 'electricity', 'wear', 'machine_labour', 'attended', 'assembly'}"""
    out = dict(machine_h=0.0, attended_h=0.0, assembly_h=0.0)
    if info.get('cut') is not None:
        out['machine_h'] = info['cut'] * c['time_factor'] / 3600
        # each sheet, and each flipped part, is loaded, squared and zeroed by hand
        out['attended_h'] = (c['setup_min'] + (info['sheets'] + info.get('flips', 0) * 0.5) * c['handling_min']
                             + info['tool_changes'] * c['tool_change_min'] + info['pauses'] * c['pause_min']) / 60
    out['assembly_h'] = ((c['asm_cabinet'] if info['carcass'] else 0) + info['drawers'] * c['asm_drawer']
                         + info['doors'] * c['asm_door'] + info['fronts'] * c['asm_front']
                         + info['edge_holes'] * c['edge_hole_min'] / 60)
    r = c['labour_rate']
    out.update(electricity=out['machine_h'] * c['kw'] * c['kwh_price'], wear=out['machine_h'] * c['wear'],
               machine_labour=out['machine_h'] * r * c['machine_labour'], attended=out['attended_h'] * r,
               assembly=out['assembly_h'] * r)
    return out


def hm(h):
    m = int(round(h * 60))
    return f'{m // 60} h {m % 60:02d} min' if m >= 60 else f'{m} min'


def report(design, csv_path, job=''):
    """(text for the summary, path of the cost CSV or None)"""
    cat = _catalog()
    hst = cat.get('_hst', 0.13)
    sg = sheet_goods(design, cat)
    hw = hardware(csv_path, cat)
    pt = paint(design, cat)
    sg_share, sg_alone = sum(r[5] for r in sg) + sum(r[2] for r in pt), sum(r[6] for r in sg) + sum(r[3] for r in pt)
    hw_share, hw_alone = sum(r[4] for r in hw), sum(r[6] for r in hw)
    c = cat['_costing']
    shop = (sg_share + hw_share) * c['shop']
    mat = sg_share + hw_share + shop                       # bought materials, before tax
    info = machine(design)
    lb = labour(info, c)
    mach = lb['electricity'] + lb['wear']
    work = lb['machine_labour'] + lb['attended'] + lb['assembly']
    total = mat * (1 + hst) + mach + work
    alone = sg_alone + hw_alone
    lines = [f'COST ESTIMATE (CAD; prices from {cat.get("_source", "hardware_catalog.json")})']
    for label, n, share, whole, price, c_share, c_alone, note in sg:
        lines.append(f'  {label}: {n} part{"s" if n != 1 else ""}, {share:.2f} sheets of material'
                     + (f' at {money(price)} = {money(c_share)}' if price else '')
                     + f'  (nests on {whole} whole sheet{"s" if whole != 1 else ""} alone)'
                     + (f'  - {note}' if note else ''))
    for item, gal, c_share, c_alone, buy, sqft in pt:
        lines.append(f'  {item}: {gal:.2f} gal for {sqft:.0f} sq ft = {money(c_share)}  (buy {buy}: {money(c_alone)})')
    lines.append(f'  Hardware: {money(hw_share)}')
    missing = [r[1] for r in hw if r[7] == 'no price']
    if missing:
        lines.append('  Not priced: ' + '; '.join(missing))
    lines.append(f'  Shop supplies ({c["shop"]:.0%} of materials: glue, sandpaper, finish): {money(shop)}')
    lines.append(f'  Materials: {money(mat)} + {hst:.0%} HST = {money(mat * (1 + hst))}')
    if info.get('cut') is not None:
        lines.append(f'  Machine: {hm(lb["machine_h"])} cutting (G-code estimate'
                     + (f' x {c["time_factor"]:g}' if c['time_factor'] != 1 else '') + f'), {info["sheets"]} sheets'
                     + (f' and {info["flips"]} flipped parts' if info.get('flips') else '') + f' to load, '
                     f'{info["tool_changes"]} tool changes: electricity {money(lb["electricity"])} '
                     f'({c["kw"]:g} kW at {money(c["kwh_price"])}/kWh), wear {money(lb["wear"])}')
    else:
        lines.append(f'  Machine: no time estimate ({info.get("error", "no G-code")})')
    lines.append(f'  Labour at {money(c["labour_rate"])}/h: {money(work)} = machine running {hm(lb["machine_h"])} at '
                 f'{c["machine_labour"]:.0%} ({money(lb["machine_labour"])}), setup and at the machine {hm(lb["attended_h"])} '
                 f'({money(lb["attended"])}), assembly {hm(lb["assembly_h"])} ({money(lb["assembly"])})')
    lines += [f'  CABINET COST: {money(total)}   (materials with HST {money(mat * (1 + hst))}, machine {money(mach)}, '
              f'labour {money(work)})',
              f'  Materials if built on its own, buying whole sheets and packs: {money(alone)} '
              f'({money(alone * (1 + hst))} with HST)',
              f'  Sheet goods include a {cat.get("_scrap", WASTE):.0%} scrap allowance (kerfs, edges, scrap not kept).']
    path = None
    if csv_path:
        path = os.path.splitext(csv_path)[0] + ' - cost.csv'
        try:
            with open(path, 'w', newline='', encoding='utf-8') as f:
                w = csv.writer(f)
                w.writerow([f'Cost estimate{" - " + job if job else ""}', 'CAD before tax'])
                w.writerow(['Item', 'Qty', 'Unit', 'Price', 'Cabinet share', 'To buy alone', 'Cost alone', 'Note'])
                for label, n, share, whole, price, c_share, c_alone, note in sg:
                    w.writerow([f'Sheet {label} ({n} part{"s" if n != 1 else ""})', f'{share:.2f}', 'sheet', price or '',
                                f'{c_share:.2f}', whole, f'{c_alone:.2f}', note])
                for item, gal, c_share, c_alone, buy, sqft in pt:
                    w.writerow([item, f'{gal:.2f}', 'gallon', '', f'{c_share:.2f}', buy, f'{c_alone:.2f}',
                                f'{sqft:.0f} sq ft'])
                for qty, item, pack, price, c_share, packs, c_alone, note in hw:
                    w.writerow([item, f'{qty:g}', f'pack of {pack}' if pack > 1 else 'each',
                                '' if price is None else price, f'{c_share:.2f}', packs, f'{c_alone:.2f}', note])
                w.writerow([f'Shop supplies {c["shop"]:.0%}', '', '', '', f'{shop:.2f}'])
                w.writerow([])
                w.writerow(['Materials', '', '', '', f'{mat:.2f}', '', f'{alone:.2f}'])
                w.writerow([f'HST {hst:.0%} on materials', '', '', '', f'{mat * hst:.2f}', '', f'{alone * hst:.2f}'])
                w.writerow(['Machine: electricity', f'{lb["machine_h"]:.2f}', 'hours', '', f'{lb["electricity"]:.2f}'])
                w.writerow(['Machine: wear', f'{lb["machine_h"]:.2f}', 'hours', '', f'{lb["wear"]:.2f}'])
                w.writerow([f'Labour: machine running ({c["machine_labour"]:.0%})', f'{lb["machine_h"]:.2f}', 'hours',
                            c['labour_rate'], f'{lb["machine_labour"]:.2f}'])
                w.writerow(['Labour: setup and at the machine', f'{lb["attended_h"]:.2f}', 'hours', c['labour_rate'],
                            f'{lb["attended"]:.2f}'])
                w.writerow(['Labour: assembly', f'{lb["assembly_h"]:.2f}', 'hours', c['labour_rate'],
                            f'{lb["assembly"]:.2f}'])
                w.writerow([])
                w.writerow(['Cabinet cost', '', '', '', f'{total:.2f}'])
        except OSError:
            path = None
    return '\n'.join(lines), path
