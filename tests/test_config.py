from pathlib import Path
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
                 boot_timeout=90, fields=["imei", "device"], pm_clear=True)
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
