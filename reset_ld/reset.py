"""Orchestrates the guest-reset flow. No Qt dependency."""
from __future__ import annotations

import time
import re
from dataclasses import dataclass, field, replace
from typing import Callable

from . import identity

# Identity fields that ldconsole can randomize itself via `auto`.
_AUTO_FIELDS = ["imei", "imsi", "simserial", "androidid", "mac"]

# App-private / external files that cache a game's guest identity. Deleting
# these with root (game closed) makes the app regenerate a fresh device id and
# register a new guest on next login. `{pkg}` is replaced with the package name.
# Defaults target the QuickGame SDK layout used by com.playpark.tsoc (TSOC).
DEFAULT_WIPE_PATHS: list[str] = [
    "/data/data/{pkg}/shared_prefs/qk_sdk.xml",
    "/data/data/{pkg}/shared_prefs/qg_Users.xml",
    "/data/data/{pkg}/shared_prefs/gs_common_prefs.xml",
    "/sdcard/Android/data/{pkg}/files/Setting.txt",
]


@dataclass
class ResetPlan:
    index: int
    fields: list[str]
    pm_clear: bool
    package: str
    boot_timeout: int = 60
    poll_interval: float = 2.0
    shutdown_timeout: int = 30
    # "identity" = randomize device identity (no root);
    # "root_wipe" = toggle root, delete the guest-id cache files, toggle root off.
    mode: str = "identity"
    wipe_paths: list[str] = field(default_factory=list)
    # Leave the instance stopped when done instead of relaunching it, so a
    # multi-instance batch only ever has one emulator running (saves RAM).
    close_when_done: bool = False


@dataclass
class ResetResult:
    success: bool
    message: str


def _identity_args(plan: "ResetPlan", rng=None) -> list[str]:
    args: list[str] = []
    for key in _AUTO_FIELDS:
        if key in plan.fields:
            args += [f"--{key}", "auto"]
    if "device" in plan.fields:
        manufacturer, model = identity.random_device(rng)
        args += ["--manufacturer", manufacturer, "--model", model]
    if "pnumber" in plan.fields:
        args += ["--pnumber", identity.random_phone_number(rng)]
    return args


def build_modify_args(plan: "ResetPlan", rng=None) -> list[str]:
    return ["--index", str(plan.index)] + _identity_args(plan, rng)


def _wait_for_boot(ld, plan, log, sleep, monotonic) -> bool:
    deadline = monotonic() + plan.boot_timeout
    adb_restarted = False
    while monotonic() < deadline:
        result = ld.getprop(plan.index, "sys.boot_completed")
        if result.ok and result.stdout.strip() == "1":
            return True
        # A hung getprop (timeout) usually means a stale adb server lost its
        # link to the restarted emulator; restarting adb once recovers it.
        if "timed out" in result.stderr and not adb_restarted:
            log("adb not responding — restarting adb server ...")
            ld.restart_adb()
            adb_restarted = True
            continue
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
            if getattr(ld, "strict_shutdown", False):
                raise RuntimeError(f"Cannot verify MuMu shutdown: {exc}") from exc
            log(f"Warning: could not check instance state ({exc}); continuing.")
            return
        if not any(i.index == plan.index and i.running for i in instances):
            log("Instance stopped.")
            return
        if monotonic() >= deadline:
            if getattr(ld, "strict_shutdown", False):
                raise RuntimeError("MuMu shutdown timed out; refusing to change a running instance")
            log("Warning: instance did not stop in time; continuing anyway.")
            return
        sleep(plan.poll_interval)


def _ensure_adb_debug(ld, plan, log) -> ResetResult | None:
    """Turn on ADB debugging (instance must be stopped). Returns a failure
    result if it could not be done, else None."""
    enable = getattr(ld, "enable_adb_debug", None)
    if enable is None:
        return None
    try:
        if enable(plan.index):
            log("Enabled ADB debugging for this instance.")
    except Exception as exc:
        msg = f"เปิด ADB debugging ไม่ได้ ({exc}) — check your emulator's developer settings"
        log(msg)
        return ResetResult(False, msg)
    return None


