# Reset LDPlayer9 Guest — Design Spec

**Date:** 2026-11-21
**Status:** Approved (pending written-spec review)

## 1. Purpose

A PySide6 desktop app (Windows) that "resets the guest user" on **LDPlayer9**
by randomizing the emulator's **device identity** (IMEI, IMSI, SIM serial,
Android ID, MAC, model/manufacturer, phone number) **without root**, plus an
optional `pm clear` of a target app's data so a game issues a fresh guest
account.

Works **one instance at a time**.

## 2. Key decisions & constraints

- **No root.** Identity is changed at the emulator (host) level via
  `ldconsole.exe modify` — which does not require root inside Android — not via
  `adb shell` property edits (those need root / don't stick without it).
- **ADB is used only where it works without root:** detecting boot completion
  and `pm clear <package>`. ADB is *not* used to change identity.
- **Randomize all identity fields** by default (each field is an individual
  checkbox, all on by default).
- **Lifecycle handled automatically:** stop → modify → start.
- `pm clear` is **optional** (toggle + package-name field).
- Target: Windows 11, Python 3.11+, PySide6. Ships as a standalone `.exe`.

## 3. Architecture

Logic is separated from Qt so it can be unit-tested without a UI.

| Module | Responsibility | Depends on |
|--------|----------------|-----------|
| `reset_ld/ldconsole.py` | Thin wrapper over `ldconsole.exe`: `list_instances` (`list2`), `quit`, `launch`, `modify`, `adb_command`. Pure subprocess; returns structured results. | subprocess |
| `reset_ld/identity.py` | Pure functions that generate random identity values: IMEI (Luhn-valid, 15 digits), IMSI (15 digits), SIM serial / ICCID, MAC, model+manufacturer (from a small built-in list), phone number. | — |
| `reset_ld/reset.py` | Orchestrates the reset flow; emits progress via a callback/log interface. No Qt import. | ldconsole, identity |
| `reset_ld/config.py` | Load/save settings as JSON at `%APPDATA%\reset-ld\config.json`. | — |
| `reset_ld/ui/main_window.py` | PySide6 `MainWindow` + a `QThread` worker that runs `reset.py` and relays signals. | all above |
| `reset_ld/ui/settings_dialog.py` | Settings dialog (LDPlayer path, boot timeout). | config |
| `reset_ld/__main__.py` | App entry point. | ui |

### Why these boundaries
- `reset.py` holds the orchestration logic with **no Qt dependency**, so the
  whole flow is testable with a fake `ldconsole`.
- `identity.py` is pure functions → trivially unit-tested.
- The UI only wires widgets to a worker thread and renders progress.

## 4. UI

Single main window + a Settings dialog.

```
Reset LDPlayer Guest
  Instance:  [ ▼ 0 - LDPlayer ]  [ Refresh ]

  Random identity
    [x] IMEI   [x] IMSI   [x] SIM serial   [x] Android ID
    [x] MAC    [x] model/manufacturer      [x] phone number

  App data
    [ ] pm clear app data    Package: [ com.playpark.tsoc        ]

  [  RESET GUEST  ]              Status: ready

  Log
    [14:02:01] quit instance 0 ... done
    [14:02:03] modify: IMEI=35xxxx MAC=xx:.. ... done
    [14:02:05] launch ... waiting for boot ...
```

- **Instance dropdown** populated from `ldconsole list2`; **Refresh** reloads.
- **Identity checkboxes**: all checked by default; unchecked fields are left
  untouched.
- **pm clear**: off by default; package field remembers the last value.
- **RESET GUEST** runs the flow in a `QThread` worker so the UI stays
  responsive; a live **log pane** shows each step; a **status indicator** shows
  ready / running / done / error.
- **Settings dialog**: LDPlayer install path (auto-detected from registry, with
  a Browse override) and boot-wait timeout (default 60s).

## 5. Reset flow (worker thread)

1. Load config; resolve `ldconsole.exe`.
2. Generate identity values for the checked fields (`identity.py`).
3. `ldconsole quit --index N` (if running).
4. `ldconsole modify --index N ...` — use `auto` for fields where ldconsole
   supports it (IMEI, Android ID, MAC); pass self-generated values for the rest
   (IMSI, SIM serial, model, manufacturer, phone number).
5. `ldconsole launch --index N`.
6. Wait for boot: poll
   `ldconsole adb --index N --command "shell getprop sys.boot_completed"`
   until it returns `1` or the timeout elapses.
7. If pm clear is enabled:
   `ldconsole adb --index N --command "shell pm clear <package>"`.
8. Report a summary of the new identity values that were set.

> Exact `ldconsole modify` flag names and which fields accept `auto` will be
> confirmed against the installed LDPlayer9 during implementation; the wrapper
> isolates any differences in one module.

## 6. Error handling

- **`ldconsole.exe` not found** → open Settings and prompt for the path; do not run.
- **No instances / `list2` parse failure** → show error, do not run.
- **`modify` / `launch` non-zero exit** → stop the flow, log stderr.
- **Boot timeout** → warn; still allow the user to retry pm clear.
- **`pm clear` failure** (e.g. package not installed) → warning, treated as
  non-fatal.
- **Confirmation dialog** before reset — especially when pm clear is enabled,
  since it permanently erases app data.

## 7. Packaging (.exe)

- **PyInstaller** `--onefile --windowed` → `dist/reset-ld.exe`, a single
  double-clickable file; no Python install needed on the target machine.
- A `build.ps1` script and a `.spec` file; PySide6 is bundled.
- **`ldconsole.exe` is not bundled** — the app calls the user's installed
  LDPlayer (path from registry or Settings).
- Config lives at `%APPDATA%\reset-ld\config.json` (not next to the exe, so a
  Program Files install still works).

## 8. Testing

- **Unit**: `identity.py` (IMEI passes Luhn, correct lengths/formats);
  `list2` output parser; `reset.py` orchestration driven by a fake `ldconsole`
  (dependency-injected) to assert the step sequence and error paths.
- **Manual**: run against a real LDPlayer9 instance once end-to-end.

## 9. Dependencies

- Runtime: `PySide6`.
- Dev: `pytest`, `pyinstaller`.
- Language of UI text: Thai.
