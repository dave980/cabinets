"""
Sheet goods inventory and bit catalogue, read from (and the inventory written back to)
GitHub: dave980/cnc-control-files, docs/sheet-goods-inventory.md and docs/bit-catalogue.md.

The markdown file stays the master copy, readable by people and by Claude. Only the two
tables in it are touched: "On hand and planned" (one row per piece) and "Used".

Settings (environment variables):
  GITHUB_REPO      dave980/cnc-control-files
  GITHUB_BRANCH    main
  GITHUB_TOKEN     fine-grained token with Contents read and write on that repo; without
                   it the lists are read-only in the app
  GITHUB_API       https://api.github.com (tests point this at a stand-in)
"""
import base64
import csv
import datetime
import io
import json
import os
import re
import time
import urllib.request

REPO = os.environ.get('GITHUB_REPO', 'dave980/cnc-control-files')
BRANCH = os.environ.get('GITHUB_BRANCH', 'main')
API = os.environ.get('GITHUB_API', 'https://api.github.com').rstrip('/')
INV_PATH = 'docs/sheet-goods-inventory.md'
BITS_PATH = 'docs/bit-catalogue.md'
SPECS_PATH = 'docs/bit-specs.csv'       # one row per bit model (sizes, RPM, uses, link)
COLS = ['ID', 'Material', 'Thickness', 'Size mm', 'Size in', 'Status', 'From', 'Notes']
USED_COLS = ['ID', 'Used for', 'Date']
STOCK_HEAD = '## On hand and planned'
USED_HEAD = '## Used'
_cache = {}


def token():
    return os.environ.get('GITHUB_TOKEN', '').strip()


def _req(method, path, body=None):
    url = f'{API}/repos/{REPO}/contents/{path}' + (f'?ref={BRANCH}' if method == 'GET' else '')
    req = urllib.request.Request(url, method=method, data=json.dumps(body).encode() if body else None)
    req.add_header('Accept', 'application/vnd.github+json')
    req.add_header('User-Agent', 'cabinet-builder')
    if token():
        req.add_header('Authorization', f'Bearer {token()}')
    if body:
        req.add_header('Content-Type', 'application/json')
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read())


def fetch(path, fresh=False):
    """(text, sha) of a file on GitHub, cached for a minute unless fresh."""
    hit = _cache.get(path)
    if hit and not fresh and time.time() - hit[2] < 60:
        return hit[0], hit[1]
    d = _req('GET', path)
    text = base64.b64decode(d['content']).decode('utf-8')
    _cache[path] = (text, d['sha'], time.time())
    return text, d['sha']


def save(path, text, sha, message):
    if not token():
        raise PermissionError('Read-only: no GitHub token is set for the app (GITHUB_TOKEN).')
    d = _req('PUT', path, {'message': message, 'branch': BRANCH, 'sha': sha,
                           'content': base64.b64encode(text.encode('utf-8')).decode()})
    _cache[path] = (text, d['content']['sha'], time.time())


# ---------------------------------------------------------------- the two tables
def _cells(line):
    return [c.strip() for c in line.strip().strip('|').split('|')]


def _table_span(lines, head):
    """(first row index, end index) of the table under a heading; rows are lines[a:b]."""
    i = next(k for k, l in enumerate(lines) if l.strip() == head)
    k = i + 1
    while k < len(lines) and not lines[k].startswith('|'):
        k += 1
    a = k + 2                                   # past the header and the --- line
    b = a
    while b < len(lines) and lines[b].startswith('|'):
        b += 1
    return a, b


def parse(text):
    lines = text.split('\n')
    a, b = _table_span(lines, STOCK_HEAD)
    rows = [dict(zip(COLS, _cells(l) + [''] * len(COLS))) for l in lines[a:b]]
    a, b = _table_span(lines, USED_HEAD)
    used = [dict(zip(USED_COLS, _cells(l) + [''] * 3)) for l in lines[a:b]]
    return rows, used


def _clean(v):
    return str(v).replace('|', '/').replace('\n', ' ').strip()


def render(text, rows, used):
    lines = text.split('\n')
    a, b = _table_span(lines, STOCK_HEAD)
    lines[a:b] = ['| ' + ' | '.join(_clean(r.get(c, '')) for c in COLS) + ' |' for r in rows]
    a, b = _table_span(lines, USED_HEAD)
    lines[a:b] = ['| ' + ' | '.join(_clean(r.get(c, '')) for c in USED_COLS) + ' |' for r in used]
    return '\n'.join(lines)


def _next_id(rows, used):
    nums = [int(m.group(1)) for r in rows + used for m in [re.match(r'SG-(\d+)', r.get('ID', ''))] if m]
    return 'SG-%03d' % (max(nums, default=0) + 1)


def _size(w, l):
    w, l = float(w), float(l)
    return f'{w:.0f} x {l:.0f}', f'{w / 25.4:.1f} x {l / 25.4:.1f}'


def state():
    text, sha = fetch(INV_PATH)
    rows, used = parse(text)
    return dict(rows=rows, used=used, writable=bool(token()), repo=REPO, path=INV_PATH,
                url=f'https://github.com/{REPO}/blob/{BRANCH}/{INV_PATH}')


