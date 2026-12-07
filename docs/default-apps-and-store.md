# Default apps ("setup bundle") and the QDisplay app store — plan

Status: planning draft, researched 2026-12-07. Nothing here is tested on a headset yet. Companion files: [`catalog/store-catalog.schema.json`](../catalog/store-catalog.schema.json) (draft JSON Schema), [`catalog/examples/alvr.client.stable.json`](../catalog/examples/alvr.client.stable.json) (sample entry, validates against the schema).

## 0. The honest premise

- On a retail Quest 2 we **cannot ship a firmware image** or pre-bake apps into the OS (see `feasibility.md`). A bootloader unlock only works on old firmware, wipes the device and can brick it. Not planned.
- So "comes preloaded" means a **setup bundle**: the PC companion app (Windows + Linux) installs a chosen set of apps over ADB in one click, and later keeps them updated. The Quest 3 is app-testing only; no flashing.
- Sideloading needs Developer Mode. Meta's developer docs (as quoted by Reality Viewers, 2026-10-23) say Developer Mode is "intended for development tasks" and other uses "may result in account limitations, suspension, or termination". Treat that as a project risk and say so in the README.
- SideQuest's "no Developer Mode" install was reported and then reported patched within days (Road to VR 2026-10-13 vs. Choosense 2026-10-13, quoting SideQuest's co-founder). Assume Developer Mode is required.

## 1. Default apps plan

### Rules for what goes in the bundle
1. Only **open-source or clearly redistributable** apps are installable by our tooling. Everything else is a **link** to the author's page.
2. The companion downloads each APK from the **upstream release URL** at install time and verifies SHA-256 + signing-cert fingerprint (pinned in the catalog). We do **not** rehost binaries. That avoids GPL/MPL source-offer obligations on our side and keeps updates authentic.
3. Three tiers, user-selectable in the companion: **Core** (ours), **Recommended**, **Optional**.
4. No piracy tooling, no ROM/BIOS/game-data links, no cracked-store clients. Emulators/engine ports are fine only as "bring your own files".
5. Do not bundle Meta SDK libraries, Google platform-tools (download from Google at runtime), or any app whose license we have not read.
6. Every candidate is "untested on Quest 2" until a development headset has passed it. The tier below is a proposal.

### Candidate table (licenses checked against each repo's LICENSE file / GitHub on 2026-12-07)

