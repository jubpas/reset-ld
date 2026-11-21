# reset-ld

PySide6 desktop tool to reset the guest user on **LDPlayer9** by randomizing a
single instance's device identity (no root), with optional `pm clear` of a
target app. All emulator control goes through `ldconsole.exe`.

## Run from source

```
pip install -r requirements-dev.txt
python -m reset_ld
```

## Test

```
python -m pytest
```

## Build the .exe

```
./build.ps1
```

Output: `dist/reset-ld.exe` (double-click to run; no Python needed).

## Notes

- `ldconsole.exe` is NOT bundled; the app auto-detects it or you set the path in
  **ตั้งค่า** (Settings). Config is saved to `%APPDATA%\reset-ld\config.json`.
- Identity flow: stop → `ldconsole modify` (random) → launch → wait for boot →
  optional `pm clear`.

## Important: `android_id` and guest resets (no-root limitation)

Verified on LDPlayer9 (Android 9): `ldconsole modify --androidid auto` randomizes
the value stored in the instance config, but it does **not** change the live
`Settings.Secure.ANDROID_ID` (SSAID) that apps actually read — that value stays
the same even after a full stop/modify/start cycle.

Why: on Android 8+ the SSAID is stored **per app** in the data partition
(`/data/system/users/0/settings_ssaid.xml`), so it is not driven by the
emulator's config and cannot be rewritten without root.

What this means for a guest reset:

- **Device-fingerprint fields change from `modify` alone** — IMEI, IMSI, SIM
  serial, MAC, model/manufacturer, phone number. Games that identify a guest by
  device fingerprint get a fresh identity.
- **Games that key the guest on `android_id` need `pm clear`.** Enable the
  **pm clear** toggle and set the game's package: clearing app data makes Android
  regenerate that app's SSAID and wipes any cached guest token. Without it, such a
  game may keep recognizing the same guest even after a device-identity reset.

**Recommendation:** for android_id-based guest systems, turn on **pm clear** with
the target package. (Reminder: `pm clear` permanently erases that app's data.)
