"""Persistent settings for reset-ld (JSON under %APPDATA%)."""
from __future__ import annotations

import json
import os
import sys
from dataclasses import dataclass, field, asdict
from pathlib import Path

ALL_FIELDS: list[str] = ["imei", "imsi", "simserial", "androidid", "mac", "device", "pnumber"]

# Files deleted in "root wipe" mode; `{pkg}` is replaced with the package name.
# Default set targets the QuickGame SDK layout (com.playpark.tsoc / TSOC).
DEFAULT_WIPE_PATHS: list[str] = [
    "/data/data/{pkg}/shared_prefs/qk_sdk.xml",
    "/data/data/{pkg}/shared_prefs/qg_Users.xml",
    "/data/data/{pkg}/shared_prefs/gs_common_prefs.xml",
    "/sdcard/Android/data/{pkg}/files/Setting.txt",
]


@dataclass
class Config:
    ldconsole_path: str | None = None
    mumutool_path: str | None = None
    mumu_adb_path: str | None = None
    package: str = ""
    boot_timeout: int = 60
    fields: list[str] = field(default_factory=lambda: list(ALL_FIELDS))
    pm_clear: bool = False
    root_wipe: bool = False
    wipe_paths: list[str] = field(default_factory=lambda: list(DEFAULT_WIPE_PATHS))
    selected_instances: list[int] = field(default_factory=list)
    close_when_done: bool = True


def config_path() -> Path:
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "reset-ld" / "config.json"
    base = os.environ.get("APPDATA") or str(Path.home())
    return Path(base) / "reset-ld" / "config.json"


def load(path: Path | None = None) -> Config:
    path = path or config_path()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return Config()
    if not isinstance(data, dict):
        return Config()
    cfg = Config()
    for key in ("ldconsole_path", "mumutool_path", "mumu_adb_path", "package", "boot_timeout", "fields",
                "pm_clear", "root_wipe", "wipe_paths", "selected_instances",
                "close_when_done"):
        if key in data:
            setattr(cfg, key, data[key])
    return cfg


def save(cfg: Config, path: Path | None = None) -> None:
    path = path or config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(asdict(cfg), indent=2), encoding="utf-8")


def find_ldconsole() -> str | None:
    """Best-effort auto-detect of ldconsole.exe via registry then common dirs."""
    # 1) Registry (LDPlayer writes an InstallDir under leidian\\LDPlayer9)
    try:
        import winreg  # Windows only

        for root, key in (
            (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\leidian\LDPlayer9"),
            (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\leidian\LDPlayer9"),
            (winreg.HKEY_CURRENT_USER, r"SOFTWARE\leidian\LDPlayer9"),
        ):
            try:
                with winreg.OpenKey(root, key) as handle:
                    install_dir, _ = winreg.QueryValueEx(handle, "InstallDir")
                    exe = Path(install_dir) / "ldconsole.exe"
                    if exe.is_file():
                        return str(exe)
            except (OSError, ValueError, TypeError):
                continue
    except ImportError:
        pass

    # 2) Common install locations across drives
    candidates = []
    for drive in ("C:", "D:", "E:"):
        candidates += [
            Path(f"{drive}\\LDPlayer\\LDPlayer9\\ldconsole.exe"),
            Path(f"{drive}\\Program Files\\LDPlayer\\LDPlayer9\\ldconsole.exe"),
            Path(f"{drive}\\Program Files (x86)\\LDPlayer\\LDPlayer9\\ldconsole.exe"),
        ]
    for exe in candidates:
        if exe.is_file():
            return str(exe)
    return None
