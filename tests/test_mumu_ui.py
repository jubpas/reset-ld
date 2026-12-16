import os
import sys

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
import pytest
pytest.importorskip('PySide6')
from PySide6.QtWidgets import QApplication
import shiboken6
from reset_ld import config
from reset_ld.ui import main_window
from reset_ld.ui.settings_dialog import SettingsDialog


@pytest.fixture(scope="session")
def app():
    return QApplication.instance() or QApplication([])


def test_mac_selects_mumu_and_filters_unsupported_fields(app, monkeypatch):
    cfg = config.Config(ldconsole_path='C:\\LDPlayer\\ldconsole.exe', mumutool_path='/mumutool', mumu_adb_path='/adb')
    monkeypatch.setattr(sys, 'platform', 'darwin')
    monkeypatch.setattr(config, 'load', lambda: cfg)
    monkeypatch.setattr(main_window.MainWindow, 'refresh_instances', lambda self: None)
    window = main_window.MainWindow()
    assert window.windowTitle() == 'Reset MuMuPlayer Guest'
    backend = window._ldconsole()
    assert backend.__class__.__name__ == 'MuMuConsole'
    assert backend.exe_path == '/mumutool'
    assert set(window._collect_fields()) == {'imei', 'androidid', 'mac', 'device'}
    assert window.field_checks['androidid'].isEnabled()
    assert 'MuMu' in window.field_checks['pnumber'].toolTip()
    assert not window.field_checks['imsi'].isEnabled()
    assert window.cfg.ldconsole_path == 'C:\\LDPlayer\\ldconsole.exe'
    window.close()
    shiboken6.delete(window)


def test_mumu_settings_has_separate_adb_path(app):
    dialog = SettingsDialog('/mumutool', 60, [], mumu=True, adb_path='/custom/adb')
    assert dialog.get_adb_path() == '/custom/adb'
    assert dialog.get_values()[0] == '/mumutool'
    shiboken6.delete(dialog)


def test_click_instance_row_and_indicator(app, monkeypatch):
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtTest import QTest
    from reset_ld.ldconsole import Instance

    monkeypatch.setattr(config, 'load', lambda: config.Config(ldconsole_path='test'))
    monkeypatch.setattr(main_window.MainWindow, '_ldconsole', lambda self: self)
    monkeypatch.setattr(main_window.MainWindow, 'list_instances',
                        lambda self: [Instance(2, 'TSM-2', False)], raising=False)
    window = main_window.MainWindow()
    try:
        window.show()
        app.processEvents()
        view = window.instance_list
        rect = view.visualItemRect(view.item(0))
        QTest.mouseClick(view.viewport(), Qt.LeftButton, pos=rect.center())
        assert window._checked_indices() == [2]
        assert '1 instance' in window.reset_btn.text()
        QTest.mouseClick(view.viewport(), Qt.LeftButton, pos=QPoint(rect.left()+8, rect.center().y()))
        assert window._checked_indices() == []
    finally:
        shiboken6.delete(window)
