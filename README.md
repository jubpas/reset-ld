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
