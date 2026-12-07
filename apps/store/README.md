# QDisplay Store (placeholder)

**Status:** stub. The in-headset app and game store is not built yet.
Catalog data lives in [`../../catalog/`](../../catalog/), licensed CC0.
The store *client* will be Apache-2.0, like the rest of the code.

The long-term idea is that a QDisplay environment (still just apps on
stock Horizon OS) comes with a store on the home screen, so people can
browse software without leaving the custom UI. It should be our own
store — a hybrid open catalog plus deep links — inspired by community
sideload catalogs such as SideQuest, not a replacement for the Meta
Store and not a fork of any existing client.

## Settled decisions

- **Hybrid:** we install only open / redistributable APKs we can
  verify; everything else deep-links to SideQuest, the Meta Store, or
  the author's site. SideQuest is a listed source, not a bundled
  dependency.
- **Upstream downloads only.** No mirroring or rehosting of APKs.
  Verify SHA-256 and the signing-certificate fingerprint.
- **Emulators are optional.** The catalog never links to ROMs, BIOS
  files, or other game data. Users bring their own files.
- **Control filters** are a first-class feature: hand tracking, Touch
  controllers, Bluetooth gamepads, keyboard and mouse.
- The store is planned as a **separate APK**
  (`io.github.zombi3slayz.qdisplay.store`) opened from a Home tile, so installer
  permissions are not entangled with the launcher.

See [../../docs/default-apps-and-store.md](../../docs/default-apps-and-store.md)
for the default-app bundle, filter logic, and MVP phases, and
[`../../catalog/store-catalog.schema.json`](../../catalog/store-catalog.schema.json)
for the entry format.

## Suggested layout (when work starts)

```
apps/store/
  README.md
  app/                 # Android UI (separate package)
```