def change(action, d, exports_dir=None):
    """Apply one change to a fresh copy of the file and commit it. Returns the new state."""
    text, sha = fetch(INV_PATH, fresh=True)
    rows, used = parse(text)
    today = datetime.date.today().isoformat()
    if action == 'add':
        mm, inch = _size(d['w'], d['l'])
        new = dict(ID=_next_id(rows, used), Material=d.get('material', ''), Thickness=d.get('thickness', ''),
                   **{'Size mm': mm, 'Size in': inch}, Status=d.get('status', 'in stock'),
                   From=d.get('from', '') or f'added {today}', Notes=d.get('notes', ''))
        rows.append(new)
        msg = f'Sheet goods: add {new["ID"]} {mm} mm {new["Material"]}'
    elif action in ('status', 'use', 'delete', 'edit'):
        r = next((r for r in rows if r['ID'] == d['id']), None)
        if r is None:
            raise KeyError(f'{d["id"]} is not on the list (it may have just been changed elsewhere).')
        if action == 'status':
            r['Status'] = d['status']
            msg = f'Sheet goods: {r["ID"]} {d["status"]}'
        elif action == 'edit':
            for k in ('Material', 'Thickness', 'Notes', 'From'):
                if k.lower() in d:
                    r[k] = d[k.lower()]
            if d.get('w') and d.get('l'):
                r['Size mm'], r['Size in'] = _size(d['w'], d['l'])
            msg = f'Sheet goods: edit {r["ID"]}'
        elif action == 'use':
            rows.remove(r)
            used.append({'ID': r['ID'], 'Date': today,
                         'Used for': f'{d.get("used_for", "")} ({r["Material"]}, {r["Thickness"]}, {r["Size mm"]} mm)'})
            msg = f'Sheet goods: {r["ID"]} used for {d.get("used_for", "")}'
        else:
            rows.remove(r)
            msg = f'Sheet goods: remove {r["ID"]}'
    elif action == 'from_export':
        folder = os.path.normpath(os.path.join(exports_dir, d['folder']))
        if os.path.dirname(folder) != os.path.normpath(exports_dir):
            raise KeyError('no such export')
        path = os.path.join(folder, 'offcuts.csv')
        if not os.path.isfile(path):
            raise KeyError('That export makes no offcuts.')
        added = []
        for o in csv.DictReader(open(path, newline='')):
            mm, inch = _size(o['Width mm'], o['Length mm'])
            src = f'{d["folder"]}, {o["Sheet"]}'
            if any(r.get('From') == src for r in rows):
                continue                         # already on the list
            new = dict(ID=_next_id(rows, used), Material=o['Material'].capitalize(),
                       Thickness=o['Thickness mm'], **{'Size mm': mm, 'Size in': inch}, Status='planned',
                       From=src, Notes=f'offcut line at Y {o["Cut line Y mm (work)"]} on tile {o["Cut on tile"]}')
            rows.append(new)
            added.append(new['ID'])
        if not added:
            raise KeyError('Those offcuts are already on the list.')
        msg = f'Sheet goods: planned offcuts {", ".join(added)} from {d["folder"]}'
    else:
        raise KeyError(f'unknown action {action}')
    save(INV_PATH, render(text, rows, used), sha, msg + ' (Cabinet Builder web app)')
    return state()


def bits():
    text, _ = fetch(BITS_PATH)
    return dict(md=text, url=f'https://github.com/{REPO}/blob/{BRANCH}/{BITS_PATH}')


# ---------------------------------------------------------------- bit storage (in the bit catalogue)
STORE_HEAD = '## Storage'
STORE_COLS = ['Place', 'Bit', 'Collet', 'Hours', 'Since', 'Notes', 'Tool']
# Tool: a hand-load number (T7 and up) carried by the bit itself. ATC pockets are T1 to T6 by place.
# Hours always belong to the bit: a job's time for a tool number goes to the bit that has that number.
_BIT_RE = re.compile(r'(SpeTool [A-Z]\d{5}|\b[WAM]\d{5}\b|Whiteside \d{3,5}|Freud [\d-]+|Sharpro [A-Z0-9]{6,}|'
                     r'Sicwood [\d/-]+" bowl|Workkyma 90 deg V|Jiiolioa [A-Z]\d+|Hozly 1/16" upcut|HQ Master 1/8" flat|'
                     r'blue-cap (?:1/4" ball nose|30 deg V|1/4" 2-flute end mill|1/8" O-flute))')
_NOT_OWNED = re.compile(r'to order|takes the place|still names|no longer needed', re.I)


def bit_names(text):
    """Bit names for the suggestions list: from the catalogue, skipping the to-order list and
    lines that only mention a bit Dave doesn't have. Bare SpeTool codes get the SpeTool prefix."""
    out, skip = set(), False
    for line in text.split('\n'):
        if line.startswith('## '):
            skip = line.lower().startswith('## to order') or line.lower().startswith('## storage')
        if skip or _NOT_OWNED.search(line):
            continue
        for m in re.finditer(r'\b([WAM])(\d{5}) to [WAM]?(\d{5})\b', line):     # W01001 to W01004
            for k in range(int(m.group(2)) + 1, int(m.group(3))):
                out.add('SpeTool %s%05d' % (m.group(1), k))
        for m in _BIT_RE.finditer(line):
            n = m.group(1)
            if re.fullmatch(r'[WAM]\d{5}', n):
                n = 'SpeTool ' + n
            out.add(n)
    return out


def _place_key(p):
    p = p.replace('Hand T', 'Hand ')
    m = re.match(r'(ATC|Hand|Rack|Tray) (\d+)(?:-(\d+))?(?: R(\d+))?', p.replace('Tray T', 'Tray '))
    if not m:
        return (9, p)
    return ({'ATC': 0, 'Hand': 1, 'Rack': 2, 'Tray': 3}[m.group(1)], int(m.group(2)), int(m.group(3) or m.group(4) or 0))


RET_HEAD = '## Retired bits'
RET_COLS = ['Bit', 'Hours', 'In service', 'Retired', 'Reason', 'Notes']
ORDER_HEAD = '## To order'
PLACE_RE = re.compile(r'^(ATC [1-6]|Rack [1-4]-[1-6]|Tray T([1-9]|1\d|2[0-5]) R[1-5])$')


def _tool(v):
    """'10', 'T10' or 't 10' -> 'T10'; '' -> ''. Hand-load numbers start at 7 (1 to 6 are the ATC pockets)."""
    v = _clean(v).upper().replace(' ', '')
    if not v:
        return ''
    m = re.fullmatch(r'T?(\d{1,3})', v)
    if not m or int(m.group(1)) < 7:
        raise KeyError(f'"{v}" is not a hand-load tool number: use T7 or higher (T1 to T6 are the ATC pockets).')
    return 'T%d' % int(m.group(1))


