---
name: workspace-guard
description: Check Git identity, owner edits and data custody for DynamisScience
---

Read AGENTS.md, the active Linear issue and its register entries first.
Stay within that authority. Check Git identity, owner edits and data custody. Require C 15 GiB (target 20), D 20 GiB plus planned peak. Refuse overlap, stale ownership or a competing lease.

From services/science inspect the selection with
`python -B -m scripts.qualify_product preflight --issue RES-1103 --dry-run`.
Use the active ID. Remove --dry-run only for authorized checks under the
resource policy. Add --hosted only on GitHub-hosted Windows for synthetic work.
Record commit, tree, receipt hashes, failures and open clauses. Exit with a
documented disposition for each selected criterion or hold it open.
