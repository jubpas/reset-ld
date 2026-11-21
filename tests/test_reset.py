import random
from reset_ld.ldconsole import CommandResult, Instance
from reset_ld.reset import ResetPlan, build_modify_args, run_reset


class FakeLD:
    def __init__(self, boot_after=1, running_seq=None):
        self.calls = []
        self._getprop_hits = 0
        self._boot_after = boot_after
        # running_seq: list of bools, one per list_instances() call; last repeats.
        self._running_seq = list(running_seq) if running_seq is not None else [False]
        self._list_hits = 0

    def list_instances(self):
        i = min(self._list_hits, len(self._running_seq) - 1)
        self._list_hits += 1
        self.calls.append(("list_instances",))
        return [Instance(0, "x", self._running_seq[i])]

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
    kinds = [c[0] for c in ld.calls if c[0] != "list_instances"]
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


def test_run_reset_boot_timeout_fails():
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
    assert ld.calls[0][0] == "quit"
    assert "modify" in result.message.lower()


def test_run_reset_launch_failure_stops():
    class FailLaunchLD(FakeLD):
        def launch(self, index):
            self.calls.append(("launch", index)); return CommandResult(1, "", "boom")

    ld = FailLaunchLD()
    result = run_reset(ld, _plan(), lambda m: None, sleep=lambda s: None)
    assert result.success is False
    assert "getprop" not in [c[0] for c in ld.calls]


def test_run_reset_pm_clear_empty_package_fails():
    ld = FakeLD()
    result = run_reset(ld, _plan(pm_clear=True, package=""), lambda m: None,
                      sleep=lambda s: None)
    assert result.success is False
    assert "package" in result.message.lower()
    assert "adb" not in [c[0] for c in ld.calls]


def test_run_reset_pm_clear_failure_is_nonfatal():
    class FailAdbLD(FakeLD):
        def adb(self, index, command):
            self.calls.append(("adb", index, command)); return CommandResult(0, "Failure", "")

    ld = FailAdbLD()
    result = run_reset(ld, _plan(pm_clear=True, package="com.x"), lambda m: None,
                      sleep=lambda s: None)
    assert result.success is True
    assert "pm clear" in result.message.lower()


def test_run_reset_multi_poll_success():
    ld = FakeLD(boot_after=2)
    sleeps = []
    result = run_reset(ld, _plan(pm_clear=True, package="com.x"), lambda m: None,
                      sleep=lambda s: sleeps.append(s))
    assert result.success is True
    assert len(sleeps) >= 1
    kinds = [c[0] for c in ld.calls]
    assert kinds.count("getprop") == 2
    assert kinds.index("adb") > max(i for i, k in enumerate(kinds) if k == "getprop")


def test_run_reset_waits_for_shutdown_before_modify():
    ld = FakeLD(running_seq=[True, True, False])
    sleeps = []
    result = run_reset(ld, _plan(), lambda m: None, sleep=lambda s: sleeps.append(s))
    assert result.success is True
    kinds = [c[0] for c in ld.calls]
    assert kinds.count("list_instances") == 3
    assert len(sleeps) >= 1
    assert kinds.index("modify") > max(i for i, k in enumerate(kinds) if k == "list_instances")


def test_run_reset_shutdown_timeout_is_nonfatal():
    ld = FakeLD(running_seq=[True])  # never stops
    clock = iter(range(0, 1000, 10))
    logs = []
    result = run_reset(ld, _plan(shutdown_timeout=30, boot_timeout=10**6), logs.append,
                       sleep=lambda s: None, monotonic=lambda: next(clock))
    assert result.success is True
    assert "modify" in [c[0] for c in ld.calls]
    assert any("did not stop" in m for m in logs)


def test_run_reset_list_instances_error_is_nonfatal():
    class RaisingLD(FakeLD):
        def list_instances(self):
            raise RuntimeError("boom")

    ld = RaisingLD()
    result = run_reset(ld, _plan(), lambda m: None, sleep=lambda s: None)
    assert result.success is True
    assert "modify" in [c[0] for c in ld.calls]