def _read_store(text):
    lines = text.split('\n')
    a, b = _table_span(lines, STORE_HEAD)
    rows = [dict(zip(STORE_COLS, _cells(l) + [''] * len(STORE_COLS))) for l in lines[a:b]]
    try:
        c, d = _table_span(lines, RET_HEAD)
        ret = [dict(zip(RET_COLS, _cells(l) + [''] * len(RET_COLS))) for l in lines[c:d]]
    except StopIteration:
        ret = []
    return lines, rows, ret


def _write_store(lines, rows, ret):
    rows = [x for x in rows if not (x['Place'].startswith(('Tray', 'Hand')) and not x['Bit'])]
    rows.sort(key=lambda x: _place_key(x['Place']))
    a, b = _table_span(lines, STORE_HEAD)
    lines[a - 2] = '| ' + ' | '.join(STORE_COLS) + ' |'         # header (adds Tool to an older table)
    lines[a - 1] = '|' + '---|' * len(STORE_COLS)
    lines[a:b] = ['| ' + ' | '.join(_clean(x.get(c, '')) for c in STORE_COLS) + ' |' for x in rows]
    c, d = _table_span(lines, RET_HEAD)
    lines[c:d] = ['| ' + ' | '.join(_clean(x.get(k, '')) for k in RET_COLS) + ' |' for x in ret]
    return '\n'.join(lines)


def _orders(lines):
    """Bullet lines in the To order section."""
    try:
        i = next(k for k, l in enumerate(lines) if l.startswith(ORDER_HEAD))
    except StopIteration:
        return []
    out = []
    for l in lines[i + 1:]:
        if l.startswith('## '):
            break
        if l.startswith('- '):
            out.append(l[2:])
    return out


def _add_order(lines, text):
    i = next(k for k, l in enumerate(lines) if l.startswith(ORDER_HEAD))
    j = i + 1
    last = i
    while j < len(lines) and not lines[j].startswith('## '):
        if lines[j].startswith('- '):
            last = j
        j += 1
    lines.insert(last + 1 if last > i else i + 2, '- ' + text)


def _hours(v):
    try:
        return float(v or 0)
    except ValueError:
        return 0.0


SPEC_COLS = ['Part no.', 'Type', 'Dia (mm)', 'Dia as sold', 'Flutes', 'Cut length (mm)', 'Shank',
             'Overall length (mm)', 'Angle / tip', 'Coating', 'Max RPM', 'RPM estimated', 'Life (h)', 'Use for',
             'ER20 collet', 'Notes', 'Product page']


def _specs(fresh=False):
    """(rows, header, sha) of docs/bit-specs.csv; no file yet = no rows."""
    try:
        text, sha = fetch(SPECS_PATH, fresh=fresh)
    except Exception:
        return [], SPEC_COLS, None
    rd = csv.DictReader(io.StringIO(text))
    return [r for r in rd if (r.get('Part no.') or '').strip()], rd.fieldnames or SPEC_COLS, sha


def storage_state():
    text, _ = fetch(BITS_PATH)
    lines, rows, ret = _read_store(text)
    specs, _, _ = _specs()
    names = sorted(bit_names(text) | {r['Bit'] for r in rows if r['Bit']} | {x['Part no.'] for x in specs})
    return dict(rows=rows, retired=ret, orders=_orders(lines), bits=names, specs=specs, writable=bool(token()),
                url=f'https://github.com/{REPO}/blob/{BRANCH}/{BITS_PATH}',
                specs_url=f'https://github.com/{REPO}/blob/{BRANCH}/{SPECS_PATH}')


def add_bit(d):
    """Add a bit model to docs/bit-specs.csv (one row of SPEC_COLS), then, if a place is given, put it
    there like storage_change set (with collet and hand-load tool number)."""
    pn = _clean(d.get('Part no.', ''))
    if not pn:
        raise KeyError('Give the part number (e.g. SpeTool W04024).')
    if re.fullmatch(r'[WAM]\d{5}', pn, re.I):
        pn = 'SpeTool ' + pn.upper()
    specs, head, sha = _specs(fresh=True)
    if any(x['Part no.'].strip().lower() == pn.lower() for x in specs):
        raise KeyError(f'{pn} is already in the bit specs.')
    link = _clean(d.get('Product page', ''))
    if link and not link.startswith('https://'):
        raise KeyError('The product page link must start with https://')
    row = {c: _clean(d.get(c, '')).replace('\u00b0', ' deg') for c in head}
    row.update({'Part no.': pn, 'Product page': link,
                'RPM estimated': 'yes' if d.get('RPM estimated') in (True, 'yes', 'on', '1') else ''})
    out = io.StringIO()
    w = csv.DictWriter(out, fieldnames=head, lineterminator='\n', extrasaction='ignore')
    w.writeheader()
    w.writerows(specs + [row])
    save(SPECS_PATH, out.getvalue(), sha, f'Bit specs: add {pn} (Cabinet Builder web app)')
    place = _clean(d.get('place', ''))
    if place:
        return storage_change({'place': place, 'bit': pn, 'collet': d.get('collet', ''),
                               'tool': d.get('tool', ''), 'notes': ''})
    return storage_state()