def run_reset(ld, plan: "ResetPlan", log: Callable[[str], None], *,
              sleep: Callable[[float], None] = time.sleep,
              monotonic: Callable[[], float] = time.monotonic,
              rng=None) -> ResetResult:
    log(f"Stopping instance {plan.index} ...")
    stopped = ld.quit(plan.index)
    if not stopped.ok:
        return ResetResult(False, f"close failed: {stopped.stderr or stopped.stdout}")
    _wait_for_shutdown(ld, plan, log, sleep, monotonic)
    if (failed := _ensure_adb_debug(ld, plan, log)) is not None:
        return failed

    modify_args = build_modify_args(plan, rng)
    log(f"Randomizing identity: {' '.join(modify_args)}")
    mod = ld.modify(modify_args)
    if not mod.ok:
        msg = f"modify failed: {mod.stderr or mod.stdout}"
        log(msg)
        return ResetResult(False, msg)

    if plan.close_when_done and not plan.pm_clear:
        # identity is applied by modify alone; no need to boot just to close again
        log("Leaving instance stopped (save RAM).")
        return ResetResult(True, "Reset complete (instance ปิดไว้)")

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

    result = ResetResult(True, "Reset complete.")
    if plan.pm_clear:
        if not plan.package.strip():
            msg = "pm clear enabled but no package name given"
            log(msg)
            result = ResetResult(False, msg)
        else:
            log(f"Clearing app data: {plan.package}")
            cleared = ld.adb(plan.index, f"shell pm clear {plan.package}")
            if not cleared.ok or "Success" not in cleared.stdout:
                log(f"pm clear warning: {cleared.stderr or cleared.stdout}")
                result = ResetResult(True, "Reset done; pm clear may have failed (see log)")

    if plan.close_when_done:
        _close(ld, plan, log, sleep, monotonic)
    return result


def _close(ld, plan, log, sleep, monotonic) -> None:
    """Stop the instance and wait until it is down, so its RAM is freed
    before the next instance in a batch boots."""
    log(f"Closing instance {plan.index} (save RAM) ...")
    stopped = ld.quit(plan.index)
    if not stopped.ok:
        raise RuntimeError(f"close failed: {stopped.stderr or stopped.stdout}")
    _wait_for_shutdown(ld, plan, log, sleep, monotonic)


def _su(ld, index: int, command: str):
    """Run a shell command as root through ldconsole's adb bridge."""
    return ld.adb(index, f"shell su -c '{command}'")


_ROOT_UID = re.compile(r"\buid=0\(")


def _root_runner(ld, index: int):
    """Return a function that runs a shell command as root, or None.

    LDPlayer's adb shell is already root. MuMu's is not, so it needs `su`,
    which exists only while the instance's root setting is on. Raises
    RuntimeError if adb itself does not answer, so a flaky probe never
    triggers a root toggle.
    """
    shell = ld.adb(index, "shell id")
    if not (shell.ok and "uid=" in shell.stdout):
        raise RuntimeError(f"adb shell ไม่ตอบ: {shell.stderr or shell.stdout or f'exit {shell.returncode}'}")
    if _ROOT_UID.search(shell.stdout):
        return lambda command: ld.adb(index, f"shell {command}")
    su = ld.adb(index, "shell su -c id")
    if su.ok and _ROOT_UID.search(su.stdout):
        return lambda command: _su(ld, index, command)
    return None


def _delete_and_verify(run, pkg: str, paths: list[str], log) -> "ResetResult | None":
    """Force-stop `pkg`, delete `paths`, and confirm each one is gone.

    `rm -f` can exit 0 without deleting anything (e.g. no permission), so the
    result is checked with `test -e` instead of trusting rm. Returns a failed
    ResetResult, or None when every file is gone.
    """
    log(f"Force-stopping {pkg} ...")
    stopped = run(f"am force-stop {pkg}")
    if not stopped.ok:
        return ResetResult(False, f"force-stop failed: {stopped.stderr or stopped.stdout}")
    for path in paths:
        log(f"Deleting {path}")
        deleted = run(f"rm -f {path}")
        if not deleted.ok:
            return ResetResult(False, f"delete failed ({path}): {deleted.stderr or deleted.stdout}")
        # Positive marker: ABSENT is printed only if this whole test runs in
        # the device shell (a lost quote becomes a syntax error, not a pass).
        check = run(f"if [ -e {path} ]; then echo PRESENT; else echo ABSENT; fi")
        if not (check.ok and check.stdout.split() == ["ABSENT"]):
            return ResetResult(False, f"ลบไม่สำเร็จ — ไฟล์ยังอยู่: {path}")
    return None


