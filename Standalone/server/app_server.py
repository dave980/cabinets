"""
Cabinet Builder web server: the stand-alone builder in a browser, for Unraid.

Standard library only. Runs the same engine as the laptop window
(Standalone/cabinet_app.py), so parts, costs, DXFs and G-code are identical.

Settings (environment variables):
  PORT       8077
  DATA_DIR   /data      batch, last settings, parts lists (persisted)
  EXPORT_DIR /exports   export folders (an Unraid share)
  FLUIDNC    192.168.0.23   router address for "Send to router" (blank = off)

API (JSON):
  GET  /api/schema            the settings list (from cabinet_front.py)
  POST /api/standard          standard sizes for a type
  POST /api/check             problems with a set of values
  POST /api/build             build one cabinet: summary, cost, 3D shapes; adds it to the batch
  GET  /api/batch             the batch;  DELETE /api/batch/<id>
  POST /api/export            export batch items: DXFs, cut list, optional G-code
  GET  /api/exports           export folders;  GET /exports/<folder>.zip, /exports/<folder>/<file>
  POST /api/send              upload .nc files of an export to the router's SD card
"""
import io
import json
import os
import re
import sys
import threading
import time
import traceback
import urllib.parse
import urllib.request
import uuid
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
STANDALONE = os.path.dirname(HERE)
DATA = os.environ.get('DATA_DIR', '/data')
EXPORTS = os.environ.get('EXPORT_DIR', '/exports')
FLUIDNC = os.environ.get('FLUIDNC', '192.168.0.23').strip()
PORT = int(os.environ.get('PORT', '8077'))
PUID, PGID = int(os.environ.get('PUID', '99')), int(os.environ.get('PGID', '100'))   # Unraid nobody:users
os.umask(0o002)
os.makedirs(DATA, exist_ok=True)
os.makedirs(EXPORTS, exist_ok=True)
os.environ['HOME'] = DATA            # parts lists and last settings land in /data

sys.path.insert(0, STANDALONE)
sys.path.insert(0, HERE)
import cabinet_app as A    # noqa: E402
import inventory as INV    # noqa: E402

PRICES = os.path.join(DATA, 'prices.json')   # stock-inventory prices for the cost estimate
os.environ['CABINET_PRICES'] = PRICES
_prices_at = [0.0]


def _refresh_prices(force=False):
    """Pull the prices and scrap allowance from the stock inventory, at most once a minute."""
    if force or time.time() - _prices_at[0] > 60:
        _prices_at[0] = time.time()
        INV.write_prices(PRICES)

LOCK = threading.Lock()               # the Fusion stand-in is one shared application
F = A.front()
BATCH_FILE = os.path.join(DATA, 'batch.json')
batch = {}                            # id -> Built


def _save_batch():
    with open(BATCH_FILE, 'w') as f:
        json.dump([{'id': k, 'values': b.values} for k, b in batch.items()], f)


def _load_batch():
    try:
        items = json.load(open(BATCH_FILE))
    except (OSError, ValueError):
        return
    for it in items:
        try:
            with LOCK:
                b = A.build(it['values'])
                b.overlaps = A.interference(b)
            batch[it['id']] = b
        except Exception:
            traceback.print_exc()


def _built_json(k, b, shapes=True):
    m = re.search(r'CABINET COST: \$([\d,]+\.\d\d)', b.summary)
    out = dict(id=k, label=b.label, values=b.values, cost=float(m.group(1).replace(',', '')) if m else None,
               overlaps=[[x, y, round(c, 2)] for x, y, c in getattr(b, 'overlaps', [])], notes=b.notes,
               summary=b.summary, parts=len(b.parts))
    if shapes:
        out['shapes'] = [[name, kind, [[[round(c, 2) for c in p] for p in face] for face in faces]]
                         for name, kind, faces in A.boxes(b)]
    return out


def schema():
    return dict(types=F.TYPES, corners=F.CORNERS, cabinets=F.CABINETS, groups=F.GROUPS,
                fields=[dict(id=f[0], label=f[1], kind=f[2], types=f[3], tip=f[4]) for f in F.FIELDS],
                defaults=F.DEFAULTS, chest_layout=F.CHEST_LAYOUT, last=F._last(), fluidnc=FLUIDNC)


