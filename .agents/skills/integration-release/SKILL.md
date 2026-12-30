---
name: integration-release
description: Review all 15 bases, trees, reviews and checks for DynamisScience
---

Read AGENTS.md, the active Linear issue and its register entries first.
Stay within that authority. Review all 15 bases, trees, reviews and checks. Inspect isolated SBOM, hashes, backup and rollback evidence. Refuse stale heads, unapproved merges or distribution.

From services/science inspect the selection with
`python -B -m scripts.qualify_product candidate --issue RES-1103 --dry-run`.
Use the active ID. Remove --dry-run only for authorized checks under the
resource policy. Add --hosted only on GitHub-hosted Windows for synthetic work.
Record commit, tree, receipt hashes, failures and open clauses. Exit with a
documented disposition for each selected criterion or hold it open.
