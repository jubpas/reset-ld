# MuMuPlayer support on macOS

The requested outcome is `make run` opening an app that can reset guests in
MuMuPlayer on macOS, including the existing selective guest-cache wipe workflow.
Opening the LDPlayer GUI alone does not meet that requirement.

## Approach

Use a MuMu backend on macOS with the existing reset orchestration and UI.
Keep the LDPlayer backend on Windows. A separate MuMu-only application would
duplicate reset logic; an ADB-only implementation would omit instance lifecycle
and root configuration. Native `mumutool` plus bundled ADB covers both.

## Behavior

- Detect MuMuPlayer Pro/MuMuPlayer app bundles and their `mumutool` and ADB tools.
  Allow paths to be corrected in settings; keep MuMu settings separate from
  saved LDPlayer executable paths.
- Obtain instance identifiers, names, running state, and ADB endpoints from
  MuMu's tools. Validate the installed version's output before relying on its
  schema. Do not infer instance ports from Windows conventions.
- Translate open, close, root, ADB enablement, and supported identity operations
  to MuMu commands. Documented configuration includes `vmRootEnable`,
  `phonePropIMEI`, `phonePropBrand`, `phonePropModel`, `macAddress`, and
  `simulationProps`. Confirm actual support before enabling each field.
- Reuse sequential reset, boot waiting, selected cache paths, progress, and
  close-after-reset behavior. Disable unsupported identity controls explicitly.
- Ensure root cleanup is attempted after failures, even when close-after-reset
  is disabled. Report unsuccessful root cleanup visibly.
- Update window/settings labels and README for the selected emulator.

## Validation and limits

Test command translation, instance parsing, endpoint selection, unsupported
settings, and root cleanup with recorded fixtures/fake runners. Run existing
tests to preserve LDPlayer behavior. Verify native command output on macOS
before claiming live support; this agent runs in Linux and cannot execute the
installed Mach-O tools. Do not reset real game data during verification without
an explicitly selected test instance.

Reference: https://www.mumuplayer.com/help/mac/developer-support-function.html
Local installation found: `/Applications/MuMuPlayer Pro.app`, version 1.10.4.
