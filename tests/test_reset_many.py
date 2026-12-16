from reset_ld.reset import ResetPlan, ResetResult, run_many, summarize


def _plans(*indices, mode="root_wipe"):
    return [ResetPlan(index=i, fields=[], pm_clear=False, package="com.playpark.tsoc",
                      mode=mode) for i in indices]


def _runner(fail=(), boom=()):
    order = []

    def run_one(ld, plan, log):
        order.append(plan.index)
        log("working")
        if plan.index in boom:
            raise RuntimeError("ldconsole exploded")
        if plan.index in fail:
            return ResetResult(False, "boot timeout")
        return ResetResult(True, "ok")

    return run_one, order


def test_runs_every_instance_in_order():
    run_one, order = _runner()
    logs = []
    results = run_many(None, _plans(0, 2, 5), logs.append, run_one=run_one)
    assert order == [0, 2, 5]
    assert [i for i, _ in results] == [0, 2, 5]
    assert all(r.success for _, r in results)
    # per-instance log lines are tagged so a mixed log stays readable
    assert "[#2] working" in logs


def test_failure_or_exception_does_not_stop_the_batch():
    run_one, order = _runner(fail={1}, boom={2})
    results = dict(run_many(None, _plans(0, 1, 2, 3), lambda _: None, run_one=run_one))
    assert order == [0, 1, 2, 3]
    assert results[1].success is False
    assert results[2].success is False and "exploded" in results[2].message
    assert results[3].success is True


def test_stop_is_only_checked_between_instances():
    run_one, order = _runner()
    stop = {"now": False}

    def run_and_request_stop(ld, plan, log):
        stop["now"] = True  # user presses Stop while instance 0 is running
        return run_one(ld, plan, log)

    results = run_many(None, _plans(0, 1, 2), lambda _: None,
                       should_stop=lambda: stop["now"], run_one=run_and_request_stop)
    assert order == [0]  # instance 0 finished, the rest were skipped
    assert len(results) == 1


def test_progress_reported_after_each_instance():
    run_one, _ = _runner()
    seen = []
    run_many(None, _plans(4, 7), lambda _: None, run_one=run_one,
             on_progress=lambda done, total: seen.append((done, total)))
    assert seen == [(1, 2), (2, 2)]


def test_summarize():
    ok, bad = ResetResult(True, "ok"), ResetResult(False, "x")
    assert summarize([(0, ok), (1, ok)], 2).success is True
    s = summarize([(0, ok), (3, bad)], 3)
    assert s.success is False
    assert "1/3" in s.message and "#3" in s.message and "ข้าม 1" in s.message


def test_file_only_removes_only_tsoc_setting_even_with_reset_options():
    from reset_ld.ldconsole import CommandResult, Instance
    from reset_ld.reset import SETTING_FILE

    class Backend:
        def list_instances(self):
            return [Instance(2, 'TSM-2', True)]

        def adb(self, index, command):
            assert (index, command) == (2, f'shell rm {SETTING_FILE}')
            return CommandResult(0, '', '')

    plan = ResetPlan(index=2, fields=['imei'], pm_clear=True, package='com.x',
                     mode='setting_file', close_when_done=True)
    assert dict(run_many(Backend(), [plan], lambda _: None))[2].success


def test_four_files_only_targets_tsoc_and_stops_on_permission_failure():
    from reset_ld.ldconsole import CommandResult, Instance
    from reset_ld.reset import TSOC_FILES

    class Backend:  # LDPlayer-style: adb shell is already root
        def list_instances(self):
            return [Instance(2, 'TSM-2', True)]

        def adb(self, index, command):
            assert index == 2
            if command == 'shell id':
                return CommandResult(0, 'uid=0(root)', '')
            if command.startswith('shell if [ -e '):
                return CommandResult(0, 'ABSENT', '')
            calls.append(command)
            if len(calls) == fail_at:
                return CommandResult(1, '', 'Permission denied')
            return CommandResult(0, '', '')

    plan = ResetPlan(index=2, fields=[], pm_clear=True, package='ignored',
                     mode='four_files', close_when_done=True)
    expected = ['shell am force-stop com.playpark.tsoc'] + [f'shell rm -f {p}' for p in TSOC_FILES]
    assert len(TSOC_FILES) == 4
    for fail_at in (None, 3):
        calls = []
        result = dict(run_many(Backend(), [plan], lambda _: None))[2]
        assert result.success == (fail_at is None)
        assert calls == expected[:fail_at]
