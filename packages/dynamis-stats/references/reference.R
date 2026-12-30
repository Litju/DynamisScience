# Independent reference values from base R 4.6 and lme4. Run: Rscript reference.R data.txt r.tsv
# Columns: method id, result path, tolerance class, value, and how independent the row is.
# "separate": an R or lme4 routine, or a different algorithm. Everything else is "formula": the published
# formula written out again, which catches coding slips but not a wrong formula. New rows start as "formula".
separate <- paste0("^(", paste(gsub(" .*", "( .*)?", fixed = TRUE, c("descriptive.sample .*", "descriptive.quantile.type7 .*", "descriptive.mean_interval interval", "standing.* (z|rank)",
  "association.pearson_spearman .*", "association.pearson_interval .*", "trend.sen_kendall kendall_tau_b", "trend.ols .*",
  "reliability.training_share ms_within", "reliability.* ms_.*", "reliability.* icc reml", "reliability.log_error (log_bias|log_sd|magnitude_error_correlation)",
  "agreement.* bias", "agreement.heteroscedasticity .*", "agreement.limits.repeated within_variance", "agreement.deming .*",
  "contrast.paired (difference|ci|p|signed_rank_p)", "contrast.independent (pairs.(ci|p|df|rank_p)|rank_holm|omnibus.*)",
  "contrast.repeated (omnibus.gg.(statistic|p)|omnibus.friedman.*|pairs.*|p_holm)", "multiplicity.holm .*",
  "simulation.ensemble .*", "simulation.paired_designs .*", "simulation.window time_.*", "uncertainty.normal_mc .*")), collapse = "|"), ")$")
lines <- grep("^#", readLines(commandArgs(TRUE)[1]), invert = TRUE, value = TRUE)
for (l in strsplit(lines, " ")) assign(l[1], as.numeric(l[-1]))
con <- file(commandArgs(TRUE)[2], "wb")
out <- function(id, path, v, tol = "closed_form") for (i in seq_along(v))
  writeLines(paste(id, if (length(v) > 1) paste0(path, ".", i - 1) else path, tol, sprintf("%.17g", v[i]),
    if (grepl(separate, sub(" +", " ", paste(id, gsub("\\.?[0-9]+(?=\\.|$)", "", path, perl = TRUE), if (tol == "reml") tol else "") |> trimws()))) "separate" else "formula", sep = "\t"), con)
D <- "distribution"

# Description
id <- "descriptive.sample"
out(id, "mean", mean(x)); out(id, "variance", var(x)); out(id, "sd", sd(x)); out(id, "median", median(x))
out(id, "quartiles", unname(quantile(x, c(.25, .75)))); out(id, "iqr", IQR(x)); out(id, "mad", mad(x, constant = 1)); out(id, "total", sum(x))
out("descriptive.quantile.type7", "", unname(quantile(x, .9)))
ci <- t.test(x)$conf.int; out("descriptive.mean_interval", "interval", ci, D); out("descriptive.mean_interval", "se", sd(x) / sqrt(length(x)))
for (s in list(c("standing.workoutpal", 1.4826), c("standing.sportsagentslab", 1 / qnorm(.75)))) {
  out(s[1], "z", as.numeric(scale(c(15), mean(x), sd(x)))); out(s[1], "robust_z", (15 - median(x)) / mad(x, constant = as.numeric(s[2])))
  out(s[1], "percentile", 100 * (mean(x < 15) + mean(x == 15) / 2)); out(s[1], "rank", rank(-c(15, x), ties.method = "min")[1])
}
for (s in c("positive_mean", "positive_values")) out(paste0("descriptive.cv.", s), "", 100 * sd(x) / mean(x))
out("descriptive.cv.absolute_mean", "", 100 * sd(-x) / abs(mean(-x)))
fit <- lm(y ~ x); id <- "association.pearson_spearman"
out(id, "pearson", cor(x, y)); out(id, "spearman", cor(x, y, method = "spearman")); out(id, "r_squared", summary(fit)$r.squared)
out(id, "intercept", unname(coef(fit)[1])); out(id, "slope", unname(coef(fit)[2]))
out("association.pearson_interval", "", cor.test(x, y)$conf.int, D)
r <- cor(x, y, method = "spearman"); out("association.spearman_interval", "", tanh(atanh(r) + c(-1, 1) * qnorm(.975) * sqrt((1 + r^2 / 2) / (length(x) - 3))), D)
d <- outer(y, y, "-") / outer(t, t, "-"); out("trend.sen_kendall", "sen_slope", median(d[lower.tri(d)])); out("trend.sen_kendall", "kendall_tau_b", cor(t, y, method = "kendall"))
fit <- lm(y ~ t); id <- "trend.ols"
out(id, "slope", unname(coef(fit)[2])); out(id, "intercept", unname(coef(fit)[1])); out(id, "se", summary(fit)$coefficients[2, 2]); out(id, "residual_sd", sigma(fit)); out(id, "interval", unname(confint(fit)[2, ]), D)

