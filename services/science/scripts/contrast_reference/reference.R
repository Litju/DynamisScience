options(digits=17)
x <- sleep$extra[sleep$group=="1"]
y <- sleep$extra[sleep$group=="2"]
contrast <- function(paired){
  fit <- t.test(y,x,paired=paired)
  c(mean(y)-mean(x),fit$conf.int,fit$p.value)
}
groups <- split(PlantGrowth$weight,PlantGrowth$group)
rank_p <- combn(names(groups),2,function(ids) {
 a <- groups[[ids[1]]]
 b <- groups[[ids[2]]]
 wilcox.test(b,a,correct=TRUE,exact=!anyDuplicated(c(a,b)))$p.value
})
omni <- oneway.test(weight~group,data=PlantGrowth)
cat(c(contrast(TRUE),contrast(FALSE),omni$statistic,omni$p.value,p.adjust(rank_p,"holm")),sep="\n")
