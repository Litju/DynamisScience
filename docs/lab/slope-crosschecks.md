# RES-1082 · External numerical cross-check

Use the original registered eight-participant precision fixture from test_random_slopes.py. In base R augment the design with independent unit innovations driving each individual's irregular residual path. Condition in coefficient space. Compare population intercept, slope and slope SD plus both future means, central interval endpoints and log predictive densities. Apply the original absolute tolerance of 1e-8. This fixture is a numerical reference only.

Separately use Julia to enumerate every ordered binary outcome for one through six observations under the measurement-value protocol. Integrate the optimal conditional payoff directly without a binomial formula. Compare all six gross gains to the registered 1e-10 absolute tolerance. Require finite values and matching output counts. These are cross-language implementations on known fixtures, not an independent human review.
