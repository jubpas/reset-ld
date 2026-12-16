import json
import re

import pytest

from reset_ld.ldconsole import CommandResult
from reset_ld.mumu import MuMuConsole, parse_info, find_mumutool


def test_parse_info_and_reject_unknown_state():
    rows = parse_info('[{"index":2,"name":"test","isRunning":true,"adbPort":16384}]')
    assert rows == [{'index': 2, 'name': 'test', 'running': True, 'adb_port': 16384}]
    assert parse_info('[]') == []
    for value in ['not json', '{}', '[{"index":0,"name":"x"}]']:
        with pytest.raises(ValueError):
            parse_info(value)


def test_commands_and_root_identity_translation():
    calls = []
    m = MuMuConsole('/Applications/MuMu Player.app/Contents/MacOS/mumutool', '/tools/adb',
                    runner=lambda a: calls.append(a) or CommandResult(0, '', ''))
    assert m.launch(2).ok
    assert m.quit(2).ok
    assert m.modify(['--index', '2', '--root', '1', '--imei', 'auto', '--manufacturer', 'google', '--model', 'Pixel 6']).ok
    assert calls[0][1:] == ['open', '2']
    assert calls[1][1:] == ['close', '2']
    settings = json.loads(calls[2][-1])
    assert settings['vmRootEnable'] is True
    assert settings['phonePropBrand'] == 'google'
    assert settings['phonePropModel'] == 'Pixel 6'
    assert len(settings['phonePropIMEI']) == 15
    before = len(calls)
    assert not m.modify(['--index', '2', '--imsi', 'auto']).ok
    assert len(calls) == before


def test_adb_uses_reported_port_and_preserves_shell_quoting():
    calls = []
    def runner(a):
        calls.append(a)
        if a[1:3] == ['info', 'all']:
            return CommandResult(0, '[{"index":2,"name":"test","isRunning":true,"adbPort":17777}]', '')
        return CommandResult(0, 'uid=0', '')
    m = MuMuConsole('/mumutool', '/adb', runner=runner)
    assert m.adb(2, "shell su -c 'rm -f /data/a'").ok
    assert calls[-2] == ['/adb', 'connect', '127.0.0.1:17777']
    assert calls[-1] == ['/adb', '-s', '127.0.0.1:17777', 'shell', "su -c 'rm -f /data/a'"]


def test_missing_endpoint_and_command_error_are_failures():
    m = MuMuConsole('/mumutool', '/adb', runner=lambda a: CommandResult(0, '[{"index":2,"name":"test","isRunning":false}]', ''))
    assert not m.getprop(2, 'sys.boot_completed').ok
    broken = MuMuConsole('/mumutool', '/adb', runner=lambda a: CommandResult(0, 'Error: server unavailable', ''))
    assert not broken.launch(0).ok
    with pytest.raises(RuntimeError):
        broken.list_instances()


def test_discovery_with_spaces(tmp_path):
    tool = tmp_path / 'MuMuPlayer Pro.app/Contents/MacOS/mumutool'
    tool.parent.mkdir(parents=True)
    tool.touch()
    assert find_mumutool([tmp_path]) == str(tool)


def test_active_adb_port_takes_precedence_over_configured_port():
    rows = parse_info('[{"vmIndex":2,"vmName":"test","isRunning":true,"adbPort":16384,"currentUsingAdbPort":17777}]')
    assert rows[0]['adb_port'] == 17777


def test_native_mumu_results_with_running_and_stopped_instances():
    # Shape captured from MuMuPlayer Pro 1.10.4 on the user's Mac.
    output = json.dumps({'results': [
        {'index': 0, 'name': 'Game LAB', 'state': 'running', 'adb_port': 26624,
         'pid': 17042, 'state_detail': {'enableScreen': True}},
        {'index': 1, 'name': 'TSM-1', 'state': 'running', 'adb_port': 26656},
        *[{'index': i, 'name': f'TSM-{i}', 'state': 'stopped'} for i in range(2, 6)],
    ]})
    rows = parse_info(output)
    assert [r['index'] for r in rows] == list(range(6))
    assert [r['running'] for r in rows] == [True, True, False, False, False, False]
    assert [r['adb_port'] for r in rows] == [26624, 26656, None, None, None, None]


