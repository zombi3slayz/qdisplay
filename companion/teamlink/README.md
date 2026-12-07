# QDisplay Team link (PC)

A small Python 3 tool that runs on **Linux, macOS and Windows** (standard library
only — no `pip` packages). While you are in QDisplay on the headset, it
pulls the live session (screen, inputs, status, errors, optional
screenshot) over USB or Wi-Fi ADB and publishes it to **one secret
GitHub gist**, which you can paste to the team. As an alternative,
`--out DIR` writes the same files to a folder on your PC and does not
create a gist.

The headset side of Team link is built into the QDisplay app
(`io.github.zombi3slayz.qdisplay`). This folder is only the PC side.

## What is shared

Each tick (default: every 5 seconds) the tool updates the **same** gist
with:

| File | Contents |
|---|---|
| `status.json` | Latest app status (schema 1): screen, focused element, theme, active input, connected gamepads, last inputs, settings, errors |
| `events.log` | Tail of the rolling events log (last 64 KiB / 200 lines) |
| `crash.txt` | Last crash text, if the app wrote one |
| `screenshot.b64` | Latest screenshot, as **base64 text** of a PNG |
| `screenshot.note.txt` | Whether the image was downscaled, original, or omitted |
| `recent.jsonl` | Last 20 ticks (screen, focus, error count) |
| `meta.json` | Session metadata (start/update time, tick count) |
| `SUMMARY.md` | A human-readable snapshot of all of the above |

The tool redacts obvious identifiers (serial numbers, MAC addresses,
IP addresses, Wi-Fi SSIDs, Android IDs) from `status.json` before it is
shared. It never includes the ADB serial in the gist.

**Screenshots in the gist.** GitHub gists only store text, so the PNG is
written as base64 in `screenshot.b64`, not as a binary file. When the
stdlib PNG codec can read the capture (typical 8-bit RGB/RGBA
`screencap` output), the image is downscaled so the longest side is at
most 640 pixels. If it cannot downscale, the original PNG is kept, but
in gist mode it is uploaded only if the base64 is under 800 KiB; larger
frames are omitted and the screenshot rate is capped to once every 15
seconds. Use `--out DIR` if you need a full-resolution history (local
mode saves every frame under `screenshots/`). Pass `--no-screens` to
skip captures entirely.

A gist only keeps the *latest* screenshot. `--out DIR` keeps a numbered
history.

## Privacy

- **Secret gists are unlisted, not private.** Anyone who has the URL can
  view the files, including screenshots of whatever is on the headset.
  Do not post the URL in a public issue or chat.
- Only turn Team link on when you are comfortable sharing that screen
  and the input log with the people you give the URL to.
- **Delete the gist when the session is over:**

      gh gist delete <gist-id>

  The tool prints this command when it exits.
- This tool never stores a GitHub token and never prints one. Prefer
  `gh auth login` over putting a token in your shell history.

## Setup

You need:

1. **Python 3** (3.9+; 3.10 or newer is a comfortable target).
2. **ADB**, unless you are only trying `--mock`. The tool looks, in this
   order, at: `--adb path/to/adb`, the `QDISPLAY_ADB` environment
   variable, then SideQuest's bundled adb (Windows: `%APPDATA%\SideQuest\platform-tools`
   and the install folder; macOS: `SideQuest.app/Contents/Resources/...`;
   Linux: `~/.local/share/SideQuest`, `/opt/SideQuest`, ...), then `PATH`,
   then the Android SDK (`ANDROID_HOME`, `~/Library/Android/sdk` on macOS),
   Homebrew (`/opt/homebrew/bin`, `/usr/local/bin`), and finally QDisplay's own
   `platform-tools` folder (`%LOCALAPPDATA%\QDisplay\platform-tools` or
   `~/QDisplay/platform-tools`). SideQuest comes before `PATH` on purpose: the
   headset's USB-debugging prompt was most likely accepted through SideQuest's
   adb, and two different adb versions fight over the same server.
3. **Developer Mode** on the headset, with USB debugging (or wireless
   ADB) authorized for this PC, and QDisplay installed and running.
