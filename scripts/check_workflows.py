#!/usr/bin/env python3
"""Check every file in .github/workflows/.

Each file must parse with yaml.safe_load, and it must have a name, a trigger,
at least one job, permissions, and a full commit SHA pin on every action it
uses. No network access. The only import outside the standard library is
PyYAML, which reads the files.

Run from the repository root:

    python3 scripts/check_workflows.py
"""

from __future__ import annotations

import re
import stat
import sys
from pathlib import Path

import yaml

WORKFLOW_DIR = Path('.github/workflows')
MAX_WORKFLOW_BYTES = 256 * 1024
PIN = re.compile(r'^[^@\s]+@[0-9a-f]{40}$')
SUFFIXES = ('.yml', '.yaml')
SAFE_FILE = re.compile(r'^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$')
SAFE_JOB = re.compile(r'^[A-Za-z0-9_.-]{1,128}$')
SAFE_REF = re.compile(r'^[A-Za-z0-9._/@:-]{1,200}$')

findings: list[str] = []


def add(name: str, message: str) -> None:
    findings.append(f'{name}: {message}')


def display_file(name: str) -> str:
    return name if SAFE_FILE.match(name) else '<unsafe filename>'


def display_job(name: str) -> str:
    return name if SAFE_JOB.match(name) else '<unsafe job name>'


def display_ref(ref: str) -> str:
    return ref if SAFE_REF.match(ref) else '<unsafe action ref>'


def path_has_symlink(path: Path) -> bool:
    current = Path('.')
    for part in path.parts:
        current = current / part
        try:
            info = current.lstat()
        except FileNotFoundError:
            return False
        except OSError:
            return True
        if stat.S_ISLNK(info.st_mode):
            return True
    return False


def iter_uses(node):
    """Yield every `uses:` string in the document."""
    if isinstance(node, dict):
        for key, value in node.items():
            if key == 'uses' and isinstance(value, str):
                yield value
            else:
                yield from iter_uses(value)
    elif isinstance(node, list):
        for item in node:
            yield from iter_uses(item)


def get_trigger(doc):
    """Return the `on:` value. A bare `on:` key reads as the key True."""
    if 'on' in doc:
        return doc['on']
    if True in doc:
        return doc[True]
    return None


def valid_trigger(trigger) -> bool:
    if isinstance(trigger, str):
        return bool(trigger.strip())
    if isinstance(trigger, list):
        return bool(trigger) and all(isinstance(item, str) and item.strip() for item in trigger)
    if isinstance(trigger, dict):
        return bool(trigger)
    return False


def valid_permissions(value) -> bool:
    if isinstance(value, str):
        return bool(value.strip())
    return isinstance(value, dict)


def valid_runs_on(value) -> bool:
    if isinstance(value, str):
        return bool(value.strip())
    if isinstance(value, list):
        return bool(value) and all(isinstance(item, str) and item.strip() for item in value)
    return False


def check(name: str, path: Path) -> None:
    try:
        info = path.lstat()
    except OSError:
        add(name, 'could not be read')
        return
    if stat.S_ISLNK(info.st_mode):
        add(name, 'is a symbolic link')
        return
    if not stat.S_ISREG(info.st_mode):
        add(name, 'is not a regular file')
        return
    if info.st_size > MAX_WORKFLOW_BYTES:
        add(name, f'is too large (limit {MAX_WORKFLOW_BYTES} bytes)')
        return

    try:
        with path.open('rb') as handle:
            data = handle.read(MAX_WORKFLOW_BYTES + 1)
    except OSError:
        add(name, 'could not be read')
        return
    if len(data) > MAX_WORKFLOW_BYTES:
        add(name, f'is too large (limit {MAX_WORKFLOW_BYTES} bytes)')
        return
    try:
        text = data.decode('utf-8')
    except UnicodeDecodeError:
        add(name, 'is not valid UTF-8')
        return

    try:
        doc = yaml.safe_load(text)
    except (yaml.YAMLError, RecursionError, ValueError):
        add(name, 'does not parse as YAML')
        return

    if not isinstance(doc, dict):
        add(name, 'top level is not a mapping')
        return

    if 'name' not in doc:
        add(name, 'has no name')
    elif not isinstance(doc['name'], str) or not doc['name'].strip():
        add(name, 'name is not a non-empty string')

    if not valid_trigger(get_trigger(doc)):
        add(name, 'has no on: trigger')

    if 'permissions' in doc and not valid_permissions(doc['permissions']):
        add(name, 'has invalid permissions')

    jobs = doc.get('jobs')
    if not isinstance(jobs, dict) or not jobs:
        add(name, 'has no jobs')
        jobs = {}

    job_items = []
    for job_name, job in jobs.items():
        if not isinstance(job_name, str) or not job_name.strip():
            add(name, 'job name is not a non-empty string')
            continue
        job_items.append((job_name, job))
    job_items.sort(key=lambda item: item[0])

    for job_name, job in job_items:
        shown_job = display_job(job_name)
        if not isinstance(job, dict):
            add(name, f'job {shown_job} is not a mapping')
            continue
        if 'uses' not in job and not valid_runs_on(job.get('runs-on')):
            add(name, f'job {shown_job} has no runs-on')
        if 'permissions' in job:
            if not valid_permissions(job['permissions']):
                add(name, f'job {shown_job} has invalid permissions')
        elif 'permissions' not in doc:
            add(name, f'job {shown_job} has no permissions')

    for uses in iter_uses(doc):
        ref = uses.strip()
        if ref.startswith('./') or ref.startswith('docker://'):
            continue
        if not PIN.match(ref):
            add(name, f'action {display_ref(ref)} is not pinned to a full commit SHA')


def main() -> int:
    if path_has_symlink(Path('.github')) or path_has_symlink(WORKFLOW_DIR):
        print(f'{WORKFLOW_DIR} is a symbolic link')
        return 1
    if not WORKFLOW_DIR.is_dir():
        print(f'{WORKFLOW_DIR} is not a directory')
        return 1

    try:
        entries = list(WORKFLOW_DIR.iterdir())
    except OSError:
        print(f'{WORKFLOW_DIR} could not be read')
        return 1

    files = sorted(
        (path for path in entries if path.suffix in SUFFIXES),
        key=lambda path: path.name,
    )
    if not files:
        print(f'{WORKFLOW_DIR} holds no workflow file')
        return 1

    for path in files:
        check(display_file(path.name), path)

    if findings:
        for line in sorted(findings):
            print(line)
        print(f'FAIL;WORKFLOWS:{len(files)};FINDINGS:{len(findings)}')
        return 1

    print(f'OK;WORKFLOWS:{len(files)}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
