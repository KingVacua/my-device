#!/usr/bin/env python3
"""Validate phone usage records and capabilities.

The check is read-only and uses only the standard library. It refuses
symbolic links, oversized files and paths that leave the repository root.
Problems in a file give one plain Error line and exit 1. Problems in data
give sorted findings and exit 1. No field value, secret or local path is
printed.

Run from the repository root:

    python3 scripts/validate_usages.py
"""

from __future__ import annotations

import json
import os
import re
import stat
import sys
from datetime import date
from pathlib import Path

MAX_FILE_BYTES = 1024 * 1024
SCHEMA_PATH = 'usages/schema.json'
USAGES_PATH = 'usages/phone-usages.jsonl'
CAPS_PATH = 'capabilities/phone-capabilities.json'

SAFE_FIELD = re.compile(r'^[A-Za-z_][A-Za-z0-9_]{0,63}$')
TIMESTAMP = re.compile(
    r'^(\d{4})-(\d{2})-(\d{2})[Tt](\d{2}):(\d{2}):(\d{2})'
    r'(?:\.\d+)?(?:[Zz]|([+-])(\d{2}):(\d{2}))$'
)

SCHEMA_TOP_KEYS = {'$schema', 'title', 'type', 'additionalProperties', 'required', 'properties'}
SCHEMA_PROP_KEYS = {'type', 'format', 'const', 'enum', 'minimum'}
SCHEMA_TYPES = {'string', 'integer', 'number', 'boolean', 'null'}
CAP_KEYS = {'id', 'domain', 'actions', 'status', 'detail'}
CAP_STATUS = {'available', 'unavailable'}
CAP_TOP_KEYS = {'device', 'updated_at', 'capabilities'}

ROOT = Path.cwd()


class InputError(Exception):
    """A file or argument problem that stops validation."""


class DuplicateKey(ValueError):
    """A JSON object has the same key twice."""


def display_field(name: object) -> str:
    """Return a safe quoted field name, or a fixed placeholder."""
    if isinstance(name, str) and SAFE_FIELD.match(name):
        return f"'{name}'"
    return '<unsafe field name>'


def read_text(rel: str, max_bytes: int) -> str:
    """Read a relative regular file under ROOT without following symlinks."""
    parts = Path(rel).parts
    current = ROOT
    data = None
    for index, part in enumerate(parts):
        current = current / part
        try:
            info = os.lstat(current)
        except FileNotFoundError as exc:
            raise InputError(f'{rel}: file not found') from exc
        except OSError as exc:
            raise InputError(f'{rel}: cannot be read') from exc
        if stat.S_ISLNK(info.st_mode):
            raise InputError(f'{rel}: is a symbolic link')
        if index < len(parts) - 1:
            if not stat.S_ISDIR(info.st_mode):
                raise InputError(f'{rel}: parent path is not a directory')
            continue
        if not stat.S_ISREG(info.st_mode):
            raise InputError(f'{rel}: is not a regular file')
        if info.st_size > max_bytes:
            raise InputError(f'{rel}: is too large (limit {max_bytes} bytes)')
        try:
            with open(current, 'rb') as handle:
                data = handle.read(max_bytes + 1)
        except OSError as exc:
            raise InputError(f'{rel}: cannot be read') from exc
        if len(data) > max_bytes:
            raise InputError(f'{rel}: is too large (limit {max_bytes} bytes)')
    if data is None:
        raise InputError(f'{rel}: file not found')
    try:
        return data.decode('utf-8')
    except UnicodeDecodeError as exc:
        raise InputError(f'{rel}: is not valid UTF-8') from exc


