# Restricted Gaussian additive mixed growth model on a shared physical time axis.
METHODS$growth <- function(job) {
  if (!requireNamespace("mgcv", quietly=TRUE)) refuse("Install mgcv in the approved offline R library.")
  suppressPackageStartupMessages(library(mgcv))
  d <- data.frame(y=job$outcome, day=job$time, id=factor(job$group))
  if (nlevels(d$id)<8 || nlevels(d$id)>100 || min(table(d$id))<5 ||
      anyDuplicated(d[c("id","day")]) || length(unique(d$day))<10 || sd(d$y)==0)
    refuse("Need 8 to 100 people, five distinct visits each, ten distinct times and varying outcomes.")
  limits <- vapply(split(d$day,d$id), range, numeric(2))
  lo <- max(limits[1,])
  hi <- min(limits[2,])
  if (lo>=hi || length(unique(d$day[d$day>=lo & d$day<=hi]))<6)
    refuse("Insufficient shared time support across people.")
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
  progress(.95)
  list(curve=cbind(grid$day,a$mu,a$se,b$mu),
       diagnostics=c(sum(m$edf[m$smooth[[1]]$first.para:m$smooth[[1]]$last.para]),
                     sqrt(m$sig2),lag,max(abs(a$mu-b$mu))/sqrt(m$sig2)),
       mgcv=as.numeric(strsplit(as.character(packageVersion("mgcv")), "[.-]")[[1]]))
}