| Category | App | License | Bundle? | Tier | Notes / Quest status |
|---|---|---|---|---|---|
| Home / launcher | QDisplay Home (`io.github.zombi3slayz.qdisplay`) | Apache-2.0 | Install | Core | Standard APK first; launcher variant only after tests |
| Monitor module | QDisplay Monitor (ours, in progress) | Apache-2.0 | Install | Core | Wired (HDMI Link is Meta's, link only) + wireless |
| Store | QDisplay Store (new, section 2) | Apache-2.0 | Install | Core | Separate APK, opened from a Home tile |
| Wireless PC streaming | ALVR client + streamer (github.com/alvr-org/ALVR) | MIT | Install client; companion fetches PC streamer | Recommended | Quest 2/3 supported. Latest stable seen: v20.14.1 (2025-07-14); nightly is v21 dev. Client and streamer versions must match |
| Game/desktop streaming (alt) | Moonlight Android (moonlight-stream/moonlight-android) + Sunshine host (LizardByte/Sunshine) | GPL-3.0 both | Install | Optional | Good for 2D desktop-as-monitor. Quest behavior unverified |
| Browser | Wolvic (github.com/Igalia/wolvic) | MPL-2.0 | Install | Recommended | Official Quest 2/3/Pro sideload APK (v1.10, Gecko). Manual installs do not auto-update, so the store/companion must |
| File manager | Fossify File Manager (FossifyOrg/File-Manager) | GPL-3.0 | Install | Optional | Quest already has a Files app; mainly useful for APK/OBB handling. Alt: Material Files (GPL-3.0) |
| Media player | VLC for Android (videolan/vlc-android) | GPL-2.0 per GitHub | Install | Recommended | 2D panel app; test 360/3D playback. Alt: Kodi (GPL-2.0), Jellyfin Android (GPL-2.0) for server users |
| Input / controller tester | Built into QDisplay Home (Controllers page) | ours | Included | Core | No third-party app needed |
| Emulation | RetroArch (libretro/RetroArch) | GPL-3.0 | Install | Optional | Bring your own ROMs; no BIOS/ROM links ever |
| Open-source games | QuestZDoom (DrBeef/QuestZDoom) | GPL-3.0 | Link | Optional | Needs the user's own WAD files (shareware WAD is separate). Quake3Quest license not verified, so it is not listed |
| Creative | Open Brush (icosa-foundation/open-brush) | Apache-2.0 | Link | Optional | Official builds from the project; hand/controller support to be tested |
| Terminal / dev | Termux (termux/termux-app) | GPL-3.0 per project; GitHub shows "NOASSERTION" | Link | Optional | Read LICENSE.md before bundling; use F-Droid/GitHub builds only |
| Open-source 2D app source | F-Droid client (f-droid/fdroidclient) | GPL-3.0 | Link | Optional | Gives a legal open 2D catalogue; also a metadata source |
| Existing launcher (prior art) | Lightning Launcher (threethan/LightningLauncher) | GPL-3.0 | Link | Optional | Already on SideQuest and the Meta Store. Study it, consider collaborating rather than competing |
| PC companion tools | scrcpy (Genymobile/scrcpy) | Apache-2.0 | Companion may call it | Core (PC) | Screen mirroring/debug. Android platform-tools: download from Google, do not redistribute |
| Privileged on-device ADB (research) | Shizuku (RikkaApps/Shizuku) | Apache-2.0 | Not yet | Research | Last push 2025-06-18, so check it is maintained before depending on it |
| Dev toolkits (for our own VR panels) | Godot (MIT), StereoKit (MIT) | MIT | n/a | Dev | Not apps; options for the immersive monitor renderer |

### Link-only (never bundle)
| App / service | Why link only |
|---|---|
| Virtual Desktop, Immersed, Bigscreen | Proprietary, paid or account-bound |
| Meta HDMI Link, Air Link, Meta Browser, Meta Store apps | Meta software; user installs from Meta |
| SideQuest (in-headset or desktop) | Desktop app repo is MIT (github.com/SideQuestVR/SideQuest), but listings and the in-headset app are not ours to redistribute. Link to it |
| Any "rookie"-style pirated-library sideloaders | Piracy risk. Out of scope and excluded from the catalog by policy |

### What "one click" would do
1. Companion detects headset over ADB (USB now, Wi-Fi later), shows Developer Mode status.
2. User picks a tier. Companion downloads each APK from upstream, checks sha256 + signer, runs `adb install -r`.
3. Writes an install receipt (`bundle.lock.json`) so updates/uninstalls are exact.
4. One-click removal of everything it installed (`adb uninstall <pkg>` per receipt).

## 2. App store: SideQuest vs our own

| Question | Preload SideQuest | Build QDisplay Store (own) | Hybrid (recommended) |
|---|---|---|---|
| Effort | Lowest | Highest | Medium: thin client + open catalog |
| Content | Largest sideload catalogue | Starts empty, grows by PRs | Own catalog + SideQuest/Meta deep links |
| Input-compatibility filters | SideQuest has an advanced filter incl. hand tracking on its website (per SideQuest staff); public list API fields I saw carry no input data | First-class: controllers / hands / gamepad / keyboard+mouse | First-class, with provenance |
| Licensing | We cannot bundle their in-headset app; link or have the user install it | All ours | Fine |
| Controls & policy | Theirs; changes can break us (e.g. install flow changed in Oct 2026) | Ours | Ours |
| Open / community editable | No (closed listings; API OpenAPI says license "Private") | Yes | Yes |
| Safety review | Open listing service; most new apps unreviewed | We can enforce hash/signer pins, open-source-only installs | Same |
| Fits the project goal (home + monitor + open source) | Weak | Strong | Strong |

Recommendation: **hybrid.** The store only installs open/redistributable APKs it can verify; everything else deep-links to SideQuest, the Meta Store or the author's site. Ship SideQuest as a listed "source", not as a bundled dependency.

## 3. Store feature set

| Feature | Detail | MVP? |
|---|---|---|
| Input filter ("I have…") | Checkboxes: Meta controllers, Bluetooth gamepad, hand tracking, keyboard+mouse. Shows apps playable with only the inputs you own | Yes |
| Input badges per app | required / supported / unsupported / unknown, with provenance (tested, manifest, developer, store, community) and confidence | Yes |
| Headset filter | Quest 2, Quest 3 (3S, Pro in schema) | Yes |
| 2D vs VR | immersive_vr, panel_2d, webxr, hybrid | Yes |
| Other filters | Category, open-source only, price, requires-your-own-files, source, hide unknown | Yes |
| Search + sort | Name/tags; sort by name, recently verified, confidence | Yes |
| Open / Get | Open-source APK: install via our installer. Others: deep link out | Yes (links), installs in M4 |
| Updates | Compare installed versionCode to catalog; update only if signer matches | M4 |
| Compat report | Home app's input tester exports a JSON report the user can submit as a GitHub issue/PR | M5 |
| Controller-free navigation | Whole store usable with hand pinch, controller, D-pad/gamepad, keyboard+mouse | Yes (inherits Home) |
| Ratings / reviews | Skip. Link to the source store's reviews | No |
| Accounts / telemetry | None. Catalog is static; no tracking | n/a |

Filter logic (client-side): the user selects the inputs they own set U. An app is playable if some input in U has level `supported` or `required`, **and** every input with level `required` is in U. Unknown never counts as supported; the UI offers "include unknown" as a toggle.

## 4. Data sources for input compatibility

| Source | What it gives | Access / terms | Use it? |
|---|---|---|---|
| **APK manifest (best)** | `oculus.software.handtracking` (absent = controllers only, `required=false` = controllers + hands, `required=true` = hands only, per Meta's app-compatibility doc); `com.oculus.supportedDevices` (`quest2`, `quest3`, `quest3s`, `questpro`); VR category `com.oculus.intent.category.VR` = immersive vs 2D panel | We read it from APKs ourselves with aapt2. Deterministic, no ToS issue | Yes: CI extracts it into `manifestFacts` |
| Meta's own docs | Defines the manifest rules above; warns store labels do not guarantee runtime behavior; 2D Android apps run with eyes/hands, no controllers | Public docs | Yes, as the rule source |
| Meta Store listing | Supported platforms, supported controllers (e.g. controllers only / hand tracking), play modes | Pages are public but there is no sanctioned API; scrapers use internal GraphQL | Link only. Do not scrape until we have written permission or legal review |
| SideQuest | Per-app flags: `supports_quest`, `is_seated`, `license` (FREE/PAID/OPENSOURCE/DEMO), `packagename`, `versioncode`, `downloads`, rating. Website has a hand-tracking filter. The list payload I pulled had **no input fields** | Documented v2 API is bearer-auth and its OpenAPI says license "Private"; the search endpoint tools use is undocumented | Ask SideQuest for permission/partnership. Use `packagename` only as a join key |
| MetaMetadata (threethan) | Daily JSON of Quest Store + SideQuest names, versions, art | GitHub repo with no license file found, so no reuse rights | Ids only, if at all |
| OculusDB (Codeberg: Kaiya/OculusDB) | Public Quest-store mirror; search results reportedly include supported input devices | Source on Codeberg, no license file visible in the listing; API docs page did not render for me | Verify and ask the maintainer; unverified |
| VRDB (vrdb.app) | Largest Quest filter set I found: hand tracking (2,911 titles), gamepad (848), keyboard/mouse (186) at fetch time | Commercial site, no stated open data | Inspiration and link-out; ask before ingesting |
| F-Droid index | Open 2D Android apps with licenses | Open data | Yes for the open-source 2D section |
| Community spreadsheets/Reddit | Informal lists (e.g. hand-tracking apps) | No GitHub dataset found | Manual seed only, marked `community`/low |
| **Our own tests + user reports** | Real behavior on Q2-DEV and, for app tests, Quest 3 | Ours | Highest trust; `tested` needs device, OS build, date |

I did not find any open, redistributable dataset of per-app input support for Quest, which is the opening for this project.

## 5. Catalog format (see `store-catalog.schema.json`)

- Repo layout: `catalog/apps/<package>.json` (one file per app so PRs rarely conflict), `catalog/store-catalog.schema.json`, `catalog/examples/`, later `tools/` (validator + APK extractor), CI in `.github/`, and a generated `catalog/dist/index.json` published to GitHub Pages/Releases.
- Data license: facts only, **CC0 1.0** (see `catalog/LICENSE`). No APKs, no copied descriptions or art; link to images or use only assets with a clear license.
- Each input (quest_controllers, hand_tracking, bluetooth_gamepad, keyboard_mouse) has `level` (required / supported / unsupported / unknown), `source`, `confidence`, optional `evidence` URLs and `testedOn` (device, OS build, date, result). `tested` requires `testedOn`; `unknown` forces low confidence.
- `devices` per headset; `modes` (immersive_vr / panel_2d / webxr / hybrid); `license` block (SPDX, redistributable flag, source URL); `distribution[]` with `direct_apk` (HTTPS URL, sha256, signer-cert sha256 are all required) or deep links (`meta_store`, `sidequest`, `itch`, `fdroid`, `github_release`, `website`, `webxr`); `requiresUserFiles`; `manifestFacts` filled by CI only.
- PR flow: contributor adds/edits one JSON file, CI validates the schema, downloads the APK for `direct_apk` entries to check sha256/signer and extracts `manifestFacts`, flags mismatches between manifest and claims, a maintainer approves via CODEOWNERS. Index is signed (minisign or GitHub release attestation) so the headset can verify it.
- Policy checks in CI: `direct_apk` only if `license.redistributable` is true; reject links to piracy sources; stale entries (not verified for 12 months) get `status: stale`.

Validated: the schema is valid JSON Schema 2020-12 (checked with Python `jsonschema`); the sample entry passes; an open-source entry missing `spdx`/`sourceUrl` is rejected; a `tested` claim without `testedOn` is rejected.

## 6. Store client architecture

```
GitHub repo (catalog/apps/*.json) --CI--> dist/index.json (+ signature) on Pages/Releases
                                              |
Headset: QDisplay Store (io.github.zombi3slayz.qdisplay.store, separate APK, opened from Home tile)
  CatalogRepo : fetch index (ETag), verify signature, cache to SQLite, bundled seed for offline
  FilterEngine: input/headset/mode/license/category filters (section 3 logic)
  UI          : focus-first grid + detail page; works with hands, controllers, gamepad D-pad, keyboard/mouse
  InstallEngine (M4): download -> sha256 + signer pin -> PackageInstaller session -> per-APK system confirm
  DeepLinks   : Meta Store / SideQuest / itch / F-Droid / website via ACTION_VIEW
PC companion: same index; "setup bundle" installs over ADB with the same verification
```

Notes:
- Keep the store a **separate APK** so the Home app stays small and the launcher path is not entangled with installer permissions.
- On-device installs need `REQUEST_INSTALL_PACKAGES` and the user granting "install unknown apps" to our app. Meta's prohibited-permissions page lists `INSTALL_PACKAGES` and `REQUEST_INSTALL_PACKAGES` as blocked for **Meta Horizon Store uploads**, which is fine for a sideloaded app but means we can never publish the store in Meta's store with that feature. Whether the flow works on Q2-DEV's current firmware is an open question: first milestone for M4 is a spike.
- Android shows a confirmation per install; we cannot bypass it and should not try.
- Deep-link behavior for Meta Store pages (`meta.com/experiences/<id>`) from inside a sideloaded app must be tested.

## 7. MVP roadmap

| Phase | Deliverable | Depends on | Effort |
|---|---|---|---|
| M0 | Public repo: README, Apache-2.0 + CC0 licenses, CODE_OF_CONDUCT, CONTRIBUTING, schema, CI schema check, trademark note (the name QDisplay avoids Quest/Oculus/Meta) | Settled in section 8 | S |
| M1 | Seed catalog (~30 entries from section 1 + a few link-only), APK manifest extractor, generated index | M0 | M |
| M2 | Companion "setup bundle": tiers, download + verify, `adb install`, receipt, one-click remove | Companion app (Back End Dev) | M |
| M3 | Store client MVP: offline seed + remote index, all filters, detail page, deep links, no installs | M1, Home app | M |
| M4 | On-device installs of open APKs + update checks (spike first on Q2-DEV) | M3, Q2-DEV online | M |
| M5 | Compat reports from the Input tester; PR template; maintainers' triage guide | M3 | S |
| M6 | Optional data partnerships (SideQuest, OculusDB, VRDB): only with written permission | M1 | S, mostly outreach |
| Later | Streaming defaults tuned (ALVR/Moonlight profiles), signed index rotation, translations | M3+ | M |

## 8. Decisions already made

These were settled for the public project (2026-12). Remaining open items are listed at the end.

1. **Code license:** Apache License 2.0 for Home, Monitor, Store, Companion, and other project code. **Catalog data** (JSON entries, schema, and examples under `catalog/`) is dedicated to the public domain under **CC0 1.0**.
2. **GitHub:** the project name is **QDisplay** and the suggested repository name is **`qdisplay`**. The repository will be **public**. The GitHub account or organization will be set when the repo is published. Nothing has been pushed yet.
3. **Store strategy:** **hybrid** — our own open, PR-editable catalog plus deep links to SideQuest, the Meta Store, or the author's site. We will not preload SideQuest as a bundled dependency.
4. **Hosting policy:** **upstream release downloads only**. The companion and store fetch APKs from the author's release URL and verify SHA-256 plus signing-certificate fingerprint. We do **not** mirror or rehost APKs.
5. **Default bundle:** Core / Recommended / Optional tiers as in section 1. **Emulators are optional** (RetroArch and similar), and the catalog must **never** link to ROMs, BIOS files, or other game data. Users bring their own files.
6. **Outreach** to SideQuest, OculusDB, or VRDB for data permission is not approved to send until a specific draft message is signed off. Do not contact them on the project's behalf before that.
7. **Name:** **QDisplay**. It avoids Meta's trademarks in the project name.

Open: which Recommended / Optional apps are pre-ticked in the first companion bundle (emulators stay optional and off unless the user opts in).

## 9. Sources
- Meta app compatibility / input: https://developers.meta.com/vr/essentials/app-compatibility/
- Meta manifest and supported devices: https://developers.meta.com/vr/resources/publish-mobile-manifest/
- Meta hand tracking manifest flags: https://developers.meta.com/vr/documentation/native/android/mobile-hand-tracking/
- Meta prohibited permissions: https://prod.developers.meta.com/horizon/resources/permissions-prohibited/
- SideQuest OpenAPI: https://artifacts.apis.io/sidequest/openapi/sidequest-apps-api-openapi.yml
- MetaMetadata: https://github.com/threethan/MetaMetadata ; OculusDB: https://codeberg.org/Kaiya/OculusDB ; VRDB: https://vrdb.app/accessibility
- Wolvic downloads: https://wolvic.com/dl/ ; ALVR release: https://github.com/alvr-org/ALVR/releases/tag/v20.14.1
- Reality Viewers on SideQuest: https://realityviewers.com/read/sidequest-quest-3-sideloading-worth-it/ ; Choosense: https://choosense.com/news/sidequest-quest-developer-mode-required-again-bluetooth/
- License files read from each project's GitHub repo (links in the repo names above).
