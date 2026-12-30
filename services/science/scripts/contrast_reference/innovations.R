# Whiten every coefficient and OU innovation independently. Solve coefficient-space normal equations.
id <- c(rep(0:7, each=4), 0, 8)
day <- c(rep(c(0,2,5,9), 8), 12, 12)
y <- c((100 + id + day*sin(id))[1:32], 98, 108)
A <- matrix(0, nrow=34, ncol=2+18+34)
A[,1] <- 5
A[,2] <- day/2
for (p in 0:8) {
    ix <- which(id==p)
    A[ix,3+2*p] <- 3-.09*day[ix]
    A[ix,4+2*p] <- .3*sqrt(1-.3^2)*day[ix]
    previous <- NA
    for (i in ix) {
        if (is.na(previous)) {
            A[i,20+i] <- 1.5
        } else {
            rho <- exp(-(day[i]-day[previous])/3)
            A[i,21:54] <- rho*A[previous,21:54]
            A[i,20+i] <- 1.5*sqrt(1-rho^2)
        }
        previous <- i
    }
}
X <- A[1:32,]
V <- solve(diag(54)+4*crossprod(X))
m <- 4*V %*% crossprod(X,y[1:32]-100)
out <- c(100+5*m[1],m[2]/2,sqrt(V[2,2])/2)
for (i in 33:34) {
    mu <- 100+sum(A[i,]*m)
    sigma <- sqrt(.25+drop(A[i,] %*% V %*% A[i,]))
    out <- c(out,mu,qnorm(c(.025,.975),mu,sigma),dnorm(y[i],mu,sigma,log=TRUE))
}
cat(sprintf("%.17g",out))
