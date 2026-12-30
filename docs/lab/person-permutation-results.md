# RES-1078 | Global permutation stress and restriction

The original prospectively specified kernel at 3e9b80f produced 512 results. See person-permutation-results.jsonl. No seed was dropped. Rejection counts with exact 95% binomial intervals follow.

| World | Rejected / total | Interval |
|---|---:|---:|
| Independent Gaussian null | 8 / 128 | 2.74% to 11.94% |
| Independent lognormal null | 10 / 128 | 3.81% to 13.90% |
| Middle shift | 128 / 128 | 97.16% to 100% |
| Duplicated profiles, invalid null | 128 / 128 | 97.16% to 100% |

Both null intervals include 5% and both are wide. The shift cleared the stated lower limit. The duplicated-profile control failed dramatically. Membership must be exchangeable at the person level. Multiple copies of the same observed person cannot be counted as independent even if their identifiers differ. This screen of a global test does not repair prior failures of interval coverage.

Repeat exactly the original 512 cases after a conservative duplicate-profile screen. Require unchanged per-seed tails and distributions for the first three worlds and explicit refusal of all 128 duplication controls. Retain the initial failures. Exact duplicates can occur through coarse measurement. Require independent source adjudication before inference and do not silently remove them. A successful screen cannot detect partial duplication, family clusters or other dependence.

After the restriction all 128 duplicated-profile panels refused. All 384 eligible panels matched the initial summaries and 101 null maximum quantiles exactly, rerunning both kernels at the same inputs. The TSV hashes each matched pair of summary and quantile table using Python JSON defaults. This is a regression comparison using the same seeds.
