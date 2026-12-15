"""
Cabinet Builder: the stand-alone window. No Fusion needed.

Pick a cabinet, fill in the list, press Build. You get the summary, cost and
parts list, a 3D view to check it, and an overlap check. Every cabinet you
build goes on the Batch tab; export one or several together for the CNC
(DXF sheets and cut list for VCarve, in Documents/Cabinet CNC).

Start it with "Cabinet Builder.bat" in this folder.
"""
import math
import os
import re
import sys
import traceback
import tkinter as tk
from tkinter import ttk, messagebox

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import cabinet_app as A          # noqa: E402
from adsk.fusion import Expr     # noqa: E402

COLOURS = {'carcass': '#d8b47a', 'box': '#f0dcae', 'front': '#a8743c', 'thin': '#c9c2b4'}
BOX_RE = re.compile(r'^[A-Z]+\d+ (Left|Right|Front|Back|Bottom)$')


def kind_of(name, faces):
    if BOX_RE.match(name):
        return 'box'
    low = name.lower()
    if ('door' in low or 'blind panel' in low or low.endswith(' front')) and 'rail' not in low:
        return 'front'
    if low == 'back' or low.startswith('back '):
        return 'thin'
    return 'carcass'


def parse_len(text):
    """Inches from what was typed: 24, 24.5, 600 mm, 2 ft. None if unreadable."""
    try:
        v, k = Expr({}).evaluate(str(text).strip())
    except Exception:
        return None
    return v / 2.54 if k == 'L' else v


