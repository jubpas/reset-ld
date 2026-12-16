"""MuMuPlayer macOS adapter for the shared reset workflow.

Commands/config keys follow MuMu's developer documentation. Info parsing is
strict: unfamiliar output must never select an arbitrary emulator or ADB port.
"""
from __future__ import annotations

import json
import re
import secrets
from pathlib import Path

from .ldconsole import CommandResult, Instance, _default_runner, QUERY_TIMEOUT, DEFAULT_TIMEOUT

# Identity fields with a documented `mumutool config` key. MuMu has no setting
# for IMSI, SIM serial or phone number, so those stay unavailable on MuMu.
FIELD_FLAGS = {
    'imei': ('--imei',),
    'androidid': ('--androidid',),
    'mac': ('--mac',),
    'device': ('--manufacturer', '--model'),
}
SUPPORTED_FIELDS = frozenset(FIELD_FLAGS)
_ALLOWED_FLAGS = frozenset({'--root'}.union(*FIELD_FLAGS.values()))
UNSUPPORTED_REASON = 'MuMuPlayer ไม่มีการตั้งค่านี้ (mumutool config ไม่รองรับ)'


def find_mumutool(roots=None) -> str | None:
    for root in roots or [Path('/Applications'), Path.home() / 'Applications']:
        for app in ('MuMuPlayer Pro.app', 'MuMuPlayer.app'):
            tool = Path(root) / app / 'Contents/MacOS/mumutool'
            if tool.is_file():
                return str(tool)
    return None


def find_adb(tool: str) -> str | None:
    macos = Path(tool).parent
    for device in ('MuMu Android Device.app', 'MuMuEmulator.app'):
        adb = macos / device / 'Contents/MacOS/tools/adb'
        if adb.is_file():
            return str(adb)
    return None


def parse_info(output: str) -> list[dict]:
    try:
        data = json.loads(output)
        # MuMu versions can wrap the results object in response metadata.
        while isinstance(data, dict):
            if data.get('code', 0) != 0 or data.get('errcode', 0) != 0:
                raise ValueError('MuMu returned an error')
            keys = [key for key in ('results', 'devices') if isinstance(data.get(key), list)]
            if len(keys) == 1:
                data = data[keys[0]]
                break
            children = [v for v in data.values() if isinstance(v, dict)]
            if isinstance(data.get('data'), list) and not keys:
                data = data['data']
                break
            if not keys and len(children) == 1:
                data = children[0]
                continue
            raise ValueError(f'expected device list; response keys: {list(data)[:12]}')
        if not isinstance(data, list):
            raise ValueError(f'expected device list; received {type(data).__name__}')
        rows = []
        for item in data:
            index = item.get('index', item.get('vmIndex'))
            name = item.get('name', item.get('vmName'))
            running = item.get('isRunning', item.get('running'))
            if 'state' in item:
                if item['state'] not in ('running', 'stopped'):
                    raise ValueError(f"unknown device state: {item['state']!r}")
                running = item['state'] == 'running'
            port = item.get('currentUsingAdbPort', item.get('adbPort', item.get('adb_port')))
            if type(index) is not int or index < 0 or not isinstance(name, str) or type(running) is not bool:
                raise ValueError('unknown device record')
            if port is not None and (type(port) is not int or not 0 <= port <= 65535):
                raise ValueError('invalid ADB port')
            if any(row['index'] == index for row in rows):
                raise ValueError('duplicate device index')
            rows.append(dict(index=index, name=name, running=running, adb_port=port))
        return rows
    except (ValueError, TypeError, AttributeError) as exc:
        raise ValueError('Unsupported MuMu info output. Check `mumutool info all` on your Mac: ' + str(exc)) from exc