# Reliability, from fitted ANOVA tables
ul <- list(u1, u2, u3, u4); v <- unlist(ul); f <- factor(rep(1:4, lengths(ul))); ms <- anova(lm(v ~ f))[["Mean Sq"]]
N <- length(v); k0 <- (N - sum(lengths(ul)^2) / N) / 3; comp <- (ms[1] - ms[2]) / k0
id <- "reliability.training_share"; out(id, "between_variance_raw", comp); out(id, "ms_within", ms[2]); out(id, "between_share", comp / (comp + ms[2]))
M <- matrix(m, ncol = 3, byrow = TRUE); n <- 8
icc <- function(M, model) {
  n <- nrow(M); k <- ncol(M); long <- data.frame(v = c(t(M)), s = factor(rep(1:n, each = k)), o = factor(rep(1:k, n)))
  two <- anova(lm(v ~ s + o, long))[["Mean Sq"]]; one <- anova(lm(v ~ s, long))[["Mean Sq"]]
  B <- two[1]; C <- two[2]; E <- two[3]; W <- one[2]
  if (model == "agreement") {
    e <- (B - E) / (B + (k - 1) * E + k * (C - E) / n); a <- k * e / (n * (1 - e)); b <- 1 + k * e * (n - 1) / (n * (1 - e))
    df <- (a * C + b * E)^2 / ((a * C)^2 / (k - 1) + (b * E)^2 / ((n - 1) * (k - 1)))
    FL <- qf(.975, n - 1, df); FU <- qf(.975, df, n - 1)
    ci <- c(n * (B - FL * E) / (FL * (k * C + (k * n - k - n) * E) + n * B), n * (FU * B - E) / (k * C + (k * n - k - n) * E + n * FU * B))
    s <- E
  } else {
    s <- if (model == "one_way") W else E; d2 <- if (model == "one_way") n * (k - 1) else (n - 1) * (k - 1)
    e <- (B - s) / (B + (k - 1) * s); q <- B / s / c(qf(.975, n - 1, d2), 1 / qf(.975, d2, n - 1)); ci <- (q - 1) / (q + k - 1)
  }
  dfe <- if (model == "one_way") n * (k - 1) else (n - 1) * (k - 1)
  list(e = e, ci = ci, ms = two, sem = sqrt(s), error = sqrt(s * dfe / qchisq(c(.975, .025), dfe)))
}
ids <- c(one_way = "reliability.icc.one_way", consistency = "reliability.icc.consistency", agreement = "reliability.icc.agreement")
for (model in names(ids)) {
  z <- icc(M, model)
  for (id in c(ids[[model]], paste0(ids[[model]], ".point"))) { out(id, "icc", z$e); out(id, "ms_subject", z$ms[1]); out(id, "ms_occasion", z$ms[2]); out(id, "ms_error", z$ms[3]); out(id, "sem", z$sem) }
  out(ids[[model]], "interval", z$ci, D); out(ids[[model]], "error_interval", z$error, D)
}
for (id in c("reliability.repeatability", "reliability.repeatability.point")) { z <- icc(M[, 1:2], "consistency"); out(id, "icc", z$e); out(id, "typical_error", sd(M[, 2] - M[, 1]) / sqrt(2)) }
out("reliability.repeatability", "error_interval", sd(M[, 2] - M[, 1]) / sqrt(2) * sqrt(7 / qchisq(c(.975, .025), 7)), D)
z <- icc(M, "agreement"); for (id in c("reliability.rater", "reliability.rater.point")) out(id, "icc", z$e); out("reliability.rater", "interval", z$ci, D)
long <- data.frame(v = c(t(M)), s = factor(rep(1:n, each = 3)), o = factor(rep(1:3, n)))
vc <- function(fit) { v <- as.data.frame(lme4::VarCorr(fit)); setNames(v$vcov, v$grp) }
opt <- lme4::lmerControl(optCtrl = list(xtol_abs = 1e-12, ftol_abs = 1e-12))
reml <- function(ids, w) for (id in ids) out(id, "icc", w[["s"]] / sum(w), "reml")
w <- vc(lme4::lmer(v ~ (1 | s), long, control = opt)); reml(paste0(ids[["one_way"]], c("", ".point")), w)
w <- vc(lme4::lmer(v ~ o + (1 | s), long, control = opt)); reml(paste0(ids[["consistency"]], c("", ".point")), w)
w <- vc(lme4::lmer(v ~ (1 | s) + (1 | o), long, control = opt)); reml(c(paste0(ids[["agreement"]], c("", ".point")), "reliability.rater", "reliability.rater.point"), w)
w <- vc(lme4::lmer(v ~ o + (1 | s), droplevels(long[long$o != 3, ]), control = opt)); reml(c("reliability.repeatability", "reliability.repeatability.point"), w)
L <- log(M[, 1:2]); dl <- L[, 2] - L[, 1]; id <- "reliability.log_error"
out(id, "log_bias", mean(dl)); out(id, "log_sd", sd(dl)); out(id, "error_cv", 100 * (exp(sd(dl) / sqrt(2)) - 1)); out(id, "ratio_limits", exp(mean(dl) + c(-1, 1) * qnorm(.975) * sd(dl)), D)
out(id, "magnitude_error_correlation", cor(rowMeans(L), abs(dl - mean(dl))))
out("reliability.error_cv", "", 100 * 1.7 / 52.3); out("change.detectable", "", qnorm(.975) * sqrt(1.7^2 + 2.1^2), D)
out("change.meaningful", "swc", .2 * 7.5); out("change.scoped", "mdc", qnorm(.95) * sqrt(2) * 1.7, D); out("change.scoped", "change_interval", 5 + c(-1, 1) * qnorm(.95) * sqrt(2) * 1.7, D)
out("change.personal_variation", "half_mean_squared_difference", mean(diff(x)^2) / 2)
q <- length(diff(x)); R <- toeplitz(c(1, -.5, rep(0, q - 2))); out("change.personal_variation", "effective_df", sum(diag(R))^2 / sum(R^2))
post <- 1 / (1 / .8 + 1 / 2.5); out("change.shrink", "shrunk", post * (2.1 / .8 + 1 / 2.5)); out("change.shrink", "weight", 2.5 / 3.3)
tau2 <- var(change) - mean(change_var); out("change.shrink_empirical", "prior_variance", tau2)
out("change.shrink_empirical", "estimates.0.shrunk", (change[1] / .8 + mean(change) / tau2) / (1 / .8 + 1 / tau2))