class View3D(tk.Canvas):
    def __init__(self, master):
        super().__init__(master, background='#f7f7f4', highlightthickness=0)
        self.faces = self.bodies = []
        self.yaw, self.pitch, self.zoom = math.radians(-35), math.radians(25), 1.0
        self.bind('<Configure>', lambda e: self.draw())
        self.bind('<ButtonPress-1>', self._press)
        self.bind('<B1-Motion>', self._drag)
        self.bind('<MouseWheel>', self._wheel)
        self.bind('<Button-4>', lambda e: self._zoom(1.1))
        self.bind('<Button-5>', lambda e: self._zoom(1 / 1.1))
        self._last = None

    def set_parts(self, parts):
        self.bodies = []
        for name, kind, faces in parts:
            pts = [p for f in faces for p in f]
            lo = tuple(min(p[n] for p in pts) for n in range(3))
            hi = tuple(max(p[n] for p in pts) for n in range(3))
            self.bodies.append((faces, COLOURS[kind], lo, hi, name))
        self.faces = self.bodies
        self.draw()

    def _press(self, e):
        self._last = (e.x, e.y)

    def _drag(self, e):
        if self._last:
            self.yaw += (e.x - self._last[0]) * 0.01
            self.pitch = max(-1.5, min(1.5, self.pitch + (e.y - self._last[1]) * 0.01))
        self._last = (e.x, e.y)
        self.draw()

    def _wheel(self, e):
        self._zoom(1.1 if e.delta > 0 else 1 / 1.1)

    def _zoom(self, f):
        self.zoom *= f
        self.draw()

    def draw(self):
        self.delete('all')
        if not self.faces:
            self.create_text(20, 20, anchor='nw', text='Build a cabinet to see it here.', fill='#777')
            return
        cy, sy = math.cos(self.yaw), math.sin(self.yaw)
        cp, sp = math.cos(self.pitch), math.sin(self.pitch)

        def proj(p):
            x, y, z = p
            x1, y1 = x * cy - y * sy, x * sy + y * cy          # turn about the vertical
            return x1, z * cp + y1 * sp, y1 * cp - z * sp      # screen x, screen up, depth (away)

        cam = (-cp * sy, -cp * cy, sp)             # from the model towards the viewer
        items = []
        allp = []
        for faces, col, lo, hi, _nm in self.bodies:
            fs = []
            for pts in faces:
                q = [proj(p) for p in pts]
                allp += q
                fs.append(q)
            xs_ = [p[0] for f in fs for p in f]
            ys_ = [p[1] for f in fs for p in f]
            depth = sum(p[2] for f in fs for p in f) / sum(len(f) for f in fs)
            items.append((fs, col, lo, hi, (min(xs_), min(ys_), max(xs_), max(ys_)), depth))
        xs, ys = [p[0] for p in allp], [p[1] for p in allp]
        w, h = max(self.winfo_width(), 50), max(self.winfo_height(), 50)
        span = max(max(xs) - min(xs), max(ys) - min(ys), 1.0)
        s = 0.85 * min(w, h) / span * self.zoom
        mx, my = (max(xs) + min(xs)) / 2, (max(ys) + min(ys)) / 2

        # draw order: a part behind another (on the far side of a plane between them) goes first
        n = len(items)
        after = [set() for _ in range(n)]          # after[i]: parts drawn after i
        for i in range(n):
            for j in range(i + 1, n):
                a2, b2 = items[i][4], items[j][4]
                if a2[2] < b2[0] or b2[2] < a2[0] or a2[3] < b2[1] or b2[3] < a2[1]:
                    continue
                li, hi_, lj, hj = items[i][2], items[i][3], items[j][2], items[j][3]
                for ax in range(3):
                    if hi_[ax] <= lj[ax] + 1e-3 and abs(cam[ax]) > 1e-6:      # i below j on this axis
                        (after[i] if cam[ax] > 0 else after[j]).add(j if cam[ax] > 0 else i)
                        break
                    if hj[ax] <= li[ax] + 1e-3 and abs(cam[ax]) > 1e-6:
                        (after[j] if cam[ax] > 0 else after[i]).add(i if cam[ax] > 0 else j)
                        break
        indeg = [0] * n
        for i in range(n):
            for j in after[i]:
                indeg[j] += 1
        self.loops = 0
        order, ready = [], sorted(range(n), key=lambda i: -items[i][5])
        ready = [i for i in ready if indeg[i] == 0]
        done = set()
        while len(order) < n:
            if not ready:            # a loop (parts that interlock): break it at the part with fewest waiting
                rest = [i for i in range(n) if i not in done]
                ready = [min(rest, key=lambda i: (indeg[i], -items[i][5]))]
                self.loops += 1
            i = ready.pop(0)
            if i in done:
                continue
            done.add(i)
            order.append(i)
            for j in after[i]:
                indeg[j] -= 1
                if indeg[j] == 0 and j not in done:
                    ready.append(j)
            ready.sort(key=lambda k: -items[k][5])

        self.last_order = [self.bodies[i][4] for i in order]
        light = (0.3, 0.8, -0.5)
        for i in order:
            fs, col = items[i][0], items[i][1]
            for q in sorted(fs, key=lambda f: -sum(p[2] for p in f) / len(f)):
                pts2 = []
                for x, y, _ in q:
                    pts2 += [w / 2 + (x - mx) * s, h / 2 - (y - my) * s]
                if len(q) >= 3:
                    ax_, ay, az = (q[1][k] - q[0][k] for k in range(3))
                    bx, by, bz = (q[2][k] - q[0][k] for k in range(3))
                    nv = (ay * bz - az * by, az * bx - ax_ * bz, ax_ * by - ay * bx)
                    ln = math.sqrt(sum(c * c for c in nv)) or 1
                    f = 0.6 + 0.4 * abs(sum(nv[k] * light[k] for k in range(3)) / ln)
                else:
                    f = 1
                r, g, b = (int(col[k:k + 2], 16) for k in (1, 3, 5))
                fill = '#%02x%02x%02x' % (int(r * f), int(g * f), int(b * f))
                self.create_polygon(pts2, fill=fill, outline='#5b4a33', width=0.6)
        self.create_text(10, h - 10, anchor='sw', fill='#777',
                         text='Drag to turn, mouse wheel to zoom. Cut-outs are not drawn.')


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title('Cabinet Builder')
        self.geometry('1280x860')
        self.F = A.front()
        self.builts = []
        self.current = None
        self.widgets, self.rows, self.vars = {}, {}, {}
        self._busy = False
        self._make_form()
        self._make_right()
        self._load(self.F._last())
        self._show()
        self._check()

    # ------------------------------------------------------------ form
    def _make_form(self):
        left = ttk.Frame(self, padding=8)
        left.pack(side='left', fill='y')
        ttk.Label(left, text='Cabinet', font=('Segoe UI', 10, 'bold')).grid(row=0, column=0, sticky='w')
        self.type_var = tk.StringVar()
        cb = ttk.Combobox(left, textvariable=self.type_var, state='readonly', width=34,
                          values=[n for _, n in self.F.TYPES])
        cb.grid(row=0, column=1, sticky='we', pady=(0, 6))
        cb.bind('<<ComboboxSelected>>', lambda e: self._changed('type'))
        r = 1
        self.groups = {}
        for gid, gname, ids in self.F.GROUPS:
            lf = ttk.LabelFrame(left, text=gname, padding=6)
            lf.grid(row=r, column=0, columnspan=2, sticky='we', pady=3)
            self.groups[gid] = lf
            r += 1
            for n, fid in enumerate(ids):
                _, label, kind, _, tip = self.F.FIELD[fid]
                lab = ttk.Label(lf, text=label)
                var = tk.BooleanVar() if kind == 'bool' else tk.StringVar()
                if kind == 'bool':
                    w = ttk.Checkbutton(lf, variable=var, command=lambda f=fid: self._changed(f))
                elif isinstance(kind, list):
                    w = ttk.Combobox(lf, textvariable=var, values=kind, state='readonly', width=22)
                    w.bind('<<ComboboxSelected>>', lambda e, f=fid: self._changed(f))
                else:
                    w = ttk.Entry(lf, textvariable=var, width=25)
                    var.trace_add('write', lambda *a, f=fid: self._changed(f, typing=True))
                lab.grid(row=n, column=0, sticky='w', padx=(0, 8), pady=1)
                w.grid(row=n, column=1, sticky='we', pady=1)
                if tip:
                    Tip(lab, tip.replace('<br>', '\n'))
                    Tip(w, tip.replace('<br>', '\n'))
                self.widgets[fid], self.rows[fid], self.vars[fid] = w, (lab, w), var
        self.status = ttk.Label(left, text='', foreground='#b00', wraplength=360, justify='left')
        self.status.grid(row=r, column=0, columnspan=2, sticky='w', pady=6)
        bf = ttk.Frame(left)
        bf.grid(row=r + 1, column=0, columnspan=2, sticky='we')
        self.build_btn = ttk.Button(bf, text='Build', command=self.build)
        self.build_btn.pack(side='left')
        ttk.Button(bf, text='Export this for CNC', command=self.export_current).pack(side='left', padx=6)
        ttk.Label(left, text='Sizes in inches (or type mm, e.g. 600 mm).', foreground='#666').grid(
            row=r + 2, column=0, columnspan=2, sticky='w', pady=(8, 0))

    def _make_right(self):
        nb = ttk.Notebook(self)
        nb.pack(side='right', fill='both', expand=True, padx=(0, 8), pady=8)
        self.nb = nb
        vf = ttk.Frame(nb)
        self.view = View3D(vf)
        self.show_fronts = tk.BooleanVar(value=True)
        ttk.Checkbutton(vf, text='Show doors and drawer fronts', variable=self.show_fronts,
                        command=lambda: self.current and self._show_view(self.current)).pack(anchor='w')
        self.view.pack(fill='both', expand=True)
        nb.add(vf, text='3D view')
        sf = ttk.Frame(nb)
        self.text = tk.Text(sf, wrap='word', font=('Consolas', 10))
        sb = ttk.Scrollbar(sf, command=self.text.yview)
        self.text.configure(yscrollcommand=sb.set)
        sb.pack(side='right', fill='y')
        self.text.pack(fill='both', expand=True)
        nb.add(sf, text='Summary and cost')
        bt = ttk.Frame(nb, padding=8)
        ttk.Label(bt, text='Cabinets built this session. Select one or more to export together on shared sheets.'
                  ).pack(anchor='w')
        self.listbox = tk.Listbox(bt, selectmode='extended', height=14, font=('Segoe UI', 10))
        self.listbox.pack(fill='both', expand=True, pady=6)
        self.listbox.bind('<<ListboxSelect>>', self._pick)
        row = ttk.Frame(bt)
        row.pack(fill='x')
        self.mode = tk.StringVar(value='rip')
        ttk.Radiobutton(row, text='Tool changer on the bed (ripped sheet, M6)', variable=self.mode,
                        value='rip').pack(side='left')
        ttk.Radiobutton(row, text='Full-width sheet, one file per bit', variable=self.mode,
                        value='full').pack(side='left', padx=10)
        gf = ttk.LabelFrame(bt, text='G-code for the router (no VCarve)', padding=6)
        gf.pack(fill='x', pady=(6, 0))
        self.gc_on = tk.BooleanVar(value=True)
        self.gc_map = tk.BooleanVar(value=True)
        self.gc_csk = tk.BooleanVar(value=True)
        self.gc_pin = tk.StringVar(value='insert R (X -25.8)')
        self.gc_tabs = tk.StringVar(value='small parts')
        self.gc_meas = tk.StringVar(value='')
        ttk.Checkbutton(gf, text='Write finished tile files (.nc) with the DXFs', variable=self.gc_on).grid(
            row=0, column=0, columnspan=2, sticky='w')
        ttk.Checkbutton(gf, text='Height-map depths: through cuts end 0.5 mm into the spoilboard',
                        variable=self.gc_map).grid(row=1, column=0, columnspan=2, sticky='w')
        ttk.Checkbutton(gf, text='Countersinks with T5 (Freud 90 deg V)', variable=self.gc_csk).grid(
            row=2, column=0, columnspan=2, sticky='w')
        ttk.Label(gf, text='Tiling pin for hole H').grid(row=3, column=0, sticky='w')
        ttk.Combobox(gf, textvariable=self.gc_pin, state='readonly', width=22,
                     values=['insert R (X -25.8)', 'hole R2 (X -690)']).grid(row=3, column=1, sticky='w')
        ttk.Label(gf, text='Holding tabs').grid(row=4, column=0, sticky='w')
        ttk.Combobox(gf, textvariable=self.gc_tabs, state='readonly', width=22,
                     values=['small parts', 'all parts', 'none']).grid(row=4, column=1, sticky='w')
        ttk.Label(gf, text='Measured sheet thickness, mm').grid(row=5, column=0, sticky='w')
        ttk.Entry(gf, textvariable=self.gc_meas, width=30).grid(row=5, column=1, sticky='w')
        ttk.Label(gf, text='e.g. 19.0=18.4, 15.9=15.6 (nominal from the file name = measured). '
                  'Blank uses the thickness the cabinet was built with.', foreground='#666').grid(
            row=6, column=0, columnspan=2, sticky='w')
        row2 = ttk.Frame(bt)
        row2.pack(fill='x', pady=6)
        ttk.Button(row2, text='Export selected for CNC', command=self.export_selected).pack(side='left')
        ttk.Button(row2, text='Remove selected', command=self.remove_selected).pack(side='left', padx=6)
        self.batch_total = ttk.Label(bt, text='')
        self.batch_total.pack(anchor='w')
        nb.add(bt, text='Batch')

    # ------------------------------------------------------------ values
    def _type(self):
        name = self.type_var.get()
        return next((k for k, n in self.F.TYPES if n == name), 'base')

    def _load(self, v):
        self._busy = True
        self.type_var.set(dict(self.F.TYPES)[v.get('type', 'base')])
        for fid, var in self.vars.items():
            val = v.get(fid, self.F.DEFAULTS[fid])
            if self.F.FIELD[fid][2] == 'len':
                var.set(self.F.fmt(float(val)) if isinstance(val, (int, float)) else str(val))
            elif self.F.FIELD[fid][2] == 'bool':
                var.set(bool(val))
            else:
                var.set(str(val))
        self._busy = False

    def values(self):
        v = {'type': self._type()}
        for fid, var in self.vars.items():
            kind = self.F.FIELD[fid][2]
            if kind == 'len':
                x = parse_len(var.get())
                v[fid] = x if x is not None else 0
            elif kind == 'bool':
                v[fid] = bool(var.get())
            else:
                v[fid] = var.get().strip()
        return v

    def _set(self, fid, val):
        var = self.vars[fid]
        if self.F.FIELD[fid][2] == 'len':
            var.set(self.F.fmt(val))
        else:
            var.set(val)

    def _show(self):
        t = self._type()
        upper_corner = t in self.F.CORNERS and self.vars['corner_kind'].get() == 'upper'
        for fid, (lab, w) in self.rows.items():
            vis = t in self.F.FIELD[fid][3] and not (upper_corner and fid in ('top', 'back', 'inside', 'support'))
            for x in (lab, w):
                x.grid() if vis else x.grid_remove()
        for gid, _, ids in self.F.GROUPS:
            any_vis = any(t in self.F.FIELD[f][3] for f in ids)
            self.groups[gid].grid() if any_vis else self.groups[gid].grid_remove()

    def _changed(self, fid, typing=False):
        if self._busy:
            return
        self._busy = True
        try:
            t = self._type()
            if fid in ('type', 'corner_kind'):
                if t == 'sink':
                    self.vars['top'].set(False)
                    self.vars['back'].set(False)
                elif t in ('base', 'chest', 'blind', 'l', 'diagonal'):
                    self.vars['top'].set(True)
                    self.vars['back'].set(True)
                for f, val in self.F.standard_sizes(t, self.vars['corner_kind'].get(), self.vars['top'].get()).items():
                    self._set(f, val)
                if t == 'chest':
                    self._set('openings', self.F.CHEST_LAYOUT[self.vars['slides'].get() or 'standard'])
            elif fid == 'top':
                h = parse_len(self.vars['height'].get()) or 0
                if self.vars['top'].get() and abs(h - 34.5) < 1e-6:
                    self._set('height', 36)
                elif not self.vars['top'].get() and abs(h - 36) < 1e-6:
                    self._set('height', 34.5)
            elif fid == 'slides':
                if self.vars['openings'].get() in self.F.CHEST_LAYOUT.values():
                    self._set('openings', self.F.CHEST_LAYOUT[self.vars['slides'].get()])
        finally:
            self._busy = False
        self._show()
        self._check()

    def _check(self):
        try:
            bad = A.problems(self.values())
        except Exception as e:
            bad = [str(e)]
        self.status.configure(text='\n'.join(bad))
        self.build_btn.state(['disabled'] if bad else ['!disabled'])
        return not bad

    # ------------------------------------------------------------ actions
    def build(self):
        if not self._check():
            return
        v = self.values()
        try:
            self.configure(cursor='watch')
            self.update()
            b = A.build(v)
            over = A.interference(b)
        except Exception:
            messagebox.showerror('Cabinet Builder', 'The build stopped with an error:\n\n' + traceback.format_exc())
            return
        finally:
            self.configure(cursor='')
        self.F._save_last(v)
        b.overlaps = over
        self.builts.append(b)
        self.current = b
        self.listbox.insert('end', b.label)
        self._show_built(b)
        self._batch_total()

    def _show_built(self, b):
        self._show_view(b)
        check = ('CHECK: no parts overlap.' if not b.overlaps else
                 'CHECK: these parts overlap - look before cutting:\n' +
                 '\n'.join(f'  {x} / {y} ({c:.1f} cm3)' for x, y, c in b.overlaps))
        notes = ('\n\nNOTES\n' + '\n'.join(f'  - {n}' for n in b.notes)) if b.notes else ''
        self.text.delete('1.0', 'end')
        self.text.insert('end', check + notes + '\n\n' + b.summary)

    def _show_view(self, b):
        parts = [(name, kind_of(name, faces), faces) for name, _, faces in A.boxes(b)]
        if not self.show_fronts.get():
            parts = [p for p in parts if p[1] != 'front']
        self.view.set_parts(parts)

    def _pick(self, e):
        sel = self.listbox.curselection()
        if len(sel) == 1:
            self.current = self.builts[sel[0]]
            self._show_built(self.current)

    def _batch_total(self):
        tot = 0.0
        for b in self.builts:
            m = re.search(r'CABINET COST: \$([\d,]+\.\d\d)', b.summary)
            if m:
                tot += float(m.group(1).replace(',', ''))
        self.batch_total.configure(text=f'{len(self.builts)} cabinet(s), about ${tot:,.2f} before tax '
                                        f'(${tot * 1.13:,.2f} with HST), sharing sheets.' if self.builts else '')

    def _export(self, builts):
        if not builts:
            messagebox.showinfo('Cabinet Builder', 'Build a cabinet first.')
            return
        try:
            self.configure(cursor='watch')
            self.update()
            folder, msg = A.export(builts, self.mode.get(), gcode=self._gcode())
        except Exception:
            messagebox.showerror('Cabinet Builder', 'The export stopped with an error:\n\n' + traceback.format_exc())
            return
        finally:
            self.configure(cursor='')
        self.text.delete('1.0', 'end')
        self.text.insert('end', msg + (f'\n\nFiles in:\n{folder}' if folder else ''))
        self.nb.select(1)
        if folder and messagebox.askyesno('Cabinet Builder', 'Exported. Open the folder?'):
            try:
                os.startfile(folder)
            except Exception:
                pass

    def _gcode(self):
        if not self.gc_on.get():
            return None
        meas = {}
        for item in self.gc_meas.get().replace(';', ',').split(','):
            if '=' in item:
                a, b = item.split('=', 1)
                try:
                    meas[round(float(a), 1)] = float(b)
                except ValueError:
                    raise ValueError(f'Measured thickness: cannot read "{item.strip()}". Use 19.0=18.4')
        return dict(heightmap=self.gc_map.get(), csk=self.gc_csk.get(),
                    hx=-25.8 if self.gc_pin.get().startswith('insert') else -690.0,
                    tabs={'small parts': 'small', 'all parts': 'all', 'none': 'none'}[self.gc_tabs.get()],
                    thick=meas)

    def export_current(self):
        self._export([self.current] if self.current else [])

    def export_selected(self):
        sel = self.listbox.curselection()
        self._export([self.builts[i] for i in sel] if sel else self.builts)

    def remove_selected(self):
        for i in sorted(self.listbox.curselection(), reverse=True):
            self.listbox.delete(i)
            del self.builts[i]
        self._batch_total()


class Tip:
    """Hover help."""

    def __init__(self, widget, text):
        self.w, self.text, self.top = widget, text, None
        widget.bind('<Enter>', self.show)
        widget.bind('<Leave>', self.hide)

    def show(self, e):
        if self.top:
            return
        self.top = tk.Toplevel(self.w)
        self.top.wm_overrideredirect(True)
        self.top.geometry(f'+{e.x_root + 12}+{e.y_root + 12}')
        tk.Label(self.top, text=self.text, background='#ffffe0', relief='solid', borderwidth=1,
                 justify='left', wraplength=380).pack()

    def hide(self, e):
        if self.top:
            self.top.destroy()
            self.top = None


if __name__ == '__main__':
    App().mainloop()
