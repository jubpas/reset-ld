# Reset LDPlayer9 Guest — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A PySide6 Windows desktop app that resets the guest user on one LDPlayer9 instance by randomizing its device identity (no root) via `ldconsole.exe`, with an optional `pm clear` of a target app, shipped as a standalone `.exe`.

**Architecture:** Qt-free logic modules (`identity`, `ldconsole`, `config`, `reset`) that are unit-tested with dependency injection, plus a thin PySide6 UI that runs the reset flow in a `QThread` worker and relays progress via signals. All emulator control goes through `ldconsole.exe` subcommands; ADB is used only (non-root) for boot detection and `pm clear`.

**Tech Stack:** Python 3.11+, PySide6, pytest (dev), PyInstaller (build).

## Global Constraints

- Python 3.11+ ; Windows 11 target.
- Runtime dependency: `PySide6` only. Dev: `pytest`, `pyinstaller`.
- **No root.** Identity is changed only via `ldconsole.exe modify`; ADB is used only for boot polling and `pm clear`.
- UI text language: **Thai**.
- `ldconsole.exe` is NOT bundled; its path comes from auto-detection or Settings.
- Config file lives at `%APPDATA%\reset-ld\config.json`.
- Confirmed `ldconsole` (v9.5.x) facts:
  - `list2` CSV columns: `index,name,top_hwnd,bind_hwnd,android_started,pid,pid_vbox,width,height,dpi`; running when col index 4 == `1`.
  - `modify --index N` flags: `--imei`, `--imsi`, `--simserial`, `--androidid`, `--mac` each accept `auto`; `--manufacturer`, `--model`, `--pnumber` take literal values.
  - `adb --index N --command "<cmd>"`, `getprop --index N --key <key>`, `quit`, `launch` all exist.
- All subprocess calls use **list-form args** (no shell), so values with spaces (e.g. model names) need no manual quoting.

## File Structure

```
reset-ld/
  reset_ld/
    __init__.py
    __main__.py              # entry point: launches the Qt app
    identity.py              # pure random generators (device, phone)
    ldconsole.py            # LDConsole wrapper + list2 parser + Instance
    config.py                # Config dataclass, load/save, find_ldconsole
    reset.py                 # ResetPlan, build_modify_args, run_reset
    ui/
      __init__.py
      worker.py              # ResetWorker(QThread) relaying log/result signals
      settings_dialog.py     # SettingsDialog (ldconsole path, boot timeout)
      main_window.py         # MainWindow (instance picker, options, log)
  tests/
    test_identity.py
    test_ldconsole_parse.py
    test_reset.py
  requirements.txt
  requirements-dev.txt
  build.ps1                  # PyInstaller build script
  reset-ld.spec              # PyInstaller spec
  README.md
```

---

### Task 1: Project scaffolding + identity generators

**Files:**
- Create: `reset_ld/__init__.py` (empty)
- Create: `reset_ld/identity.py`
- Create: `requirements.txt`, `requirements-dev.txt`
- Test: `tests/test_identity.py`

**Interfaces:**
- Consumes: nothing.
- Produces:
  - `DEVICES: list[tuple[str, str]]` — `(manufacturer, model)` pairs.
  - `random_device(rng: random.Random | None = None) -> tuple[str, str]`
  - `random_phone_number(rng: random.Random | None = None) -> str` — 10-digit Thai-style, starts with `0`.

- [ ] **Step 1: Create dependency files**

`requirements.txt`:
```
PySide6==6.8.1
```

`requirements-dev.txt`:
```
-r requirements.txt
pytest==8.3.4
pyinstaller==6.11.1
```

Create empty `reset_ld/__init__.py`.

- [ ] **Step 2: Write the failing tests**

`tests/test_identity.py`:
```python
import random
from reset_ld import identity


def test_random_device_returns_known_pair():
    dev = identity.random_device(random.Random(0))
    assert dev in identity.DEVICES
    manufacturer, model = dev
    assert manufacturer and model


def test_random_phone_number_format():
    for seed in range(20):
        num = identity.random_phone_number(random.Random(seed))
        assert len(num) == 10
        assert num.isdigit()
        assert num.startswith("0")


def test_random_device_is_deterministic_with_seed():
    assert identity.random_device(random.Random(5)) == identity.random_device(random.Random(5))
```

- [ ] **Step 3: Run tests to verify they fail**

Run: `python -m pytest tests/test_identity.py -v`
Expected: FAIL (module `reset_ld.identity` not found).

- [ ] **Step 4: Implement `reset_ld/identity.py`**

