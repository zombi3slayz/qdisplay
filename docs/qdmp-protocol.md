> Synced from the Monitor source (`/workspace/quest-monitor/PROTOCOL.md`) until Monitor moves into `apps/monitor` in M2.

# QDMP v1: QDisplay Monitor Protocol

QDMP carries a PC desktop to the QDisplay Monitor headset app, which shows it on a virtual screen.
This document is the **canonical** contract for the PC companion (Windows/Linux). It supersedes
`/workspace/quest-display-docs/streaming-protocol-proposal.md`.

The Python tool in `tools/qdmp_sender.py` is a **reference and test sender** only (ffmpeg pipe; it
cannot force an IDR within 100 ms). The **product sender** is the companion's GStreamer
`VideoSender` (`/workspace/quest-companion`). `tools/qdmp_test_client.py` acts like the headset
for sender tests.

Status: **v1, draft**. Tested PC to PC only (sender and test client). Not yet tested on a headset.

Default stream: **1920×1080 at 60 fps, H.264, 20 Mbit/s**, adjustable. No B-frames, CBR or
low-delay, 1 s GOP plus on-demand IDR within 100 ms when the PC advertises `force_idr`.

## 1. Roles and transport

| | PC companion | Headset app |
|---|---|---|
| Network role | **TCP server** (listens) | **TCP client** (connects) |
| Stream role | sends video | receives and decodes |

