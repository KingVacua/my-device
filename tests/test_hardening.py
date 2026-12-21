"""Adversarial tests for my-device validation, workflow check and hook install."""

from __future__ import annotations

import concurrent.futures
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
VALIDATOR = REPO / 'scripts' / 'validate_usages.py'
CHECK_WORKFLOWS = REPO / 'scripts' / 'check_workflows.py'
INSTALL = REPO / 'install.sh'
HOOK = REPO / 'hooks' / 'pre-push-audit.sh'
SCHEMA_SOURCE = REPO / 'usages' / 'schema.json'

USAGE_FILE = 'usages/phone-usages.jsonl'
CAPS_FILE = 'capabilities/phone-capabilities.json'
SCHEMA_FILE = 'usages/schema.json'
VALID_USAGE = {
    'id': '2026-10-25T21:35:00Z-1',
    'recorded_at': '2026-10-25T21:35:00Z',
    'device': 'phone',
    'category': 'app',
    'action': 'opened',
    'capability_id': 'apps.open',
    'detail': 'Example app',
    'source': 'user',
}
VALID_CAPS = {
    'device': 'phone',
    'updated_at': '2026-10-25T21:35:00Z',
    'capabilities': [
        {
            'id': 'apps.open',
            'domain': 'app',
            'actions': ['open', 'launch'],
            'status': 'available',
            'detail': 'Open an installed app or a URL.',
        }
    ],
}


def env_for(root: Path) -> dict[str, str]:
    env = os.environ.copy()
    env['TMPDIR'] = str(root / 'tmp')
    env['PYTHONDONTWRITEBYTECODE'] = '1'
    (root / 'tmp').mkdir(parents=True, exist_ok=True)
    return env


def write_fixture(root: Path, *, schema: object | None = None,
                  caps: object | None = None, usages: object | None = None) -> None:
    (root / 'usages').mkdir(parents=True, exist_ok=True)
    (root / 'capabilities').mkdir(parents=True, exist_ok=True)
    if schema is None:
        schema = json.loads(SCHEMA_SOURCE.read_text(encoding='utf-8'))
    (root / SCHEMA_FILE).write_text(json.dumps(schema), encoding='utf-8')
    if caps is None:
        caps = VALID_CAPS
    (root / CAPS_FILE).write_text(json.dumps(caps), encoding='utf-8')
    if usages is None:
        usages = [VALID_USAGE]
    if isinstance(usages, str):
        (root / USAGE_FILE).write_text(usages, encoding='utf-8')
    elif isinstance(usages, bytes):
        (root / USAGE_FILE).write_bytes(usages)
    else:
        lines = [json.dumps(item) for item in usages]
        (root / USAGE_FILE).write_text('\n'.join(lines) + ('\n' if lines else ''), encoding='utf-8')


def run_cmd(args: list[str], cwd: Path, *, env: dict[str, str] | None = None):
    return subprocess.run(args, cwd=str(cwd), env=env, capture_output=True, text=True, timeout=30)


def run_validator(root: Path, *args: str):
    return run_cmd([sys.executable, str(VALIDATOR), *args], root, env=env_for(root))


class ValidatorTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.addCleanup(self.tmp.cleanup)

    def test_valid_fixture_passes(self):
        write_fixture(self.root)
        result = run_validator(self.root)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn('checked 1 usage line(s)', result.stdout)
        self.assertNotIn('Traceback', result.stdout + result.stderr)

    def test_empty_usage_log_is_allowed(self):
        write_fixture(self.root, usages=[])
        result = run_validator(self.root)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn('checked 0 usage line(s)', result.stdout)

    def test_bad_arguments_refused_plainly(self):
        write_fixture(self.root)
        result = run_validator(self.root, '--bad-SECRET=1')
        combined = result.stdout + result.stderr
        self.assertEqual(result.returncode, 2, combined)
        self.assertTrue(combined.strip().startswith('Error:'), combined)
        self.assertNotIn('Traceback', combined)
        self.assertNotIn('SECRET', combined)

    def test_missing_usage_file_plain_error(self):
        write_fixture(self.root)
        (self.root / USAGE_FILE).unlink()
        result = run_validator(self.root)
        combined = result.stdout + result.stderr
        self.assertEqual(result.returncode, 1)
        self.assertTrue(combined.strip().startswith('Error:'), combined)
        self.assertEqual(len(combined.strip().splitlines()), 1, combined)
        self.assertNotIn('Traceback', combined)
        self.assertNotIn(str(self.root), combined)

    def test_missing_capabilities_file_plain_error(self):
        write_fixture(self.root)
        (self.root / CAPS_FILE).unlink()
        result = run_validator(self.root)
        combined = result.stdout + result.stderr
        self.assertEqual(result.returncode, 1)
        self.assertEqual(len(combined.strip().splitlines()), 1, combined)
        self.assertTrue(combined.strip().startswith('Error:'), combined)
        self.assertNotIn('Traceback', combined)
        self.assertNotIn(str(self.root), combined)

    def test_missing_or_corrupt_schema_plain_error(self):
        cases = [
            ('missing', None),
            ('corrupt', '{bad'),
            ('wrong-type', '[]'),
        ]
        for name, content in cases:
            with self.subTest(name=name):
                case_root = self.root / name
                write_fixture(case_root)
                if content is None:
                    (case_root / SCHEMA_FILE).unlink()
                else:
                    (case_root / SCHEMA_FILE).write_text(content, encoding='utf-8')
                result = run_validator(case_root)
                combined = result.stdout + result.stderr
                self.assertEqual(result.returncode, 1)
                self.assertEqual(len(combined.strip().splitlines()), 1, combined)
                self.assertTrue(combined.strip().startswith('Error:'), combined)
                self.assertNotIn('Traceback', combined)
                self.assertNotIn(str(case_root), combined)

    def test_corrupt_capabilities_json_plain_error(self):
        write_fixture(self.root)
        (self.root / CAPS_FILE).write_text('{bad', encoding='utf-8')
        result = run_validator(self.root)
        combined = result.stdout + result.stderr
        self.assertEqual(result.returncode, 1)
        self.assertEqual(len(combined.strip().splitlines()), 1, combined)
        self.assertTrue(combined.strip().startswith('Error:'), combined)
        self.assertNotIn('Traceback', combined)

    def test_corrupt_usage_line_plain_without_echoing_secret(self):
        secret = 'SECRET_TOKEN_ABC123'
        write_fixture(self.root, usages='{"id": "' + secret + '\n')
        result = run_validator(self.root)
        combined = result.stdout + result.stderr
        self.assertEqual(result.returncode, 1)
        self.assertNotIn('Traceback', combined)
        self.assertIn('is not valid JSON', combined)
        self.assertNotIn(secret, combined)
        self.assertNotIn(str(self.root), combined)

    def test_invalid_utf8_plain_error(self):
        write_fixture(self.root, usages=b'\xff\xfe')
        result = run_validator(self.root)
        combined = result.stdout + result.stderr
        self.assertEqual(result.returncode, 1)
        self.assertEqual(len(combined.strip().splitlines()), 1, combined)
        self.assertTrue(combined.strip().startswith('Error:'), combined)
        self.assertNotIn('Traceback', combined)
        self.assertNotIn(str(self.root), combined)

    def test_capabilities_wrong_shape_fails_plainly(self):
        cases = [
            ('missing-key', {'device': 'phone'}),
            ('wrong-type', {'capabilities': 'nope'}),
            ('list-top', []),
        ]
        for name, caps in cases:
            with self.subTest(name=name):
                case_root = self.root / name
                write_fixture(case_root, caps=caps)
                result = run_validator(case_root)
                combined = result.stdout + result.stderr
                self.assertEqual(result.returncode, 1, combined)
                self.assertNotIn('Traceback', combined)
                self.assertIn('phone-capabilities.json', combined)

    def test_bad_capability_entries_fail_plainly(self):
        caps = {
            'device': 'phone',
            'updated_at': '2026-10-25T21:35:00Z',
            'capabilities': [
                {'domain': 'app', 'actions': ['open'], 'status': 'available'},
                {'id': 'bad.status', 'domain': 'app', 'actions': ['x'], 'status': 'broken'},
                {'id': 'bad.actions', 'domain': 'app', 'actions': 'open', 'status': 'available'},
                {'id': 'dup', 'domain': 'app', 'actions': ['x'], 'status': 'available'},
                {'id': 'dup', 'domain': 'app', 'actions': ['x'], 'status': 'available'},
                {'id': 'bad.unknown', 'domain': 'app', 'actions': ['x'], 'status': 'available', 'secret': 'TOPSECRET'},
            ],
        }
        write_fixture(self.root, caps=caps)
        result = run_validator(self.root)
        combined = result.stdout + result.stderr
        self.assertEqual(result.returncode, 1, combined)
        self.assertNotIn('Traceback', combined)
        self.assertIn("missing required field 'id'", combined)
        self.assertIn('field \'actions\': must be a list', combined)
        self.assertIn("field 'status': value is not allowed", combined)
        self.assertIn("field 'id': duplicates an earlier capability id", combined)
        self.assertIn("unknown field 'secret'", combined)
        self.assertNotIn('TOPSECRET', combined)

    def test_bad_usage_fields_and_unknown_fields_fail_plainly(self):
        hostile_name = 'evil\nTOKEN=secret'
        records = [
            {},
            {
                'id': 7,
                'recorded_at': 'not-a-date',
                'device': 'tablet',
                'category': 'bogus',
                'action': 'x',
                'duration_seconds': -1,
                'source': 'other',
                'extra': 'x',
                hostile_name: 'x',
            },
        ]
        write_fixture(self.root, usages=records)
        result = run_validator(self.root)
        combined = result.stdout + result.stderr
        self.assertEqual(result.returncode, 1, combined)
        self.assertNotIn('Traceback', combined)
        self.assertIn("missing required field 'id'", combined)
        self.assertIn("field 'id': must be a string", combined)
        self.assertIn("field 'recorded_at': must be an RFC 3339 date-time", combined)
        self.assertIn("field 'device': value does not match the required constant", combined)
        self.assertIn("field 'category': value is not allowed", combined)
        self.assertIn("field 'duration_seconds': must be at least 0", combined)
        self.assertIn("field 'source': value is not allowed", combined)
        self.assertIn("unknown field 'extra'", combined)
        self.assertIn('<unsafe field name>', combined)
        self.assertNotIn('TOKEN', combined)
        self.assertNotIn('secret', combined)

    def test_invalid_timestamp_rejected(self):
        bad = dict(VALID_USAGE, recorded_at='2026-13-40T99:99:99')
        write_fixture(self.root, usages=[bad])
        result = run_validator(self.root)
        combined = result.stdout + result.stderr
        self.assertEqual(result.returncode, 1, combined)
        self.assertIn("field 'recorded_at': must be an RFC 3339 date-time", combined)
        self.assertNotIn('Traceback', combined)

    def test_unknown_capability_reference_rejected(self):
        bad = dict(VALID_USAGE, capability_id='missing.cap')
        write_fixture(self.root, usages=[bad])
        result = run_validator(self.root)
        combined = result.stdout + result.stderr
        self.assertEqual(result.returncode, 1, combined)
        self.assertIn("field 'capability_id': references an unknown capability", combined)
        self.assertNotIn('missing.cap', combined)

    def test_duplicate_usage_id_rejected(self):
        write_fixture(self.root, usages=[VALID_USAGE, dict(VALID_USAGE)])
        result = run_validator(self.root)
        combined = result.stdout + result.stderr
        self.assertEqual(result.returncode, 1, combined)
        self.assertIn("field 'id': duplicates an earlier usage id", combined)
        self.assertNotIn('Traceback', combined)

    def test_duplicate_json_keys_rejected(self):
        line = json.dumps(VALID_USAGE)[:-1] + ', "id": "other"}\n'
        write_fixture(self.root, usages=line)
        result = run_validator(self.root)
        combined = result.stdout + result.stderr
        self.assertEqual(result.returncode, 1, combined)
        self.assertIn('has duplicate JSON keys', combined)
        self.assertNotIn('Traceback', combined)

    def test_symlinked_usage_file_refused_without_reading_target(self):
        write_fixture(self.root, usages=[])
        outside = self.root / 'outside-usages.jsonl'
        outside.write_text(json.dumps(VALID_USAGE) + '\n', encoding='utf-8')
        (self.root / USAGE_FILE).unlink()
        (self.root / USAGE_FILE).symlink_to(outside)
        result = run_validator(self.root)
        combined = result.stdout + result.stderr
        self.assertEqual(result.returncode, 1, combined)
        self.assertIn('symbolic link', combined)
        self.assertNotIn('Traceback', combined)
        self.assertNotIn(str(self.root), combined)
        self.assertNotIn('Example app', combined)

    def test_symlinked_usage_directory_refused(self):
        write_fixture(self.root, usages=[])
        real = self.root / 'real-usages'
        real.mkdir()
        (real / 'schema.json').write_text((self.root / SCHEMA_FILE).read_text(encoding='utf-8'), encoding='utf-8')
        (real / 'phone-usages.jsonl').write_text(json.dumps(VALID_USAGE) + '\n', encoding='utf-8')
        for child in (self.root / 'usages').iterdir():
            child.unlink()
        (self.root / 'usages').rmdir()
        (self.root / 'usages').symlink_to(real, target_is_directory=True)
        result = run_validator(self.root)
        combined = result.stdout + result.stderr
        self.assertEqual(result.returncode, 1, combined)
        self.assertIn('symbolic link', combined)
        self.assertNotIn('Traceback', combined)

    def test_oversized_usage_file_rejected_plainly(self):
        write_fixture(self.root, usages=[])
        (self.root / USAGE_FILE).write_bytes(b' ' * (1024 * 1024 + 1))
        result = run_validator(self.root)
        combined = result.stdout + result.stderr
        self.assertEqual(result.returncode, 1, combined)
        self.assertIn('too large', combined)
        self.assertNotIn('Traceback', combined)
        self.assertNotIn(str(self.root), combined)

    def test_output_is_sorted_and_deterministic_across_concurrent_runs(self):
        records = [
            {'id': 'x', 'recorded_at': 'bad', 'device': 'phone', 'category': 'bogus', 'action': 'x'},
            {'id': 'x', 'recorded_at': 'bad', 'device': 'phone', 'category': 'bogus', 'action': 'x'},
        ]
        write_fixture(self.root, usages=records)

        def call():
            result = run_validator(self.root)
            return result.returncode, result.stdout, result.stderr

        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
            outputs = list(pool.map(lambda _: call(), range(4)))
        self.assertEqual(outputs[0][0], 1)
        self.assertTrue(all(item == outputs[0] for item in outputs), outputs)
        lines = [line for line in outputs[0][1].splitlines() if line.startswith(USAGE_FILE + ':')]
        self.assertEqual(lines, sorted(lines))


class CheckWorkflowsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        (self.root / '.github' / 'workflows').mkdir(parents=True)
        self.addCleanup(self.tmp.cleanup)

    def run_check(self):
        return run_cmd([sys.executable, str(CHECK_WORKFLOWS), '.'], self.root, env=env_for(self.root))

    def good_workflow(self) -> str:
        return (
            "name: ok\n"
            "on:\n"
            "  push:\n"
            "  pull_request:\n"
            "permissions:\n"
            "  contents: read\n"
            "jobs:\n"
            "  test:\n"
            "    runs-on: ubuntu-latest\n"
            "    steps:\n"
            "      - uses: actions/checkout@11d5960a326750d5838078e36cf38b85af677262\n"
        )

    def test_good_workflow_passes(self):
        (self.root / '.github' / 'workflows' / 'ok.yml').write_text(self.good_workflow(), encoding='utf-8')
        result = self.run_check()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn('0 findings', result.stdout)

    def test_non_utf8_workflow_no_traceback(self):
        (self.root / '.github' / 'workflows' / 'bad.yml').write_bytes(b'\xff\xfe')
        result = self.run_check()
        combined = result.stdout + result.stderr
        self.assertEqual(result.returncode, 1)
        self.assertNotIn('Traceback', combined)
        self.assertIn('bad.yml', combined)
        self.assertIn('not valid UTF-8', combined)
        self.assertNotIn(str(self.root), combined)

    def test_mixed_job_key_types_no_traceback(self):
        text = (
            "name: x\non: push\npermissions: {}\n"
            "jobs:\n"
            "  1:\n    runs-on: ubuntu-latest\n"
            "  a:\n    runs-on: ubuntu-latest\n"
        )
        (self.root / '.github' / 'workflows' / 'mixed.yml').write_text(text, encoding='utf-8')
        result = self.run_check()
        combined = result.stdout + result.stderr
        self.assertEqual(result.returncode, 1)
        self.assertNotIn('Traceback', combined)
        self.assertIn('P9', combined)

    def test_symlinked_workflow_refused(self):
        outside = self.root / 'outside'
        outside.mkdir()
        (outside / 'evil.yml').write_text(self.good_workflow(), encoding='utf-8')
        (self.root / '.github' / 'workflows' / 'link.yml').symlink_to(outside / 'evil.yml')
        result = self.run_check()
        combined = result.stdout + result.stderr
        self.assertEqual(result.returncode, 1)
        self.assertNotIn('Traceback', combined)
        self.assertIn('symbolic link', combined)
        self.assertNotIn('OK;WORKFLOWS', combined)

    def test_symlinked_workflows_directory_refused(self):
        outside = self.root / 'outside-workflows'
        outside.mkdir()
        (outside / 'evil.yml').write_text(self.good_workflow(), encoding='utf-8')
        wf = self.root / '.github' / 'workflows'
        wf.rmdir()
        wf.symlink_to(outside, target_is_directory=True)
        result = self.run_check()
        combined = result.stdout + result.stderr
        self.assertEqual(result.returncode, 1)
        self.assertNotIn('Traceback', combined)
        self.assertIn('symbolic link', combined)
        self.assertNotIn('OK;WORKFLOWS', combined)

    def test_oversized_workflow_rejected_plainly(self):
        text = self.good_workflow() + ('#' * (1024 * 1024 + 1))
        (self.root / '.github' / 'workflows' / 'big.yml').write_text(text, encoding='utf-8')
        result = self.run_check()
        combined = result.stdout + result.stderr
        self.assertEqual(result.returncode, 1)
        self.assertNotIn('Traceback', combined)
        self.assertIn('too large', combined)
        self.assertNotIn(str(self.root), combined)

    def test_hostile_action_ref_not_echoed(self):
        text = (
            "name: x\non: push\npermissions: {}\njobs:\n  j:\n    runs-on: ubuntu-latest\n"
            '    steps:\n      - uses: "evil\\nSECRET=1@main"\n'
        )
        (self.root / '.github' / 'workflows' / 'hostile.yml').write_text(text, encoding='utf-8')
        result = self.run_check()
        combined = result.stdout + result.stderr
        self.assertEqual(result.returncode, 1)
        self.assertIn('P2', combined)
        self.assertIn('commit SHA', combined)
        self.assertNotIn('\nSECRET', combined)
        self.assertNotIn('Traceback', combined)

    def test_wrong_type_fields_fail_plainly(self):
        cases = (
            ("duplicate.yml", "name: a\nname: b\non: [push, pull_request]\njobs: {}\n", "duplicate key"),
            ("types.yml", "name: x\non: [push, pull_request]\njobs: []\n", "jobs"),
        )
        for filename, text, expected in cases:
            with self.subTest(filename=filename):
                path = self.root / '.github' / 'workflows' / filename
                for old in (self.root / '.github' / 'workflows').glob('*.yml'):
                    old.unlink()
                path.write_text(text, encoding='utf-8')
                result = self.run_check()
                combined = result.stdout + result.stderr
                self.assertEqual(result.returncode, 1, combined)
                self.assertNotIn('Traceback', combined)
                self.assertIn(expected, combined)


class InstallTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.repo = self.root / 'repo'
        self.repo.mkdir()
        env = env_for(self.root)
        subprocess.run(['git', 'init', '-q', str(self.repo)], check=True, env=env)
        self.env = env
        self.addCleanup(self.tmp.cleanup)

    def run_install(self, *args: str, script: Path | None = None):
        return run_cmd(['bash', str(script or INSTALL), *args], self.repo, env=self.env)

    def test_install_and_status_in_temp_repo(self):
        result = self.run_install('install')
        combined = result.stdout + result.stderr
        self.assertEqual(result.returncode, 0, combined)
        hook = self.repo / '.git' / 'hooks' / 'pre-push'
        self.assertTrue(hook.is_file())
        self.assertTrue(os.access(hook, os.X_OK))
        self.assertEqual(hook.read_bytes(), HOOK.read_bytes())
        leftovers = [p.name for p in (self.repo / '.git' / 'hooks').iterdir() if p.name.startswith('.pre-push.')]
        self.assertEqual(leftovers, [])
        status = self.run_install('status')
        self.assertEqual(status.returncode, 0, status.stdout + status.stderr)
        self.assertIn('installed:', status.stdout)

    def test_install_refuses_symlink_hook_without_touching_target(self):
        outside = self.root / 'outside'
        outside.mkdir()
        victim = outside / 'victim'
        victim.write_text('KEEP_ME\n', encoding='utf-8')
        hooks = self.repo / '.git' / 'hooks'
        hooks.mkdir(parents=True, exist_ok=True)
        hook = hooks / 'pre-push'
        if hook.exists() or hook.is_symlink():
            hook.unlink()
        hook.symlink_to(victim)
        result = self.run_install('install')
        combined = result.stdout + result.stderr
        self.assertNotEqual(result.returncode, 0, combined)
        self.assertNotIn('Traceback', combined)
        self.assertIn('symbolic link', combined)
        self.assertEqual(victim.read_text(encoding='utf-8'), 'KEEP_ME\n')
        self.assertTrue(hook.is_symlink())
        self.assertEqual(list(hooks.glob('pre-push.backup.*')), [])

    def test_install_refuses_symlink_hooks_directory(self):
        outside = self.root / 'outside-hooks'
        outside.mkdir()
        hooks = self.repo / '.git' / 'hooks'
        if hooks.is_symlink() or hooks.is_file():
            hooks.unlink()
        elif hooks.is_dir():
            for child in hooks.iterdir():
                child.unlink()
            hooks.rmdir()
        hooks.symlink_to(outside, target_is_directory=True)
        result = self.run_install('install')
        combined = result.stdout + result.stderr
        self.assertNotEqual(result.returncode, 0, combined)
        self.assertNotIn('Traceback', combined)
        self.assertIn('symbolic link', combined)
        self.assertFalse((outside / 'pre-push').exists())

    def test_install_rejects_extra_argument(self):
        result = self.run_install('install', 'extra')
        combined = result.stdout + result.stderr
        self.assertEqual(result.returncode, 2, combined)
        self.assertIn('usage:', combined)
        self.assertNotIn('Traceback', combined)
        self.assertFalse((self.repo / '.git' / 'hooks' / 'pre-push').exists())

    def test_missing_source_error_does_not_echo_local_path(self):
        tool = self.root / 'tool'
        tool.mkdir()
        copied = tool / 'install.sh'
        copied.write_text(INSTALL.read_text(encoding='utf-8'), encoding='utf-8')
        result = self.run_install('install', script=copied)
        combined = result.stdout + result.stderr
        self.assertEqual(result.returncode, 1, combined)
        self.assertIn('not found', combined)
        self.assertNotIn(str(self.root), combined)
        self.assertNotIn('Traceback', combined)

    def test_uninstall_does_not_restore_symlink_backup(self):
        hooks = self.repo / '.git' / 'hooks'
        hooks.mkdir(parents=True, exist_ok=True)
        (hooks / 'pre-push').write_text('# old hook\n', encoding='utf-8')
        outside = self.root / 'outside'
        outside.mkdir()
        victim = outside / 'victim'
        victim.write_text('EVIL_BACKUP\n', encoding='utf-8')
        (hooks / 'pre-push.backup.20260101000000').symlink_to(victim)
        result = self.run_install('uninstall')
        combined = result.stdout + result.stderr
        self.assertEqual(result.returncode, 0, combined)
        self.assertFalse((hooks / 'pre-push').exists())
        self.assertEqual(victim.read_text(encoding='utf-8'), 'EVIL_BACKUP\n')


class HookTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.repo = self.root / 'repo'
        self.repo.mkdir()
        self.env = env_for(self.root)
        subprocess.run(['git', 'init', '-q', str(self.repo)], check=True, env=self.env)
        subprocess.run(
            ['git', '-C', str(self.repo), '-c', 'user.name=Test', '-c', 'user.email=test@example.com',
             'commit', '--allow-empty', '-q', '-m', 'init'],
            check=True, env=self.env,
        )
        self.addCleanup(self.tmp.cleanup)

    def run_hook(self, *args: str, env: dict[str, str] | None = None):
        return run_cmd(['bash', str(HOOK), *args], self.repo, env=env or self.env)

    def test_unknown_argument_refused_plainly(self):
        result = self.run_hook('--bogus-SECRET=1')
        combined = result.stdout + result.stderr
        self.assertEqual(result.returncode, 2, combined)
        self.assertTrue(combined.strip().startswith('Error:'), combined)
        self.assertEqual(len(combined.strip().splitlines()), 1, combined)
        self.assertIn('usage:', combined)
        self.assertNotIn('SECRET', combined)
        self.assertNotIn('audit summary', combined)
        self.assertNotIn('Traceback', combined)

    def test_log_symlink_not_written(self):
        outside = self.root / 'outside'
        outside.mkdir()
        victim = outside / 'victim'
        victim.write_text('KEEP_LOG\n', encoding='utf-8')
        log_link = self.repo / '.git' / 'pre-push-audit.log'
        log_link.symlink_to(victim)
        env = dict(self.env)
        env['PRE_PUSH_AUDIT_SKIP_TESTS'] = '1'
        env['PRE_PUSH_AUDIT_SKIP_LINT'] = '1'
        result = self.run_hook('--check', env=env)
        combined = result.stdout + result.stderr
        self.assertEqual(result.returncode, 0, combined)
        self.assertIn('symbolic link', combined)
        self.assertEqual(victim.read_text(encoding='utf-8'), 'KEEP_LOG\n')
        self.assertNotIn('Traceback', combined)


if __name__ == '__main__':
    unittest.main()
