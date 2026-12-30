# Restricted Gaussian additive mixed growth model on a shared physical time axis.
METHODS$growth <- function(job) {
  if (!requireNamespace("mgcv", quietly=TRUE)) refuse("Install mgcv in the approved offline R library.")
  suppressPackageStartupMessages(library(mgcv))
  d <- data.frame(y=job$outcome, day=job$time, id=factor(job$group))
  if (nlevels(d$id)<8 || nlevels(d$id)>100 || min(table(d$id))<5 ||
      anyDuplicated(d[c("id","day")]) || length(unique(d$day))<10 || sd(d$y)==0)
    refuse("Need 8 to 100 people, five distinct visits each, ten distinct times and varying outcomes.")
  posterior <- identical(job$method, "growth_posterior")
  if (posterior) {
    if (packageVersion("mgcv") != "1.9.4") refuse("Conditional sampling requires mgcv 1.9-4.")
    if (nlevels(d$id)>30 || nrow(d)>600 || min(table(d$id))<6)
      refuse("Posterior sampling requires 8 to 30 people, six distinct visits each and at most 600 rows.")
    d <- d[order(d$id,d$day),]
    mid <- unname(vapply(split(seq_len(nrow(d)),d$id),function(i) i[ceiling(length(i)/2)],integer(1)))
    held <- d[mid,]
    fraction <- (held$day-d$day[mid-1])/(d$day[mid+1]-d$day[mid-1])
    baseline <- d$y[mid-1]+fraction*(d$y[mid+1]-d$y[mid-1])
    d <- d[-mid,]
    if (length(unique(d$day))<10 || sd(d$y)==0) refuse("Need ten distinct training days and variable training values after masking.")
  }
  limits <- vapply(split(d$day,d$id), range, numeric(2))
  lo <- max(limits[1,])
  hi <- min(limits[2,])
  if (lo>=hi || length(unique(d$day[d$day>=lo & d$day<=hi]))<6)
    refuse("Insufficient shared time support across people.")
  if (posterior && any(held$day < lo | held$day > hi))
    refuse("Masked visits must lie within shared time support.")
  grid <- data.frame(day=seq(lo,hi,length.out=41), id=d$id[1])
  progress(.1)
  fit <- function(k) {
    model <- tryCatch(gam(y ~ s(day,bs="cr",k=k) + s(id,bs="re"), data=d, method="REML"),
                     error=function(e) refuse("Growth fit failed. Check scale and replication."),
                     warning=function(w) refuse("Unstable growth fit. Check the time grid and replication."))
    if (!isTRUE(model$converged) || !identical(model$outer.info$conv,"full convergence") ||
        model$rank<ncol(model$Vp) || is.null(model$Vc) || model$sig2<=0)
      refuse("Growth fit or smoothing uncertainty is unresolved.")
    pred <- predict(model,grid,exclude="s(id)",se.fit=TRUE,unconditional=TRUE)
    list(model=model,mu=pred$fit,se=pred$se.fit)
  }
  a <- fit(6)
  progress(.55)
  b <- fit(10)
  m <- a$model
  err <- residuals(m)[order(d$id,d$day)]
  id <- sort(d$id)
  same <- id[-1]==id[-length(id)]
  lag <- cor(head(err,-1)[same],tail(err,-1)[same])
  if (!is.finite(lag)) refuse("No residual variation available for serial checks.")
  progress(.6)
  result <- list(curve=cbind(grid$day,a$mu,a$se,b$mu),
       diagnostics=c(sum(m$edf[m$smooth[[1]]$first.para:m$smooth[[1]]$last.para]),
                     sqrt(m$sig2),lag,max(abs(a$mu-b$mu))/sqrt(m$sig2)),
       mgcv=as.numeric(strsplit(as.character(packageVersion("mgcv")), "[.-]")[[1]]))
  if (!posterior) return(result)
  if (abs(lag)>.3 || result$diagnostics[4]>.25) refuse("Check residual dependence or basis sensitivity before sampling.")
  X <- model.matrix(m)
  L <- predict(m,grid,type="lpmatrix",exclude="s(id)")
  H <- predict(m,held,type="lpmatrix")
  P <- matrix(0,ncol(X),ncol(X))
  for (i in seq_along(m$smooth)) {
    sm <- m$smooth[[i]]
    idx <- sm$first.para:sm$last.para
    P[idx,idx] <- m$sp[i]*sm$S[[1]]
  }
  result$design <- X
  result$penalty <- P
  result$train <- d$y
  result$projection <- L
  result$accepted <- numeric(4)
  result$conditional <- sqrt(rowSums((L %*% m$Vp)*L))
  chains <- vector("list",4)
  for (i in 1:4) {
    sim <- mgcv::gam.mh(m,ns=1200,burn=300,t.df=40,rw.scale=-1)
    result$accepted[i] <- sim$accept
    chains[[i]] <- sim$bs
    progress(.6+.08*i)
  }
  draws <- do.call(rbind,chains)
  result$paths <- draws %*% t(L)
  result$prediction <- cbind(as.numeric(as.character(held$id)),held$day,held$y,baseline,
                             H %*% coef(m),sqrt(m$sig2+rowSums((H %*% m$Vp)*H)))
  errors <- sweep(draws %*% t(X),2,d$y,"-")
  result$ppc <- pchisq(rowSums(errors^2)/m$sig2,nrow(X),lower.tail=FALSE)
  progress(.98)
  result
}
METHODS$growth_posterior <- METHODS$growth