def run_root_wipe(ld, plan: "ResetPlan", log: Callable[[str], None], *,
                  sleep: Callable[[float], None] = time.sleep,
                  monotonic: Callable[[], float] = time.monotonic,
                  rng=None) -> ResetResult:
    """Reset the guest by deleting the game's cached identity files.

    Flow: stop -> enable root (+ optional identity) -> launch -> verify root ->
    force-stop app + delete cache files -> stop -> disable root -> launch.
    The game must be launched with root OFF (many games refuse to run rooted),
    so this always leaves the instance with root disabled.
    """
    pkg = plan.package.strip()
    if not pkg:
        msg = "root wipe needs a package name"
        log(msg)
        return ResetResult(False, msg)
    templates = plan.wipe_paths or DEFAULT_WIPE_PATHS
    paths = [t.format(pkg=pkg) for t in templates]
    if not paths:
        msg = "no files configured to wipe"
        log(msg)
        return ResetResult(False, msg)

    # 1. stop
    log(f"Stopping instance {plan.index} ...")
    stopped = ld.quit(plan.index)
    if not stopped.ok:
        return ResetResult(False, f"close failed: {stopped.stderr or stopped.stdout}")
    _wait_for_shutdown(ld, plan, log, sleep, monotonic)
    # adb must be able to see the instance for every step below
    if (failed := _ensure_adb_debug(ld, plan, log)) is not None:
        return failed

    # 2. enable root (optionally randomize identity in the same modify call)
    log("Enabling root ...")
    modify_args = ["--index", str(plan.index), "--root", "1"] + _identity_args(plan, rng)
    rooted_mod = ld.modify(modify_args)
    if not rooted_mod.ok:
        msg = f"enable root failed: {rooted_mod.stderr or rooted_mod.stdout}"
        log(msg)
        return ResetResult(False, msg)

    # 3. launch + wait for boot (root phase)
    log(f"Launching instance {plan.index} (root on) ...")
    launched = ld.launch(plan.index)
    if not launched.ok:
        msg = f"launch failed: {launched.stderr or launched.stdout}"
        log(msg)
        return ResetResult(False, msg)
    if not _wait_for_boot(ld, plan, log, sleep, monotonic):
        msg = "boot timeout (root phase)"
        log(msg)
        return ResetResult(False, msg)

    # 4. verify root is actually available
    log("Checking root access — if the emulator asks for Superuser access, choose Allow.")
    checked = ld.adb(plan.index, "shell su -c id")
    if not (checked.ok and "uid=0" in checked.stdout):
        detail = checked.stderr.strip() or checked.stdout.strip() or "no output"
        msg = f"root check failed (exit {checked.returncode}): {detail}"
        if not checked.stdout.strip() and not checked.stderr.strip():
            # Probe before cleanup closes this instance and changes its root setting.
            shell = ld.adb(plan.index, "shell id")
            if not shell.ok:
                reason = shell.stderr.strip() or shell.stdout.strip() or f"exit {shell.returncode}"
                msg += f"; ADB shell id failed: {reason}"
            else:
                location = ld.adb(plan.index, "shell command -v su")
                msg += f"; ADB shell: {shell.stdout.strip() or 'no output'}"
                if location.ok and location.stdout.strip():
                    msg += f"; su found at {location.stdout.strip()}"
                else:
                    msg += f"; su lookup returned exit {location.returncode}"
                    reason = location.stderr.strip() or location.stdout.strip()
                    if reason:
                        msg += f": {reason}"
        log(msg)
        return ResetResult(False, msg)

    # 5. force-stop the app, then delete the cached guest-identity files
    failed = _delete_and_verify(lambda c: _su(ld, plan.index, c), pkg, paths, log)
    if failed is not None:
        log(failed.message)
        return failed

    # 6. stop so the root toggle can take effect cleanly
    log("Stopping instance to disable root ...")
    stopped = ld.quit(plan.index)
    if not stopped.ok:
        return ResetResult(False, f"close failed: {stopped.stderr or stopped.stdout}")
    _wait_for_shutdown(ld, plan, log, sleep, monotonic)

    # 7. disable root (game-safe)
    log("Disabling root ...")
    unroot = ld.modify(["--index", str(plan.index), "--root", "0"])
    if not unroot.ok:
        msg = f"disable root failed: {unroot.stderr or unroot.stdout}"
        log(msg)
        return ResetResult(False, msg)

    if plan.close_when_done:
        # root-off is applied by modify while stopped; skip the final boot so
        # the next instance in a batch gets the RAM.
        log("Leaving instance stopped (root off, save RAM).")
        return ResetResult(True, "ล้าง guest เรียบร้อย (instance ปิดไว้) — "
                                 "เปิด instance + เกม แล้ว login ใหม่เพื่อรับ guest ใหม่")

    # 8. launch + wait for boot (final, root off)
    log(f"Launching instance {plan.index} (root off) ...")
    relaunched = ld.launch(plan.index)
    if not relaunched.ok:
        msg = f"relaunch failed: {relaunched.stderr or relaunched.stdout}"
        log(msg)
        return ResetResult(False, msg)
    if not _wait_for_boot(ld, plan, log, sleep, monotonic):
        msg = "boot timeout (final phase)"
        log(msg)
        return ResetResult(False, msg)

    return ResetResult(True, "ล้าง guest เรียบร้อย — เปิดเกมแล้ว login ใหม่เพื่อรับ guest ใหม่")


