"""Run from services/science with python -m scripts.qualify_recovery_speed OUTPUT_DIRECTORY."""
import json
import math
import platform
import sys
import time
import traceback
from pathlib import Path

import numpy as np
import polars as pl
import scipy

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tests'))
from test_recovery_trials import fit, Refusal


def run(root):
    root.mkdir(parents=True, exist_ok=True)
    start = time.monotonic()
    out = {'python': platform.python_version(), 'numpy': np.__version__, 'scipy': scipy.__version__, 'polars': pl.__version__, 'studies': []}
    with (root / 'results.jsonl').open('x') as log:
        for i in range(8):
            power = [100, 180][i // 4]
            model = ['null', 'faster', 'two_rates', 'drift'][i % 4]
            durations = [30, 60, 90, 120, 60, 90, 45, 105]
            x = [(300 - power) * t / 20000 for t in durations]
            panel = []
            for j in range(200):
                seed = 10031000 + i * 1000 + j
                r = dict(power=power, model=model, seed=seed)
                try:
                    rng = np.random.Generator(np.random.PCG64(seed))
                    rates = [[1.0] * 8, [1.35] * 8, [None] * 8, [1.35] * 6 + [0.85] * 2][i % 4]
                    deficit = [(-math.log(0.4 * math.exp(-2 * t) + 0.6 * math.exp(-0.45 * t)) if rate is None else rate * t) + err for rate, t, err in zip(rates, x, rng.normal(0, 0.025, 8))]
                    work = [20000 * (1 - math.exp(-v)) for v in deficit]
                    data = pl.DataFrame(dict(who=['A'] * 8, protocol=['one'] * 8, day=range(8), power=[power] * 8, duration=durations, recovered=work))
                    par, later, errors = fit(data)
                    a, lo, hi, *_ = par['rows'][0]
                    ref = np.linalg.lstsq(np.array(x[:6])[:, None], deficit[:6], rcond=None)[0][0]
                    mae, base, _ = errors['rows'][0]
                    r.update(rate=a, bias=a - rates[0] if rates[0] else None, oracle=abs(a - ref), slope=lo <= rates[0] <= hi if rates[0] else None, short=later['rows'][0][2] <= work[6] <= later['rows'][0][3], long=later['rows'][1][2] <= work[7] <= later['rows'][1][3], mae=mae, baseline=base, delta=mae - base)
                except Refusal as e:
                    r['refusal'] = str(e)
                except Exception:
                    r['error'] = traceback.format_exc()
                print(json.dumps(r, allow_nan=False), file=log, flush=True)
                panel.append(r)
            ok = [r for r in panel if 'rate' in r]
            s = dict(model=model, power=power, n=len(ok), errors=sum(('error' in r for r in panel)), refused=sum(('refusal' in r for r in panel)))
            for q in ['bias', 'slope', 'short', 'long', 'mae', 'baseline', 'delta', 'oracle']:
                vals = [r[q] for r in ok if r[q] is not None]
                if vals:
                    s[q] = float((max if q == 'oracle' else np.median if q in ('mae', 'baseline', 'delta') else np.mean)(vals))
            if i % 4 < 2:
                s['pass'] = len(ok) == 200 and abs(s['bias']) < 0.01 and all((0.89 <= s[k] <= 0.995 for k in ('short', 'long', 'slope'))) and (s['oracle'] < 1e-10) and (i % 4 == 0 or s['delta'] < 0)
            out['studies'].append(s)
            print(power, model, *[s.get(k) for k in ['n', 'short', 'long', 'pass']])
    out['seconds'] = time.monotonic() - start
    (root / 'summary.json').write_text(json.dumps(out, indent=2))
    if any((r['errors'] or not r.get('pass', True) for r in out['studies'])):
        raise RuntimeError('At least one prespecified check failed. Keep the complete results.')


if __name__ == '__main__':
    run(Path(sys.argv[1]))