# Agreement
e <- b - a; n <- length(e)
for (id in c("agreement.errors", "agreement.prescription", "agreement.limits.single")) { out(id, "bias", mean(e)); out(id, "mae", mean(abs(e))); out(id, "rmse", sqrt(mean(e^2))) }
out("agreement.prescription", "descriptive_limits", mean(e) + c(-1.96, 1.96) * sd(e))
id <- "agreement.limits.single"; out(id, "limits", mean(e) + c(-1, 1) * qnorm(.975) * sd(e), D); out(id, "limit_se_core", sd(e) * sqrt(3 / n)); out(id, "limit_se_normal", sd(e) * sqrt(1 / n + qnorm(.975)^2 / (2 * (n - 1))), D)
h <- lm(e ~ I((a + b) / 2)); id <- "agreement.heteroscedasticity"; out(id, "slope", unname(coef(h)[2])); out(id, "intercept", unname(coef(h)[1])); out(id, "rank_association", cor((a + b) / 2, abs(resid(h)), method = "spearman"))
s <- factor(subject); ms <- anova(lm(e ~ s))[["Mean Sq"]]; k0 <- (n - sum(table(s)^2) / n) / 3; raw <- (ms[1] - ms[2]) / k0; id <- "agreement.limits.repeated"
out(id, "within_variance", ms[2]); out(id, "between_variance_raw", raw); out(id, "limits", mean(e) + c(-1, 1) * qnorm(.975) * sqrt(max(raw, 0) + ms[2]), D)
lambda <- 1.5; ax <- eigen(cov(cbind(a * sqrt(lambda), b)))$vectors[, 1]; sl <- ax[2] / ax[1] * sqrt(lambda); out("agreement.deming", "slope", sl); out("agreement.deming", "intercept", mean(b) - sl * mean(a))
ij <- combn(n, 2); S <- sort((b[ij[2, ]] - b[ij[1, ]]) / (a[ij[2, ]] - a[ij[1, ]])); K <- sum(S < -1); S <- S[S != -1]; NN <- length(S); id <- "agreement.passing_bablok"
sl <- if (NN %% 2) S[(NN + 1) / 2 + K] else mean(S[NN / 2 + K + 0:1]); out(id, "slope", sl); out(id, "intercept", median(b - sl * a))
C <- qnorm(.975) * sqrt(n * (n - 1) * (2 * n + 5) / 18); M1 <- round((NN - C) / 2); out(id, "slope_interval", c(S[M1 + K], S[NN - M1 + 1 + K]))

