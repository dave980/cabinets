"""
Run-time estimate for G-code files on Dave's FluidNC router.

Feed moves at their F (capped at the machine's max rates), rapids at the max rates, plus the time
to speed up and slow down wherever the path turns sharply (acceleration from docs/machine-reference.md
in dave980/cnc-control-files: X and Y 150 mm/s2, Z 100 mm/s2; max rates X and Y 3000, Z 2500 mm/min).
Tool changes (M6) and pauses (M0) are counted separately, because they need someone at the machine.
It is an estimate: compare it with the Job Timer's real times and adjust the factors below.
"""
import math
import re

XY_MAX, Z_MAX = 3000.0, 2500.0          # mm/min
XY_ACC, Z_ACC = 150.0, 100.0            # mm/s2
TURN = math.radians(30)                 # a turn sharper than this means slowing to a stop and starting again
WORD = re.compile(r'([A-Z])\s*([-+]?\d*\.?\d+)')


def estimate(paths):
    """{'cut': seconds of motion, 'tool_changes': n, 'pauses': n, 'dwell': seconds, 'files': n}"""
    out = dict(cut=0.0, tool_changes=0, pauses=0, dwell=0.0, files=0)
    for p in paths:
        out['files'] += 1
        pos = [0.0, 0.0, 0.0]
        mode, feed, last_dir = 0, 1000.0, None
        with open(p, encoding='ascii', errors='replace') as f:
            for raw in f:
                line = raw.split('(')[0].split(';')[0].strip().upper()
                if not line:
                    continue
                words = WORD.findall(line)
                g = [float(v) for k, v in words if k == 'G']
                m = [int(float(v)) for k, v in words if k == 'M']
                if 6 in m:
                    out['tool_changes'] += 1
                if 0 in m or 1 in m:
                    out['pauses'] += 1
                if 4 in g:
                    out['dwell'] += next((float(v) for k, v in words if k == 'P'), 0.0)
                    continue
                if 53 in g or 38.2 in g or 38.3 in g:     # machine-coordinate moves and probes: skip the
                    last_dir = None                      # position bookkeeping, they are short
                    continue
                for v in g:
                    if v in (0, 1, 2, 3):
                        mode = int(v)
                fv = next((float(v) for k, v in words if k == 'F'), None)
                if fv:
                    feed = fv
                tgt = list(pos)
                moved = False
                for k, v in words:
                    if k in 'XYZ':
                        tgt['XYZ'.index(k)] = float(v)
                        moved = True
                if not moved:
                    continue
                d = [tgt[i] - pos[i] for i in range(3)]
                L = math.sqrt(sum(c * c for c in d))
                pos = tgt
                if L < 1e-6:
                    continue
                zfrac = abs(d[2]) / L
                cap = Z_MAX if zfrac > 0.7 else XY_MAX
                v = cap if mode == 0 else min(feed, cap)
                v_s = v / 60.0
                acc = Z_ACC if zfrac > 0.7 else XY_ACC
                u = [c / L for c in d]
                sharp = last_dir is None or mode == 0 or \
                    math.acos(max(-1.0, min(1.0, sum(a * b for a, b in zip(u, last_dir))))) > TURN
                t = L / v_s
                if sharp:                                   # speed up from rest and slow down again
                    t_acc = v_s / acc
                    d_acc = v_s * v_s / acc                 # distance to speed up and slow down
                    t = (L - d_acc) / v_s + 2 * t_acc if L > d_acc else 2 * math.sqrt(L / acc)
                out['cut'] += t
                last_dir = None if mode == 0 else u
    return out
