# my-device hardening audit

Date: 2026-12-19

## Scope

`KingVacua/my-device` records phone device usages and capabilities. Its live
checks are `validate.yml` (usage log, schema and capabilities), `workflow-check.yml`
(workflow policy check with `scripts/check_workflows.py`), the pre-push hook
`hooks/pre-push-audit.sh`, and `install.sh`.

The usage log is intentionally empty in the public repository. No personal data
belongs here.

## Risks found and fixed

| Risk | File | Fix | Test | Result |
|---|---|---|---|---|
| Missing, corrupt, wrong-type or non-UTF-8 schema, usage or capabilities files crashed the inline validator with a traceback and local paths | `.github/workflows/validate.yml`, `scripts/validate_usages.py` | Extracted the check to a standard-library script. Safe bounded reads, plain `Error:` line for file/schema problems, exit 1 | `ValidatorTests.test_missing_usage_file_plain_error`, `test_missing_capabilities_file_plain_error`, `test_missing_or_corrupt_schema_plain_error`, `test_corrupt_capabilities_json_plain_error`, `test_corrupt_usage_line_plain_without_echoing_secret`, `test_invalid_utf8_plain_error` | pass |
| `recorded_at` had `format: date-time` but `jsonschema` was created without a format checker, so bad timestamps passed | `scripts/validate_usages.py` | Validate RFC 3339 date-time with date and offset checks | `test_invalid_timestamp_rejected` | pass |
| Capabilities file only checked for a top-level `capabilities` key; bad entries, duplicate ids and dangling `capability_id` references passed | `scripts/validate_usages.py` | Validate top-level fields, required capability fields, types, status, duplicate ids and usage references | `test_capabilities_wrong_shape_fails_plainly`, `test_bad_capability_entries_fail_plainly`, `test_unknown_capability_reference_rejected` | pass |
| JSON Schema error messages echoed field values or hostile field names; duplicate JSON keys were accepted | `scripts/validate_usages.py` | Print field paths and generic reasons only; sanitize unsafe field names; reject unknown fields and duplicate keys; reject duplicate usage ids | `test_bad_usage_fields_and_unknown_fields_fail_plainly`, `test_duplicate_usage_id_rejected`, `test_duplicate_json_keys_rejected` | pass |
| Symlinked usage/schema/capability paths were followed outside the repository; unbounded files were read | `scripts/validate_usages.py` | Refuse symlinks in every path part; require regular files; 1 MiB cap per file; sorted findings | `test_symlinked_usage_file_refused_without_reading_target`, `test_symlinked_usage_directory_refused`, `test_oversized_usage_file_rejected_plainly`, `test_output_is_sorted_and_deterministic_across_concurrent_runs` | pass |
| Bad validator arguments were not refused | `scripts/validate_usages.py` | Reject arguments with a plain usage error, exit 2 | `test_bad_arguments_refused_plainly` | pass |
| `check_workflows.py` crashed on non-UTF-8 files and mixed-type job keys, followed symlinked files or directories, read unbounded files, accepted wrong-type fields and echoed hostile action refs | `scripts/check_workflows.py` | Catch read/decode/YAML errors as findings; validate field types; refuse symlinks; 256 KiB cap; sanitize names; sorted findings | `CheckWorkflowsTests.test_non_utf8_workflow_no_traceback`, `test_mixed_job_key_types_no_traceback`, `test_symlinked_workflow_refused`, `test_symlinked_workflows_directory_refused`, `test_oversized_workflow_rejected_plainly`, `test_hostile_action_ref_not_echoed`, `test_wrong_type_fields_fail_plainly` | pass |
| `install.sh` followed a symlinked pre-push hook and overwrote the target outside the repository; followed a symlinked hooks directory; accepted extra arguments; echoed a local source path; restored a symlinked backup | `install.sh` | Refuse symlinked hook, hooks directory and source; atomic temp-then-rename install and restore; choose only regular backups; reject extra arguments; plain errors without local paths | `InstallTests.test_install_refuses_symlink_hook_without_touching_target`, `test_install_refuses_symlink_hooks_directory`, `test_install_rejects_extra_argument`, `test_missing_source_error_does_not_echo_local_path`, `test_uninstall_does_not_restore_symlink_backup`, `test_install_and_status_in_temp_repo` | pass |
| Pre-push hook ignored unknown arguments and appended its audit log through a symlink outside the repository; failure text was not JSON-escaped | `hooks/pre-push-audit.sh` | Reject unknown arguments with a plain usage error, exit 2; skip a symlinked log with a plain warning; escape failure text for JSON | `HookTests.test_unknown_argument_refused_plainly`, `test_log_symlink_not_written` | pass |
| Validator path changes did not start `validate-usages` | `.github/workflows/validate.yml` | Add `scripts/validate_usages.py` to both push and pull_request path filters | existing workflow check (`CheckWorkflowsTests.test_good_workflow_passes`) | pass |

## Limits and decisions for Jermont

- File caps are 1 MiB for each data/schema/capabilities file and 256 KiB for each workflow file.
- A schema file with an unsupported JSON Schema keyword now fails plainly instead of being partly ignored.
- Usage `id` and `action` must be non-empty strings. Capability ids, domains, status and actions are validated. Top-level `device` and `updated_at` are type/date checked when present; `capabilities` is required.
- `recorded_at` and `updated_at` must be RFC 3339 date-time strings with an offset or `Z`.
- Duplicate usage ids and duplicate capability ids are rejected. Unknown fields in usages, capabilities and capability entries are rejected.
- The validator uses only the Python standard library. The workflow no longer runs `pip install jsonschema==4.26.0`.
- Tests are in `tests/test_hardening.py`. They run with `python3 -m unittest discover -s tests -p 'test_*.py'`, and the installed pre-push hook detects them. They are not wired into a CI workflow; `validate.yml` calls only `scripts/validate_usages.py`.
- `workflow-check.yml` still watches only `.github/workflows/**`; a change to `scripts/check_workflows.py` alone starts no CI job.
- The pre-push hook is a shared copy. Fixes here may need to be copied back to the canonical repository if it owns one.

## Checks run

- `python3 -m unittest discover -s tests -p 'test_*.py'` (36 tests): OK
- `python3 scripts/validate_usages.py`: OK (`checked 0 usage line(s)`)
- `python3 scripts/check_workflows.py`: OK (`OK;WORKFLOWS:2`)
- `bash hooks/pre-push-audit.sh --check`: PUSH ALLOWED (tests passed; no applicable linters)
- `bash -n install.sh hooks/pre-push-audit.sh`: OK