def storage_change(d):
    """d['action']:
      set      place, bit, collet, notes, move, from: put a bit in a place. With move, the bit's other
               place is emptied and its hours, start date and collet come along with it. With from
               (a place), that is the place it came from; the new place must be empty.
      replace  place, reason (worn out / broken), notes: the bit there is worn out or broken: it goes to Retired bits with its hours and
               a new one of the same kind starts at 0 hours in the same collet.
      discard  place, notes: retire the bit and leave the place empty.
      order    bit, note: add a backup to the To order list.
    replace and discard answer with spares = how many other places hold the same bit."""
    text, sha = fetch(BITS_PATH, fresh=True)
    lines, rows, ret = _read_store(text)
    today = datetime.date.today().isoformat()
    act = d.get('action', 'set')
    if act == 'order':
        bit = _clean(d['bit'])
        _add_order(lines, f'{bit}: backup' + (f' ({_clean(d["note"])})' if d.get('note') else '') +
                   f', added {today}')
        save(BITS_PATH, _write_store(lines, rows, ret), sha, f'To order: {bit} (Cabinet Builder web app)')
        return storage_state()
    place = _clean(d['place'])
    if not PLACE_RE.match(place):
        raise KeyError(f'"{place}" is not a place: use ATC 1-6, Rack 1-1 to Rack 4-6, or Tray T1 R1 to T25 R5.')
    r = next((r for r in rows if r['Place'] == place), None)
    if r is None:
        r = dict(Place=place, Bit='', Collet='', Hours='', Since='', Notes='')
        rows.append(r)
    extra = {}
    if act in ('replace', 'discard'):
        if not r['Bit']:
            raise KeyError(f'{place} is empty.')
        bit = r['Bit']
        reason = 'broken' if d.get('reason') == 'broken' else 'worn out'
        ret.append({'Bit': bit, 'Hours': r['Hours'] or '0', 'In service': r['Since'], 'Retired': today,
                    'Reason': reason, 'Notes': _clean(d.get('notes', '')) or f'from {place}'})
        if act == 'replace':
            r['Hours'], r['Since'] = '0', today
            msg = f'Bit storage: new {bit} in {place}, old one retired ({reason}) at {ret[-1]["Hours"]} h'
        else:
            r.update(Bit='', Hours='', Since='', Notes='', Tool='')
            msg = f'Bit storage: {bit} retired ({reason}) from {place} at {ret[-1]["Hours"]} h'
        extra['spares'] = sum(1 for x in rows if x is not r and x['Bit'] == bit)
        extra['bit'] = bit
    else:
        old_bit = r['Bit']
        new_bit = _clean(d.get('bit', r['Bit']))
        moved_from = None
        src_place = _clean(d.get('from', ''))
        if src_place:
            if src_place == place:
                raise KeyError(f'The bit is already in {place}.')
            if old_bit:
                raise KeyError(f'{place} already holds {old_bit}. Empty it or move that bit first.')
            if not next((o for o in rows if o['Place'] == src_place and o['Bit'] == new_bit), None):
                raise KeyError(f'{src_place} no longer holds {new_bit}. Reload the page.')
        if d.get('move') and new_bit and new_bit != old_bit:
            src = next((o for o in rows if o is not r and o['Bit'] == new_bit and (not src_place or o['Place'] == src_place)), None)
            if src:
                moved_from = src['Place']
                for k in ('Collet', 'Hours', 'Since'):
                    r[k] = src[k]
                if not place.startswith('ATC'):
                    r['Tool'] = src.get('Tool', '')
                src['Tool'] = ''
                if not d.get('notes'):
                    r['Notes'] = src['Notes'] if not src['Place'].startswith('ATC') else r['Notes']
                src.update(Bit='', Hours='', Since='')
                if not src['Place'].startswith('ATC'):
                    src.update(Collet='', Notes='')
        if new_bit and new_bit != old_bit and not moved_from:
            r['Hours'], r['Since'] = '0', today                 # a new bit
        r['Bit'] = new_bit
        if not new_bit:
            r.update(Hours='', Since='', Tool='')
        if 'tool' in d and new_bit:
            t = _tool(d['tool'])
            if t and place.startswith('ATC'):
                raise KeyError(f'{place} is tool {place[4:]}; a hand-load number is for a bit kept in a rack or the tray.')
            if t:
                for o in rows:
                    if o is not r and o.get('Tool') == t:
                        o['Tool'] = ''          # one bit per number
            r['Tool'] = t
        if d.get('collet') is not None and d.get('collet') != '':
            r['Collet'] = _clean(d['collet'])
        if 'notes' in d:
            r['Notes'] = _clean(d['notes'])
        if r['Bit']:
            msg = f'Bit storage: {r["Bit"]} in {place}' + (f' (from {moved_from})' if moved_from else '')
        else:
            msg = f'Bit storage: {place} emptied' + (f' ({old_bit})' if old_bit else '')
    save(BITS_PATH, _write_store(lines, rows, ret), sha, msg + ' (Cabinet Builder web app)')
    out = storage_state()
    out.update(extra)
    return out


def add_hours(job, bits, done_path):
    """From the Job Timer: bits = [{tool, name, spindle (ms), run (ms)}]. Adds spindle hours to the
    bit in each ATC pocket. Hours belong to bits, not tool numbers: T1 to T6 go to the bit in that
    pocket, a higher number to the bit whose Tool column holds it, wherever that bit is kept.
    A job is only counted once (its id is kept in done_path)."""
    try:
        done = set(json.load(open(done_path)))
    except (OSError, ValueError):
        done = set()
    if job in done:
        return dict(ok=True, note='already counted')
    text, sha = fetch(BITS_PATH, fresh=True)
    lines, rows, ret = _read_store(text)
    parts, skipped = [], []
    for b in bits:
        try:
            t = int(b.get('tool'))
        except (TypeError, ValueError):
            continue
        h = float(b.get('spindle') or 0) / 3600000.0
        if t < 1 or h <= 0:
            continue
        name = _clean(b.get('name') or '')
        if t <= 6:                                               # ATC pocket: the bit sitting in it
            r = next((x for x in rows if x['Place'] == f'ATC {t}'), None)
            if r is None:
                continue
            if not r['Bit']:
                r['Bit'], r['Since'] = name or f'T{t} bit', datetime.date.today().isoformat()
                r['Notes'] = (r['Notes'] + ' ' if r['Notes'] else '') + 'name from the job timer'
        else:                                                    # loaded by hand: the bit carrying that number
            r = next((x for x in rows if x.get('Tool') == f'T{t}' and x['Bit']), None)
            if r is None:                                        # older catalogue: a Hand T row
                r = next((x for x in rows if x['Place'] == f'Hand T{t}' and x['Bit']), None)
            if r is None and name:                               # no number set: the one bit of that name
                same = [x for x in rows if x['Bit'] == name and not x['Place'].startswith('ATC')]
                r = same[0] if len(same) == 1 else None
            if r is None:
                skipped.append(f'T{t}' + (f' ({name})' if name else '') + f' {h:.2f} h: no bit has that number')
                continue
        r['Hours'] = '%.2f' % (_hours(r['Hours']) + h)
        parts.append(f'T{t} {r["Bit"]} ({r["Place"]}) +{h:.2f} h')
    if parts:
        save(BITS_PATH, _write_store(lines, rows, ret), sha,
             f'Bit hours: {"; ".join(parts)} ({job[:60]}) (job timer)')
    done.add(job)
    json.dump(sorted(done)[-500:], open(done_path, 'w'))
    return dict(ok=True, added=parts, skipped=skipped)