def _own(path):
    """Hand files to nobody:users so they can be changed over the network share."""
    if os.getuid() != 0:
        return
    for root, dirs, files in os.walk(path):
        for n in [root] + [os.path.join(root, f) for f in files]:
            try:
                os.chown(n, PUID, PGID)
            except OSError:
                pass


def _clean_job(j):
    return re.sub(r'[^A-Za-z0-9 ._:/-]+', '_', str(j))[:120] or 'job'


def _export_list():
    out = []
    for d in sorted(os.listdir(EXPORTS), key=lambda n: -os.path.getmtime(os.path.join(EXPORTS, n))):
        p = os.path.join(EXPORTS, d)
        if os.path.isdir(p):
            files = sorted(os.listdir(p))
            out.append(dict(folder=d, files=files, nc=[f for f in files if f.endswith('.nc')],
                            offcuts='offcuts.csv' in files))
    return out[:30]


# ---------------------------------------------------------------- router upload (FluidNC SD card)
def _multipart(fields, fname, data):
    b = '----cab' + uuid.uuid4().hex
    body = io.BytesIO()
    for k, v in fields.items():
        body.write(f'--{b}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode())
    body.write(f'--{b}\r\nContent-Disposition: form-data; name="myfile[]"; filename="{fname}"\r\n'
               f'Content-Type: application/octet-stream\r\n\r\n'.encode())
    body.write(data)
    body.write(f'\r\n--{b}--\r\n'.encode())
    return b, body.getvalue()


NOPROXY = urllib.request.build_opener(urllib.request.ProxyHandler({}))   # the router is on the LAN


def _fluid(path, data=None, ctype=None, timeout=60):
    req = urllib.request.Request(f'http://{FLUIDNC}{path}', data=data)
    if ctype:
        req.add_header('Content-Type', ctype)
    with NOPROXY.open(req, timeout=timeout) as r:
        return json.loads(r.read().decode('utf-8', 'replace') or '{}')


def send_to_router(folder, files):
    """Upload files to the router's SD card under /cabinets/<folder>/. Names get spaces replaced."""
    if not FLUIDNC:
        raise ValueError('No router address set (FLUIDNC).')
    sub = re.sub(r'[^A-Za-z0-9._-]+', '_', folder)[:40]
    q = urllib.parse.quote
    _fluid(f'/upload?path=/&action=createdir&filename=cabinets')
    _fluid(f'/upload?path={q("/cabinets/")}&action=createdir&filename={q(sub)}')
    sent = []
    for fn in files:
        src = os.path.join(EXPORTS, folder, fn)
        if not (fn.endswith('.nc') and os.path.isfile(src)):
            continue
        name = re.sub(r'[^A-Za-z0-9._-]+', '_', fn)
        data = open(src, 'rb').read()
        dest = f'/cabinets/{sub}/'
        b, body = _multipart({'path': dest, f'{dest}{name}S': str(len(data))}, f'{dest}{name}', data)
        res = _fluid(f'/upload?path={q(dest)}', body, f'multipart/form-data; boundary={b}', timeout=300)
        names = [x.get('name') for x in res.get('files', [])]
        if name not in names:
            raise RuntimeError(f'{name}: the router did not list it after upload ({res.get("status")})')
        sent.append(name)
    return f'/cabinets/{sub}/', sent



# ---------------------------------------------------------------- HTTP
class Handler(BaseHTTPRequestHandler):
    server_version = 'CabinetBuilder/1'

    def log_message(self, fmt, *args):
        sys.stderr.write('%s %s\n' % (time.strftime('%H:%M:%S'), fmt % args))

    def _send(self, code, body, ctype='application/json', extra=None):
        if isinstance(body, (dict, list)):
            body = json.dumps(body).encode()
        elif isinstance(body, str):
            body = body.encode()
        self.send_response(code)
        self.send_header('Content-Type', ctype)
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'no-store')
        self.send_header('Access-Control-Allow-Origin', '*')
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def _json(self):
        n = int(self.headers.get('Content-Length') or 0)
        return json.loads(self.rfile.read(n) or b'{}')

    def _err(self, e, code=400):
        msg = e.args[0] if isinstance(e, KeyError) and e.args else str(e)
        self._send(code, {'error': msg, 'trace': traceback.format_exc()[-1500:]})

    def do_GET(self):
        p = urllib.parse.unquote(self.path.split('?')[0])
        try:
            if p in ('/', '/index.html'):
                return self._send(200, open(os.path.join(HERE, 'static', 'index.html'), 'rb').read(),
                                  'text/html; charset=utf-8')
            if p.startswith('/static/'):
                fn = os.path.normpath(os.path.join(HERE, p.lstrip('/')))
                if fn.startswith(os.path.join(HERE, 'static')) and os.path.isfile(fn):
                    ct = {'.png': 'image/png', '.json': 'application/json', '.js': 'text/javascript'}.get(
                        os.path.splitext(fn)[1], 'application/octet-stream')
                    return self._send(200, open(fn, 'rb').read(), ct)
            if p == '/api/schema':
                return self._send(200, schema())
            if p == '/api/batch':
                return self._send(200, [_built_json(k, b, shapes=False) for k, b in batch.items()])
            if p.startswith('/api/batch/'):
                k = p.rsplit('/', 1)[1]
                return self._send(200, _built_json(k, batch[k]))
            if p == '/api/exports':
                return self._send(200, _export_list())
            if p == '/api/sheetgoods':
                return self._send(200, INV.state())
            if p == '/api/stock':
                return self._send(200, INV.hw_state())
            if p == '/api/bits':
                return self._send(200, INV.bits())
            if p == '/api/storage':
                return self._send(200, INV.storage_state())
            if p.startswith('/exports/'):
                rest = p[len('/exports/'):]
                if rest.endswith('.zip') and '/' not in rest:
                    folder = os.path.join(EXPORTS, rest[:-4])
                    if not os.path.isdir(folder):
                        return self._send(404, {'error': 'no such export'})
                    buf = io.BytesIO()
                    with zipfile.ZipFile(buf, 'w', zipfile.ZIP_DEFLATED) as z:
                        for fn in sorted(os.listdir(folder)):
                            z.write(os.path.join(folder, fn), fn)
                    return self._send(200, buf.getvalue(), 'application/zip',
                                      {'Content-Disposition': f'attachment; filename="{rest}"'})
                fn = os.path.normpath(os.path.join(EXPORTS, rest))
                if fn.startswith(EXPORTS) and os.path.isfile(fn):
                    ct = {'.pdf': 'application/pdf', '.png': 'image/png'}.get(os.path.splitext(fn)[1].lower(),
                                                                               'text/plain; charset=utf-8')
                    return self._send(200, open(fn, 'rb').read(), ct)
            return self._send(404, {'error': 'not found'})
        except Exception as e:
            self._err(e, 500)

    def do_OPTIONS(self):
        self.send_response(204)
        self.send_header('Access-Control-Allow-Origin', '*')
        self.send_header('Access-Control-Allow-Methods', 'GET, POST, DELETE')
        self.send_header('Access-Control-Allow-Headers', 'Content-Type')
        self.end_headers()

    def do_DELETE(self):
        p = urllib.parse.unquote(self.path.split('?')[0])
        if p.startswith('/api/exports/'):
            name = p[len('/api/exports/'):]
            folder = os.path.normpath(os.path.join(EXPORTS, name))
            if '/' in name or not name or os.path.dirname(folder) != os.path.normpath(EXPORTS) \
                    or not os.path.isdir(folder):
                return self._send(404, {'error': 'no such export'})
            import shutil
            shutil.rmtree(folder)
            return self._send(200, {'ok': True})
        if p.startswith('/api/batch/'):
            batch.pop(p.rsplit('/', 1)[1], None)
            _save_batch()
            return self._send(200, {'ok': True})
        self._send(404, {'error': 'not found'})

    def do_POST(self):
        p = self.path.split('?')[0]
        try:
            d = self._json()
            if p == '/api/standard':
                return self._send(200, F.standard_sizes(d['type'], d.get('kind', 'base'), d.get('top', True)))
            if p == '/api/check':
                return self._send(200, {'problems': A.problems(d)})
            if p == '/api/build':
                _refresh_prices()
                bad = A.problems(d)
                if bad:
                    return self._send(400, {'error': '\n'.join(bad)})
                with LOCK:
                    b = A.build(d)
                    b.overlaps = A.interference(b)
                k = uuid.uuid4().hex[:8]
                batch[k] = b
                F._save_last(dict(F.DEFAULTS, **d))
                _save_batch()
                return self._send(200, _built_json(k, b))
            if p == '/api/export':
                items = [batch[k] for k in d.get('ids', []) if k in batch] or list(batch.values())
                if not items:
                    return self._send(400, {'error': 'Build a cabinet first.'})
                g = d.get('gcode')
                if g is not None:
                    g = dict(heightmap=g.get('heightmap', True), csk=g.get('csk', True),
                             hx=float(g.get('hx', -25.8)), tabs=g.get('tabs', 'small'),
                             thick={round(float(a), 1): float(v) for a, v in (g.get('thick') or {}).items()})
                import datetime
                jobs = {b.values.get('job') for b in items if b.values.get('job')}
                stem = jobs.pop() if len(jobs) == 1 else (items[0].label if len(items) == 1 else f'Batch of {len(items)}')
                stem = re.sub(r'[^A-Za-z0-9 ._-]+', '_', stem).strip()
                out = os.path.join(EXPORTS, f'{stem} {datetime.datetime.now():%Y-%m-%d %H%M}')
                with LOCK:
                    folder, msg = A.export(items, d.get('mode', 'rip'), out_dir=out, gcode=g)
                    # parts and cost lists for these cabinets go in the folder too
                    hw = os.path.join(DATA, 'Documents', 'Cabinet Hardware Lists')
                    for b in items:
                        for m in re.finditer(r'(/[^\n]*?\.csv)', b.summary):
                            src = m.group(1).strip()
                            for f in (src, src[:-4] + ' - cost.csv'):
                                if os.path.isfile(f) and f.startswith(hw):
                                    with open(f, 'rb') as s, open(os.path.join(folder, os.path.basename(f)), 'wb') as t:
                                        t.write(s.read())
                _own(folder)
                name = os.path.basename(folder)
                return self._send(200, {'folder': name, 'summary': msg, 'files': sorted(os.listdir(folder))})
            if p == '/api/standard_sheet':
                import datetime
                g = d.get('gcode') or {}
                g = dict(heightmap=g.get('heightmap', True), csk=g.get('csk', True), tabs=g.get('tabs', 'small'),
                         thick={round(float(a), 1): float(v) for a, v in (g.get('thick') or {}).items()})
                w = float(d.get('width', 24))
                out = os.path.join(EXPORTS, f'Standard sheet {w:g} in {datetime.datetime.now():%Y-%m-%d %H%M}')
                with LOCK:
                    folder, msg = A.standard_sheet(w, out, g)
                _own(folder)
                return self._send(200, {'folder': os.path.basename(folder), 'summary': msg,
                                        'files': sorted(os.listdir(folder))})
            if p == '/api/storage':
                return self._send(200, INV.storage_change(d))
            if p == '/api/bitspecs':
                return self._send(200, INV.add_bit(d))
            if p == '/api/bithours':
                return self._send(200, INV.add_hours(_clean_job(d.get('job', '')), d.get('bits') or [],
                                                      os.path.join(DATA, 'bithours_done.json')))
            if p == '/api/sheetgoods':
                return self._send(200, INV.change(d.pop('action'), d, EXPORTS))
            if p == '/api/stock':
                r = INV.hw_change(d)
                _refresh_prices(force=True)
                return self._send(200, r)
            if p == '/api/stockcheck':
                return self._send(200, INV.check(EXPORTS, d['folder']))
            if p == '/api/built':
                return self._send(200, INV.built(EXPORTS, d['folder'], d.get('sheets')))
            if p == '/api/send':
                dest, sent = send_to_router(d['folder'], d.get('files') or [])
                return self._send(200, {'dest': dest, 'sent': sent})
            self._send(404, {'error': 'not found'})
        except Exception as e:
            self._err(e)


def main():
    threading.Thread(target=_load_batch, daemon=True).start()
    threading.Thread(target=_refresh_prices, kwargs=dict(force=True), daemon=True).start()
    srv = ThreadingHTTPServer(('0.0.0.0', PORT), Handler)
    print(f'Cabinet Builder on port {PORT}, exports in {EXPORTS}, router {FLUIDNC or "off"}', flush=True)
    srv.serve_forever()


if __name__ == '__main__':
    main()
