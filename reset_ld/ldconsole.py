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
        errors="replace",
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
