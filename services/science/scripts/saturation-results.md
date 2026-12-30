# RES-1079 | New participant dose shape study 1 results

Protocol db4e29a. Python implementation and study e91e247792fa96059e304a989021b526d3e7963f. The initial development check failed because the study generator emitted NumPy timestamps outside strict provider admission. Only the generator was corrected. The dense independent reference, outcome exclusion, support refusal and sheet tests passed before confirmation.

Run from services/science with the frozen dependency. Use `python -m scripts.qualify_saturation development` and `python -m scripts.qualify_saturation confirmation --confirmation` with fresh output directories. Development and confirmation use separate seeds.

All 2,048 confirmation panels produced scores. Mean loss in nats was 1.78735 for the mixture and 1.83847 for the linear model. Paired difference −0.05112 (MCSE 0.00634) met the preregistered aggregate improvement rule. Mean squared errors were 2.19208, 2.19829 and 2.46056 for mixture, linear and peer mean respectively. No squared error superiority test was registered. Multiclass Brier score was 0.37285 (MCSE 0.00955).

| True curvature | Panels | Mean paired log loss difference | Nominal coverage | Triple target noise |
| --- | ---: | ---: | ---: | ---: |
| 0 | 679 | +0.00085 | 0.94698 | 0.93078 |
| 0.25 | 655 | −0.02993 | 0.95878 | 0.94198 |
| 1 | 714 | −0.11999 | 0.95378 | 0.94118 |
| Combined | 2048 | −0.05112 | 0.95313 | 0.93799 |

Central coverage was 1952/2048 (MCSE 0.00467) with declared noise and 1921/2048 (MCSE 0.00533) under the paired stress. Both meet the registered aggregate tolerance. The lower stress coverage matters. This experiment increases only the error of one unseen reading while the latent state has substantial uncertainty. It does not qualify a changed protocol or repair the historical undercoverage for returning participants. Results use known decay, variances and shared shape support with the generating law inside the model. No empirical validity, individual mechanism, causal interpretation or clinical utility is established. The linear subgroup shows no improvement.

Retained confirmation panels SHA-256 `e2980ce91d6555baeb31d9f33a5862c61c7a9c15abadc4c53ed949e7d376f69d`. Summary SHA-256 `a81c673e3027e1aff1f3e708b60825ee58fab29fb6add7ecdb92c13caa2cad5f`.
