# my-device

Private VacuaInterval record of phone device usages and capabilities.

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