# ---------------------------------------------------------------- hardware and full-sheet stock
HW_PATH = 'docs/hardware-inventory.md'
COST_HEAD, SHEET_HEAD, HW_HEAD, MOVE_HEAD = '## Costing', '## Full sheets', '## Hardware', '## Movements'
COST_COLS = ['Setting', 'Value', 'Notes']
SHEET_COLS = ['Material', 'Thickness', 'Size', 'On hand', 'Reorder at', 'Price', 'Supplier', 'Updated', 'Notes']
HW_COLS = ['Key', 'Item', 'On hand', 'Unit', 'Reorder at', 'Pack', 'Pack price', 'Supplier', 'Updated', 'Notes']
MOVE_COLS = ['Date', 'Job', 'Item', 'Change', 'Notes']
NOMINAL = {'3/4': 19.05, '5/8': 15.875, '1/2': 12.7, '1/4': 6.35, '1/8': 3.175}
SHEET_MM2 = 1219.0 * 2440.0
SHOP_KEYS = {'glue'}      # shop supplies: covered by the shop supplies percentage, not counted or priced
# Costing table rows: (setting name, cost key, value as written when the row is added, notes)
SETTINGS = [
    ('Scrap allowance', 'scrap', '20 %', 'Added to the sheet area each cabinet uses, for kerfs, edge margins and the scrap that is not kept. Each export shows its real scrap, so set this from those.'),
    ('HST', 'hst', '13 %', 'Ontario, on materials'),
    ('Shop supplies', 'shop', '3 %', 'Of the materials: glue, sandpaper, finish and other small supplies that are not priced one by one'),
    ('Labour rate', 'labour_rate', '20 $/h', 'Full rate for assembly and for work at the machine (loading sheets, tool changes)'),
    ('Labour while the machine cuts', 'machine_labour', '25 %', 'Of the labour rate, for the time the machine runs on its own'),
    ('Machine power', 'kw', '2.5 kW', 'Spindle, steppers and dust collection while cutting'),
    ('Electricity', 'kwh_price', '0.15 $/kWh', 'Ontario, all in'),
    ('Machine wear', 'wear', '1 $/h', 'Bits, spoilboard and upkeep, per hour of cutting'),
    ('Machine time factor', 'time_factor', '1', 'Times the G-code estimate; set it from the Job Timer real times'),
    ('Job setup', 'setup_min', '20 min', 'A job (each export, or each cabinet when priced on its own): home, check the bits in the tool changer, load the files, dry run'),
    ('Sheet handling', 'handling_min', '10 min', 'A sheet: load, square, zero, height map, unload (half for a flipped part)'),
    ('Tool change', 'tool_change_min', '1.5 min', 'Dust shoe off and on'),
    ('Pause', 'pause_min', '3 min', 'Offcut screws'),
    ('Assembly per cabinet', 'asm_cabinet', '1 h', 'Carcass, back and getting it ready to install'),
    ('Assembly per drawer', 'asm_drawer', '0.5 h', 'Box, slides, front and pull'),
    ('Assembly per door', 'asm_door', '0.25 h', 'Hinges, plates, hanging and adjusting'),
    ('Assembly per front', 'asm_front', '0.25 h', 'Doors and drawer fronts made on their own'),
    ('Edge hole by hand', 'edge_hole_min', '0.5 min', 'Each edge pilot drilled at assembly'),
]


def _num(v, default=0.0):
    try:
        return float(str(v).replace('$', '').replace(',', '').replace('%', '').strip())
    except ValueError:
        return default


def _fmt(v):
    v = float(v)
    return str(int(v)) if v == int(v) else f'{v:g}'


def _table(lines, head, cols):
    a, b = _table_span(lines, head)
    return [dict(zip(cols, _cells(l) + [''] * len(cols))) for l in lines[a:b]]


def _put(lines, head, cols, rows):
    a, b = _table_span(lines, head)
    lines[a:b] = ['| ' + ' | '.join(_clean(r.get(c, '')) for c in cols) + ' |' for r in rows]


def hw_parse(text):
    lines = text.split('\n')
    return dict(costing=_table(lines, COST_HEAD, COST_COLS), sheets=_table(lines, SHEET_HEAD, SHEET_COLS),
                hardware=_table(lines, HW_HEAD, HW_COLS), moves=_table(lines, MOVE_HEAD, MOVE_COLS))


def hw_render(text, t):
    lines = text.split('\n')
    _put(lines, COST_HEAD, COST_COLS, t['costing'])
    _put(lines, SHEET_HEAD, SHEET_COLS, t['sheets'])
    _put(lines, HW_HEAD, HW_COLS, t['hardware'])
    _put(lines, MOVE_HEAD, MOVE_COLS, t['moves'])
    return '\n'.join(lines)


