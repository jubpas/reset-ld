# MuMu macOS Implementation Plan

**Goal:** Make `make run` control MuMuPlayer on macOS.
**Architecture:** A MuMu adapter implements the existing LDConsole interface;
platform selection in configuration/UI keeps existing reset flows shared.
**Tech stack:** Python, PySide6, mumutool, bundled ADB, pytest.
**Spec:** docs/superpowers/specs/2026-12-04-mumu-macos-design.md

## Constraints and review focus

Preserve Windows support; never assume Windows ADB ports on macOS. Reject
unrecognized MuMu output and unsupported identity fields. Root cleanup must
run after failure regardless of close-after-reset. Test tool paths with spaces,
command failures, invalid JSON, stopped instances, and unsupported settings.
Native MuMu execution cannot be verified in this Linux workspace.

## Tasks

- [x] Add tests for MuMu discovery, info parsing, lifecycle/config commands,
  ADB endpoint discovery and error propagation in `tests/test_mumu.py`;
  implement `reset_ld/mumu.py` after observing failures.
- [x] Add config/platform-selection tests; wire separate MuMu paths into
  `config.py`, `ui/main_window.py`, and `ui/settings_dialog.py`. Disable fields
  without MuMu support and preserve LDPlayer settings.
- [x] Add root cleanup failure tests in `tests/test_close_when_done.py`;
  implement cleanup independent of the close preference and propagate failures.
- [x] Run the complete pytest suite, review diff, update README with actual
  supported behavior and native verification instructions.

## Evidence

Baseline: 51 passed, 1 skipped, 1 failed on Linux. Existing failure:
`test_restart_adb_uses_ldplayer_adb` uses a Windows path with host Path semantics.

Implementation: MuMu adapter, separate settings, macOS selection, unsupported
field controls, and failure cleanup covered by tests. Windows path issue fixed
using PureWindowsPath. Qt offscreen tests explicitly delete their widgets to
avoid teardown crashes with cached PySide6.

Review: independent reviewer found no remaining confirmed serious issue after
strict MuMu shutdown and quit checks. Added regression coverage for the active
ADB port taking precedence over a configured port. Identity support deliberately
limited to IMEI, MAC, brand/model; Android ID is disabled pending verified native
configuration behavior. Native info schema remains unverified; fixtures are
synthetic. No emulator instances or game data were modified during verification.
