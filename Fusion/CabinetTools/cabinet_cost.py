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
SHARE = {'glue': 0.1}        # listed as 1 bottle; a cabinet uses about a tenth of it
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
            src = 'the stock inventory'
        except (OSError, ValueError):
            pass
    cat['_source'] = src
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
        out.append((f'{nom}" {mat}', len(group), share, whole, price,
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
        price, pack = c.get('price'), c.get('pack') or 0
        if price is None:
            out.append((qty, r[1], pack, None, 0.0, 0, 0.0, 'no price'))
            continue
        if pack == 0 or price == 0:
            out.append((qty, r[1], pack, 0.0, 0.0, 0, 0.0, 'included'))
            continue
        each = price / pack if pack > 1 else price
        packs = math.ceil(qty / pack) if pack > 1 else int(math.ceil(qty))
        use = qty * SHARE.get(key, 1)            # what this cabinet uses of it
        out.append((qty, r[1], pack, price, use * each, packs, packs * price,
                    f'{SHARE[key]:.0%} of one a cabinet' if key in SHARE else ''))
    return out


def report(design, csv_path, job=''):
    """(text for the summary, path of the cost CSV or None)"""
    cat = _catalog()
    hst = cat.get('_hst', 0.13)
    sg = sheet_goods(design, cat)
    hw = hardware(csv_path, cat)
    pt = paint(design, cat)
    sg_share, sg_alone = sum(r[5] for r in sg) + sum(r[2] for r in pt), sum(r[6] for r in sg) + sum(r[3] for r in pt)
    hw_share, hw_alone = sum(r[4] for r in hw), sum(r[6] for r in hw)
    total, alone = sg_share + hw_share, sg_alone + hw_alone
    lines = [f'COST ESTIMATE (CAD before tax; prices from {cat.get("_source", "hardware_catalog.json")})']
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
    lines += [f'  CABINET COST: {money(total)}   ({money(total * (1 + hst))} with {hst:.0%} HST)',
              f'  Built on its own, buying whole sheets and packs: {money(alone)} '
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
                w.writerow([])
                w.writerow(['Total', '', '', '', f'{total:.2f}', '', f'{alone:.2f}'])
                w.writerow([f'With HST {hst:.0%}', '', '', '', f'{total * (1 + hst):.2f}', '',
                            f'{alone * (1 + hst):.2f}'])
        except OSError:
            path = None
    return '\n'.join(lines), path