TSOC_PKG = "com.playpark.tsoc"
TSOC_FILES = tuple(path.format(pkg=TSOC_PKG) for path in DEFAULT_WIPE_PATHS)
FILE_MODES = {"setting_file", "four_files"}
SETTING_FILE = "/sdcard/Android/data/com.playpark.tsoc/files/Setting.txt"


def delete_setting_file(ld, plan, log):
    if not any(i.index == plan.index and i.running for i in ld.list_instances()):
        return ResetResult(False, "เปิด instance ก่อนลบ Setting.txt")
    log(f"Deleting {SETTING_FILE}")
    result = ld.adb(plan.index, f"shell rm {SETTING_FILE}")
    if not result.ok:
        return ResetResult(False, result.stderr or result.stdout or f"rm exit {result.returncode}")
    return ResetResult(True, "ลบ Setting.txt แล้ว")


def delete_four_files(ld, plan, log, *, sleep=time.sleep, monotonic=time.monotonic):
    """Delete the 4 TSOC guest files from a running instance, as root.

    With a root shell (LDPlayer, or su already allowed) the files are deleted
    in place. Otherwise (MuMu with root off) root is enabled temporarily via
    the guest-wipe flow, which always turns root back off.
    """
    if not any(i.index == plan.index and i.running for i in ld.list_instances()):
        return ResetResult(False, "เปิด instance ก่อนลบไฟล์")
    try:
        run = _root_runner(ld, plan.index)
    except RuntimeError as exc:
        return ResetResult(False, str(exc))
    if run is None:
        log("adb shell ไม่มีสิทธิ์ root — เปิด root ชั่วคราวเพื่อลบไฟล์ แล้วปิด root ให้")
        root_plan = replace(plan, mode="root_wipe", package=TSOC_PKG, fields=[], pm_clear=False,
                            wipe_paths=list(DEFAULT_WIPE_PATHS), close_when_done=False)
        try:
            result = run_root_wipe(ld, root_plan, log, sleep=sleep, monotonic=monotonic)
        except Exception as exc:  # run_many skips cleanup for file modes: root must go off here
            result = ResetResult(False, f"เกิดข้อผิดพลาด: {exc}")
        if not result.success:
            cleanup_error = _cleanup_failed(ld, root_plan, log, sleep=sleep, monotonic=monotonic)
            if cleanup_error:
                return ResetResult(False, result.message + "; ROOT CLEANUP FAILED: " + cleanup_error)
            return result
        return ResetResult(True, "ลบครบ 4 ไฟล์แล้ว (ตรวจแล้วว่าไม่มีไฟล์เหลือ, ปิด root แล้ว)")
    failed = _delete_and_verify(run, TSOC_PKG, list(TSOC_FILES), log)
    return failed or ResetResult(True, "ลบครบ 4 ไฟล์แล้ว (ตรวจแล้วว่าไม่มีไฟล์เหลือ)")


