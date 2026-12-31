# RES-1039. Sensitivity to sampling and a fixed band boundary

For 0deff16 before running, use six frequencies 0.10, 0.145, 0.149, 0.151, 0.155, 0.25 Hz at mean NN intervals 650 and 1000 ms. Use four unseen phases 0.32, 1.03, 2.67 and 5.74. Generate 320 s plus two intervals at the mean count, 20 ms amplitude, time indexed by the preceding elapsed beat intervals. Compare every LF/HF PSD ordinate against the existing independent direct complex sum. Require maximum discrepancy per bin at most 1e-7 + 1e-9 times the reference. Require absolute peak frequency error within 1/120 Hz, no refusal and 20-fold separation at both interior tones. Report frequency-band assignment failures and leakage near 0.15 without changing fixed bins. Compare total band power against input sinusoid variance 200 ms² to quantify attenuation. Independent scalar fixtures only. Not an uncertainty estimate or physiological interpretation.

## Findings

All 48 phase and sampling combinations met the numerical checks. The largest ordinate error divided by its tolerance was below 0.00025. The check covers 44 bins in each spectrum.

| Input (Hz) | Share of LF plus HF power in the opposite band |
|---:|---:|
|0.100|under 0.005%|
|0.145|42.44–42.46%|
|0.149|76.73–76.74%|
|0.151|11.29–11.30%|
|0.155|1.01–1.02%|
|0.250|under 0.001%|

The 0.15 Hz bin contributes to HF. At 0.149 Hz that bin receives much of the windowed signal even though the generating frequency is lower. The gap between generated variance and integrated power at 0.25 Hz was 16.09–33.88% across sampling conditions. Report these quantities as descriptions of the processed signal. They cannot localize a physiological source or justify assigning a boundary peak to one mechanism.

Run from services/science with python -m scripts.qualify_nn_boundary NEW_DIRECTORY. Raw records SHA-256 8dfefc151f1870a745a9311ad0a8c995ccfd3f0ba4e7eb18d01d00d1f9625643.
