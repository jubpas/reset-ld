"""close_when_done: a batch must never have more than one emulator running."""
from reset_ld.ldconsole import CommandResult, Instance
from reset_ld.reset import ResetPlan, run_many

OK = CommandResult(0, "", "")


class EmulatorFarm:
    """Fake ldconsole that tracks which instances are running."""

    def __init__(self, indices, su_ok=True):
        self.indices = indices
        self.running: set[int] = set()
        self.max_running = 0
        self.root: dict[int, str] = {}
        self.su_ok = su_ok
        self.adb_debug: set[int] = set()

    def list_instances(self):
        return [Instance(i, f"LD-{i}", i in self.running) for i in self.indices]

    def enable_adb_debug(self, i):
        assert i not in self.running, "config must only be written while stopped"
        changed = i not in self.adb_debug
        self.adb_debug.add(i)
        return changed

    def launch(self, i):
        assert i in self.adb_debug, "launched before ADB debugging was enabled"
        self.running.add(i)
        self.max_running = max(self.max_running, len(self.running))
        return OK

    def quit(self, i):
        self.running.discard(i)
        return OK

    def modify(self, args):
        if "--root" in args:
            self.root[int(args[1])] = args[args.index("--root") + 1]
        return OK

    def getprop(self, i, key):
        return CommandResult(0, "1" if i in self.running else "", "")

    def adb(self, i, cmd):
        if "su -c id" in cmd:
            return CommandResult(0, "uid=0(root)" if self.su_ok else "denied", "")
        if "[ -e " in cmd:
            return CommandResult(0, "ABSENT", "")
        return CommandResult(0, "Success", "")


def _plans(indices, mode, **kw):
    return [ResetPlan(index=i, fields=["imei"], pm_clear=False, package="com.playpark.tsoc",
                      poll_interval=0, mode=mode, close_when_done=True, **kw)
            for i in indices]


def test_root_wipe_batch_runs_one_emulator_at_a_time():
    farm = EmulatorFarm([0, 1, 2, 3])
    results = run_many(farm, _plans([0, 1, 2, 3], "root_wipe"), lambda _: None)
    assert all(r.success for _, r in results)
    assert farm.max_running == 1
    assert farm.running == set()                      # all left stopped
    assert farm.root == {0: "0", 1: "0", 2: "0", 3: "0"}  # root off on every one


def test_identity_batch_without_pm_clear_never_boots():
    farm = EmulatorFarm([0, 1])
    results = run_many(farm, _plans([0, 1], "identity"), lambda _: None)
    assert all(r.success for _, r in results)
    assert farm.max_running == 0


def test_identity_batch_with_pm_clear_closes_after_each():
    farm = EmulatorFarm([0, 1, 2])
    plans = [ResetPlan(index=i, fields=[], pm_clear=True, package="com.x",
                       poll_interval=0, close_when_done=True) for i in (0, 1, 2)]
    results = run_many(farm, plans, lambda _: None)
    assert all(r.success for _, r in results)
    assert farm.max_running == 1
    assert farm.running == set()


def test_failed_instance_is_closed_and_unrooted_before_next():
    farm = EmulatorFarm([0, 1], su_ok=False)  # root check fails mid-way, root is ON
    results = run_many(farm, _plans([0, 1], "root_wipe"), lambda _: None)
    assert not any(r.success for _, r in results)
    assert farm.max_running == 1
    assert farm.running == set()
    assert farm.root == {0: "0", 1: "0"}


def test_adb_debug_failure_stops_that_instance_with_clear_message():
    farm = EmulatorFarm([0, 1])

    def broken(i):
        if i == 0:
            raise PermissionError("config is read-only")
        farm.adb_debug.add(i)
        return True

    farm.enable_adb_debug = broken
    results = dict(run_many(farm, _plans([0, 1], "root_wipe"), lambda _: None))
    assert results[0].success is False and "ADB debugging" in results[0].message
    assert results[1].success is True  # batch carries on


def test_default_still_leaves_instance_running():
    farm = EmulatorFarm([0])
    plan = ResetPlan(index=0, fields=[], pm_clear=False, package="com.playpark.tsoc",
                     poll_interval=0, mode="root_wipe")
    run_many(farm, [plan], lambda _: None)
    assert farm.running == {0}


def test_failed_root_wipe_unroots_even_when_close_is_disabled():
    farm = EmulatorFarm([0], su_ok=False)
    plan = ResetPlan(index=0, fields=[], pm_clear=False, package='com.x',
                     poll_interval=0, mode='root_wipe', close_when_done=False)
    result = dict(run_many(farm, [plan], lambda _: None))[0]
    assert not result.success
    assert farm.root[0] == '0'
    assert not farm.running


def test_root_cleanup_failure_is_reported_in_result():
    farm = EmulatorFarm([0], su_ok=False)
    original = farm.modify
    def modify(args):
        if '--root' in args and args[-1] == '0':
            return CommandResult(1, '', 'cannot disable root')
        return original(args)
    farm.modify = modify
    plan = ResetPlan(index=0, fields=[], pm_clear=False, package='com.x',
                     poll_interval=0, mode='root_wipe', close_when_done=False)
    result = dict(run_many(farm, [plan], lambda _: None))[0]
    assert 'ROOT CLEANUP FAILED' in result.message
