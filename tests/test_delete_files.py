"""'ลบ 4 ไฟล์' must really delete the TSOC files on every emulator.

LDPlayer's adb shell is already root; MuMu's is not, so plain `rm -f` cannot
touch /data/data there (and may still exit 0). The mode must get root first and
confirm each file is gone instead of trusting rm's exit status.
"""
import re

from reset_ld.ldconsole import CommandResult, Instance
from reset_ld.reset import ResetPlan, TSOC_FILES, delete_four_files, run_many

PKG = "com.playpark.tsoc"


class FakeEmulator:
    """adb shell runs as `shell_uid`; `su` works only while root is enabled."""

    def __init__(self, *, shell_root=False, root_enabled=False, undeletable=(), su_ok=True):
        self.shell_root = shell_root
        self.root_enabled = root_enabled
        self.su_ok = su_ok
        self.running = True
        self.files = set(TSOC_FILES)
        self.undeletable = set(undeletable)
        self.calls = []

    def list_instances(self):
        return [Instance(2, "TSM-2", self.running)]

    def quit(self, index):
        self.calls.append(("quit", index))
        self.running = False
        return CommandResult(0, "", "")

    def launch(self, index):
        self.calls.append(("launch", index))
        self.running = True
        return CommandResult(0, "", "")

    def modify(self, args):
        self.calls.append(("modify", list(args)))
        if "--root" in args:
            self.root_enabled = args[args.index("--root") + 1] == "1"
        return CommandResult(0, "", "")

    def enable_adb_debug(self, index):
        return False

    def getprop(self, index, key):
        return CommandResult(0, "1", "")

    def restart_adb(self):
        pass

    def _sh(self, cmd, root):
        if cmd == "id":
            return CommandResult(0, "uid=0(root)" if root else "uid=2000(shell)", "")
        if cmd.startswith("am force-stop"):
            return CommandResult(0, "", "")
        if cmd.startswith("rm -f "):
            path = cmd[6:]
            if root and path not in self.undeletable:
                self.files.discard(path)
            return CommandResult(0, "", "")  # toybox rm -f can stay silent
        m = re.fullmatch(r"if \[ -e (\S+) \]; then echo PRESENT; else echo ABSENT; fi", cmd)
        if cmd.startswith("if ") or "[ -e" in cmd:
            assert m, f"unexpected check command: {cmd!r}"
            if not root:  # cannot stat /data/data as shell: looks missing
                return CommandResult(0, "ABSENT", "")
            return CommandResult(0, "PRESENT" if m.group(1) in self.files else "ABSENT", "")
        return CommandResult(0, "", "")

    def adb(self, index, command):
        assert index == 2
        self.calls.append(("adb", command))
        assert command.startswith("shell ")
        cmd = command[6:]
        if cmd.startswith("su -c "):
            if not (self.root_enabled and self.su_ok):
                return CommandResult(1, "", "su: not found")
            inner = cmd[6:]
            if inner != "id":  # everything else must be one quoted argument
                assert inner.startswith("'") and inner.endswith("'"), inner
                inner = inner[1:-1]
            return self._sh(inner, True)
        return self._sh(cmd, self.shell_root)


def _plan(**kw):
    base = dict(index=2, fields=[], pm_clear=False, package="ignored", mode="four_files",
                boot_timeout=5, poll_interval=0.0, shutdown_timeout=5)
    base.update(kw)
    return ResetPlan(**base)


def _run(ld):
    return delete_four_files(ld, _plan(), lambda _: None)


def test_root_adb_shell_deletes_directly_like_ldplayer():
    ld = FakeEmulator(shell_root=True)
    assert _run(ld).success
    assert ld.files == set()
    assert not any(c[0] in ("modify", "quit", "launch") for c in ld.calls)
    assert ("adb", f"shell rm -f {TSOC_FILES[0]}") in ld.calls


def test_su_is_used_when_root_already_enabled():
    ld = FakeEmulator(root_enabled=True)
    assert _run(ld).success
    assert ld.files == set()
    assert ("adb", f"shell su -c 'rm -f {TSOC_FILES[0]}'") in ld.calls
    assert not any(c[0] == "modify" for c in ld.calls)


def test_mumu_without_root_enables_root_temporarily_then_disables_it():
    ld = FakeEmulator()
    result = _run(ld)
    assert result.success, result.message
    assert ld.files == set()
    modifies = [c[1] for c in ld.calls if c[0] == "modify"]
    assert modifies[0][-2:] == ["--root", "1"]
    assert modifies[-1] == ["--index", "2", "--root", "0"]
    assert ld.root_enabled is False
    assert ld.running  # left running, as before the reset


def test_file_still_present_after_rm_is_a_failure():
    ld = FakeEmulator(shell_root=True, undeletable={TSOC_FILES[1]})
    result = _run(ld)
    assert not result.success
    assert TSOC_FILES[1] in result.message


def test_root_fallback_failure_turns_root_back_off():
    ld = FakeEmulator(su_ok=False)
    results = dict(run_many(ld, [_plan()], lambda _: None))
    assert not results[2].success
    assert ld.root_enabled is False
    assert ld.files == set(TSOC_FILES)


def test_instance_must_be_running():
    ld = FakeEmulator(shell_root=True)
    ld.running = False
    assert not _run(ld).success
    assert ld.files == set(TSOC_FILES)


def test_root_wipe_mode_also_verifies_deletion():
    from reset_ld.reset import run_root_wipe
    ld = FakeEmulator(undeletable={TSOC_FILES[0]})
    plan = _plan(mode="root_wipe", package=PKG)
    result = run_root_wipe(ld, plan, lambda _: None, sleep=lambda _: None)
    assert not result.success
    assert TSOC_FILES[0] in result.message


def test_error_during_root_fallback_still_turns_root_off():
    ld = FakeEmulator()
    ld.strict_shutdown = True  # MuMu: unverifiable shutdown raises
    real_quit = ld.quit
    quits = []

    def quit_then_hang(index):
        quits.append(index)
        if len(quits) == 2:  # stop after deleting, with root on: instance never stops
            return CommandResult(0, "", "")
        return real_quit(index)
    ld.quit = quit_then_hang
    results = dict(run_many(ld, [_plan(shutdown_timeout=0)], lambda _: None))
    assert not results[2].success
    assert "shutdown timed out" in results[2].message
    assert ld.root_enabled is False


def test_adb_not_answering_does_not_toggle_root():
    ld = FakeEmulator()
    real_adb = ld.adb
    ld.adb = lambda i, c: CommandResult(-1, "", "timed out") if c == "shell id" else real_adb(i, c)
    result = _run(ld)
    assert not result.success and "timed out" in result.message
    assert not any(c[0] in ("modify", "quit") for c in ld.calls)


def test_cleanup_failure_is_reported():
    ld = FakeEmulator(su_ok=False)
    real_modify = ld.modify
    ld.modify = lambda args: (CommandResult(1, "", "config locked") if args[-2:] == ["--root", "0"]
                              else real_modify(args))
    results = dict(run_many(ld, [_plan()], lambda _: None))
    assert "ROOT CLEANUP FAILED" in results[2].message