# Contrasts on independent people
hedges <- function(df) 1 - 3 / (4 * df - 1)
q <- t.test(b, a, paired = TRUE); id <- "contrast.paired"; dz <- hedges(n - 1) * mean(e) / sd(e); out(id, "difference", unname(q$estimate)); out(id, "ci", q$conf.int, D); out(id, "p", q$p.value, D)
out(id, "signed_rank_p", wilcox.test(b, a, paired = TRUE, exact = TRUE)$p.value, D); out(id, "g_difference", dz); out(id, "g_difference_ci", sapply(c(.975,.025), function(q) uniroot(function(ncp) pt(sqrt(n)*mean(e)/sd(e), n-1, ncp=ncp)-q, c(-30,30), tol=1e-12)$root/sqrt(n))); v <- (var(a) + var(b)) / 2; gav <- mean(e) / sqrt(v); jj <- hedges(n - 1)
out(id, "g_rms_ci", jj * (gav + c(-1.96, 1.96) * sqrt(var(e) / (n * v) + mean(e)^2 * (var(a)^2 + var(b)^2 + 2 * cov(a, b)^2) / (8 * (n - 1) * v^3)))); out(id, "g_rms", hedges(n - 1) * mean(e) / sqrt((var(a) + var(b)) / 2))
G <- list(g1, g2, g3); v <- unlist(G); f <- factor(rep(1:3, lengths(G))); id <- "contrast.independent"; pairs <- list(c(1, 2), c(1, 3), c(2, 3)); ranks <- c()
for (i in 1:3) {
  p1 <- G[[pairs[[i]][1]]]; p2 <- G[[pairs[[i]][2]]]; q <- t.test(p2, p1); P <- paste0("pairs.", i - 1, "."); se <- q$stderr
  out(id, paste0(P, "ci"), q$conf.int, D); out(id, paste0(P, "p"), q$p.value, D); out(id, paste0(P, "df"), unname(q$parameter))
  pooled <- summary(lm(c(p1, p2) ~ rep(0:1, c(length(p1), length(p2)))))$sigma; out(id, paste0(P, "g_pooled"), hedges(length(p1) + length(p2) - 2) * (mean(p2) - mean(p1)) / pooled)
  gp <- hedges(length(p1) + length(p2) - 2) * (mean(p2) - mean(p1)) / pooled; NN <- length(p1) + length(p2); out(id, paste0(P, "g_pooled_ci"), gp + c(-1.96, 1.96) * sqrt(NN / (length(p1) * length(p2)) + gp^2 / (2 * NN)))
  out(id, paste0(P, "games_howell_p"), ptukey(abs(mean(p2) - mean(p1)) / se * sqrt(2), 3, q$parameter, lower.tail = FALSE), "studentized_range")
  out(id, paste0(P, "games_howell_ci"), mean(p2) - mean(p1) + c(-1, 1) * unname(qtukey(.95, 3, q$parameter)) * se / sqrt(2), "studentized_range")
  ranks[i] <- wilcox.test(p2, p1, exact = TRUE)$p.value; out(id, paste0(P, "rank_p"), ranks[i], D)
}
out(id, "rank_holm", p.adjust(ranks, "holm"), D); q <- oneway.test(v ~ f); out(id, "omnibus.welch.statistic", unname(q$statistic)); out(id, "omnibus.welch.p", q$p.value, D); q <- kruskal.test(v, f); out(id, "omnibus.kruskal.statistic", unname(q$statistic)); out(id, "omnibus.kruskal.p", q$p.value, D)
id <- "contrast.repeated"; fit <- lm(M ~ 1); q <- anova(fit, X = ~1, test = "Spherical"); # anova.mlm loses about nine digits in F here, so F comes from the additive two-way table.
out(id, "omnibus.gg.statistic", anova(lm(v ~ s + o, long))[["F value"]][2]); out(id, "omnibus.gg.p", q[1, "G-G Pr"], D)
SS <- cov(M %*% contr.helmert(3) %*% diag(1 / sqrt(colSums(contr.helmert(3)^2)))); out(id, "omnibus.gg.epsilon", sum(diag(SS))^2 / (2 * sum(SS^2)))
q <- friedman.test(M); out(id, "omnibus.friedman.statistic", unname(q$statistic)); out(id, "omnibus.friedman.p", q$p.value, D)
prs <- list(c(1, 2), c(1, 3), c(2, 3)); for (i in 1:3) { q <- t.test(M[, prs[[i]][2]], M[, prs[[i]][1]], paired = TRUE); out(id, paste0("pairs.", i - 1, ".difference"), unname(q$estimate)); out(id, paste0("pairs.", i - 1, ".ci"), q$conf.int, D) }
ps <- sapply(list(c(1, 2), c(1, 3), c(2, 3)), function(i) t.test(M[, i[2]], M[, i[1]], paired = TRUE)$p.value); out(id, "p_holm", p.adjust(ps, "holm"), D)
out("multiplicity.holm", "", p.adjust(p, "holm"))