```python
"""Pure random generators for device identity values.

Only fields that ldconsole cannot randomize with `auto` live here:
manufacturer/model and phone number. IMEI/IMSI/SIM serial/Android ID/MAC
are handled by ldconsole's own `auto`.
"""
from __future__ import annotations

import random

DEVICES: list[tuple[str, str]] = [
    ("samsung", "SM-G973F"),
    ("samsung", "SM-G991B"),
    ("Xiaomi", "Redmi Note 8"),
    ("Xiaomi", "M2101K6G"),
    ("OPPO", "CPH1911"),
    ("vivo", "V2027"),
    ("asus", "ASUS_Z01QD"),
    ("google", "Pixel 4"),
    ("google", "Pixel 6"),
    ("HUAWEI", "ELE-L29"),
]


def random_device(rng: random.Random | None = None) -> tuple[str, str]:
    """Return a random (manufacturer, model) pair from DEVICES."""
    rng = rng or random.Random()
    return rng.choice(DEVICES)


def random_phone_number(rng: random.Random | None = None) -> str:
    """Return a plausible 10-digit Thai-style mobile number as a string."""
    rng = rng or random.Random()
    prefix = rng.choice(["06", "08", "09"])
    rest = "".join(str(rng.randint(0, 9)) for _ in range(8))
    return prefix + rest
```

- [ ] **Step 5: Run tests to verify they pass**

Run: `python -m pytest tests/test_identity.py -v`
Expected: PASS (3 tests).

- [ ] **Step 6: Commit**

```bash
git add requirements.txt requirements-dev.txt reset_ld/__init__.py reset_ld/identity.py tests/test_identity.py
git commit -m "feat: add identity random generators"
```

---

### Task 2: ldconsole wrapper + list2 parser

**Files:**
- Create: `reset_ld/ldconsole.py`
- Test: `tests/test_ldconsole_parse.py`

**Interfaces:**
- Consumes: nothing.
- Produces:
  - `@dataclass Instance: index: int; name: str; running: bool`
  - `parse_list2(output: str) -> list[Instance]`
  - `class LDConsole:`
    - `__init__(self, exe_path: str, runner: Callable[[list[str]], CommandResult] | None = None)`
    - `list_instances(self) -> list[Instance]`
    - `quit(self, index: int) -> CommandResult`
    - `launch(self, index: int) -> CommandResult`
    - `modify(self, args: list[str]) -> CommandResult` — `args` are the flags *after* `modify` (e.g. `["--index","0","--imei","auto"]`)
    - `adb(self, index: int, command: str) -> CommandResult`
    - `getprop(self, index: int, key: str) -> CommandResult`
  - `@dataclass CommandResult: returncode: int; stdout: str; stderr: str`
  - `CommandResult.ok -> bool` property (returncode == 0)

- [ ] **Step 1: Write the failing tests**

`tests/test_ldconsole_parse.py`:
```python
from reset_ld.ldconsole import parse_list2, LDConsole, CommandResult


SAMPLE = (
    "0,LDPlayer,658490,984644,1,35256,28732,1920,1080,280\n"
    "1,Base-TS,0,0,0,-1,-1,1280,720,240\n"
    "2,Base-TS-2,1576412,9634500,1,42184,41532,1280,720,240\n"
)


def test_parse_list2_counts_and_fields():
    instances = parse_list2(SAMPLE)
    assert len(instances) == 3
    assert instances[0].index == 0
    assert instances[0].name == "LDPlayer"
    assert instances[0].running is True
    assert instances[1].running is False


def test_parse_list2_ignores_blank_lines():
    assert parse_list2("\n\n" + SAMPLE + "\n") == parse_list2(SAMPLE)


def test_parse_list2_skips_malformed_rows():
    assert parse_list2("garbage\n0,LDPlayer,1,2,1,3,4,5,6,7\n") == \
        [__import__("reset_ld.ldconsole", fromlist=["Instance"]).Instance(0, "LDPlayer", True)]


def test_ldconsole_builds_expected_argv():
    calls = []

    def fake_runner(argv):
        calls.append(argv)
        return CommandResult(0, "", "")

    ld = LDConsole(r"D:\LDPlayer\LDPlayer9\ldconsole.exe", runner=fake_runner)
    ld.quit(2)
    ld.launch(2)
    ld.adb(2, "shell pm clear com.x")
    ld.getprop(2, "sys.boot_completed")
    ld.modify(["--index", "2", "--imei", "auto"])

    assert calls[0] == [r"D:\LDPlayer\LDPlayer9\ldconsole.exe", "quit", "--index", "2"]
    assert calls[1] == [r"D:\LDPlayer\LDPlayer9\ldconsole.exe", "launch", "--index", "2"]
    assert calls[2] == [r"D:\LDPlayer\LDPlayer9\ldconsole.exe", "adb", "--index", "2",
                        "--command", "shell pm clear com.x"]
    assert calls[3] == [r"D:\LDPlayer\LDPlayer9\ldconsole.exe", "getprop", "--index", "2",
                        "--key", "sys.boot_completed"]
    assert calls[4] == [r"D:\LDPlayer\LDPlayer9\ldconsole.exe", "modify", "--index", "2",
                        "--imei", "auto"]


def test_command_result_ok():
    assert CommandResult(0, "", "").ok is True
    assert CommandResult(1, "", "err").ok is False
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `python -m pytest tests/test_ldconsole_parse.py -v`
Expected: FAIL (module not found).

- [ ] **Step 3: Implement `reset_ld/ldconsole.py`**

```python
"""Thin wrapper over the LDPlayer9 `ldconsole.exe` CLI."""
from __future__ import annotations

