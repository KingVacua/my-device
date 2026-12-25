# AGENTS.md - my-device

## Process rules

- Work on a branch; never commit to `main`.
- Open a pull request; merge only when every job passed (green). Never merge red.
- Never weaken, skip or remove a check, a guard or a required job.
- Leave deploy workflows, other workflows and branch protection alone unless the task names them.
- Add every CI cause or new rule to `plans/knowledge/ci-causes.md` with Cause, Evidence, Fix, Final shape where it helps, and Rule (K number).
- Never add personal data here (no names, contacts, message text or locations); `usages/phone-usages.jsonl` is append-only.
- No bypass, no token in argv, no force-push, no `--no-verify` in CI.

## Local checks before push

- Validate data: `python3 scripts/validate_usages.py`.
- Workflow files: `python3 scripts/check_workflows.py .`.
- Tests: `python3 -m unittest discover -s tests -p 'test_*.py'` (needs `pyyaml` and `jsonschema`).
- Canonical checker from `KingVacua/pre-push-audit`: `python3 scripts/check_all.py ../my-device --repo-name KingVacua/my-device`.

## When a job fails

- Read the failing job log and the matching K entry in `plans/knowledge/ci-causes.md`.
- Reproduce locally with the commands above, fix the cause, never silence the job, then rerun.

## Required checks on main

- `validate` (`.github/workflows/validate.yml`) and `check` (`.github/workflows/workflow-check.yml`).