def _imei() -> str:
    digits = [secrets.randbelow(10) for _ in range(14)]
    total = sum(d if i % 2 == 0 else (d * 2 // 10 + d * 2 % 10) for i, d in enumerate(digits))
    return ''.join(map(str, digits)) + str((-total) % 10)


class MuMuConsole:
    strict_shutdown = True

    def __init__(self, exe_path: str, adb_path: str | None = None, runner=None):
        self.exe_path = exe_path
        self.adb_path = adb_path or find_adb(exe_path)
        self._runner = runner

    def _call(self, argv, timeout=60):
        try:
            result = self._runner(argv) if self._runner else _default_runner(argv, timeout)
        except OSError as exc:
            return CommandResult(-1, '', str(exc))
        # Some mumutool failures are printed with a successful process status.
        if result.ok:
            message = result.stdout.strip()
            if message.lower().startswith('error:'):
                return CommandResult(-1, result.stdout, message)
            try:
                payload = json.loads(message)
            except ValueError:
                pass
            else:
                if isinstance(payload, dict) and (payload.get('errcode', 0) != 0 or payload.get('code', 0) != 0):
                    return CommandResult(-1, result.stdout, message)
        return result

    def _tool(self, *args, timeout=60):
        return self._call([self.exe_path, *args], timeout)

    def _info(self):
        result = self._tool('info', 'all', timeout=QUERY_TIMEOUT)
        if not result.ok:
            raise RuntimeError('MuMu info failed; open MuMuPlayer and sign in if required: ' + (result.stderr or result.stdout))
        return parse_info(result.stdout)

    def list_instances(self):
        return [Instance(r['index'], r['name'], r['running']) for r in self._info()]

    def quit(self, index):
        return self._tool('close', str(index))

    def launch(self, index):
        return self._tool('open', str(index))

    def _config(self, index, settings):
        return self._tool('config', str(index), '--setting', json.dumps(settings))

    def enable_adb_debug(self, index):
        result = self._config(index, {'usingNormalADBPort': True})
        if not result.ok:
            raise RuntimeError(result.stderr or result.stdout)
        return True

    def modify(self, args):
        try:
            if len(args) % 2:
                raise ValueError('invalid setting arguments')
            options = dict(zip(args[::2], args[1::2]))
            index = int(options.pop('--index'))
            if index < 0:
                raise ValueError('invalid instance index')
            if options.keys() - _ALLOWED_FLAGS:
                raise ValueError('Unsupported MuMu identity fields: ' + ', '.join(sorted(options.keys() - _ALLOWED_FLAGS)))
            settings = {}
            for key, value in options.items():
                if key == '--root':
                    if value not in ('0', '1'):
                        raise ValueError('invalid root value')
                    settings['vmRootEnable'] = value == '1'
                elif key == '--imei':
                    settings['phonePropIMEI'] = _imei() if value == 'auto' else value
                elif key == '--androidid':
                    value = secrets.token_hex(8) if value == 'auto' else value.lower()
                    if not re.fullmatch('[0-9a-f]{16}', value) or not value.strip('0'):
                        raise ValueError('Android ID must be 16 hex digits')
                    # Documented form; MuMu applies it as the device's Android ID.
                    settings['simulationProps'] = f'android_id={value}'
                elif key == '--mac':
                    settings['macAddress'] = ('02:' + ':'.join(f'{secrets.randbelow(256):02x}' for _ in range(5))) if value == 'auto' else value
                elif key == '--manufacturer':
                    settings['phonePropBrand'] = value
                else:
                    # MuMu has a model code (phonePropMiit) and a display name
                    # (phonePropModel); use the same model string for both.
                    settings['phonePropMiit'] = value
                    settings['phonePropModel'] = value
            return self._config(index, settings) if settings else CommandResult(0, '', '')
        except (ValueError, KeyError) as exc:
            return CommandResult(-1, '', str(exc))

    def adb(self, index, command):
        if not self.adb_path:
            return CommandResult(-1, '', 'MuMu ADB not found; set its path in Settings.')
        try:
            row = next((r for r in self._info() if r['index'] == index), None)
            if not row or not row['running'] or not row['adb_port']:
                raise ValueError(f'MuMu instance {index} has no running ADB endpoint')
            endpoint = f"127.0.0.1:{row['adb_port']}"
            connected = self._call([self.adb_path, 'connect', endpoint], QUERY_TIMEOUT)
            if not connected.ok or 'cannot connect' in connected.stdout.lower() or 'failed' in connected.stdout.lower():
                return CommandResult(-1, connected.stdout, connected.stderr or connected.stdout)
            # Pass the entire remote shell expression as one argument so quotes
            # survive adb's joining of arguments on the Android side.
            if not command.startswith('shell '):
                raise ValueError('MuMu adapter only supports ADB shell commands')
            # The first su call may wait for interactive Superuser consent.
            timeout = DEFAULT_TIMEOUT if command == 'shell su -c id' else QUERY_TIMEOUT
            return self._call([self.adb_path, '-s', endpoint, 'shell', command[6:]], timeout)
        except (RuntimeError, ValueError) as exc:
            return CommandResult(-1, '', str(exc))

    def getprop(self, index, key):
        return self.adb(index, 'shell getprop ' + key)

    def restart_adb(self):
        # Do not kill the shared ADB server: other instances may be using it.
        if self.adb_path:
            self._call([self.adb_path, 'start-server'], QUERY_TIMEOUT)