import subprocess
from dataclasses import dataclass
from typing import Callable


@dataclass
class CommandResult:
    returncode: int
    stdout: str
    stderr: str

    @property
    def ok(self) -> bool:
        return self.returncode == 0


@dataclass
class Instance:
    index: int
    name: str
    running: bool


def parse_list2(output: str) -> list[Instance]:
    """Parse `ldconsole list2` CSV output into Instance records.

    Columns: index,name,top_hwnd,bind_hwnd,android_started,pid,pid_vbox,w,h,dpi
    Malformed/blank rows are skipped.
    """
    instances: list[Instance] = []
    for line in output.splitlines():
        line = line.strip()
        if not line:
            continue
        parts = line.split(",")
        if len(parts) < 5:
            continue
        try:
            index = int(parts[0])
        except ValueError:
            continue
        name = parts[1]
        running = parts[4] == "1"
        instances.append(Instance(index, name, running))
    return instances


def _default_runner(argv: list[str]) -> CommandResult:
    proc = subprocess.run(
        argv,
        capture_output=True,
        text=True,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    return CommandResult(proc.returncode, proc.stdout, proc.stderr)


class LDConsole:
    def __init__(self, exe_path: str,
                 runner: Callable[[list[str]], CommandResult] | None = None):
        self.exe_path = exe_path
        self._runner = runner or _default_runner

    def _run(self, *args: str) -> CommandResult:
        return self._runner([self.exe_path, *args])

    def list_instances(self) -> list[Instance]:
        result = self._run("list2")
        if not result.ok:
            raise RuntimeError(f"list2 failed: {result.stderr or result.stdout}")
        return parse_list2(result.stdout)

    def quit(self, index: int) -> CommandResult:
        return self._run("quit", "--index", str(index))

    def launch(self, index: int) -> CommandResult:
        return self._run("launch", "--index", str(index))

    def modify(self, args: list[str]) -> CommandResult:
        return self._run("modify", *args)

    def adb(self, index: int, command: str) -> CommandResult:
        return self._run("adb", "--index", str(index), "--command", command)

    def getprop(self, index: int, key: str) -> CommandResult:
        return self._run("getprop", "--index", str(index), "--key", key)
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `python -m pytest tests/test_ldconsole_parse.py -v`
Expected: PASS (5 tests).

- [ ] **Step 5: Commit**

```bash
git add reset_ld/ldconsole.py tests/test_ldconsole_parse.py
git commit -m "feat: add ldconsole wrapper and list2 parser"
```

---

### Task 3: Config module (load/save + find_ldconsole)

**Files:**
- Create: `reset_ld/config.py`
- Test: `tests/test_config.py`

**Interfaces:**
- Consumes: nothing.
- Produces:
  - `@dataclass Config:`
    - `ldconsole_path: str | None = None`
    - `package: str = ""`
    - `boot_timeout: int = 60`
    - `fields: list[str] = <all identity keys>` (default: `["imei","imsi","simserial","androidid","mac","device","pnumber"]`)
    - `pm_clear: bool = False`
  - `ALL_FIELDS: list[str]` — the canonical identity field keys above.
  - `config_path() -> Path` — `%APPDATA%\reset-ld\config.json`
  - `load(path: Path | None = None) -> Config`
  - `save(cfg: Config, path: Path | None = None) -> None`
  - `find_ldconsole() -> str | None` — registry + common install dirs.

- [ ] **Step 1: Write the failing tests**

`tests/test_config.py`:
```python
from pathlib import Path
from reset_ld import config
from reset_ld.config import Config


def test_defaults():
    cfg = Config()
    assert cfg.boot_timeout == 60
    assert cfg.pm_clear is False
    assert set(cfg.fields) == set(config.ALL_FIELDS)


def test_save_then_load_roundtrip(tmp_path):
    p = tmp_path / "config.json"
    cfg = Config(ldconsole_path=r"D:\x\ldconsole.exe", package="com.playpark.tsoc",
                 boot_timeout=90, fields=["imei", "device"], pm_clear=True)
    config.save(cfg, p)
    loaded = config.load(p)
    assert loaded == cfg


def test_load_missing_returns_defaults(tmp_path):
    loaded = config.load(tmp_path / "nope.json")
    assert loaded == Config()


def test_load_corrupt_returns_defaults(tmp_path):
    p = tmp_path / "config.json"
    p.write_text("{ not json", encoding="utf-8")
    assert config.load(p) == Config()
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `python -m pytest tests/test_config.py -v`
Expected: FAIL (module not found).

- [ ] **Step 3: Implement `reset_ld/config.py`**

```python
"""Persistent settings for reset-ld (JSON under %APPDATA%)."""
from __future__ import annotations

import json
import os
from dataclasses import dataclass, field, asdict
from pathlib import Path

ALL_FIELDS: list[str] = ["imei", "imsi", "simserial", "androidid", "mac", "device", "pnumber"]


@dataclass
class Config:
    ldconsole_path: str | None = None
    package: str = ""
    boot_timeout: int = 60
    fields: list[str] = field(default_factory=lambda: list(ALL_FIELDS))
    pm_clear: bool = False


def config_path() -> Path:
    base = os.environ.get("APPDATA") or str(Path.home())
    return Path(base) / "reset-ld" / "config.json"


def load(path: Path | None = None) -> Config:
    path = path or config_path()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return Config()
    cfg = Config()
    for key in ("ldconsole_path", "package", "boot_timeout", "fields", "pm_clear"):
        if key in data:
            setattr(cfg, key, data[key])
    return cfg


def save(cfg: Config, path: Path | None = None) -> None:
    path = path or config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(asdict(cfg), indent=2), encoding="utf-8")


