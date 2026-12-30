"""Reproduce the synthetic band-boundary checks in docs/lab/nn-spectrum-sensitivity.md."""
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tests'))
from test_nn_spectrum import compute, direct
from math import sin, pi, ceil
import polars as pl
import traceback, json
from itertools import product


def run(folder):
    folder.mkdir(parents=True, exist_ok=False)
    allrows = []
    with (folder / 'records.jsonl').open('x') as f:
        for freq, mean, phase in product([0.1, 0.145, 0.149, 0.151, 0.155, 0.25], [650, 1000], [0.32, 1.03, 2.67, 5.74]):
            r = dict(freq=freq, mean=mean, phase=phase)
            try:
                n = ceil(320000 / mean) + 2
                rr = []
                t = 0
                for i in range(n):
                    rr.append(mean + 20 * sin(2 * pi * freq * t + phase))
                    t += rr[-1] / 1000
                data = pl.DataFrame(dict(who=['P'] * n, day=[1] * n, beat=range(n), rr=rr, protocol=['seated v1'] * n))
                bands, psd, segments = compute(data)['tables'][-3:]
                lf, hf = [v[1] for v in bands['rows']]
                diffs = [abs(row[1] - ref) / (1e-07 + 1e-09 * abs(ref)) for row, ref in zip(psd['rows'], direct(rr), strict=True)]
                peak = max(psd['rows'], key=lambda x: x[1])[0]
                desired, other = (lf, hf) if freq < 0.15 else (hf, lf)
                r.update(max_scaled=max(diffs), peak=peak, leakage=other / (lf + hf), attenuation=1 - (lf + hf) / 200, passed=max(diffs) <= 1 and abs(peak - freq) <= 1 / 120 and (freq not in (0.1, 0.25) or desired > 20 * other))
            except Exception:
                r.update(error=traceback.format_exc(), passed=False)
            print(json.dumps(r, allow_nan=False), file=f, flush=True)
            allrows.append(r)
    print(sum((r['passed'] for r in allrows)), len(allrows))
    if 'error' in allrows[0]:
        print(allrows[0]['error'])
    for freq in [0.1, 0.145, 0.149, 0.151, 0.155, 0.25]:
        block = [r for r in allrows if r['freq'] == freq and 'error' not in r]
        if block:
            print(freq, *[(min((r[k] for r in block)), max((r[k] for r in block))) for k in ['leakage', 'attenuation', 'max_scaled']])
    if not all((r['passed'] for r in allrows)):
        raise RuntimeError('At least one spectral check failed. Keep the records.')
if __name__ == '__main__':
    run(Path(sys.argv[1]))
