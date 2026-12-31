# RES-1003. Independent-trial stress check, synthetic only

Use the exact 5024b8f implementation. Before evaluation, fix 200 independent seeds per world, PCG64 10031000 plus 1000 times the zero-based world and replicate index. Each eight-trial panel uses the six original training durations 30, 60, 90, 120, 60, 90 followed by 45 and 105 seconds. CP 300 W. Capacity 20000 J. Fixed recovery powers 100 and 180 W. Add independent Gaussian noise SD 0.025 to log deficit on all eight trials, including both predictions. Generate work via scalar exp and compare fitted speed against an independent least-squares solve. No pooling of protocols.

Order the worlds by powers 100 then 180, then within each power use (1) unit rate, (2) rate 1.35, (3) a mixture of 40% fast at 2.0 and 60% slow at 0.45, (4) rate 1.35 during fitting and 0.85 after. The last two violate the model intentionally.

For matched worlds report bias, slope and separate held-out prediction coverage, both median errors, paired error difference and refusal fraction. Require no errors, no refusals, absolute mean speed bias below .01, slope and each duration coverage between .89 and .995, speed difference from least squares below 1e-10, and lower paired median error at 1.35. For rate 1 require no unsupported interpretation of a gain. For misspecification retain all failures and refusals, record errors and restrict transfer across kinetic regimes or time. No general qualification, physiological recommendation or empirical assertion. Preserve raw replicates.

## Observations on 5024b8f

The study exercised the Python provider directly. Studio could not load at this revision because of a script naming collision. That separate failure does not affect the Python measurements. Reproduce from services/science with `python -m scripts.qualify_recovery_speed OUTPUT_DIRECTORY` in a fresh output directory.

| Recovery W | World | Slope coverage | 45 s coverage | 105 s coverage | Median paired change in error (J) |
|---|---|---:|---:|---:|---:|
|100|Unit speed|95.5%|94%|95.5%|+1.19|
|100|Speed 1.35|94%|96%|93%|−1881.70|
|100|Two rates|–|98%|99.5%|−457.33|
|100|Slowing|94%|0%|0%|+1996.64|
|180|Unit speed|96%|97%|93.5%|+3.39|
|180|Speed 1.35|94.5%|94%|95.5%|−1554.38|
|180|Two rates|–|95%|98%|−110.73|
|180|Slowing|94.5%|0.5%|0%|+1740.15|

All 1,600 synthetic panels ran, with zero errors or refusals. The four correctly specified worlds met the prespecified checks. The largest absolute speed difference from least squares was below 9e−16. Negative error changes favor the fitted multiplier. Coverage is marginal by duration with 200 panels per row. In the slowing worlds the slope comparison concerns the training rate only. Only 1 of 800 later observations was covered. A good training fit cannot justify transfer across a rate change. The two-rate case has no single true slope. High coverage there cannot distinguish mechanisms.

Raw replicate SHA-256 bdc5a45c2f63057f9e3950a2006822661eb7f310ad331ccf973eae0dc08354ad. Python 3.12.13, NumPy 2.5.3, SciPy 1.18.1, Polars 1.44.2.
