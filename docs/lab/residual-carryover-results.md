# Residual carryover sensitivity results

[Protocol](residual-carryover-protocol.md) and [per-world results](residual-carryover-results.jsonl). Run `python -m scripts.qualify_carryover` in services/science. All 2,048 synthetic panels ran without refusal or error. All endpoints were ordered. Maximum absolute discrepancy against the independent scalar posterior was below 9e-15.

| Period-two shifts after A and B | Unadjusted posterior | Known shifts subtracted | Envelope at bound 2 |
|---|---:|---:|---:|
| 0, 0 |475|475|511|
| 2, −2 |309|479|495|
| 2, 2 |477|477|512|
| 5, −5 |10|481|144|

Entries count generated population contrasts covered among 512 prior-predictive panels per row. All four corrected fits and the three in-bound envelopes met the 90% screen. At 95% coverage, Monte Carlo standard error is about one percentage point. The known shifts are an oracle available to the simulation. The registered envelope uses only the bound. Its poor coverage outside the bound and the unadjusted failure under differential carryover rule out an unconditional claim. A common additive shift cancels in the balanced population contrast but can distort individual estimates.
