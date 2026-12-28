# 0.3.0 numerical and engineering review

AI-assisted implementation review. Independent human approval is outstanding. The references are independent calculations to the extent specified per output in the contract.

The original 24 seeded designs at 9ed56f887ca097dba727e83f1081907f91d924ed replayed exactly. Preserve 4,000 replicates per design except 1,000 for Games–Howell, the original seed strings and the 93–97% target. The new study ran all designs, then reran both difference-SD designs after fixing the inversion bracket. No point estimate or denominator was substituted.

| Design | Prior coverage | Disposition |
| --- | --- | --- |
| Agreement ICC, 20 × 2, occasion SD 1 | 91.25% | Withhold. Bonferroni projection covered 100% |
| Agreement ICC, 20 × 2, occasion SD 2 | 80.80% | Withhold. Projection covered 99.875% |
| Difference SD, five pairs, d = 2 | 90.80% | Noncentral t, 94.73%, zero withheld |
| RMS, five pairs, correlation .5 | 90.87% | Withhold. Sensitivity analysis with t multiplier covered 96.55% |
| RMS, five pairs, correlation .9 | 86.70% | Withhold. Sensitivity analysis with t multiplier covered 95.05% |

The two RMS sensitivity results use the original failure samples. They provide no independent validation, and the correlated RMS denominator does not have a single chi-square distribution. Keep the five-pair points and withhold unsupported bounds. Null coverage counts as neither success nor failure. The other 20 published interval scenarios met the target.

The initial noncentral t root bracket caused NaNs in the opposite tail at t = 6.52867. It lost 52 and 12 intervals in the five- and fifteen-pair designs. Reflection, a lower noncentrality bound of −2 and a CDF residual check recovered all 8,000 intervals. The fifteen-pair coverage was 94.67%. Base R pt warned about precision at extreme bracket probes. Both resulting roots matched the independent Python calculation at the original tolerance.

The legacy envelope admitted contradictory success, null success, missing provenance, bad digests and numerical refusals with no reason. Draft 2020-12 tests now apply each method schema, both status branches, and adversarial mutations. Additional checks cover Boolean rater identity, standalone null Fisher bounds, malformed arguments across every reference input, UTF-16 ordering and negative zero. A previous overflow test exercised a now-withheld RMS calculation. Its regression checks rescaling of the remaining point and refusal beyond the supported range.

Use coverage.py and alternatives.py with separate output paths. Use reference.R and reference.jl with the committed data and tolerances. The R table separates formula transcription from independent implementations. The Julia table uses 256-bit intermediates. Verified arithmetic does not establish measurement validity, external validity or product integration.
