from reset_ld.ldconsole import CommandResult, Instance
from reset_ld.reset import ResetPlan, run_root_wipe, DEFAULT_WIPE_PATHS


class FakeLD:
    def __init__(self, *, su_ok=True, boot=True):
        self.calls = []
        self._su_ok = su_ok
        self._boot = boot
        self._t = 0

    # list_instances() -> always "not running" so shutdown waits return at once
    def list_instances(self):
        self.calls.append(("list_instances",))
        return []

    def quit(self, index):
        self.calls.append(("quit", index))
        return CommandResult(0, "", "")

    def launch(self, index):
        self.calls.append(("launch", index))
        return CommandResult(0, "", "")

    def modify(self, args):
        self.calls.append(("modify", list(args)))
        return CommandResult(0, "", "")

    def getprop(self, index, key):
        self.calls.append(("getprop", index, key))
        return CommandResult(0, "1" if self._boot else "0", "")

    def adb(self, index, command):
        self.calls.append(("adb", index, command))
        if command == "shell su -c id":
            if self._su_ok:
                return CommandResult(0, "uid=0(root) gid=0(root)", "")
            return CommandResult(0, "", "su: not found")
        if "[ -e " in command:
            return CommandResult(0, "ABSENT", "")
        return CommandResult(0, "", "")


def _no_sleep(_):
    pass


def _clock():
    t = {"v": 0.0}

    def monotonic():
        t["v"] += 1.0
        return t["v"]

    return monotonic


def _plan(**kw):
    base = dict(index=3, fields=[], pm_clear=False, package="com.playpark.tsoc",
                boot_timeout=5, poll_interval=0.0, shutdown_timeout=5,
                mode="root_wipe", wipe_paths=[])
    base.update(kw)
    return ResetPlan(**base)


def test_root_wipe_happy_path_sequence():
    ld = FakeLD()
    logs = []
    result = run_root_wipe(ld, _plan(), logs.append,
                           sleep=_no_sleep, monotonic=_clock())
    assert result.success is True

    modifies = [c for c in ld.calls if c[0] == "modify"]
    # exactly two modify calls: root on, then root off
    assert modifies[0][1] == ["--index", "3", "--root", "1"]
    assert modifies[-1][1] == ["--index", "3", "--root", "0"]

    # root verified via su id
    assert ("adb", 3, "shell su -c id") in ld.calls
    # force-stop happened
    assert ("adb", 3, "shell su -c 'am force-stop com.playpark.tsoc'") in ld.calls
    # every default file deleted (package substituted)
    for tmpl in DEFAULT_WIPE_PATHS:
        path = tmpl.format(pkg="com.playpark.tsoc")
        assert ("adb", 3, f"shell su -c 'rm -f {path}'") in ld.calls

    # two launches (root-on phase, then root-off phase)
    assert [c for c in ld.calls if c[0] == "launch"] == [("launch", 3), ("launch", 3)]


def test_root_wipe_requires_package():
    ld = FakeLD()
    result = run_root_wipe(ld, _plan(package=""), lambda *_: None,
                           sleep=_no_sleep, monotonic=_clock())
    assert result.success is False
    assert "package" in result.message.lower()
    assert ld.calls == []  # nothing touched


def test_root_wipe_fails_when_su_unavailable():
    ld = FakeLD(su_ok=False)
    result = run_root_wipe(ld, _plan(), lambda *_: None,
                           sleep=_no_sleep, monotonic=_clock())
    assert result.success is False
    assert "root" in result.message.lower()
    assert "su: not found" in result.message
    # must NOT delete anything or disable root if su failed
    assert not any(c[0] == "adb" and "rm -f" in c[2] for c in ld.calls)
    assert not any(c == ("modify", ["--index", "3", "--root", "0"]) for c in ld.calls)


def test_root_wipe_identity_folded_into_root_modify():
    ld = FakeLD()
    result = run_root_wipe(ld, _plan(fields=["imei", "device"]),
                           lambda *_: None, sleep=_no_sleep,
                           monotonic=_clock(), rng=__import__("random").Random(1))
    assert result.success is True
    root_on = [c for c in ld.calls if c[0] == "modify"][0][1]
    assert root_on[:4] == ["--index", "3", "--root", "1"]
    assert "--imei" in root_on and "auto" in root_on
    assert "--manufacturer" in root_on and "--model" in root_on


def test_root_wipe_custom_paths_override_defaults():
    ld = FakeLD()
    custom = ["/data/data/{pkg}/shared_prefs/only.xml"]
    result = run_root_wipe(ld, _plan(wipe_paths=custom), lambda *_: None,
                           sleep=_no_sleep, monotonic=_clock())
    assert result.success is True
    rm_calls = [c for c in ld.calls if c[0] == "adb" and "rm -f" in c[2]]
    assert len(rm_calls) == 1
    assert "only.xml" in rm_calls[0][2]
    # a default-only file must NOT be deleted
    assert not any("qk_sdk.xml" in c[2] for c in rm_calls)


def test_root_wipe_boot_timeout_fails():
    ld = FakeLD(boot=False)
    result = run_root_wipe(ld, _plan(boot_timeout=3), lambda *_: None,
                           sleep=_no_sleep, monotonic=_clock())
    assert result.success is False
    assert "boot" in result.message.lower()


def test_failed_cache_delete_is_not_reported_as_success():
    ld = FakeLD()
    original = ld.adb
    def adb(index, command):
        if 'rm -f' in command:
            return CommandResult(1, '', 'permission denied')
        return original(index, command)
    ld.adb = adb
    result = run_root_wipe(ld, _plan(), lambda _: None, sleep=_no_sleep, monotonic=_clock())
    assert not result.success
    assert 'permission denied' in result.message


def test_root_wipe_stops_before_modification_if_close_fails():
    ld = FakeLD()
    ld.quit = lambda index: CommandResult(1, '', 'close refused')
    result = run_root_wipe(ld, _plan(), lambda _: None, sleep=_no_sleep, monotonic=_clock())
    assert not result.success
    assert 'close refused' in result.message
    assert not any(c[0] == 'modify' for c in ld.calls)


def test_mumu_refuses_root_changes_when_shutdown_cannot_be_confirmed():
    import pytest
    ld = FakeLD()
    ld.strict_shutdown = True
    ld.list_instances = lambda: [Instance(3, 'test', True)]
    with pytest.raises(RuntimeError, match='shutdown timed out'):
        run_root_wipe(ld, _plan(shutdown_timeout=1), lambda _: None,
                      sleep=_no_sleep, monotonic=_clock())
    assert not any(c[0] == 'modify' for c in ld.calls)


def test_silent_su_failure_reports_shell_and_su_before_cleanup():
    ld = FakeLD()
    replies = {'shell su -c id': CommandResult(1, '', ''),
               'shell id': CommandResult(0, 'uid=2000(shell)', ''),
               'shell command -v su': CommandResult(0, '/system/bin/su', '')}
    ld.adb = lambda index, cmd: replies[cmd]
    result = run_root_wipe(ld, _plan(), lambda _: None, sleep=_no_sleep, monotonic=_clock())
    assert not result.success
    assert 'uid=2000(shell)' in result.message and '/system/bin/su' in result.message
