"""Thin wrapper over the LDPlayer9 `ldconsole.exe` CLI."""
from __future__ import annotations

import json
import os
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path, PureWindowsPath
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


# Per-call time limits (seconds). ldconsole forwards adb/getprop to the emulator,
# and `adb shell` can block forever while Android is still booting; without a
# limit one stuck call freezes the whole reset. Quick queries get a short limit
# so polling loops (boot wait) keep their own deadline meaningful.
QUERY_TIMEOUT = 10.0
DEFAULT_TIMEOUT = 60.0

_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)

# Instance-config key for Settings > Other > "ADB debugging" (1 = local connection).
ADB_DEBUG_KEY = "basicSettings.adbDebug"


def _kill_tree(pid: int) -> None:
    """Kill a process and its children (ldconsole spawns adb.exe)."""
    if sys.platform == "win32":
        subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"],
                       capture_output=True, creationflags=_NO_WINDOW)


def _default_runner(argv: list[str], timeout: float = DEFAULT_TIMEOUT) -> CommandResult:
    proc = subprocess.Popen(
        argv,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        errors="replace",
        creationflags=_NO_WINDOW,
    )
    try:
        stdout, stderr = proc.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        _kill_tree(proc.pid)
        proc.kill()
        proc.communicate()
        return CommandResult(-1, "", f"timed out after {timeout:.0f}s: {' '.join(argv[1:])}")
    return CommandResult(proc.returncode, stdout, stderr)


class LDConsole:
    def __init__(self, exe_path: str,
                 runner: Callable[[list[str]], CommandResult] | None = None):
        self.exe_path = exe_path
        self._runner = runner

    def _run(self, *args: str, timeout: float = DEFAULT_TIMEOUT) -> CommandResult:
        argv = [self.exe_path, *args]
        if self._runner is None:
            return _default_runner(argv, timeout)
        return self._runner(argv)

    def list_instances(self) -> list[Instance]:
        result = self._run("list2", timeout=QUERY_TIMEOUT)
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

    def instance_config_path(self, index: int) -> Path:
        return Path(self.exe_path).parent / "vms" / "config" / f"leidian{index}.config"

    def enable_adb_debug(self, index: int) -> bool:
        """Turn on the instance's "ADB debugging" (local connection).

        Without it adb cannot see the instance at all ("device not found"), so
        every getprop/adb step fails. ldconsole has no switch for this, so it is
        written to the instance config (`basicSettings.adbDebug`: 1). The
        instance must be stopped; LDPlayer reads it on the next launch.
        Returns True if the file was changed.
        """
        path = self.instance_config_path(index)
        data: dict = {}
        if path.is_file():
            data = json.loads(path.read_text(encoding="utf-8-sig"))
            if not isinstance(data, dict):
                raise ValueError(f"unexpected config format: {path}")
        if data.get(ADB_DEBUG_KEY) == 1:
            return False
        data[ADB_DEBUG_KEY] = 1
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(path.suffix + ".tmp")
        tmp.write_text(json.dumps(data, indent=4, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, path)  # atomic: never leave LDPlayer a half-written config
        return True

    def restart_adb(self) -> None:
        """Restart LDPlayer's adb server.

        After an instance restarts, a long-lived adb server can keep a dead
        connection to the emulator, so every `adb shell` hangs even though the
        device is listed. Restarting the server clears it.
        """
        path_type = PureWindowsPath if "\\" in self.exe_path else Path
        adb = str(path_type(self.exe_path).with_name("adb.exe"))
        for cmd in ("kill-server", "start-server"):
            if self._runner is None:
                _default_runner([adb, cmd], QUERY_TIMEOUT)
            else:
                self._runner([adb, cmd])

    def getprop(self, index: int, key: str) -> CommandResult:
        return self._run("getprop", "--index", str(index), "--key", key,
                         timeout=QUERY_TIMEOUT)
