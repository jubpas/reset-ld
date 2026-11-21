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
    shutdown_timeout: int = 30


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


def _wait_for_shutdown(ld, plan, log, sleep, monotonic) -> None:
    """Best-effort wait until the instance has stopped; never raises."""
    log("Waiting for instance to stop ...")
    deadline = monotonic() + plan.shutdown_timeout
    while True:
        try:
            instances = ld.list_instances()
        except Exception as exc:  # best-effort
            log(f"Warning: could not check instance state ({exc}); continuing.")
            return
        if not any(i.index == plan.index and i.running for i in instances):
            log("Instance stopped.")
            return
        if monotonic() >= deadline:
            log("Warning: instance did not stop in time; continuing anyway.")
            return
        sleep(plan.poll_interval)


def run_reset(ld, plan: "ResetPlan", log: Callable[[str], None], *,
              sleep: Callable[[float], None] = time.sleep,
              monotonic: Callable[[], float] = time.monotonic,
              rng=None) -> ResetResult:
    log(f"Stopping instance {plan.index} ...")
    ld.quit(plan.index)
    _wait_for_shutdown(ld, plan, log, sleep, monotonic)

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
