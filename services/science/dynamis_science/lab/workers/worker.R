# One job, one process. Reads numbers from the job folder, runs one named method, writes numbers back.
job <- commandArgs(trailingOnly = TRUE)[1]
here <- dirname(sub("^--file=", "", grep("^--file=", commandArgs(FALSE), value = TRUE)[1]))
refuse <- function(...) stop(structure(class = c("refusal", "error", "condition"), list(message = paste0(...), call = NULL)))
progress <- function(share) cat(sprintf("%.4f\n", share), file = file.path(job, "progress.txt"))

read_job <- function() {
  lines <- strsplit(readLines(file.path(job, "job.txt")), "\t", fixed = TRUE)
  out <- list()
  for (x in lines) {
    if (x[1] == "method") out$method <- x[2]
    if (x[1] == "seed") out$seed <- as.integer(x[2])
    if (x[1] == "number") out[[x[2]]] <- as.numeric(x[3])
    if (x[1] == "array") {
      shape <- as.integer(x[-(1:2)])
      value <- readBin(file.path(job, paste0(x[2], ".f64")), "double", prod(shape), endian = "little")
      out[[x[2]]] <- if (length(shape) == 2) matrix(value, shape[1], shape[2]) else value
    }
  }
  out
}
write_result <- function(result) {
  lines <- vapply(names(result), function(name) {
    value <- result[[name]]
    writeBin(as.double(value), file.path(job, paste0(name, ".f64")), endian = "little")
    paste(c(name, if (is.matrix(value)) dim(value) else length(value)), collapse = "\t")
  }, "")
  writeLines(lines, file.path(job, "done.txt"))
}

METHODS <- list()
for (file in sort(setdiff(list.files(here, "\\.R$", full.names = TRUE), file.path(here, "worker.R")))) source(file, local = FALSE)
given <- read_job()
set.seed(given$seed, kind = "Mersenne-Twister", normal.kind = "Inversion", sample.kind = "Rejection")
if (is.null(METHODS[[given$method]])) stop("unknown method ", given$method)
tryCatch(write_result(METHODS[[given$method]](given)), refusal = function(e) writeLines(conditionMessage(e), file.path(job, "refused.txt"), useBytes = TRUE))