* There is one TCP connection per session. All messages are framed (§3). `TCP_NODELAY` must be set on both ends.
* Default ports: **TCP 47800** (session) and **UDP 47801** (discovery). Both are configurable.
* The headset is always the TCP client, so the same code works over Wi-Fi and over USB:
  * **Wi-Fi:** the headset finds the PC (§2) and connects to `PC_IP:47800`.
  * **USB cable (wired):** "Wired" means this USB path, not HDMI into the headset. The **companion
    owns** `adb reverse tcp:47800 tcp:47800`. Setting the same reverse up twice is harmless (adb
    replaces or reports the existing mapping). The headset then connects to `127.0.0.1:47800`.
    This is scrcpy's default tunnel pattern
    ([scrcpy develop.md](https://github.com/Genymobile/scrcpy/blob/master/doc/develop.md)):
    the computer listens first, then the device connects, so there's no connect/retry race.
    `adb reverse` needs USB adb. It does not work over `adb connect` (Wi-Fi adb). The reference
    sender may call `adb reverse` when run with `--adb-reverse` for tests; the product path still
    treats the companion as the owner.
* **Probe connections:** the headset may open a TCP connection and close it immediately without
  sending anything, to check that a port is reachable. The server must ignore a connection that
  closes, or sends no HELLO within 5 s, without logging an error.
* **One client at a time.** If a session is already active and a second client sends HELLO, the
  server replies `CONTROL {"type":"error","code":"busy","message":"…"}` and closes that new
  connection. It must **not** take over or silently drop the first client. Probe connections
  (no HELLO) are not a second client.
* **Security (v1 / M1):** v1 has no authentication or encryption. Use it on a trusted private LAN
  or USB only. The companion should bind to the LAN interface (or 127.0.0.1 when only USB is used)
  and show the connected device. HELLO, CONFIG, the UDP announce and mDNS TXT all carry
  `"auth":"none"` in this mode. **M3** adds a pairing PIN and TLS-PSK (`auth` reserved value
  `"psk"`). Pairing secrets live only in the Monitor app's **private storage**, never in
  `monitor-settings.json`, the settings bridge, Team link files, or any export.

## 2. Discovery

The headset tries the following in order and uses the first that works:

1. An explicit host from settings (`host`, `port`).
2. `127.0.0.1:<port>` (the adb reverse tunnel). Skipped when source = `wireless`.
3. **UDP broadcast.** The headset sends a datagram to `255.255.255.255:47801` about every 600 ms for 2 s:
   ```json
   {"proto":"qdmp","type":"discover","version":1,"device":"Quest 2"}
   ```
   The PC replies **unicast** to the sender's address and port. `name` is a human-readable PC name
   (hostname or a user label), with no serial numbers or account identifiers:
   ```json
   {"proto":"qdmp","type":"announce","version":1,"min_version":1,"name":"Living-room PC",
    "port":47800,"codecs":["h264","hevc"],"auth":"none"}
   ```
4. **mDNS / DNS-SD.** Service type `_qdmp._tcp` (registered as `_qdmp._tcp.local.`). TXT records:
   `version`, `port`, `name`, `codecs` (comma-separated), `auth` (`none` or, later, `psk`).
   The headset uses Android `NsdManager`. mDNS is optional for the PC, but recommended when
   broadcasts are filtered (some mesh or guest Wi-Fi).

The companion should answer discovery only while it is ready to stream (and not already busy,
or it may still announce and then return `busy` on HELLO).

## 3. Framing

Every message has a 16-byte header followed by `length` payload bytes. All integers are **big-endian**.

| Offset | Size | Field | Notes |
|---|---|---|---|
| 0 | 2 | magic | ASCII `QD` (0x51 0x44). A mismatch means desync: close the connection (`bad_message`). |
| 2 | 1 | type | see §4 |
| 3 | 1 | flags | bit0 `KEYFRAME`, bit1 `DISCONTINUITY`; other bits are 0 and must be ignored |
| 4 | 4 | length | payload length, unsigned, ≤ 16 MiB |
| 8 | 8 | pts_us | signed microseconds of the sender's **monotonic** clock |

**PTS.** For `VIDEO_FRAME`, `pts_us` is the capture time on the PC and is used as MediaCodec
`presentationTimeUs` on the headset. The prototype still releases each decoded buffer immediately
(`releaseOutputBuffer(index, true)`) so it does not wait on the clock; pts is also used for
ordering, latency stats, and `keyframe_ack`. Audio in v2 will use the same timebase for A/V sync.
Other message types may put the sender's monotonic time in this field.

Unknown `type` values must be skipped (read and discard `length` bytes). This is how later versions
add messages without breaking v1 peers.

## 4. Message types

| Type | Name | Direction | Payload |
|---|---|---|---|
| 0x01 | HELLO | headset → PC | JSON (§5) |
| 0x02 | CONFIG | PC → headset | JSON (§5); may be re-sent only at an IDR boundary (§6) |
| 0x03 | CONTROL | both | JSON object with a `type` field (§7) |
| 0x10 | VIDEO_CONFIG | PC → headset | Annex-B parameter sets: H.264 `SPS PPS`, H.265 `VPS SPS PPS`, each with a `00 00 00 01` start code |
| 0x11 | VIDEO_FRAME | PC → headset | exactly one Annex-B **access unit** (all NAL units of one picture) |
| 0x20 | INPUT | headset → PC | JSON back-channel. **Off in M1** (`input_backchannel: false`). Schema is specified for **M2** in §8. |
| 0x30–0x3F | reserved | | **Audio in v2**, on this same TCP socket (not a second port, not muxed into the video bitstream). |

## 5. Handshake and negotiation

1. The headset connects and sends **HELLO**:
   ```json
   {"proto":"qdmp","version":1,"min_version":1,"app":"qdisplay-monitor","app_version":"0.1.0",
    "device":"Quest 2","link":"usb|lan","auth":"none",
    "decoders":{"h264":{"max_width":4096,"max_height":2304,"decoder":"c2.qti.avc.decoder"},
                "hevc":{"max_width":4096,"max_height":2304}},
    "codec_preference":["h264"],
    "max_width":1920,"max_height":1080,"max_fps":60,"max_bitrate_kbps":20000,
    "input_backchannel":false,
    "features":["keyframe_request","keyframe_ack","force_idr","set_screen","set_bitrate","ping"]}
   ```
   `auth` is `"none"` on USB and a private LAN. The reserved value `"psk"` is for M3. The headset
   advertises `force_idr` to mean it understands `CONFIG.features` and will send `keyframe_ack`.
2. The PC picks the stream settings:
   * **Version:** if the PC can't speak any version in `[min_version, version]`, it sends
     `CONTROL {"type":"error","code":"version","message":"..."}` and closes.
   * **Auth:** if the PC requires pairing and HELLO has `auth: "none"`, it sends
     `code":"auth_required"` and closes. M1 implementations accept `none`.
   * **Codec:** the first entry of `codec_preference` that the PC can encode and that appears in
     `decoders`. H.264 is mandatory and is the default. H.265 is optional. If nothing can be
     encoded, send `unsupported_codec` and close.
   * **Resolution:** the source resolution scaled down (keeping aspect) to fit `max_width × max_height`
     and the decoder limits. Width and height must be even. The default, and the Quest 2 sweet
     spot, is 1920×1080 at 60 fps and 20 Mbit/s.
   * **fps** ≤ `max_fps`, and **bitrate** ≤ `max_bitrate_kbps`.
3. The PC sends **CONFIG**:
   ```json
   {"type":"config","version":1,"codec":"h264","width":1920,"height":1080,"fps":60,
    "bitrate_kbps":20000,"session":"9f2c51a0e1b3","input":false,"auth":"none",
    "color":{"primaries":"bt709","range":"limited"},
    "features":["force_idr"]}
   ```
   `version` is the negotiated version. `features` is optional. Include `"force_idr"` only when the
   PC can honour a `keyframe` request by forcing an IDR within 100 ms. The reference ffmpeg sender
   omits it; the product GStreamer sender includes it. Unknown feature names are ignored (additive).
   The headset resizes its video surface to `width×height`.
4. The PC sends **VIDEO_CONFIG**, then a **VIDEO_FRAME** with `KEYFRAME` (IDR), then normal frames.

**Mid-stream CONFIG.** The PC may change codec, resolution, fps or bitrate only at an **IDR
boundary**, and must follow the new CONFIG with VIDEO_CONFIG (if the parameter sets changed) and a
`KEYFRAME` VIDEO_FRAME. The headset tears down and recreates its decoder and surface when width,
height or codec change. Expect about 100–300 ms of black. A CONFIG in the middle of a GOP, or a
CONFIG not followed by an IDR, is a protocol error (`bad_message`); the headset should request a
keyframe and may drop the connection.

A malformed header or a JSON payload that cannot be parsed is `bad_message`; the receiver closes.

## 6. Video rules

* **Codec:** H.264 High (or Main) profile, or H.265 Main. **No B-frames.** Frames must decode in
  presentation order, so the decoder can render each one as soon as it arrives.
* **Low latency:** use the encoder's zero-latency or low-delay preset and constant bitrate (CBR) or
  capped variable bitrate (VBR). Send each access unit as soon as it is encoded.
* **Parameter sets:** send VIDEO_CONFIG before the first IDR and whenever the parameter sets change.
  Repeating SPS/PPS in-band before every IDR is recommended too (x264 `repeat-headers=1`, or the
  `dump_extra=freq=keyframe` bitstream filter for hardware encoders).
* **Keyframes:** set flags bit0 on IDR (H.264 NAL 5) and IRAP (H.265 NAL 16–21) access units. Use a
  periodic IDR at least every 2 s (1 s recommended) so a lost decoder recovers even if a request is
  missed.
* **Keyframe request:** the headset sends `CONTROL {"type":"keyframe","reason":"..."}` when its
  decoder (re)starts or hits an error. The PC **should force an IDR within 100 ms** when it has
  advertised `force_idr` (NVENC `NV_ENC_PIC_FLAG_FORCEIDR`, AMF `FORCE_PICTURE_TYPE=IDR`, QSV
  `MFX_FRAMETYPE_IDR`, x264 `x264_picture_t.i_type = X264_TYPE_IDR`, GStreamer force-key-unit,
  Media Foundation `CODECAPI_AVEncVideoForceKeyFrame`). The reference sender cannot do this through
  an ffmpeg pipe, so it relies on its 1 s GOP and does not advertise `force_idr`.
* **Keyframe ack:** when the headset decodes (and presents) a keyframe that it had requested, it
  sends `CONTROL {"type":"keyframe_ack","reason":"…","pts_us":…}` with the reason from the request
  and the presented frame's `pts_us`. This makes the force-IDR budget testable. The PC may also
  send a `keyframe_ack` when it emits the forced IDR; the headset ignores that or uses it for
  stats. Flags bit0 on the frame is still required.
* **Timestamps:** see §3 (monotonic microseconds, used as MediaCodec presentation time).
* **Discontinuity:** set flags bit1 on the first frame after the source changes or the encoder restarts.
* **Back-pressure:** if the socket send buffer is full, the PC should drop non-key frames rather than
  queue them, and request an IDR from its own encoder once the buffer drains.
* **Bitrate hint:** the headset sends `CONTROL {"type":"set_bitrate","kbps":N,"dropped":N}` when it
  is dropping frames (currently once per 2 s stats window). The product sender should treat this as
  a real encoder reconfigure, clamped to a safe range. The reference sender may log and ignore it.
* **Not supported:** HDCP-protected content and DRM video. A capture API will usually return black.

## 7. CONTROL messages (JSON, `type` field)

| type | dir | fields | meaning |
|---|---|---|---|
| `ping` | both | `t_us` | Reply with `pong` echoing `t_us`. The headset pings every 2 s. |
| `pong` | both | `t_us`, `server_us`? | Round-trip time; `server_us` helps estimate clock offset. |
| `keyframe` | H→PC | `reason` | Force an IDR (§6). |
| `keyframe_ack` | H→PC (optional PC→H) | `reason`, `pts_us` | Headset: a requested keyframe was decoded. |
| `set_bitrate` | H→PC | `kbps`, `dropped`? | Headset hint when dropping frames. The PC should reconfigure the encoder. |
| `stats` | H→PC | `text`, `dropped` | Every 2 s. Informational. |
| `set_screen` | PC→H | `width_m`, `distance_m`, `curvature` (0–1) | Moves or resizes the virtual screen; the headset saves it. |
| `recenter` | PC→H | | Puts the screen back in front of the user. |
| `theme` | PC→H | `theme`: `dark` or `light` | Changes the HUD and background theme. |
| `hud` | PC→H | `visible` | Shows or hides the info panel. |
| `error` | both | `code`, `message` | See the error-code set below. |
| `bye` | both | `reason`? | Graceful close. |

**Error codes** (`error.code`), plus a human-readable `message`:

| code | when |
|---|---|
| `version` | No overlap between the peers' `[min_version, version]`. |
| `busy` | A session is already active; the new client must not take over. |
| `unsupported_codec` | The PC cannot encode any codec in the client's preference list. |
| `auth_required` | The PC requires pairing (`psk`) and the client offered `auth: "none"`. Unused in M1. |
| `bad_message` | Corrupt framing, bad magic, oversize payload, or unparseable JSON / illegal mid-GOP CONFIG. |

Unknown `type` values and unknown JSON fields are ignored (forward compatible).

**Liveness:** each side must send something at least every 2 s; video frames count. The headset
drops the connection after 6 s of silence and reconnects. The PC should drop it after 10 s without
receiving anything.

## 8. Input back-channel (INPUT, 0x20) — off in M1, schema in M2

M1: the headset's HELLO has `input_backchannel: false` and CONFIG answers `"input": false`. No
INPUT messages are sent.

M2 (reserved schema, one JSON event per INPUT message):

```json
{"type":"pointer","x":0.42,"y":0.77,"buttons":1}
{"type":"scroll","dx":0,"dy":-1}
{"type":"key","code":"KeyA","down":true}
{"type":"text","text":"é"}
```

`x`/`y` are normalised to the video frame (controller or hand ray hit). `code` uses W3C
`KeyboardEvent.code` values. The companion injects these with `SendInput` (Windows) or
`uinput`/XTest (Linux), and only after the user enables remote input on the PC.

## 9. Versioning

* `version` is an integer. The two sides use the highest version in the overlap of `[min_version, version]`.
* Additive changes (new optional JSON fields, new CONTROL types, new message types, `CONFIG.features`)
  don't bump the version. Peers ignore what they don't understand.
* Changes to the header, the framing or the meaning of existing fields need a new version.
* Reserved:
  * **v2 / audio:** types `0x30–0x3F` on this same socket; same `pts_us` timebase.
  * **v2 / multi-monitor:** a stream id in a header extension.
  * **v2 / FEC:** optional UDP media path for Wi-Fi.
  * **M3 / pairing:** `auth: "psk"`, PIN entry in the Monitor app, TLS-PSK. Secrets stay in
    Monitor private storage only.

## 10. Wired use over USB (adb reverse)

"Wired" in Monitor settings and the home app means this USB stream, which works on Quest 2.
Meta Quest HDMI Link is an optional hand-off for a capture card, not the meaning of "Wired".

```bash
adb devices                                # headset authorised (SideQuest's adb works)
# The companion owns this. Doing it twice is harmless:
adb reverse tcp:47800 tcp:47800            # headset 127.0.0.1:47800 -> PC 127.0.0.1:47800
# Reference / test sender only:
python3 tools/qdmp_sender.py --source desktop --adb-reverse --bind 127.0.0.1
adb shell am start -n io.github.zombi3slayz.qdisplay.monitor/.LaunchActivity --es source usb
adb reverse --remove tcp:47800             # cleanup
```

USB 3 gives several hundred Mbit/s through adb, so 1080p60 at 20–50 Mbit/s fits. adb adds about
1–3 ms. Wired and Wi-Fi use the same protocol, so the companion only needs one media path plus
the `adb reverse` call.

## 11. Launch extras (home app → Monitor)

The home app, when the Monitor package is installed, starts
`io.github.zombi3slayz.qdisplay.monitor/.LaunchActivity` with action
`io.github.zombi3slayz.qdisplay.MONITOR` and these optional extras (string labels from Home
settings, or the normalised / numeric forms). The receiver also accepts a pushed
`files/monitor-settings.json`.

| Extra | Example | Meaning |
|---|---|---|
| `display.screen_size` | `Large` | Small / Medium / Large / Huge / Cinema |
| `display.distance` | `1.5 m` | Screen distance |
| `display.curvature` | `Flat` | Flat / Slight / Medium / Strong |
| `display.theme` | `Dark` | Dark / Light (other Home themes map to dark except Light) |
| `monitor.source` | `PC wired (USB)` | Home label; see below |
| `source` | `usb` | Normalised: `auto` / `wireless` / `usb` / `hdmi` / `ask` |
| `width_m`, `distance_m`, `curvature` | `1.8` | Numeric layout |
| `host`, `port`, `theme` | | Optional connection / look overrides |

`source=usb` or `wired` (and the Home label `PC wired (USB)`, including the older `Wired HDMI`
label) starts the QDMP USB stream. `source=hdmi` is the optional HDMI Link hand-off only.
Settings (no second launcher icon) open with action `io.github.zombi3slayz.qdisplay.MONITOR_SETTINGS`
or from inside the immersive app (left-stick click, gamepad View/Select, keyboard S).

## 12. Team link

Monitor writes the same `files/teamlink/` contract as the home app and Q-UI
(`status.json` / `events.log` / `crash.txt`, schema 1, no identifiers):

```
/sdcard/Android/data/io.github.zombi3slayz.qdisplay.monitor/files/teamlink/
```

Broadcasts use the same action names, scoped to this package:

```bash
adb shell am broadcast -p io.github.zombi3slayz.qdisplay.monitor -a io.github.zombi3slayz.qdisplay.TEAMLINK_ON
adb shell am broadcast -p io.github.zombi3slayz.qdisplay.monitor -a io.github.zombi3slayz.qdisplay.TEAMLINK_OFF
adb shell am broadcast -p io.github.zombi3slayz.qdisplay.monitor -a io.github.zombi3slayz.qdisplay.TEAMLINK_SNAPSHOT
```

The companion pulls this directory with `--package monitor`.

## 13. Reference tools

```bash
# Test pattern, Wi-Fi discovery, default 1080p60 H.264 at 20 Mbit/s
python3 tools/qdmp_sender.py --source test
# Linux desktop (X11) or Windows desktop (gdigrab), hardware encoder (still a test tool)
python3 tools/qdmp_sender.py --source desktop --encoder h264_nvenc --bitrate 20000
# Simulate the headset (no hardware):
python3 tools/qdmp_test_client.py --discover --frames 120 --out /tmp/s.h264 && ffprobe /tmp/s.h264
```

Sender defaults match the headset: `--size 1920x1080 --fps 60 --bitrate 20000`, codec H.264 when
`--codec auto` and the client prefers it. While the sender runs, type `recenter`,
`screen 2.4 1.6 0.3`, `theme light` or `hud on` to drive the headset.