def _value(v):
    """'20 %' -> 0.2, '2.5 kW' -> 2.5"""
    m = re.search(r'[-+]?\d*\.?\d+', str(v))
    if not m:
        return None
    x = float(m.group(0))
    return x / 100 if '%' in str(v) else x


def _setting(t, name, default):
    r = next((r for r in t['costing'] if r['Setting'].lower() == name.lower()), None)
    v = _value(r['Value']) if r else None
    return default if v is None else v


def costing(t):
    """{cost key: value} for every setting in the table."""
    out = {}
    for name, key, _, _ in SETTINGS:
        r = next((r for r in t['costing'] if r['Setting'].lower() == name.lower()), None)
        v = _value(r['Value']) if r else None
        if v is not None:
            out[key] = v
    return out


def sheet_key(r):
    return f'{r["Material"].strip().lower()} {r["Thickness"].strip()}'


def prices(t):
    """The prices the cost estimate uses: {sheets, hw, scrap, hst}."""
    return dict(sheets={sheet_key(r): _num(r['Price']) for r in t['sheets'] if _num(r['Price'])},
                hw={r['Key']: dict(pack=int(_num(r['Pack'], 1)) or 1, price=_num(r['Pack price']))
                    for r in t['hardware'] if r['Key']},
                scrap=_setting(t, 'Scrap allowance', 0.20), hst=_setting(t, 'HST', 0.13), costing=costing(t))


def write_prices(path):
    """Refresh the price file the builder's cost estimate reads (CABINET_PRICES). Quiet on failure."""
    try:
        text, _ = fetch(HW_PATH)
        p = prices(hw_parse(text))
        with open(path, 'w', encoding='utf-8') as f:
            json.dump(p, f)
        return p
    except Exception:
        return None


def _to_buy(t):
    out = []
    for kind, rows in (('sheet', t['sheets']), ('hardware', t['hardware'])):
        for r in rows:
            on, at = _num(r['On hand']), _num(r['Reorder at'])
            if at > 0 and on <= at:
                name = f'{r["Material"]} {r["Thickness"]}" sheet' if kind == 'sheet' else r['Item']
                out.append(dict(kind=kind, item=name, on_hand=on, reorder_at=at))
    return out


def hw_state():
    text, sha = fetch(HW_PATH)
    t = hw_parse(text)
    for r in t['hardware']:
        pack = _num(r['Pack'], 1) or 1
        r['each'] = round(_num(r['Pack price']) / pack, 4)
    have = {r['Setting'].lower() for r in t['costing']}
    for name, key, val, note in SETTINGS:              # settings not in the file yet show their defaults
        if name.lower() not in have:
            t['costing'].append({'Setting': name, 'Value': val, 'Notes': note})
    return dict(t, scrap=_setting(t, 'Scrap allowance', 0.20), hst=_setting(t, 'HST', 0.13), to_buy=_to_buy(t),
                writable=bool(token()), url=f'https://github.com/{REPO}/blob/{BRANCH}/{HW_PATH}')


def _find(t, d):
    if d.get('kind') == 'sheet':
        r = next((r for r in t['sheets'] if sheet_key(r) == d['key'].lower()), None)
    else:
        r = next((r for r in t['hardware'] if r['Key'] == d['key']), None)
    if r is None:
        raise KeyError(f'{d["key"]} is not on the list (it may have just been changed elsewhere).')
    return r


def hw_change(d):
    """action: set (fields), receive (qty, pack_price), count (on_hand), add, delete, setting (name, value)."""
    text, sha = fetch(HW_PATH, fresh=True)
    t = hw_parse(text)
    today = datetime.date.today().isoformat()
    a = d.get('action')
    if a == 'setting':
        r = next((r for r in t['costing'] if r['Setting'].lower() == d['name'].lower()), None)
        if r is None:
            spec = next((x for x in SETTINGS if x[0].lower() == d['name'].lower()), None)
            if spec is None:
                raise KeyError(f'no setting {d["name"]}')
            r = {'Setting': spec[0], 'Value': spec[2], 'Notes': spec[3]}
            t['costing'].append(r)
        v = _num(d['value'], -1)
        if v < 0 or ('%' in r['Value'] and v > 100):
            raise KeyError('Give a number of 0 or more' + (' (a percentage up to 100).' if '%' in r['Value'] else '.'))
        r['Value'] = re.sub(r'[-+]?\d*\.?\d+', _fmt(v), r['Value'], count=1)
        msg = f'Costing: {r["Setting"]} {r["Value"]}'
    elif a == 'add':
        if d.get('kind') == 'sheet':
            if any(sheet_key(r) == f'{d["material"].lower()} {d["thickness"]}' for r in t['sheets']):
                raise KeyError('That sheet is already on the list.')
            t['sheets'].append({'Material': d['material'], 'Thickness': d['thickness'], 'Size': d.get('size') or '4 x 8',
                                'On hand': '0', 'Reorder at': '0', 'Price': f'{_num(d.get("price")):.2f}',
                                'Supplier': d.get('supplier', ''), 'Updated': today, 'Notes': d.get('notes', '')})
            msg = f'Stock: add {d["material"]} {d["thickness"]} sheets'
        else:
            key = re.sub(r'[^a-z0-9_]+', '_', (d.get('key') or d['item']).lower()).strip('_')[:30]
            if any(r['Key'] == key for r in t['hardware']):
                raise KeyError(f'{key} is already on the list.')
            t['hardware'].append({'Key': key, 'Item': d['item'], 'On hand': '0', 'Unit': d.get('unit', 'each'),
                                  'Reorder at': '0', 'Pack': _fmt(_num(d.get('pack'), 1) or 1),
                                  'Pack price': f'{_num(d.get("pack_price")):.2f}', 'Supplier': d.get('supplier', ''),
                                  'Updated': today, 'Notes': d.get('notes', '')})
            msg = f'Stock: add {d["item"]}'
    else:
        r = _find(t, d)
        name = f'{r["Material"]} {r["Thickness"]} sheet' if d.get('kind') == 'sheet' else r['Item']
        if a == 'set':
            price_col = 'Price' if d.get('kind') == 'sheet' else 'Pack price'
            for k in ('Reorder at', 'Pack', 'Unit', 'Supplier', 'Notes', 'Item', 'Size'):
                if k in d and k in r:
                    r[k] = _fmt(_num(d[k])) if k in ('Reorder at', 'Pack') else str(d[k])
            if price_col in d:
                r[price_col] = f'{_num(d[price_col]):.2f}'
                r['Updated'] = today
            msg = f'Stock: edit {name}'
        elif a in ('receive', 'count'):
            old = _num(r['On hand'])
            new = old + _num(d['qty']) if a == 'receive' else _num(d['qty'])
            r['On hand'] = _fmt(new)
            if a == 'receive' and d.get('price'):
                col = 'Price' if d.get('kind') == 'sheet' else 'Pack price'
                r[col] = f'{_num(d["price"]):.2f}'
                r['Updated'] = today
            t['moves'].append({'Date': today, 'Job': '', 'Item': name, 'Change': f'{new - old:+g}',
                               'Notes': 'received' + (f' at ${_num(d["price"]):.2f}' if d.get('price') else '')
                               if a == 'receive' else f'counted: {_fmt(new)}'})
            msg = f'Stock: {name} {"received " + _fmt(_num(d["qty"])) if a == "receive" else "counted " + _fmt(new)}'
        elif a == 'delete':
            (t['sheets'] if d.get('kind') == 'sheet' else t['hardware']).remove(r)
            msg = f'Stock: remove {name}'
        else:
            raise KeyError(f'unknown action {a}')
    save(HW_PATH, hw_render(text, t), sha, msg + ' (Cabinet Builder web app)')
    return hw_state()