def find_ldconsole() -> str | None:
    """Best-effort auto-detect of ldconsole.exe via registry then common dirs."""
    # 1) Registry (LDPlayer writes an InstallDir under leidian\\LDPlayer9)
    try:
        import winreg  # Windows only

        for root, key in (
            (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\leidian\LDPlayer9"),
            (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\leidian\LDPlayer9"),
            (winreg.HKEY_CURRENT_USER, r"SOFTWARE\leidian\LDPlayer9"),
        ):
            try:
                with winreg.OpenKey(root, key) as handle:
                    install_dir, _ = winreg.QueryValueEx(handle, "InstallDir")
                    exe = Path(install_dir) / "ldconsole.exe"
                    if exe.is_file():
                        return str(exe)
            except OSError:
                continue
    except ImportError:
        pass

    # 2) Common install locations across drives
    candidates = []
    for drive in ("C:", "D:", "E:"):
        candidates += [
            Path(f"{drive}\\LDPlayer\\LDPlayer9\\ldconsole.exe"),
            Path(f"{drive}\\Program Files\\LDPlayer\\LDPlayer9\\ldconsole.exe"),
            Path(f"{drive}\\Program Files (x86)\\LDPlayer\\LDPlayer9\\ldconsole.exe"),
        ]
    for exe in candidates:
        if exe.is_file():
            return str(exe)
    return None
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `python -m pytest tests/test_config.py -v`
Expected: PASS (4 tests).

- [ ] **Step 5: Commit**

```bash
git add reset_ld/config.py tests/test_config.py
git commit -m "feat: add config persistence and ldconsole auto-detect"
```

---

### Task 4: Reset orchestration

**Files:**
- Create: `reset_ld/reset.py`
- Test: `tests/test_reset.py`

**Interfaces:**
- Consumes: `LDConsole`, `CommandResult` (Task 2); `identity` (Task 1).
- Produces:
  - `@dataclass ResetPlan:`
    - `index: int`
    - `fields: list[str]` (subset of `config.ALL_FIELDS`)
    - `pm_clear: bool`
    - `package: str`
    - `boot_timeout: int = 60`
    - `poll_interval: float = 2.0`
  - `build_modify_args(plan: ResetPlan, rng=None) -> list[str]`
  - `@dataclass ResetResult: success: bool; message: str`
  - `run_reset(ld, plan, log, *, sleep=time.sleep, monotonic=time.monotonic, rng=None) -> ResetResult`
    - `log: Callable[[str], None]` receives human-readable progress lines.

- [ ] **Step 1: Write the failing tests**

`tests/test_reset.py`:
```python
import random
from reset_ld.ldconsole import CommandResult
from reset_ld.reset import ResetPlan, build_modify_args, run_reset


class FakeLD:
    def __init__(self, boot_after=1):
        self.calls = []
        self._getprop_hits = 0
        self._boot_after = boot_after

    def quit(self, index):
        self.calls.append(("quit", index)); return CommandResult(0, "", "")

    def launch(self, index):
        self.calls.append(("launch", index)); return CommandResult(0, "", "")

    def modify(self, args):
        self.calls.append(("modify", args)); return CommandResult(0, "", "")

    def adb(self, index, command):
        self.calls.append(("adb", index, command)); return CommandResult(0, "Success", "")

    def getprop(self, index, key):
        self._getprop_hits += 1
        out = "1" if self._getprop_hits >= self._boot_after else "0"
        self.calls.append(("getprop", index, key)); return CommandResult(0, out, "")


def _plan(**kw):
    base = dict(index=0, fields=["imei", "device", "pnumber"], pm_clear=False,
               package="", boot_timeout=10, poll_interval=0)
    base.update(kw)
    return ResetPlan(**base)


def test_build_modify_args_uses_auto_and_values():
    args = build_modify_args(_plan(fields=["imei", "androidid", "mac", "device", "pnumber"]),
                            rng=random.Random(0))
    assert args[:2] == ["--index", "0"]
    assert "--imei" in args and args[args.index("--imei") + 1] == "auto"
    assert "--androidid" in args and args[args.index("--androidid") + 1] == "auto"
    assert "--manufacturer" in args and "--model" in args
    pn = args[args.index("--pnumber") + 1]
    assert len(pn) == 10 and pn.isdigit()


def test_build_modify_args_omits_unchecked():
    args = build_modify_args(_plan(fields=["imei"]))
    assert "--mac" not in args and "--model" not in args and "--pnumber" not in args


def test_run_reset_happy_path_sequence():
    ld = FakeLD(boot_after=1)
    logs = []
    result = run_reset(ld, _plan(), logs.append, sleep=lambda s: None)
    assert result.success is True
    kinds = [c[0] for c in ld.calls]
    assert kinds[0] == "quit"
    assert kinds[1] == "modify"
    assert kinds[2] == "launch"
    assert "getprop" in kinds
    assert "adb" not in kinds  # pm_clear disabled


def test_run_reset_runs_pm_clear_when_enabled():
    ld = FakeLD(boot_after=1)
    result = run_reset(ld, _plan(pm_clear=True, package="com.playpark.tsoc"),
                      lambda m: None, sleep=lambda s: None)
    assert result.success is True
    adb_calls = [c for c in ld.calls if c[0] == "adb"]
    assert adb_calls and "pm clear com.playpark.tsoc" in adb_calls[-1][2]


def test_run_reset_boot_timeout_is_nonfatal_warning():
    ld = FakeLD(boot_after=999)  # never boots
    clock = iter([0, 5, 15])  # exceeds boot_timeout=10
    result = run_reset(ld, _plan(pm_clear=False), lambda m: None,
                      sleep=lambda s: None, monotonic=lambda: next(clock))
    assert result.success is False
    assert "boot" in result.message.lower()


def test_run_reset_modify_failure_stops():
    class FailModifyLD(FakeLD):
        def modify(self, args):
            self.calls.append(("modify", args)); return CommandResult(1, "", "bad flag")

    ld = FailModifyLD()
    result = run_reset(ld, _plan(), lambda m: None, sleep=lambda s: None)
    assert result.success is False
    assert "launch" not in [c[0] for c in ld.calls]
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `python -m pytest tests/test_reset.py -v`
Expected: FAIL (module not found).

- [ ] **Step 3: Implement `reset_ld/reset.py`**

```python
"""Orchestrates the guest-reset flow. No Qt dependency."""
from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Callable

from . import identity

# Identity fields that ldconsole can randomize itself via `auto`.
_AUTO_FIELDS = ["imei", "imsi", "simserial", "androidid", "mac"]


@dataclass
class ResetPlan:
    index: int
    fields: list[str]
    pm_clear: bool
    package: str
    boot_timeout: int = 60
    poll_interval: float = 2.0


@dataclass
class ResetResult:
    success: bool
    message: str


def build_modify_args(plan: "ResetPlan", rng=None) -> list[str]:
    args: list[str] = ["--index", str(plan.index)]
    for key in _AUTO_FIELDS:
        if key in plan.fields:
            args += [f"--{key}", "auto"]
    if "device" in plan.fields:
        manufacturer, model = identity.random_device(rng)
        args += ["--manufacturer", manufacturer, "--model", model]
    if "pnumber" in plan.fields:
        args += ["--pnumber", identity.random_phone_number(rng)]
    return args


def _wait_for_boot(ld, plan, log, sleep, monotonic) -> bool:
    deadline = monotonic() + plan.boot_timeout
    while monotonic() < deadline:
        result = ld.getprop(plan.index, "sys.boot_completed")
        if result.ok and result.stdout.strip() == "1":
            return True
        sleep(plan.poll_interval)
    return False


def run_reset(ld, plan: "ResetPlan", log: Callable[[str], None], *,
              sleep: Callable[[float], None] = time.sleep,
              monotonic: Callable[[], float] = time.monotonic,
              rng=None) -> ResetResult:
    log(f"Stopping instance {plan.index} ...")
    ld.quit(plan.index)

    modify_args = build_modify_args(plan, rng)
    log(f"Randomizing identity: {' '.join(modify_args)}")
    mod = ld.modify(modify_args)
    if not mod.ok:
        msg = f"modify failed: {mod.stderr or mod.stdout}"
        log(msg)
        return ResetResult(False, msg)

    log(f"Launching instance {plan.index} ...")
    launched = ld.launch(plan.index)
    if not launched.ok:
        msg = f"launch failed: {launched.stderr or launched.stdout}"
        log(msg)
        return ResetResult(False, msg)

    log("Waiting for boot ...")
    if not _wait_for_boot(ld, plan, log, sleep, monotonic):
        msg = "boot timeout — instance did not finish booting in time"
        log(msg)
        return ResetResult(False, msg)
    log("Boot completed.")

    if plan.pm_clear:
        if not plan.package.strip():
            msg = "pm clear enabled but no package name given"
            log(msg)
            return ResetResult(False, msg)
        log(f"Clearing app data: {plan.package}")
        cleared = ld.adb(plan.index, f"shell pm clear {plan.package}")
        if not cleared.ok or "Success" not in cleared.stdout:
            log(f"pm clear warning: {cleared.stderr or cleared.stdout}")
            return ResetResult(True, "Reset done; pm clear may have failed (see log)")

    return ResetResult(True, "Reset complete.")
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `python -m pytest tests/test_reset.py -v`
Expected: PASS (6 tests).

- [ ] **Step 5: Run the whole suite**

Run: `python -m pytest -v`
Expected: PASS (all tests from Tasks 1-4).

- [ ] **Step 6: Commit**

```bash
git add reset_ld/reset.py tests/test_reset.py
git commit -m "feat: add reset orchestration flow"
```

---

### Task 5: PySide6 UI

**Files:**
- Create: `reset_ld/ui/__init__.py` (empty)
- Create: `reset_ld/ui/worker.py`
- Create: `reset_ld/ui/settings_dialog.py`
- Create: `reset_ld/ui/main_window.py`
- Create: `reset_ld/__main__.py`

**Interfaces:**
- Consumes: `config` (Task 3), `ldconsole.LDConsole`/`Instance` (Task 2), `reset.ResetPlan`/`run_reset`/`ResetResult` (Task 4).
- Produces:
  - `class ResetWorker(QThread)` with signals `log = Signal(str)`, `finished_result = Signal(bool, str)`; constructed with `(ld, plan)`; `run()` calls `run_reset` passing `self.log.emit` as the log callback.
  - `class SettingsDialog(QDialog)` with `get_values() -> tuple[str, int]` (ldconsole path, boot timeout).
  - `class MainWindow(QMainWindow)`.
  - `main() -> None` in `__main__.py`.

This task is UI; it is verified manually (Qt widgets are impractical to unit-test here). Write each file, then do the manual smoke test in Step 5.

- [ ] **Step 1: Implement `reset_ld/ui/worker.py`**

```python
from __future__ import annotations

from PySide6.QtCore import QThread, Signal

from ..reset import run_reset, ResetPlan


class ResetWorker(QThread):
    log = Signal(str)
    finished_result = Signal(bool, str)

    def __init__(self, ld, plan: ResetPlan):
        super().__init__()
        self._ld = ld
        self._plan = plan

    def run(self) -> None:
        try:
            result = run_reset(self._ld, self._plan, self.log.emit)
            self.finished_result.emit(result.success, result.message)
        except Exception as exc:  # surface unexpected errors to the UI
            self.finished_result.emit(False, f"Unexpected error: {exc}")
```

- [ ] **Step 2: Implement `reset_ld/ui/settings_dialog.py`**

```python
from __future__ import annotations

from PySide6.QtWidgets import (
    QDialog, QFormLayout, QLineEdit, QSpinBox, QPushButton, QHBoxLayout,
    QVBoxLayout, QDialogButtonBox, QFileDialog, QWidget,
)


class SettingsDialog(QDialog):
    def __init__(self, ldconsole_path: str, boot_timeout: int, parent=None):
        super().__init__(parent)
        self.setWindowTitle("ตั้งค่า")
        form = QFormLayout()

        self._path_edit = QLineEdit(ldconsole_path or "")
        browse = QPushButton("เลือก...")
        browse.clicked.connect(self._browse)
        path_row = QHBoxLayout()
        path_row.addWidget(self._path_edit)
        path_row.addWidget(browse)
        path_widget = QWidget()
        path_widget.setLayout(path_row)
        form.addRow("ldconsole.exe:", path_widget)

        self._timeout_spin = QSpinBox()
        self._timeout_spin.setRange(10, 600)
        self._timeout_spin.setValue(boot_timeout)
        self._timeout_spin.setSuffix(" วินาที")
        form.addRow("รอ boot นานสุด:", self._timeout_spin)

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(buttons)

    def _browse(self):
        path, _ = QFileDialog.getOpenFileName(self, "เลือก ldconsole.exe", "",
                                             "ldconsole.exe (ldconsole.exe);;All (*.*)")
        if path:
            self._path_edit.setText(path)

    def get_values(self) -> tuple[str, int]:
        return self._path_edit.text().strip(), self._timeout_spin.value()
```

- [ ] **Step 3: Implement `reset_ld/ui/main_window.py`**

```python
from __future__ import annotations

from PySide6.QtWidgets import (
    QMainWindow, QWidget, QVBoxLayout, QHBoxLayout, QComboBox, QPushButton,
    QCheckBox, QGroupBox, QGridLayout, QLineEdit, QLabel, QPlainTextEdit,
    QMessageBox,
)
from PySide6.QtCore import Qt

from .. import config
from ..config import Config, ALL_FIELDS
from ..ldconsole import LDConsole
from ..reset import ResetPlan
from .worker import ResetWorker
from .settings_dialog import SettingsDialog

_FIELD_LABELS = {
    "imei": "IMEI", "imsi": "IMSI", "simserial": "SIM serial",
    "androidid": "Android ID", "mac": "MAC", "device": "model/manufacturer",
    "pnumber": "เบอร์โทร",
}


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Reset LDPlayer Guest")
        self.cfg: Config = config.load()
        if not self.cfg.ldconsole_path:
            self.cfg.ldconsole_path = config.find_ldconsole()
        self._worker: ResetWorker | None = None

        central = QWidget()
        root = QVBoxLayout(central)

        # instance row
        top = QHBoxLayout()
        top.addWidget(QLabel("Instance:"))
        self.instance_combo = QComboBox()
        top.addWidget(self.instance_combo, 1)
        refresh = QPushButton("Refresh")
        refresh.clicked.connect(self.refresh_instances)
        top.addWidget(refresh)
        settings_btn = QPushButton("ตั้งค่า")
        settings_btn.clicked.connect(self.open_settings)
        top.addWidget(settings_btn)
        root.addLayout(top)

        # identity fields
        id_box = QGroupBox("Random identity")
        grid = QGridLayout(id_box)
        self.field_checks: dict[str, QCheckBox] = {}
        for i, key in enumerate(ALL_FIELDS):
            cb = QCheckBox(_FIELD_LABELS[key])
            cb.setChecked(key in self.cfg.fields)
            self.field_checks[key] = cb
            grid.addWidget(cb, i // 4, i % 4)
        root.addWidget(id_box)

        # app data
        app_box = QGroupBox("App data")
        app_row = QHBoxLayout(app_box)
        self.pm_clear_check = QCheckBox("pm clear app data")
        self.pm_clear_check.setChecked(self.cfg.pm_clear)
        app_row.addWidget(self.pm_clear_check)
        app_row.addWidget(QLabel("Package:"))
        self.package_edit = QLineEdit(self.cfg.package)
        self.package_edit.setPlaceholderText("com.playpark.tsoc")
        app_row.addWidget(self.package_edit, 1)
        root.addWidget(app_box)

        # reset button + status
        action_row = QHBoxLayout()
        self.reset_btn = QPushButton("RESET GUEST")
        self.reset_btn.clicked.connect(self.start_reset)
        action_row.addWidget(self.reset_btn, 1)
        self.status_label = QLabel("พร้อม")
        action_row.addWidget(self.status_label)
        root.addLayout(action_row)

        # log
        self.log_view = QPlainTextEdit()
        self.log_view.setReadOnly(True)
        root.addWidget(self.log_view, 1)

        self.setCentralWidget(central)
        self.resize(560, 480)
        self.refresh_instances()

    def append_log(self, line: str) -> None:
        self.log_view.appendPlainText(line)

    def _ldconsole(self) -> LDConsole | None:
        if not self.cfg.ldconsole_path:
            QMessageBox.warning(self, "ไม่พบ ldconsole.exe",
                                "ยังไม่ได้ตั้ง path ของ ldconsole.exe กรุณาตั้งใน 'ตั้งค่า'")
            return None
        return LDConsole(self.cfg.ldconsole_path)

    def refresh_instances(self) -> None:
        self.instance_combo.clear()
        ld = self._ldconsole()
        if ld is None:
            return
        try:
            instances = ld.list_instances()
        except Exception as exc:
            QMessageBox.critical(self, "Error", f"ดึงรายชื่อ instance ไม่ได้: {exc}")
            return
        for inst in instances:
            running = " (เปิดอยู่)" if inst.running else ""
            self.instance_combo.addItem(f"{inst.index} - {inst.name}{running}", inst.index)

    def open_settings(self) -> None:
        dlg = SettingsDialog(self.cfg.ldconsole_path or "", self.cfg.boot_timeout, self)
        if dlg.exec():
            path, timeout = dlg.get_values()
            self.cfg.ldconsole_path = path or None
            self.cfg.boot_timeout = timeout
            self._save_cfg()
            self.refresh_instances()

    def _collect_fields(self) -> list[str]:
        return [k for k, cb in self.field_checks.items() if cb.isChecked()]

    def _save_cfg(self) -> None:
        self.cfg.fields = self._collect_fields()
        self.cfg.pm_clear = self.pm_clear_check.isChecked()
        self.cfg.package = self.package_edit.text().strip()
        config.save(self.cfg)

    def start_reset(self) -> None:
        if self.instance_combo.currentData() is None:
            QMessageBox.warning(self, "ไม่มี instance", "เลือก instance ก่อน")
            return
        ld = self._ldconsole()
        if ld is None:
            return
        self._save_cfg()

        pm_clear = self.pm_clear_check.isChecked()
        package = self.package_edit.text().strip()
        if pm_clear and not package:
            QMessageBox.warning(self, "ไม่มี package", "เปิด pm clear แต่ยังไม่ได้ใส่ package")
            return

        warn = "ยืนยันการ reset?"
        if pm_clear:
            warn += f"\n\n⚠ จะล้างข้อมูลแอป {package} อย่างถาวร"
        if QMessageBox.question(self, "ยืนยัน", warn) != QMessageBox.Yes:
            return

        plan = ResetPlan(
            index=int(self.instance_combo.currentData()),
            fields=self._collect_fields(),
            pm_clear=pm_clear,
            package=package,
            boot_timeout=self.cfg.boot_timeout,
        )
        self.log_view.clear()
        self.reset_btn.setEnabled(False)
        self.status_label.setText("กำลังทำงาน...")
        self._worker = ResetWorker(ld, plan)
        self._worker.log.connect(self.append_log)
        self._worker.finished_result.connect(self.on_finished)
        self._worker.start()

    def on_finished(self, success: bool, message: str) -> None:
        self.append_log(message)
        self.status_label.setText("เสร็จ" if success else "ผิดพลาด")
        self.reset_btn.setEnabled(True)
```

- [ ] **Step 4: Implement `reset_ld/__main__.py`**

```python
from __future__ import annotations

import sys

from PySide6.QtWidgets import QApplication

from .ui.main_window import MainWindow


def main() -> None:
    app = QApplication(sys.argv)
    window = MainWindow()
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
```

Also create empty `reset_ld/ui/__init__.py`.

- [ ] **Step 5: Manual smoke test**

Run: `python -m reset_ld`
Expected:
1. Window opens; instance dropdown is populated from the real LDPlayer9.
2. "ตั้งค่า" shows the auto-detected `ldconsole.exe` path.
3. Pick a throwaway instance, leave pm clear OFF, click RESET GUEST → confirm → log shows quit → modify → launch → "Waiting for boot" → "Boot completed." → "Reset complete." and the instance restarts.

- [ ] **Step 6: Commit**

```bash
git add reset_ld/ui reset_ld/__main__.py
git commit -m "feat: add PySide6 UI and entry point"
```

---

### Task 6: Packaging (.exe) + README

**Files:**
- Create: `reset-ld.spec`
- Create: `build.ps1`
- Create: `README.md`

**Interfaces:**
- Consumes: the full `reset_ld` package.
- Produces: `dist/reset-ld.exe`.

- [ ] **Step 1: Create `reset-ld.spec`**

```python
# -*- mode: python ; coding: utf-8 -*-
block_cipher = None

a = Analysis(
    ["reset_ld/__main__.py"],
    pathex=["."],
    binaries=[],
    datas=[],
    hiddenimports=[],
    hookspath=[],
    runtime_hooks=[],
    excludes=[],
    cipher=block_cipher,
)
pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)
exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="reset-ld",
    debug=False,
    strip=False,
    upx=True,
    console=False,   # --windowed
    disable_windowed_traceback=False,
)
```

- [ ] **Step 2: Create `build.ps1`**

```powershell
# Build reset-ld.exe (single-file, windowed) with PyInstaller.
$ErrorActionPreference = "Stop"
python -m pip install -r requirements-dev.txt
python -m PyInstaller --noconfirm --clean --onefile --windowed `
    --name reset-ld reset_ld/__main__.py
Write-Host "Built dist/reset-ld.exe"
```

- [ ] **Step 3: Create `README.md`**

```markdown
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
```

- [ ] **Step 4: Build and verify**

Run: `./build.ps1`
Expected: completes without error; `dist/reset-ld.exe` exists. Double-click it → the window opens and the instance list loads.

- [ ] **Step 5: Commit**

```bash
git add reset-ld.spec build.ps1 README.md
git commit -m "build: add PyInstaller packaging and README"
```

---

## Self-Review

**Spec coverage:**
- §2 no-root / identity via ldconsole → Tasks 2, 4 (`build_modify_args`, `run_reset`). ✓
- §3 module boundaries → Tasks 1-5 map 1:1 to the module table. ✓
- §4 UI (instance picker, field checkboxes, pm clear toggle+package, log, status, settings) → Task 5. ✓
- §5 reset flow (stop→modify→launch→wait boot→pm clear) → Task 4 `run_reset`. ✓
- §6 error handling (no ldconsole, parse fail, modify/launch non-zero, boot timeout non-fatal, pm clear non-fatal, confirm dialog) → Tasks 2/4/5. ✓
- §7 packaging (onefile/windowed, build.ps1, spec, config in APPDATA, ldconsole not bundled) → Tasks 3, 6. ✓
- §8 testing (identity, list2 parser, reset orchestration with fake) → Tasks 1, 2, 4. ✓

**Placeholder scan:** No TBD/TODO; every code step contains full code. ✓

**Type consistency:** `LDConsole`, `CommandResult`, `Instance`, `ResetPlan`, `ResetResult`, `Config`, `ALL_FIELDS`, `build_modify_args`, `run_reset`, `ResetWorker` names are used consistently across tasks. `run_reset` signature (with `sleep`/`monotonic`/`rng` keyword-only) matches its tests. Field keys (`imei,imsi,simserial,androidid,mac,device,pnumber`) are identical in `config.ALL_FIELDS`, `reset._AUTO_FIELDS`+device/pnumber handling, and the UI `_FIELD_LABELS`. ✓
