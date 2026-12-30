# Three-level reference results

[Prespecified protocol](refinement-protocol.md). From services/science run `python tests/test_refinement.py`. The 64 rows in [the receipt](refinement-results.txt) contain seed, discrepancy acceptance, unshifted coverage, shared-bias coverage and estimated cost ratio. The fine cost of 100 seconds includes all matched refinements. The coarse cost is one second.

All 64 panels and the 64 shared-bias counterparts computed. Every panel passed the discrepancy screen. All 2,816 matched order and error calculations on the unshifted panels agreed with their generating quantities to within 1e-8. All four malformed sequence tests refused. The Monte Carlo interval covered 19.5 N in 59 of 64 original panels and zero of 64 biased counterparts. The estimated equal-variance cost ratio averaged 2.59 and ranged from 1.58 to 3.98. These ratios use synthetic declared costs and estimated variance. No measured speedup or physical validation follows.

A matched resolution series can reveal oscillation, inadequate refinement or incompatible convergence order. It cannot distinguish a common one-newton bias from truth. The envelope is the observed input range. Extrapolation still requires additional fine runs.
