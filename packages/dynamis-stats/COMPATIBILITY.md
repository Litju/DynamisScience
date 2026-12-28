# Compatibility and migration

## Identity

Every distinct package content has its own version. `0.1.0` was reused for two different contents on development branches: the published package, and one that also contained `research.py`. Only the first is the historical `0.1.0`.

| | 0.1.0 | 0.2.0 |
| --- | --- | --- |
| Reference schema | `dynamis-stats/local-1` | unchanged |
| Stable methods | 40 | 51: the same 40 and 11 additions |
| Catalogue SHA-256 | `b3408643d4effb66ea4dfe04a4315ffdf616a1e350c95f72451ecea4ae8495af` | see `fixtures/catalogue-0.2.0.json` |
| Experimental methods | none | 8, only in `dynamis_stats.research` |

A consumer pinned to the 0.1.0 digest keeps working: `registry.historical("0.1.0")` rebuilds that catalogue exactly, and `fixtures/catalogue-0.1.0.json` is the same document. Do not compare the 0.2.0 catalogue with the old digest.

## What a 0.1.0 consumer can rely on

- Every 0.1.0 method reference still resolves, with the same method version, policy, units rule, estimand and result fields.
- Results for ordinary inputs are the same to the last bit. `references/parity.py` checks this against the published source for 19 kernels, and CI runs it.
- Refusals are still `ValueError` (now the subclass `Refusal`, with a `.code`). A missing runtime is still `ImportError`.

## What changed

1. **ICC, repeatability and rater reliability** declare `runtime: "scipy"`, because their default call returns an interval. In a core-only install `capability()` now says `unavailable`, where 0.1.0 said `available` and then failed. Binding them and passing `interval=False` still works. New references ending in `.point` need only the core.
2. **`capability()`** has an extra `withheld` list. For simulation ensembles it names `mean_interval` when the runtime is absent.
3. **Nonfinite and vanishing results** are gone. Values such as RMSE are rescaled where a finite answer exists. Otherwise the call refuses with `NUMERIC_RANGE`, where 0.1.0 returned infinity, zero or a raw `OverflowError`.
4. **Rounding noise is not variation.** Pairs that differ by a constant except for rounding now refuse, where 0.1.0 could report a p value near 1e-48.
5. **Agreement ICC intervals** that would exclude their own estimate refuse with `INTERVAL_UNDEFINED`.
6. **Identical independent replicates** give no mean interval, with a reason, instead of an interval of zero width.
7. **Covariance checks** are relative to each pair of inputs. An impossible correlation between small inputs is now refused even when another input is large. Exactly singular matrices that 0.1.0 sometimes refused are accepted. In `linear_covariance`, an output variance below 1e-14 of its summed terms becomes zero, and the call refuses if a real covariance remains.
8. **Pearson** is limited to [-1, 1]. Rounding could previously return 1.0000000000000002.
9. **Booleans and numeric strings** are refused in every numeric argument. Flags such as `interval` and `ratio_scale` accept only `true` or `false`. Text, mappings and sets are refused where a list is expected.
10. **Rounding-only differences** within one pair count as zero in the signed-rank test and in Passing-Bablok slopes, so those results can change for such data.
11. **Shrinkage** gives the right weight when the sum of the two variances exceeds binary64, where 0.1.0 returned a weight of zero.

## Migrate

1. Verify the wheel hash against `build-receipt.json`, then install it.
2. Replace the pin `0.1.0` with `0.2.0`, and the catalogue digest with the one in `fixtures/catalogue-0.2.0.json`.
3. Run `fixtures/vectors.json` through your adapter. It has accepted, refused, incompatible and runtime-unavailable cases. Compare numbers with a relative tolerance of 1e-12, and refusals by `code`.
4. If you run core-only, move ICC and repeatability to the `.point` references.
5. Stored 0.1.0 results stay valid as 0.1.0 results. Keep their recorded version. Do not relabel them.

## Roll back

Install the 0.1.0 wheel over 0.2.0. Nothing is written outside the package, so there is no data to convert. After a downgrade the 11 new references give `Unknown statistical method`, and `dynamis_stats.contracts` does not exist.

## Consumers reviewed

- **WorkoutPal PR 148** pins the 0.1.0 schema, revision, digest and 40 methods as metadata. It needs no change while it stays on 0.1.0. Its digest check correctly rejects 0.2.0 until it adopts the new catalogue file.
- **PEE 1.1 draft** exchanges method references and refusals. The envelopes here are additive, and nothing in this package implements a PEE transport.
