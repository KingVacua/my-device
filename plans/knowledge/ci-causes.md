# CI causes

One entry per live break. Each entry names the cause, the evidence, and the rule that stops it coming back.

## 2026-12-14 - workflow-only change started no job (K-7 / P9) - my-device

Cause (K-7): the only workflow, `validate.yml`, filters both `push` and `pull_request` on data paths (`usages/**`, `capabilities/**`). A pull request that changes only `.github/workflows/**` matches no path filter, so no job starts. That is why the action pin change in PR #2 merged with zero checks.

Evidence: PR #2 ("Pin GitHub Actions to full commit SHAs") changed `.github/workflows/validate.yml` only and merged with no check run. Commit 12aa75c is the result. Before this entry, `git ls-files .github/workflows` held one file, and both of its path filters listed data paths only.

Fix: add `.github/workflows/workflow-check.yml`. It runs on `pull_request` when `.github/workflows/**` changes, and runs `scripts/check_workflows.py`. That script parses every file in `.github/workflows/` with `yaml.safe_load` and fails on a YAML error, a missing name, trigger, job, `runs-on` or `permissions`, and an action that is not pinned to a full commit SHA. The data workflow keeps its paths and its logic; the new job does not run on data-path changes.

Rule (P9): every repository needs one check that runs on a workflow-file change. A path filter that lists only data paths leaves the workflow files unchecked. When you add a workflow or change its paths, confirm that a pull request touching only `.github/workflows/**` starts a job.