# ---------------------------------------------------------------- what an export needs
def _nominal(mm):
    return min(NOMINAL, key=lambda k: abs(NOMINAL[k] - float(mm)))


def _export_needs(folder):
    """(hardware {key: [item, qty]}, sheets {'material nom': count}, scrap facts) from an export folder."""
    hw = {}
    for fn in sorted(os.listdir(folder)):
        if not fn.endswith('.csv') or fn.endswith(' - cost.csv') or fn in ('cutlist.csv', 'offcuts.csv'):
            continue
        rows = list(csv.reader(open(os.path.join(folder, fn), newline='', encoding='utf-8')))
        if len(rows) < 2 or 'Catalog key' not in rows[1]:
            continue
        ki = rows[1].index('Catalog key')
        for r in rows[2:]:
            if not r or not r[0].strip() or ki >= len(r) or not r[ki]:
                continue
            q = _num(r[0], 0)
            if q and r[ki] not in SHOP_KEYS:
                hw.setdefault(r[ki], [r[1], 0])[1] += q
    sheets, parts_mm2, off_mm2, n_sheets = {}, 0.0, 0.0, 0
    summ = os.path.join(folder, 'summary.txt')
    if os.path.isfile(summ):
        for m in re.finditer(r'^([\d.]+) mm (\w+): \d+ parts on (\d+) sheet', open(summ).read(), re.M):
            nom = _nominal(m.group(1))
            k = 'hardboard 1/8' if nom == '1/8' else f'{m.group(2).lower()} {nom}'
            sheets[k] = sheets.get(k, 0) + int(m.group(3))
            n_sheets += int(m.group(3))
    cl = os.path.join(folder, 'cutlist.csv')
    if os.path.isfile(cl):
        for r in csv.DictReader(open(cl, newline='')):
            parts_mm2 += _num(r['Width mm']) * _num(r['Length mm'])
    oc = os.path.join(folder, 'offcuts.csv')
    if os.path.isfile(oc):
        for r in csv.DictReader(open(oc, newline='')):
            off_mm2 += _num(r['Width mm']) * _num(r['Length mm'])
    total = n_sheets * SHEET_MM2
    scrap = dict(sheets=n_sheets, parts=round(parts_mm2 / total, 3) if total else 0,
                 offcuts=round(off_mm2 / total, 3) if total else 0,
                 scrap=round(1 - (parts_mm2 + off_mm2) / total, 3) if total else 0)
    return hw, sheets, scrap


FUSION = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), 'Fusion')