# Simulation and propagation
N <- 2:100000; out("simulation.precision", "replicates", N[which(qt(.975, N - 1) * 3 / sqrt(N) <= .5)[1]])
w <- c(2, -1, .5)^2 * c(1, 3, 4)^2 / 12; out("simulation.additive_sobol", "variance", sum(w)); out("simulation.additive_sobol", "first", w / sum(w))
q <- t.test(x); out("simulation.ensemble", "mean_interval", q$conf.int, D); out("simulation.ensemble", "mcse", q$stderr); q <- t.test(y - x); out("simulation.paired_designs", "summary.mean_interval", q$conf.int, D); out("simulation.paired_designs", "summary.mean", unname(q$estimate))
out("simulation.refinement", "order", log2((1.3 - 1.08) / (1.08 - 1.02)))
simpson <- function(g) sum(diff(t) / 6 * (g(head(y, -1)) + 4 * g((head(y, -1) + tail(y, -1)) / 2) + g(tail(y, -1))))
id <- "simulation.window"; out(id, "time_integral", simpson(identity)); out(id, "time_mean", simpson(identity) / 25); out(id, "time_rms", sqrt(simpson(function(z) z^2) / 25)); out(id, "sample_rms", sqrt(mean(y^2)))
J <- matrix(jacobian, 2, byrow = TRUE); V <- J %*% matrix(sigma, 3) %*% t(J); for (i in 1:2) out("uncertainty.linear", as.character(i - 1), V[i, ]); for (i in 1:2) out("uncertainty.normal_mc", paste0("covariance.", i - 1), V[i, ], "monte_carlo")
close(con)
