from pathlib import Path

import pytest

from reset_ld import config
from reset_ld.config import Config


def test_defaults():
    cfg = Config()
    assert cfg.boot_timeout == 60
    assert cfg.pm_clear is False
    assert set(cfg.fields) == set(config.ALL_FIELDS)


def test_save_then_load_roundtrip(tmp_path):
    p = tmp_path / "config.json"
    cfg = Config(ldconsole_path=r"D:\x\ldconsole.exe", package="com.playpark.tsoc",
                 boot_timeout=90, fields=["imei", "device"], pm_clear=True,
                 selected_instances=[0, 2, 5])
    config.save(cfg, p)
    loaded = config.load(p)
    assert loaded == cfg


def test_load_missing_returns_defaults(tmp_path):
    loaded = config.load(tmp_path / "nope.json")
    assert loaded == Config()


def test_load_corrupt_returns_defaults(tmp_path):
    p = tmp_path / "config.json"
    p.write_text("{ not json", encoding="utf-8")
    assert config.load(p) == Config()


def test_load_non_object_json_returns_defaults(tmp_path):
    p = tmp_path / "config.json"
    p.write_text("42", encoding="utf-8")
    assert config.load(p) == Config()


def test_find_ldconsole_does_not_raise_on_non_string_registry_value(monkeypatch):
    winreg = pytest.importorskip("winreg")

    class FakeKey:
        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

    monkeypatch.setattr(winreg, "OpenKey", lambda root, key: FakeKey())
    # REG_DWORD-style value: not a string, so Path(install_dir) would raise TypeError
    monkeypatch.setattr(winreg, "QueryValueEx", lambda handle, name: (123, 4))

    result = config.find_ldconsole()
    assert result is None or isinstance(result, str)


def test_mumu_paths_roundtrip_and_macos_config_location(tmp_path, monkeypatch):
    monkeypatch.setattr(config.sys, 'platform', 'darwin')
    monkeypatch.setenv('APPDATA', '/windows/settings')
    monkeypatch.setattr(Path, 'home', lambda: tmp_path)
    assert config.config_path() == tmp_path / 'Library/Application Support/reset-ld/config.json'
    cfg = Config(mumutool_path='/Applications/MuMuPlayer Pro.app/Contents/MacOS/mumutool', mumu_adb_path='/tools/adb')
    config.save(cfg)
    assert config.load() == cfg