def test_native_mumu_unknown_state_is_not_treated_as_stopped():
    with pytest.raises(ValueError, match='unknown device state'):
        parse_info('{"results":[{"index":0,"name":"test","state":"unexpected"}]}')


def test_nested_result_with_metadata_and_unrelated_data():
    record = {'index': 0, 'name': 'Game LAB', 'state': 'running', 'adb_port': 26624}
    output = {'response': {'data': None, 'results': [record]}, 'version': 1}
    assert parse_info(json.dumps(output))[0]['adb_port'] == 26624
    with pytest.raises(ValueError):
        parse_info(json.dumps({'a': {'results': [record]}, 'b': {'results': []}}))


def test_android_id_uses_documented_simulation_props():
    calls = []
    m = MuMuConsole('/mumutool', '/adb', runner=lambda a: calls.append(a) or CommandResult(0, '', ''))
    assert m.modify(['--index', '1', '--androidid', 'auto']).ok
    props = json.loads(calls[-1][-1])['simulationProps']
    assert re.fullmatch(r'android_id=[0-9a-f]{16}', props)
    assert m.modify(['--index', '1', '--androidid', '0123456789ABCDEF']).ok
    assert json.loads(calls[-1][-1]) == {'simulationProps': 'android_id=0123456789abcdef'}
    before = len(calls)
    assert not m.modify(['--index', '1', '--androidid', 'not-hex']).ok
    assert len(calls) == before


def test_model_sets_both_documented_model_keys():
    calls = []
    m = MuMuConsole('/mumutool', '/adb', runner=lambda a: calls.append(a) or CommandResult(0, '', ''))
    assert m.modify(['--index', '0', '--manufacturer', 'samsung', '--model', 'SM-G991B']).ok
    settings = json.loads(calls[-1][-1])
    assert settings == {'phonePropBrand': 'samsung', 'phonePropMiit': 'SM-G991B', 'phonePropModel': 'SM-G991B'}


def test_identity_plan_for_all_supported_fields_is_accepted():
    from reset_ld.mumu import SUPPORTED_FIELDS
    from reset_ld.reset import ResetPlan, build_modify_args
    calls = []
    m = MuMuConsole('/mumutool', '/adb', runner=lambda a: calls.append(a) or CommandResult(0, '', ''))
    plan = ResetPlan(index=3, fields=sorted(SUPPORTED_FIELDS), pm_clear=False, package='')
    assert m.modify(build_modify_args(plan)).ok
    assert set(json.loads(calls[-1][-1])) == {'phonePropIMEI', 'macAddress', 'simulationProps',
                                              'phonePropBrand', 'phonePropMiit', 'phonePropModel'}


@pytest.mark.parametrize('field', ['--imsi', '--simserial', '--pnumber'])
def test_fields_without_mumu_config_key_are_rejected(field):
    m = MuMuConsole('/mumutool', '/adb', runner=lambda a: pytest.fail('must not call mumutool'))
    result = m.modify(['--index', '0', field, 'auto'])
    assert not result.ok and field in result.stderr


def test_mixed_supported_and_unsupported_request_makes_no_call():
    m = MuMuConsole('/mumutool', '/adb', runner=lambda a: pytest.fail('must not call mumutool'))
    assert not m.modify(['--index', '0', '--imei', 'auto', '--imsi', 'auto']).ok
    assert not m.modify(['--index', '-1', '--imei', 'auto']).ok
    assert not m.modify(['--index', '0', '--androidid', '0' * 16]).ok