def _reject_duplicate_keys(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise DuplicateKey()
        result[key] = value
    return result


def _reject_constant(_text):
    raise ValueError('invalid JSON constant')


def parse_json(text: str):
    """Return (value, error). Error is plain and never includes input text."""
    try:
        value = json.loads(
            text,
            object_pairs_hook=_reject_duplicate_keys,
            parse_constant=_reject_constant,
        )
    except DuplicateKey:
        return None, 'has duplicate JSON keys'
    except (json.JSONDecodeError, ValueError, RecursionError, TypeError):
        return None, 'is not valid JSON'
    return value, None


def load_json_file(rel: str):
    text = read_text(rel, MAX_FILE_BYTES)
    value, error = parse_json(text)
    if error:
        raise InputError(f'{rel}: {error}')
    return value


def is_scalar(value: object) -> bool:
    return value is None or isinstance(value, (str, int, float, bool))


def same_scalar(left: object, right: object) -> bool:
    if isinstance(left, bool) or isinstance(right, bool):
        return type(left) is type(right) and left == right
    if isinstance(left, (int, float)) and isinstance(right, (int, float)):
        return left == right
    return type(left) is type(right) and left == right


def valid_timestamp(value: str) -> bool:
    match = TIMESTAMP.match(value)
    if not match:
        return False
    year, month, day, hour, minute, second = (int(part) for part in match.groups()[:6])
    if hour > 23 or minute > 59 or second > 60:
        return False
    try:
        date(year, month, day)
    except ValueError:
        return False
    if match.group(7) is not None:
        if int(match.group(8)) > 23 or int(match.group(9)) > 59:
            return False
    return True


def type_matches(value: object, expected: str) -> bool:
    if expected == 'string':
        return isinstance(value, str)
    if expected == 'integer':
        return isinstance(value, int) and not isinstance(value, bool)
    if expected == 'number':
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    if expected == 'boolean':
        return isinstance(value, bool)
    if expected == 'null':
        return value is None
    return False


def compile_schema(document: object) -> dict:
    def bad(detail: str):
        raise InputError(f'{SCHEMA_PATH}: invalid schema: {detail}')

    if not isinstance(document, dict):
        bad('top level must be a JSON object')
    for key in document:
        if key not in SCHEMA_TOP_KEYS:
            bad('unsupported schema keyword')
    if '$schema' in document and not isinstance(document['$schema'], str):
        bad('$schema must be a string')
    if 'title' in document and not isinstance(document['title'], str):
        bad('title must be a string')
    if document.get('type') != 'object':
        bad('type must be object')

    properties = document.get('properties')
    if not isinstance(properties, dict) or not properties:
        bad('properties must be a non-empty object')

    additional = document.get('additionalProperties', True)
    if not isinstance(additional, bool):
        bad('additionalProperties must be true or false')

    required = document.get('required', [])
    if (
        not isinstance(required, list)
        or any(not isinstance(name, str) or not SAFE_FIELD.match(name) for name in required)
        or len(set(required)) != len(required)
    ):
        bad('required must be a list of unique safe field names')
    if any(name not in properties for name in required):
        bad('required names a field not in properties')

    compiled = {}
    for field, spec in properties.items():
        if not isinstance(field, str) or not SAFE_FIELD.match(field):
            bad('property name is not safe')
        if not isinstance(spec, dict):
            bad('property schema must be an object')
        for key in spec:
            if key not in SCHEMA_PROP_KEYS:
                bad('unsupported property keyword')
        expected_type = spec.get('type')
        if expected_type not in SCHEMA_TYPES:
            bad('property type is not supported')
        if 'format' in spec:
            if expected_type != 'string' or spec['format'] != 'date-time':
                bad('unsupported format')
        if 'const' in spec and not is_scalar(spec['const']):
            bad('const must be a scalar')
        if 'enum' in spec:
            allowed = spec['enum']
            if not isinstance(allowed, list) or not allowed or any(not is_scalar(item) for item in allowed):
                bad('enum must be a list of scalars')
        if 'minimum' in spec:
            minimum = spec['minimum']
            if (
                expected_type not in ('integer', 'number')
                or isinstance(minimum, bool)
                or not isinstance(minimum, (int, float))
            ):
                bad('minimum must be a number')
        compiled[field] = spec
    return {
        'properties': compiled,
        'required': set(required),
        'additional': additional,
    }


def check_value(value: object, spec: dict, label: str, findings: set[str]) -> None:
    expected_type = spec['type']
    if not type_matches(value, expected_type):
        if expected_type == 'string':
            findings.add(f'{label}: must be a string')
        elif expected_type == 'integer':
            findings.add(f'{label}: must be an integer')
        elif expected_type == 'number':
            findings.add(f'{label}: must be a number')
        elif expected_type == 'boolean':
            findings.add(f'{label}: must be true or false')
        else:
            findings.add(f'{label}: must be null')
        return

    if spec.get('format') == 'date-time' and not valid_timestamp(value):
        findings.add(f'{label}: must be an RFC 3339 date-time')
        return
    if 'const' in spec and not same_scalar(value, spec['const']):
        findings.add(f'{label}: value does not match the required constant')
        return
    if 'enum' in spec and not any(same_scalar(value, item) for item in spec['enum']):
        findings.add(f'{label}: value is not allowed')
        return
    if 'minimum' in spec and value < spec['minimum']:
        findings.add(f"{label}: must be at least {spec['minimum']}")


def validate_capabilities(document: object) -> tuple[set[str], set[str]]:
    findings: set[str] = set()
    ids: set[str] = set()
    if not isinstance(document, dict):
        findings.add(f'{CAPS_PATH}: top level must be a JSON object')
        return findings, ids

    for key in document:
        if key not in CAP_TOP_KEYS:
            findings.add(f'{CAPS_PATH}: unknown field {display_field(key)}')

    if 'device' in document:
        value = document['device']
        if not isinstance(value, str):
            findings.add(f"{CAPS_PATH}: field 'device': must be a string")
        elif not value.strip():
            findings.add(f"{CAPS_PATH}: field 'device': must be a non-empty string")

    if 'updated_at' in document:
        value = document['updated_at']
        if not isinstance(value, str):
            findings.add(f"{CAPS_PATH}: field 'updated_at': must be a string")
        elif not valid_timestamp(value):
            findings.add(f"{CAPS_PATH}: field 'updated_at': must be an RFC 3339 date-time")

    if 'capabilities' not in document:
        findings.add(f"{CAPS_PATH}: missing required field 'capabilities'")
        return findings, ids

    entries = document['capabilities']
    if not isinstance(entries, list):
        findings.add(f"{CAPS_PATH}: field 'capabilities': must be a list")
        return findings, ids

    for index, entry in enumerate(entries):
        prefix = f'{CAPS_PATH}: capabilities[{index}]'
        if not isinstance(entry, dict):
            findings.add(f'{prefix}: must be a JSON object')
            continue
        for key in entry:
            if key not in CAP_KEYS:
                findings.add(f'{prefix}: unknown field {display_field(key)}')
        for name in ('id', 'domain', 'actions', 'status'):
            if name not in entry:
                findings.add(f"{prefix}: missing required field '{name}'")

        if 'id' in entry:
            value = entry['id']
            if not isinstance(value, str) or not value.strip():
                findings.add(f"{prefix}: field 'id': must be a non-empty string")
            elif value in ids:
                findings.add(f"{prefix}: field 'id': duplicates an earlier capability id")
            else:
                ids.add(value)
        if 'domain' in entry:
            value = entry['domain']
            if not isinstance(value, str) or not value.strip():
                findings.add(f"{prefix}: field 'domain': must be a non-empty string")
        if 'actions' in entry:
            value = entry['actions']
            if not isinstance(value, list):
                findings.add(f"{prefix}: field 'actions': must be a list")
            elif not value:
                findings.add(f"{prefix}: field 'actions': must be a non-empty list")
            elif any(not isinstance(item, str) or not item.strip() for item in value):
                findings.add(f"{prefix}: field 'actions': must hold non-empty strings")
            elif len(set(value)) != len(value):
                findings.add(f"{prefix}: field 'actions': contains a duplicate value")
        if 'status' in entry:
            value = entry['status']
            if not isinstance(value, str) or value not in CAP_STATUS:
                findings.add(f"{prefix}: field 'status': value is not allowed")
        if 'detail' in entry and not isinstance(entry['detail'], str):
            findings.add(f"{prefix}: field 'detail': must be a string")
    return findings, ids


def validate_usages(schema: dict, capability_ids: set[str]) -> tuple[int, set[str]]:
    text = read_text(USAGES_PATH, MAX_FILE_BYTES)
    findings: set[str] = set()
    seen_ids: set[str] = set()
    count = 0

    for number, line in enumerate(text.splitlines(), 1):
        if not line.strip():
            continue
        count += 1
        prefix = f'{USAGES_PATH}:{number}'
        value, error = parse_json(text=line)
        if error:
            findings.add(f'{prefix}: {error}')
            continue
        if not isinstance(value, dict):
            findings.add(f'{prefix}: must be a JSON object')
            continue

        for name in sorted(schema['required']):
            if name not in value:
                findings.add(f"{prefix}: missing required field '{name}'")
        if not schema['additional']:
            for key in value:
                if key not in schema['properties']:
                    findings.add(f'{prefix}: unknown field {display_field(key)}')

        for field in value:
            spec = schema['properties'].get(field)
            if spec is None:
                continue
            label = f'{prefix}: field {display_field(field)}'
            check_value(value[field], spec, label, findings)
            if field in ('id', 'action') and isinstance(value[field], str) and not value[field].strip():
                findings.add(f"{label}: must be a non-empty string")

        identifier = value.get('id')
        if isinstance(identifier, str) and identifier.strip():
            if identifier in seen_ids:
                findings.add(f"{prefix}: field 'id': duplicates an earlier usage id")
            else:
                seen_ids.add(identifier)

        capability = value.get('capability_id')
        if isinstance(capability, str) and capability not in capability_ids:
            findings.add(f"{prefix}: field 'capability_id': references an unknown capability")

    return count, findings


def run(argv: list[str]) -> int:
    if argv:
        print('Error: usage: python3 scripts/validate_usages.py', file=sys.stderr)
        return 2

    schema_document = load_json_file(SCHEMA_PATH)
    schema = compile_schema(schema_document)
    capability_document = load_json_file(CAPS_PATH)
    cap_findings, capability_ids = validate_capabilities(capability_document)
    count, usage_findings = validate_usages(schema, capability_ids)

    findings = sorted(cap_findings | usage_findings)
    for line in findings:
        print(line)
    print(f'checked {count} usage line(s)')
    return 1 if findings else 0


def main() -> int:
    try:
        return run(sys.argv[1:])
    except InputError as exc:
        print(f'Error: {exc}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())
