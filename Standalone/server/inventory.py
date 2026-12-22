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
