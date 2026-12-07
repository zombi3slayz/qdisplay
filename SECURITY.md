# Security policy

## Supported versions

QDisplay is pre-1.0. Security fixes will be applied on the default branch and
cut into the next debug or release build of the home app. Please say which
APK version (`versionName` / file name) you tested.

## How to report a vulnerability

Please **do not** open a public issue for a security vulnerability.

Once this project is published on GitHub, report privately with
[GitHub Security Advisories](https://docs.github.com/en/code-security/security-advisories/guidance-on-reporting-and-writing-information-about-vulnerabilities/privately-reporting-a-security-vulnerability)
on this repository. Until a public repository exists, contact the maintainers
through the same private channel you already use for the project.

Include:

- The QDisplay version and which APK variant (standard or launcher)
- Headset model and software version only (no serial numbers or account IDs)
- Steps to reproduce, and the impact
- A log excerpt if you have one, with identifiers stripped

We will acknowledge the report when we can, and we will credit reporters who
want to be named once a fix is available.

## Project scope

In scope:

- The home / launcher app (`apps/home`)
- The future monitor, store, catalog, and companion code in this repository
- The build scripts and CI workflow in this repository
- Accidental leakage of personal device data (serials, accounts) in logs or docs

Out of scope (please do not send these as “vulnerabilities”):

- Requests or proofs for bootloader unlocks, custom firmware, kernel exploits,
  or bypassing Horizon OS / Meta account protections
- Issues that only appear after flashing, kexec, or other system-level mods
- Physical theft of an unlocked headset

This project will not ship or accept firmware-flashing tools. See the safety
notes in the [README](README.md).

## Signing and secrets

- Never commit keystores, private keys, or release signing material.
- Debug builds use the public Android debug keystore credentials, which are
  **not** a secret and must not be used for a store release.
- Do not include headset serials, `adb devices -l` dumps, or account
  identifiers in issues, pull requests, or commit messages.