def _load(path, name):
    import importlib.util
    spec = importlib.util.spec_from_file_location(name, os.path.join(FUSION, path))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def _job_labour(folder, sheets, cset):
    """Machine time, machine and labour cost for an export, from its G-code and cut list."""
    cc = _load('CabinetTools/cabinet_cost.py', 'inv_cost')
    nt = _load('CabinetExport/nc_time.py', 'inv_nc_time')
    c = dict(cc.COSTING, **{k: v for k, v in cset.items() if k in cc.COSTING})
    files = sorted(os.listdir(folder))
    ncs = [os.path.join(folder, f) for f in files if f.endswith('.nc')]
    raw, holes = [], 0
    cl = os.path.join(folder, 'cutlist.csv')
    if os.path.isfile(cl):
        for r in csv.DictReader(open(cl, newline='')):
            raw.append(r['Part'])
            holes += int(_num(r.get('Edge holes by hand', 0)))
    batch = bool(raw) and all(re.match(r'^[A-Z] ', n) for n in raw)     # batch exports prefix the cabinet letter
    names = [n[2:] for n in raw] if batch else raw
    cabinets = {n[0] for n in raw} if batch else None
    info = dict(edge_holes=holes, sheets=sheets, flips=len([f for f in files if f.startswith('flip_') and f.endswith('.nc')]),
                drawers=sum(1 for n in names if re.search(r'(^|\s)D\d+ Bottom$', n)),
                doors=sum(1 for n in names if 'Door' in n and not re.search(r'(^|\s)D\d+ Door', n)),
                fronts=len({n for n in names if re.match(r'F\d+ ', n)}), carcass=True)
    summ = os.path.join(folder, 'summary.txt')
    standard = os.path.isfile(summ) and open(summ).read().startswith('Standard sheet')
    if standard:                      # each standard flip file is run twice (two sides of each hand)
        info['flips'] *= 2
    if ncs:
        t = nt.estimate(ncs + ([f for f in ncs if os.path.basename(f).startswith('flip_')] if standard else []))
        tc = t['tool_changes']
        if not tc:                    # full-width files: one file per bit, the bit changed by hand between them
            groups = {}
            for f in ncs:
                g = re.sub(r'_T\d+', '', os.path.basename(f))
                groups[g] = groups.get(g, 0) + 1
            tc = sum(n - 1 for n in groups.values())
        info.update(cut=t['cut'] + t['dwell'], tool_changes=tc, pauses=t['pauses'])
    else:
        info.update(cut=None)
    if standard:
        info.update(carcass=False, drawers=0, doors=0, fronts=0, edge_holes=0)   # parts for the shelf: no assembly
    lb = cc.labour(info, c)
    if info['carcass'] and not any(re.search(r'Side|Bottom$|Back', n) for n in names):
        lb['assembly'] -= c['asm_cabinet'] * c['labour_rate']
        lb['assembly_h'] -= c['asm_cabinet']
    n_cab = len(cabinets) if cabinets else 1
    if n_cab > 1:                                  # a batch: carcass assembly once per cabinet
        lb['assembly_h'] += (n_cab - 1) * c['asm_cabinet']
        lb['assembly'] += (n_cab - 1) * c['asm_cabinet'] * c['labour_rate']
    lb = {k: round(v, 2) for k, v in lb.items()}
    lb.update(has_gcode=bool(ncs), rate=c['labour_rate'], machine_share=c['machine_labour'], shop=c['shop'])
    return lb


def _folder(exports_dir, name):
    folder = os.path.normpath(os.path.join(exports_dir, name))
    if os.path.dirname(folder) != os.path.normpath(exports_dir) or not os.path.isdir(folder):
        raise KeyError('no such export')
    return folder


def check(exports_dir, name):
    """Stock check for an export: what it needs, what is on hand, what is short, and what it costs."""
    hw, sheets, scrap = _export_needs(_folder(exports_dir, name))
    text, _ = fetch(HW_PATH)
    t = hw_parse(text)
    built = any(m['Job'] == name and m['Notes'].startswith('built') for m in t['moves'])
    rows = []
    for k, n in sorted(sheets.items()):
        r = next((r for r in t['sheets'] if sheet_key(r) == k), None)
        on = _num(r['On hand']) if r else 0
        price = _num(r['Price']) if r else 0
        rows.append(dict(kind='sheet', key=k, item=(f'{r["Material"]} {r["Thickness"]}" sheet' if r else f'{k} sheet'),
                         need=n, on_hand=on, short=max(0, n - on), each=price, cost=round(n * price, 2),
                         listed=r is not None))
    for k, (item, n) in sorted(hw.items(), key=lambda kv: kv[1][0]):
        r = next((r for r in t['hardware'] if r['Key'] == k), None)
        on = _num(r['On hand']) if r else 0
        each = _num(r['Pack price']) / (_num(r['Pack'], 1) or 1) if r else 0
        n = round(n, 2)
        rows.append(dict(kind='hardware', key=k, item=r['Item'] if r else item, unit=r['Unit'] if r else '',
                         need=n, on_hand=on, short=max(0, n - on), each=round(each, 4), cost=round(n * each, 2),
                         listed=r is not None))
    sheet_cost = sum(x['cost'] for x in rows if x['kind'] == 'sheet')
    cset = costing(t)
    try:
        lb = _job_labour(_folder(exports_dir, name), scrap['sheets'], cset)
    except Exception as e:
        lb = dict(error=str(e))
    offcut_value = sheet_cost * scrap['offcuts']          # sheet money that stays on the shelf as offcuts
    return dict(folder=name, rows=rows, built=built, scrap=scrap, allowance=_setting(t, 'Scrap allowance', 0.20),
                labour=lb, hst=_setting(t, 'HST', 0.13), sheet_cost=round(sheet_cost, 2), offcut_value=round(offcut_value, 2), hw_cost=round(sum(x['cost'] for x in rows if x['kind'] == 'hardware'), 2),
                short=[x for x in rows if x['short'] and x['listed']], unlisted=[x['item'] for x in rows if not x['listed']])


def built(exports_dir, name, sheets_used=None):
    """Take an export's hardware and full sheets off the stock and log it. sheets_used: {key: count} if the
    job used offcuts and fewer full sheets than the layout."""
    c = check(exports_dir, name)
    if c['built']:
        raise KeyError('That export is already marked as built.')
    text, sha = fetch(HW_PATH, fresh=True)
    t = hw_parse(text)
    today = datetime.date.today().isoformat()
    took = []
    for x in c['rows']:
        if not x['listed']:
            continue
        n = x['need'] if x['kind'] == 'hardware' else _num((sheets_used or {}).get(x['key'], x['need']))
        if not n:
            continue
        r = next(r for r in (t['sheets'] if x['kind'] == 'sheet' else t['hardware'])
                 if (sheet_key(r) if x['kind'] == 'sheet' else r['Key']) == x['key'])
        r['On hand'] = _fmt(_num(r['On hand']) - n)
        t['moves'].append({'Date': today, 'Job': name, 'Item': x['item'], 'Change': f'-{_fmt(n)}',
                           'Notes': 'built' + (' (now below zero: count it)' if _num(r['On hand']) < 0 else '')})
        took.append(x['item'])
    if not took:
        raise KeyError('Nothing on the list to take off.')
    save(HW_PATH, hw_render(text, t), sha, f'Stock: built {name} (Cabinet Builder web app)')
    return check(exports_dir, name)
