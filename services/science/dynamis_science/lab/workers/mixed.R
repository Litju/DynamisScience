# Linear mixed model with nlme: y ~ X + (1 | group) or (1 + first covariate | group), optional serial correlation in time.
# Columns of X arrive ready made, with the intercept first. Approximate degrees of freedom are nlme's containment rule.
METHODS$mixed_model <- function(d) {
  suppressPackageStartupMessages(library(nlme))
  y <- d$outcome; X <- as.matrix(d$design); g <- factor(d$group); slopes <- d$random_slope == 1; serial <- d$serial == 1
  n <- length(y); p <- ncol(X); m <- nlevels(g)
  if (m < 5) refuse("A mixed model needs at least 5 groups, such as athletes; ", m, " given.")
  if (sum(table(g) > 1) < 5) refuse("Fewer than 5 groups were measured more than once, so within-group change cannot be separated.")
  if (n < 5 * p + m) refuse("Too few observations for this many effects: ", n, " rows, ", p, " effects and ", m, " groups.")
  if (qr(X)$rank < p) refuse("Some predictors carry the same information, so their effects cannot be told apart.")
  colnames(X) <- paste0("x", seq_len(p)); frame <- data.frame(y = y, X, g = g)
  if (serial) { frame$t <- d$time; if (any(duplicated(frame[c("g", "t")]))) refuse("Serial correlation needs one row per group and time.") }
  fixed <- as.formula(paste("y ~ 0 +", paste(colnames(X), collapse = " + ")))
  random <- if (slopes) list(g = pdSymm(~ 1 + x2)) else list(g = pdSymm(~ 1))
  fit <- tryCatch(lme(fixed, frame, random, correlation = if (serial) corCAR1(form = ~ t | g) else NULL, method = "REML",
                      control = lmeControl(opt = "optim", maxIter = 200, msMaxIter = 400, returnObject = FALSE)),
                  error = function(e) refuse("The model did not converge, so no estimate is given. Try without random slopes or serial correlation."))
  progress(0.7)
  table <- summary(fit)$tTable; v <- as.matrix(getVarCov(fit)); q <- qt(0.975, table[, "DF"])
  if (any(!is.finite(table))) refuse("The model converged without usable standard errors.")
  r <- residuals(fit, type = "normalized"); marginal <- as.vector(X %*% fixef(fit)); total <- var(marginal) + sigma(fit)^2 + mean(rowSums((cbind(1, if (slopes) X[, 2]) %*% v) * cbind(1, if (slopes) X[, 2])))
  b <- as.matrix(ranef(fit))
  small <- min(eigen(v / max(diag(v), 1e-300), only.values = TRUE)$values) < 1e-5 || min(diag(v)) < 1e-8 * sigma(fit)^2
  list(estimate = table[, 1], se = table[, 2], df = table[, 3], p = table[, 5], low = table[, 1] - q * table[, 2], high = table[, 1] + q * table[, 2],
       group_cov = v, residual_sd = sigma(fit), serial_phi = if (serial) as.numeric(coef(fit$modelStruct$corStruct, unconstrained = FALSE)) else 0, group_effect = b,
       fitted = as.vector(fitted(fit)), residual = as.vector(r), loglik = as.numeric(logLik(fit)), r2_marginal = var(marginal) / total, singular = as.numeric(small),
       normality_p = if (n <= 5000) shapiro.test(r)$p.value else 1)
}
