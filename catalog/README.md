# Store catalog

This directory holds the community catalog used by `apps/store`:
**metadata about apps and games, not the binaries themselves.**

Catalog data (schema, examples, and future listings) is dedicated to
the public domain under [CC0 1.0](LICENSE). Project code is Apache-2.0.

**Do not** commit APKs, paid store dumps, serial numbers, or personal
accounts. Listings point at an official or author-provided download
page. We fetch APKs from **upstream releases only** and do not mirror
them.

## Layout

```
catalog/
  LICENSE                      CC0 1.0
  store-catalog.schema.json    Draft JSON Schema (2020-12)
  examples/                    Sample entries that must validate
  apps/                        One JSON file per title (later)
```

The schema and the example entry come from the store plan in
[docs/default-apps-and-store.md](../docs/default-apps-and-store.md).
When the `$id` in the schema still points at a placeholder host,
update it to the public repository URL after publish.

## Store policy (settled)

- **Hybrid catalog:** we list and, where the license allows, install
  open / redistributable apps; everything else is a **deep link** to
  SideQuest, the Meta Store, itch, F-Droid, or the author's site.
- **No mirroring:** `direct_apk` URLs must be the upstream HTTPS
  release asset. The installer verifies SHA-256 and the signing
  certificate fingerprint.
- **Emulators are optional** and must set `requiresUserFiles`. The
  catalog will **never** link to ROMs, BIOS files, or other game data.
- Input support is first-class: Quest controllers, hand tracking,
  Bluetooth gamepad (Xbox / PlayStation / generic), keyboard and
  mouse, each with a level, source, and confidence.

## Contributing an entry

1. Copy `examples/alvr.client.stable.json` to `apps/<id>.json` once
   that directory exists (for now, open an issue or PR against
   `examples/`).
2. Keep claims honest: use `unknown` rather than guessing. A `tested`
   claim requires a `testedOn` record (device, OS build, date — no
   serials).
3. Validate against the schema before you open a PR.

A CI workflow will be expanded to download and hash `direct_apk`
assets later. The first step is schema validation of every JSON file
in this tree.
