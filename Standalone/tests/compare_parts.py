"""Compare two part dumps (see dump_parts.py): Fusion's export reading vs the
stand-alone flattener. Prints the differences; exit code 1 if any.
Needs shapely (pip install shapely) for the pocket and outline areas."""
import json
import sys
from collections import Counter

from shapely.geometry import Polygon
from shapely.ops import unary_union


def swap(p):
    """The other frame: x and y swapped (seen from the other face), up and down swapped."""
    s = lambda q: [q[1], q[0]] + q[2:]
    q = dict(p, w=p['h'], h=p['w'], outline=[s(v) for v in p['outline']])
    flip = lambda fs: [dict(f, x=f['y'], y=f['x'], poly=[s(v) for v in f['poly']] if f['poly'] else None)
                       for f in fs]
    q['up'], q['down'] = flip(p['up']), flip(p['down'])
    return q


def holes(fs):
    return [(f['kind'], round(f['dia'], 1), None if f['depth'] is None else round(f['depth'], 1), f['x'], f['y'])
            for f in fs if f['kind'] != 'pocket']


def hole_diff(ha, hb, tol=0.2):
    """Holes in ha with no match in hb (same kind, size, depth; centre within tol mm)."""
    left = list(hb)
    out = []
    for h in ha:
        m = next((g for g in left if g[:3] == h[:3] and abs(g[3] - h[3]) <= tol and abs(g[4] - h[4]) <= tol), None)
        if m:
            left.remove(m)
        else:
            out.append(h)
    return out


def depth_map(fs):
    """{depth: area cut at least that deep}: two sets of pockets machine the same
    if these match, however the pockets are split up."""
    ps = [(round(f['depth'], 2), Polygon([(v[0], v[1]) for v in f['poly']]).buffer(0)) for f in fs if f['kind'] == 'pocket']
    return {d: unary_union([p for dd, p in ps if dd >= d]) for d in sorted({d for d, _ in ps})}


def compare(fa, fb, label=''):
    A = {p['name']: p for p in json.load(open(fa))['parts']}
    B = {p['name']: p for p in json.load(open(fb))['parts']}
    out = []
    for n in sorted(set(A) | set(B)):
        if n not in A or n not in B:
            out.append(f'{n}: only in {"Fusion" if n in A else "stand-alone"}')
            continue
        a, b = A[n], B[n]
        if abs(a['w'] - b['w']) > 0.1 or abs(a['h'] - b['h']) > 0.1:
            b = swap(b)
        diffs = []
        for k in ('thick', 'w', 'h'):
            if abs(a[k] - b[k]) > 0.1:
                diffs.append(f'{k} {a[k]:.1f} vs {b[k]:.1f}')
        if a['material'] != b['material']:
            diffs.append(f'material {a["material"]} vs {b["material"]}')
        if a['pilots'] != b['pilots']:
            diffs.append(f'edge holes {a["pilots"]} vs {b["pilots"]}')
        oa = Polygon([(v[0], v[1]) for v in a['outline']]).buffer(0)
        ob = Polygon([(v[0], v[1]) for v in b['outline']]).buffer(0)
        if oa.symmetric_difference(ob).area > 1.0:
            diffs.append(f'outline differs by {oa.symmetric_difference(ob).area:.0f} mm2')
        for side in ('up', 'down'):
            ha, hb = holes(a[side]), holes(b[side])
            only_a, only_b = hole_diff(ha, hb), hole_diff(hb, ha)
            if only_a or only_b:
                diffs.append(f'{side} holes: Fusion only {only_a}; stand-alone only {only_b}')
            pa, pb = depth_map(a[side]), depth_map(b[side])
            for d in sorted(set(pa) | set(pb)):
                ga = pa.get(d) or unary_union([g for dd, g in pa.items() if dd > d] or [Polygon()])
                gb = pb.get(d) or unary_union([g for dd, g in pb.items() if dd > d] or [Polygon()])
                if ga.symmetric_difference(gb).area > 1.0:
                    diffs.append(f'{side} cut {d} mm deep or more: area differs by '
                                 f'{ga.symmetric_difference(gb).area:.0f} mm2')
        if diffs:
            out.append(f'{n}: ' + '; '.join(diffs))
    return out, len(A), len(B)


if __name__ == '__main__':
    out, na, nb = compare(sys.argv[1], sys.argv[2])
    print(f'{na} parts in Fusion, {nb} stand-alone, {len(out)} with differences')
    print('\n'.join(out))
    sys.exit(1 if out else 0)
