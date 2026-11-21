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