def run_many(ld, plans: list["ResetPlan"], log: Callable[[str], None], *,
             should_stop: Callable[[], bool] = lambda: False,
             on_progress: Callable[[int, int], None] = lambda done, total: None,
             run_one: Callable | None = None) -> list[tuple[int, ResetResult]]:
    """Reset several instances one after another.

    Sequential on purpose: instances share one adb server (which the boot wait
    may restart) and booting many emulators at once overloads the PC. A failure
    on one instance does not stop the rest. `should_stop` is checked only
    *between* instances, so a run is never cut off mid-way (e.g. with root on).
    """
    results: list[tuple[int, ResetResult]] = []
    total = len(plans)
    for n, plan in enumerate(plans, 1):
        if should_stop():
            log(f"หยุดแล้ว — ข้าม {total - n + 1} instance ที่เหลือ")
            break
        log(f"===== [{n}/{total}] instance {plan.index} =====")
        prefix = f"[#{plan.index}] "
        runner = run_one or {"four_files": delete_four_files, "setting_file": delete_setting_file, "root_wipe": run_root_wipe, "identity": run_reset}[plan.mode]
        try:
            result = runner(ld, plan, lambda m, p=prefix: log(p + m))
        except Exception as exc:  # one broken instance must not stop the batch
            result = ResetResult(False, f"เกิดข้อผิดพลาด: {exc}")
        if not result.success and ld is not None and plan.mode not in FILE_MODES and (plan.close_when_done or plan.mode == "root_wipe"):
            cleanup_error = _cleanup_failed(ld, plan, lambda m, p=prefix: log(p + m))
            if cleanup_error:
                result = ResetResult(False, result.message + "; ROOT CLEANUP FAILED: " + cleanup_error)
        log(f"{prefix}{'✔' if result.success else '✘'} {result.message}")
        results.append((plan.index, result))
        on_progress(n, total)
    return results


def _cleanup_failed(ld, plan, log, *, sleep=time.sleep, monotonic=time.monotonic) -> str | None:
    """After a failed reset: close the instance (free RAM for the next one) and,
    in root mode, make sure root is not left on. Best-effort, never raises."""
    errors = []
    try:
        _close(ld, plan, log, sleep, monotonic)
    except Exception as exc:
        errors.append(str(exc))
    if plan.mode == "root_wipe":
        try:
            log("Making sure root is off ...")
            result = ld.modify(["--index", str(plan.index), "--root", "0"])
            if not result.ok:
                errors.append(result.stderr or result.stdout or "disable root failed")
        except Exception as exc:
            errors.append(str(exc))
    if errors:
        message = "; ".join(errors)
        log(f"Warning: cleanup failed ({message})")
        return message
    return None


def summarize(results: list[tuple[int, ResetResult]], total: int) -> ResetResult:
    """One overall result for a batch: success only if every instance succeeded."""
    failed = [i for i, r in results if not r.success]
    skipped = total - len(results)
    msg = f"สรุป: สำเร็จ {len(results) - len(failed)}/{total}"
    if failed:
        msg += " · ล้มเหลว: " + ", ".join(f"#{i}" for i in failed)
    if skipped:
        msg += f" · ข้าม {skipped}"
    return ResetResult(not failed and not skipped, msg)