4. **Gist auth**, unless you use `--out DIR`:
   - Install the [GitHub CLI](https://cli.github.com/) and run
     `gh auth login` (the token must include the `gist` scope), **or**
   - Set a `GITHUB_TOKEN` environment variable with the `gist` scope.
     Do not commit or share that token.

The in-app Team link toggle can be left off: the tool sends
`TEAMLINK_ON` when it starts (or `TEAMLINK_SNAPSHOT` with `--once`).

### Windows

Install Python 3 from https://www.python.org/downloads/ and tick
“Add python.exe to PATH”. Install [SideQuest](https://sidequestvr.com/)
(or the Android platform-tools) and the
[GitHub CLI](https://cli.github.com/). Then in PowerShell or Command
Prompt, from a clone of this repository:

```bat
gh auth login
python companion\teamlink\qdisplay_teamlink.py
```

Local-only (no gist):

```bat
python companion\teamlink\qdisplay_teamlink.py --out %USERPROFILE%\qdisplay-teamlink
```

### macOS

Python 3 comes with the Xcode Command Line Tools (`xcode-select --install`
gives `python3`) or Homebrew (`brew install python`). Then
`brew install --cask android-platform-tools` (or use SideQuest's adb) and
`brew install gh`:

```bash
gh auth login
python3 companion/teamlink/qdisplay_teamlink.py
```

`gh` is also found in `/opt/homebrew/bin` and `/usr/local/bin` when your
shell's `PATH` lacks them. With a python.org Python you may see
`CERTIFICATE_VERIFY_FAILED` when using `GITHUB_TOKEN`; the tool then retries
with `/etc/ssl/cert.pem` and tells you to run *Install Certificates.command*.

### Linux

Install Python 3 (usually `python3` from your package manager), `adb`
(`android-sdk-platform-tools` or the SideQuest bundle), and `gh`. Then:

```bash
gh auth login
python3 companion/teamlink/qdisplay_teamlink.py
```

Local-only (no gist):

```bash
python3 companion/teamlink/qdisplay_teamlink.py --out ~/qdisplay-teamlink
```

## One-line run commands

From the repository root, with one headset connected:

```bash
# Linux / macOS — secret gist, default 5s interval
python3 companion/teamlink/qdisplay_teamlink.py

# Windows
python companion\teamlink\qdisplay_teamlink.py

# Single snapshot
python3 companion/teamlink/qdisplay_teamlink.py --once

# No screenshots
python3 companion/teamlink/qdisplay_teamlink.py --no-screens

# Several headsets connected: pick one by serial
python3 companion/teamlink/qdisplay_teamlink.py --serial SERIAL

# Custom adb binary or refresh interval
python3 companion/teamlink/qdisplay_teamlink.py --adb /path/to/adb --interval 3

# Sample data only (no headset) — useful to test gist auth
python3 companion/teamlink/qdisplay_teamlink.py --mock --once
```

The gist URL is printed on its own line. Paste it to the team. On this
box the team reads it with:

```bash
python3 companion/teamlink/read_session.py https://gist.github.com/USER/ID
# or
gh gist view ID
gh api gists/ID
```

`read_session.py` prints the latest screen, inputs and errors, and
saves a decoded `screenshot.png` plus the other files to a folder
(`./teamlink-session-<id>` by default, or `--out DIR`).

## How to stop

Press **Ctrl+C**. The tool sends `TEAMLINK_OFF` to the headset (so the
app stops writing the 2-second log), writes a final summary into the
gist (or `--out` folder), and prints the gist URL again plus the
`gh gist delete` command.

`--once` and `--ticks N` exit on their own after 1 or N snapshots. They
still write the final summary. `--once` does not leave continuous
logging on (it sends `TEAMLINK_SNAPSHOT` only).

## Limits

- Authenticated GitHub API: 5,000 requests per hour. A 5-second
  interval is about 720 updates/hour, plus a final patch — well under
  the cap. Secondary “abuse” limits can still trigger if many large
  uploads happen in a short time; raise `--interval` or use
  `--no-screens` if that happens.
- Gist file size: keep each text file comfortably under 10 MB. That is
  why screenshots are downscaled and why the 800 KiB base64 cap exists.
- A gist holds the latest snapshot, not a full video or every frame.
- `adb exec-out screencap -p` captures the Android compositor, which
  may not match a stereoscopic VR layer pixel-for-pixel. It is still
  usually enough to see which QDisplay screen is open.
- The PC running this tool must be the one with ADB access to the
  headset. A remote bot cannot open an inbound connection to your PC;
  the gist is the share path.

## Protocol

The app writes under
`/sdcard/Android/data/io.github.zombi3slayz.qdisplay/files/teamlink/` and listens for
package-scoped broadcasts (`TEAMLINK_ON`, `TEAMLINK_OFF`,
`TEAMLINK_SNAPSHOT`). The contract is documented in the project notes
(`team-link.md` in the working docs tree) and is summarized above.
