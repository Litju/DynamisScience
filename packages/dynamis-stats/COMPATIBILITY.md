# Compatibility and migration

## 0.3.1 private candidate

This correction uses contract-3 and result-3. Request-1 and local-1 remain stable.
Integer counts, seeds and numeric IDs accept integral binary64 values from
−9007199254740991 through 9007199254740991, subject to each argument’s tighter
bounds. Decimal and exponent spellings have identical meaning. Booleans and
fractions are refused. Text IDs remain distinct. The type 7 singleton returns
its sole observation. The schema checks individual bounds. Kernels also check
alignment, eligible complete cases, aggregate budgets and numerical resolution.

Validate result-3 against fixtures/envelope.schema.json and run
`contracts.verify_evidence(request, envelope)` in the recorded runtime for
exact replay. This checks value, provenance, restrictions and all three hashes
even if an altered envelope was rehashed. A different runtime or platform can
require the original environment. Retain the trusted source receipt separately.

Each returned interval has one path. Present bounds are nominal. Restricted
designs and unavailable optional inference are withheld. Unresolved slope ranks,
noncentral inversion and zero replicate spread are undefined. Point-only ICC
and inapplicable two-group Games–Howell bounds are not_requested. Withheld or
undefined entries require restricted status. A standalone undefined correlation
still refuses with INTERVAL_UNDEFINED. No state grants scientific acceptance.

## 0.3.0 historical candidate

This is an opt-in change to output semantics. Keep the original wheel, source, catalogue digest and evidence together for replay. Do not replace a wheel under an old version. Applications that cannot consume result-2 must remain pinned. The local-1 reference and request-1 parameter names remain stable. Select the package revision before executing any reference.

| Version | Source for historical replay | Catalogue |
| --- | --- | --- |
| 0.1.0 | 3daa888103b4d3b275195d26a9bf1b211801c040 | catalogue-0.1.0.json |
| 0.2.0 | 9ed56f887ca097dba727e83f1081907f91d924ed | catalogue-0.2.0.json |
| 0.3.0 | 3eb0068386c2c72939a0928ed83659ecfde2fed1 | catalogue-0.3.0.json |
| 0.3.1 | source_commit in build-receipt.json | catalogue-0.3.1.json |

The historical 0.2.0 wheel SHA-256 is 812aaeb946e8551d29ce5935428c6e60e551a979788cfeacee1fdbcbcc4eb9ee. The previous Python sorted JSON profile remains available as registry.digest for historical records. Old result-1 hashes cover values only and do not bind qualification. Preserve original JSON number types and bytes for historical replay. Never convert an old digest to a new claim.

For new evidence, parse with canonical.parse before evaluate. Validate the envelope, then use canonical.digest on the request, value and whole result excluding evidence_sha256 itself. This last digest binds the status, scientific restrictions, runtime and provenance. Verify it against a trusted receipt. A digest alone does not authenticate an issuer. The jcs-2 profile uses UTF-8, UTF-16 key order, ECMAScript binary64 formatting, no Unicode normalization and no duplicate, surrogate or __proto__ members. Use strings for large identifiers. Compare separately computed numbers with the tolerances in references/tolerances.json before creating fresh evidence. Equivalent rounded displays cannot establish identity. Run node --experimental-strip-types fixtures/verify.ts for the TypeScript checks. The contract and result versions advance independently of the reference.

### Scientific restrictions

* The agreement ICC for two occasions has one occasion degree of freedom. Withhold its F interval and df, including through repeatability and rater calls. Report the ICC and separately labelled paired typical-error uncertainty. A simultaneous Bonferroni projection of the three balanced normal mean squares is conservative. Its width is dominated by one occasion degree of freedom. See references/alternatives.py.
* For paired and repeated contrasts invert the noncentral t distribution at .975 and .025 for the population mean difference divided by the difference SD. Divide noncentrality by sqrt(n). Hedges correction applies to the point only. The inversion requires independent normal differences and is withheld for unresolved roots or |t| >= 10000. It does not apply to the correlated marginal RMS denominator.
* The RMS effect needs five complete pairs. Withhold its delta interval below twelve complete pairs, the smallest independently formula-checked input in the reference set. Twelve is an operational restriction, not a coverage guarantee. At larger sizes it remains nominal under joint normality. Replacing 1.96 with a t critical value is only a sensitivity analysis. Use complete people after aggregation. No interval is empirically approved.
* A standalone undefined correlation interval is a refusal. Retrieve the point via association.pearson_spearman. Strict identifier, scope and finite-number checks can reject previously accepted ambiguous inputs.

### Product handoff

RES-1058 documents 01, 02A–C and 03 hold source custody, the method-by-product analysis and the architecture decision. fixtures/scope-0.3.1.json maps their 50 rows to the exact stable subset. Empty rows have no stable provider. The separate experimental catalogue grants no additional stable capability. Product eligibility, unit conversion, consent, source identities and historical records stay with the originating product. The package has no network or data service.

| Owner | Offline check and migration boundary |
| --- | --- |
| WorkoutPal | PR #148 head 12e0432486a1fdf932b6bcb32c56ea6869b26ea0 binds PEE 1.1.0 draft metadata to all 40 historical 0.1.0 entries. Keep that pin and the release hold. No replacement contract or activation. |
| SportsAgentsLab | Select the measurement-compatible reference population upstream. Preserve the named MAD policy and rater identities. Limit ICC interpretation to the declared design. |
| DynamisSimBench | Align model revision, design, seed and replicate. Keep fixed runs descriptive. MCSE measures sampling precision only. |
| DynamisScience | The local Python adapter resolves references. Existing direct lab comparisons remain product migration work under RES-1070. No UI or worker change here. |

Reinstall the previous pinned wheel and historical fixtures to roll back. Recompute only as a new analysis with a fresh identity. Never treat a missing provider or withheld interval as zero. Independent engineering, scientific and owner distribution decisions remain pending.

## Historical 0.2.0 migration notes


### Historical identity

Every distinct package content has its own version. `0.1.0` was reused for two different contents on development branches: the published package, and one that also contained `research.py`. Only the first is the historical `0.1.0`.

| | 0.1.0 | 0.2.0 |
| --- | --- | --- |
| Reference schema | `dynamis-stats/local-1` | unchanged |
| Stable methods | 40 | 51: the same 40 and 11 additions |
| Catalogue SHA-256 | `b3408643d4effb66ea4dfe04a4315ffdf616a1e350c95f72451ecea4ae8495af` | see `fixtures/catalogue-0.2.0.json` |
| Experimental methods | none | 8, only in `dynamis_stats.research` |

A consumer pinned to the 0.1.0 digest keeps working: `registry.historical("0.1.0")` rebuilds that catalogue exactly, and `fixtures/catalogue-0.1.0.json` is the same document. Do not compare the 0.2.0 catalogue with the old digest.

### 0.1.0 to 0.2.0

- Every 0.1.0 method reference still resolves, with the same method version, policy, units rule, estimand and result fields.
- Results for ordinary inputs are the same to the last bit. `references/parity.py` checks this against the published source for 19 kernels, and CI runs it.
- Refusals are still `ValueError` (now the subclass `Refusal`, with a `.code`). A missing runtime is still `ImportError`.

### Changes in 0.2.0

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
