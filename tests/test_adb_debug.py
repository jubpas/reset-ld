import json

from reset_ld.ldconsole import ADB_DEBUG_KEY, LDConsole


def _ld(tmp_path):
    (tmp_path / "vms" / "config").mkdir(parents=True)
    return LDConsole(str(tmp_path / "ldconsole.exe"), runner=lambda argv: None)


def test_enables_adb_debug_and_keeps_other_settings(tmp_path):
    ld = _ld(tmp_path)
    cfg = ld.instance_config_path(3)
    cfg.write_text(json.dumps({"propertySettings.phoneIMEI": "123",
                               "statusSettings.playerName": "ฟาร์ม-3",
                               "basicSettings.rootMode": False}), encoding="utf-8")
    assert ld.enable_adb_debug(3) is True
    data = json.loads(cfg.read_text(encoding="utf-8"))
    assert data[ADB_DEBUG_KEY] == 1
    assert data["propertySettings.phoneIMEI"] == "123"
    assert data["statusSettings.playerName"] == "ฟาร์ม-3"  # non-ASCII names survive
    assert data["basicSettings.rootMode"] is False


def test_already_enabled_leaves_file_untouched(tmp_path):
    ld = _ld(tmp_path)
    cfg = ld.instance_config_path(0)
    original = json.dumps({ADB_DEBUG_KEY: 1, "x": 2})
    cfg.write_text(original, encoding="utf-8")
    assert ld.enable_adb_debug(0) is False
    assert cfg.read_text(encoding="utf-8") == original


def test_turns_off_value_on(tmp_path):
    ld = _ld(tmp_path)
    cfg = ld.instance_config_path(1)
    cfg.write_text(json.dumps({ADB_DEBUG_KEY: 0}), encoding="utf-8")
    assert ld.enable_adb_debug(1) is True
    assert json.loads(cfg.read_text(encoding="utf-8"))[ADB_DEBUG_KEY] == 1


def test_missing_config_is_created(tmp_path):
    ld = _ld(tmp_path)
    assert ld.enable_adb_debug(7) is True
    assert json.loads(ld.instance_config_path(7).read_text(encoding="utf-8")) == {ADB_DEBUG_KEY: 1}


def test_handles_utf8_bom(tmp_path):
    ld = _ld(tmp_path)
    cfg = ld.instance_config_path(2)
    cfg.write_bytes(b"\xef\xbb\xbf" + json.dumps({"a": 1}).encode())
    assert ld.enable_adb_debug(2) is True
    assert json.loads(cfg.read_text(encoding="utf-8-sig"))[ADB_DEBUG_KEY] == 1
