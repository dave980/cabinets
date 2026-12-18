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
