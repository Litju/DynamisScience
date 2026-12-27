# Conditional synthetic recovery

These are development measurements on 73f8dfe242b9f0ccf257be7e6f21b2cdcf8c178a. Run `scripts/qualify_extensions.py` from the service environment with the matching DynamisStats source. Two invocations produced identical JSON, SHA-256 A513C4800E07B0B31D767C5BD2D695AD3864CEE8104FA105A46A2548BD950D3B on Windows with a final CRLF. Preserve all four arms. The same implementation repeated twice establishes determinism only.

The prior screens in RES-1077 and RES-1079 require 256 complete replications per condition, absolute bias under 0.15 and nominal 95% coverage between 90% and 99%. Seeds start at 712000 for calibrated trajectories, 713000 for underestimated noise, 714000 for measured strata and 715000 for hidden confounding. No refusals occurred.

| Condition | Bias | Coefficient or contrast covered | Future measurement covered | Decision |
|---|---:|---:|---:|---|
| Force only | 0.0060 | 245/256 | 246/256 | Passed conditionally |
| Combined | 0.0104 | 243/256 | 243/256 | Passed conditionally |
| Force only, triple noise | -0.0058 | 203/256 | 164/256 | Failed |
| Combined, triple noise | -0.0107 | 200/256 | 167/256 | Failed |
| Fixed strata | -0.0021 | 244/256 | — | Passed conditionally |
| Hidden confounder | 1.7786 | 51/256 | — | Failed |

Day 24 is never supplied to the filter. The generating process uses the stated Gaussian prior, decay and measurement mapping. The paired mean log loss difference was −0.01056 with standard error 0.00999. No superiority claim follows. Under hidden confounding the supplied 1.8 sensitivity bound was constructed from the generating mechanism. It cannot establish a plausible real-world bound. Restrict interpretation to exploratory contrasts and explicitly calibrated synthetic forecasts. Preserve all earlier panel, joint and optimization failures and withdrawals.

## Method references

* [Hernán and Robins, What If, chapter 2](https://www.hsph.harvard.edu/miguel-hernan/wp-content/uploads/sites/1268/2024/01/hernanrobins_WhatIf_2jan24.pdf#page=29) discusses standardization and identification assumptions.
* [Bland and Altman, section 5.3](https://communities.sas.com/kntur85557/attachments/kntur85557/statistical_procedures/25624/1/bland2016.pdf#page=23) discusses paired repeated measurements.
* [Functional principal component analysis](https://onlinelibrary.wiley.com/doi/10.1002/9781118445112.stat00516.pub2) provides context for basis and covariance choices.

These references do not constitute an independent review of the code, external calibration or practitioner acceptance.
