# Quest 2 standalone display — feasibility

Researched 2026-12-02, with a follow-up on auto-open (2026-12-04). The
safe path is ordinary Android apps in Developer Mode. Everything below
the “Not possible / high risk” line is **not recommended** and is not a
QDisplay deliverable.

| Spec feature | Verdict | Notes |
|---|---|---|
| Sideload custom 2D/VR apps (Dev Mode + ADB) | **Doable** | Dev Mode via the Meta Horizon phone app, needs a developer account (verified, 18+). Sideloaded apps show under Library → Unknown Sources. [1][2] |
| Custom interface app, controller-optional | **Doable** | A 2D panel app works with keyboard, D-pad, mouse, hand tracking, Touch controllers, and Bluetooth gamepads. Built as the home app (v0.2.0). |
| Custom launcher running on top of Quest software | **Doable with caveats** | Apps need a MAIN/LAUNCHER filter (plus `com.oculus.intent.category.VR` for immersive apps). [3] Horizon OS does not document a supported “replace Home” API; treat QDisplay as a normal app you launch. |
| Replace Meta Home / boot straight into a custom app | **Not possible (supported)** | No supported way on a locked retail OS. Closest safe option: launch the app yourself, or an opt-in auto-open (see the addendum). |
| Bluetooth keyboard / mouse | **Doable with caveats** | Quest supports pairing in system settings (2D panels, browser, Android apps). Immersive apps must handle key events themselves. Verify on-device. |
| Controller-optional operation | **Doable with caveats** | System UI may still prompt for controllers or hand tracking at times; 2D apps work with keyboard and mouse. |
| Wireless PC desktop streaming | **Doable** | ALVR (open source, Quest 2 supported, Windows PC streamer) [4]; Virtual Desktop and Meta Air Link / Link also exist. Use existing tools first. |
| Wired video via HDMI→USB-C UVC capture | **Doable with caveats** | Meta “HDMI Link” supports Quest 2 with UVC+UAC 1080p capture cards; USB 3 recommended; HDCP content is blank. [5][6] Since around 2024–25, Horizon OS blocks third-party / sideloaded apps from UVC camera feeds, so our own app likely **cannot** read the capture card; HDMI Link only. [7] DisplayPort alt-mode is not supported by Quest. [8] |
| Xbox compatibility | **Doable with caveats** | Xbox via HDMI→capture→HDMI Link (HDCP on console menus / streaming may blank); Xbox controller over Bluetooth for input is plausible. |
| Physical-button interception (power / volume) | **Mostly not possible** | Apps cannot intercept the Oculus / power buttons; volume keys may reach the foreground app. Verify with the Input test screen. |
| Companion PC software (Windows and Linux) | **Doable** | ADB over USB / Wi-Fi from a desktop app; install or update APKs, send commands. |
| Software update system via companion | **Doable** | Via `adb install -r` (same signing key). |
| Switch between monitor mode and normal VR | **Doable** | App switching. |
| Android-based custom environment | **Doable with caveats** | Apps only, within Horizon OS limits. |
| Bootloader unlock | **Not possible on stock units / high risk** | A community exploit exists only for Quest 2 on firmware v59; v60+ has a rollback fuse; it wipes data, can brick the device, and has no supported unbrick. [9] **Do not attempt this** as part of QDisplay. |
| Custom firmware / dual boot / other OS | **Not possible (supported); experimental only** | A community port has shown Arch Linux via `quest-kexec` on a locked bootloader — a demo, not a product. [10] Out of scope for this project; it violates “avoid irreversible mods.” |
| Quest 3 | **APK testing only** | Sideloading the standard QDisplay APK is fine. Flashing, custom firmware, bootloader work, or any system-image change on a Quest 3 is out of scope. |

## Platform notes

- Quest 2 is at the end of feature development; v2.13 is the final OS
  release (all devices by March 2027), with security patches through the
  end of 2027. Plan around a frozen platform. If you keep a stock
  reference headset, consider leaving its firmware un-updated so it
  stays a stable baseline. [11]
- Meta Developer Mode terms: use only for development; do not use it
  for activities that risk account limits. A dedicated or secondary
  Meta account is an option if you are concerned.

## Sources

1. https://developers.meta.com/vr/documentation/android-apps/enable-developer-mode/
2. https://developers.meta.com/vr/documentation/native/android/mobile-device-setup/?device=QUEST
3. https://latest.developers.meta.com/horizon/documentation/native/android/mobile-native-manifest/
4. https://alvr.app/alvr-supported-headsets/ and https://vrarwiki.com/wiki/ALVR
5. https://www.meta.com/blog/hdmi-link-launch/
6. https://www.howtogeek.com/how-to-connect-an-hdmi-device-to-your-meta-quest-headset/
7. https://developers.meta.com/vr/support/investigations/1507375434108610/
8. https://hackaday.com/2024/09/01/vr-headset-with-hdmi-input-invites-a-new-kind-of-cyberdeck/
9. https://github.com/darknight1050/quest1-bootloader-unlocker-web and https://www.reddit.com/r/OculusQuest/comments/1w0onev/
10. https://www.reddit.com/r/OculusQuest/comments/1x44bad/quest_2_boots_arch_linux/
11. https://developers.meta.com/vr/blog/meta-quest-2-quest-pro-end-of-feature-development-what-to-know/

Caveat: this is brief research; Reddit items are community reports.
Bluetooth input and button behavior must be confirmed on hardware.

## Addendum (4 Dec 2026, UTC-5): auto-open on boot, safe options

Research follow-up on “replace Meta Home / boot straight into a custom
app.” Replacing Home itself is still not supported, but opening our app
automatically after the headset boots looks doable without root or
firmware changes:

- Android `BOOT_COMPLETED` receiver: Meta’s developer support says
  auto-launch is technically possible on Quest by catching
  `BOOT_COMPLETED` and starting the activity, with caveats for store
  distribution (fine for a sideloaded app). The app must be opened once
  after install to register the receiver. Example tested on Quest 2:
  https://github.com/stefanhuber/meta-quest-boot-launch-example ;
  Meta note: https://developers.meta.com/vr/support/investigations/2685347365156014/
- Existing sideloaded launchers already do this on Quest 2 (Evolve
  Launcher, Metulas), using an autostart toggle plus the “Display over
  other apps” permission. That is evidence the approach survives
  current Horizon OS.
  https://github.com/JarJarBlinkz/Evolve_Launcher_v2 ,
  https://github.com/stormwiwormPI/Metulas
- Limits stay the same as any user app: it cannot run other apps inside
  itself, and it cannot take over the menu button.
- **Not recommended:** tools that replace the Home environment APK by
  spoofing Meta’s package (for example Quest-Home-Editor’s “Haven 2025
  spoof”). Reversible per their docs, but they touch system shell
  content. They are not part of QDisplay.

A planned home-app follow-up is an opt-in “Open on boot” toggle (off by
default) using a `BOOT_COMPLETED` receiver, requesting the overlay
permission only if needed.
