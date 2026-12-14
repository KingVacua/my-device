# my-device

VacuaInterval record of phone device usages and capabilities.

This repository is public and the usage log is empty on purpose. It holds no
personal data: no names, no contacts, no message text, no locations. Every line
is checked against `usages/schema.json` by `.github/workflows/validate.yml`
on every push and pull request. Do not add personal data here.

## Usages

New phone usages are appended as one JSON object per line to `usages/phone-usages.jsonl`. Do not rewrite earlier lines. Shape: `usages/schema.json`.

Required usage fields: `id`, `recorded_at`, `device`, `category`, `action`.

`category` is one of: `app`, `call`, `message`, `media`, `navigation`, `reminder`, `calendar`, `note`, `gallery`, `clock`, `setting`, `other`.

`source` is `device`, `user`, or `github`.

## Capabilities

What this phone connection can do is listed in `capabilities/phone-capabilities.json`. Add a capability there before logging usages that depend on it. Each capability has an `id`, `domain`, `actions`, and `status` (`available` or `unavailable`).

## Adding a usage

```json
{"id":"2026-10-25T21:35:00Z-1","recorded_at":"2026-10-25T21:35:00Z","device":"phone","category":"app","action":"opened","capability_id":"apps.open","detail":"Example app","source":"user"}
```
