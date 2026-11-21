import sys
import time

from reset_ld.ldconsole import _default_runner, CommandResult, LDConsole
from reset_ld.reset import ResetPlan, _wait_for_boot


class HungAdbLD:
    """getprop hangs (times out) until adb is restarted, then reports booted."""

    def __init__(self):
        self.restarts = 0

    def getprop(self, index, key):
        if self.restarts == 0:
            return CommandResult(-1, "", "timed out after 10s: getprop")
        return CommandResult(0, "1", "")

    def restart_adb(self):
        self.restarts += 1


def test_wait_for_boot_restarts_stale_adb_once():
    ld = HungAdbLD()
    plan = ResetPlan(index=0, fields=[], pm_clear=False, package="",
                     boot_timeout=60, poll_interval=0)
    logs = []
    assert _wait_for_boot(ld, plan, logs.append, lambda _: None, lambda: 0.0)
    assert ld.restarts == 1
    assert any("restarting adb" in m for m in logs)


def test_restart_adb_uses_ldplayer_adb():
    calls = []
    ld = LDConsole(r"C:\LDPlayer\LDPlayer9\ldconsole.exe",
                   runner=lambda argv: calls.append(argv) or CommandResult(0, "", ""))
    ld.restart_adb()
    assert calls == [[r"C:\LDPlayer\LDPlayer9\adb.exe", "kill-server"],
                     [r"C:\LDPlayer\LDPlayer9\adb.exe", "start-server"]]


def test_default_runner_kills_hung_command():
    """A command that never returns (like adb during boot) must not block forever."""
    argv = [sys.executable, "-c", "import time; time.sleep(30)"]
    start = time.monotonic()
    result = _default_runner(argv, timeout=1)
    elapsed = time.monotonic() - start

    assert elapsed < 10
    assert not result.ok
    assert "timed out" in result.stderr


def test_default_runner_returns_output():
    argv = [sys.executable, "-c", "print('1')"]
    result = _default_runner(argv, timeout=10)
    assert result.ok
    assert result.stdout.strip() == "1"
