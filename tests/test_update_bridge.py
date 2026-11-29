# -*- coding: utf-8 -*-
"""Offline tests for the update/options bridge: HTTP is injected, never networked."""
from __future__ import annotations

import hashlib
import io
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from kaizen import __main__ as cli
from kaizen import desktop_bridge, ffmpeg_options, update_bridge, updater

LATEST_URL = 'https://api.github.com/repos/SugeethJSA/kaizen/releases/latest'
ASSET_NAME = 'Kaizen-0.2.0-windows-x64.exe'
ASSET_URL = f'https://downloads.test/{ASSET_NAME}'
SUMS_URL = 'https://downloads.test/SHA256SUMS.txt'
PAYLOAD = b'installer-data'


class FakeHTTP:
    """Callable http_get with canned responses; unmocked URLs are hard errors."""

    def __init__(self, responses):
        self.responses = dict(responses)
        self.calls = []

    def __call__(self, url, headers, timeout):
        self.calls.append((url, dict(headers), timeout))
        if url not in self.responses:
            raise AssertionError(f'Unexpected HTTP call: {url}')
        value = self.responses[url]
        if isinstance(value, Exception):
            raise value
        return value


def release_payload(assets=None):
    return {
        'tag_name': 'v0.2.0',
        'name': 'Kaizen 0.2.0',
        'body': 'notes',
        'prerelease': False,
        'draft': False,
        'assets': assets if assets is not None else [
            {'name': ASSET_NAME, 'browser_download_url': ASSET_URL,
             'size': len(PAYLOAD)},
        ],
    }


def http_for(payload):
    return FakeHTTP({LATEST_URL: json.dumps(payload).encode('utf-8')})


def sums_bytes(name, digest):
    return f'{digest}  {name}\n'.encode('utf-8')


def bridge_kwargs(**extra):
    return dict(platform='windows', frontend='winui', arch='x86_64',
                current='0.1.0', **extra)


def good_http(asset_name):
    """A fully verifiable release/asset/checksum triple for one asset name."""
    url = f'https://downloads.test/{asset_name}'
    asset = {'name': asset_name, 'browser_download_url': url,
             'size': len(PAYLOAD)}
    return FakeHTTP({
        LATEST_URL: json.dumps(release_payload(assets=[asset])).encode('utf-8'),
        url: PAYLOAD,
        SUMS_URL: sums_bytes(asset_name, hashlib.sha256(PAYLOAD).hexdigest()),
    })


# --------------------------------------------------------------------------
# Check-only
# --------------------------------------------------------------------------

def test_check_only_payload_is_honest():
    http = http_for(release_payload())
    payload = update_bridge.perform_update(http, check_only=True, **bridge_kwargs())
    assert payload['mode'] == 'check' and payload['check_only'] is True
    assert payload['current_version'] == '0.1.0'
    assert payload['latest_version'] == '0.2.0'
    assert payload['update_available'] is True
    assert payload['asset']['name'] == ASSET_NAME
    assert payload['apply'] is None and payload['downloaded'] is None
    assert payload['verified'] is False and payload['success'] is False
    assert payload['error'] is None and payload['ok'] is True
    assert [phase['executed'] for phase in payload['phases']] == [True, False, False, False]
    assert len(http.calls) == 1


def test_check_only_offline_reports_not_available_without_error():
    http = FakeHTTP({LATEST_URL: OSError('offline')})
    payload = update_bridge.perform_update(http, check_only=True, **bridge_kwargs())
    assert payload['update_available'] is False
    assert payload['latest_version'] == updater.Status.NOT_AVAILABLE
    assert 'offline' in payload['reason']
    assert payload['error'] is None and payload['success'] is False


# --------------------------------------------------------------------------
# No matching asset
# --------------------------------------------------------------------------

def test_update_available_without_matching_asset_is_honest():
    other = {
        'name': 'Kaizen-0.2.0-macos-arm64.dmg',
        'browser_download_url': 'https://downloads.test/Kaizen-0.2.0-macos-arm64.dmg',
        'size': 3,
    }
    http = http_for(release_payload(assets=[other]))
    payload = update_bridge.perform_update(http, **bridge_kwargs())
    assert payload['latest_version'] == '0.2.0'
    assert payload['update_available'] is False
    assert payload['asset'] is None
    assert 'no matching asset' in payload['reason']
    assert payload['downloaded'] is None and payload['apply'] is None
    assert payload['success'] is False and payload['error'] is None
    assert [phase['executed'] for phase in payload['phases']] == [True]
    assert len(http.calls) == 1  # no download was attempted


# --------------------------------------------------------------------------
# Verified download + honest apply
# --------------------------------------------------------------------------

def test_verified_download_and_honest_windows_apply(monkeypatch, tmp_path):
    digest = hashlib.sha256(PAYLOAD).hexdigest()
    http = FakeHTTP({
        LATEST_URL: json.dumps(release_payload()).encode('utf-8'),
        ASSET_URL: PAYLOAD,
        SUMS_URL: sums_bytes(ASSET_NAME, digest),
    })
    calls = {}

    class FakePopen:
        def __init__(self, argv, **kwargs):
            calls['argv'] = argv

    monkeypatch.setattr(updater.subprocess, 'Popen', FakePopen)
    stage = tmp_path / 'stage'
    payload = update_bridge.perform_update(
        http, **bridge_kwargs(dest_dir=stage, app_dir=tmp_path))

    assert payload['error'] is None and payload['ok'] is True
    assert payload['verified'] is True
    # Cleanup removed the staged installer; do not report a dangling path.
    assert payload['downloaded'] is None
    assert payload['download_removed'] is True
    assert 'removed during staging cleanup' in payload['download_note']
    assert payload['apply']['status'] == updater.Status.STARTED
    assert payload['apply']['started'] is True
    assert payload['apply']['success'] is False
    assert payload['success'] is False  # never claim an installer finished
    assert updater.RESTART_REQUIRED in payload['restart_instructions']
    assert payload['state'] == updater.UpdateState.RESTART_REQUIRED
    assert ASSET_NAME in payload['cleanup']['removed']
    assert [phase['executed'] for phase in payload['phases']] == [True, True, True, True]
    assert calls['argv'][0] == str(stage / ASSET_NAME)
    assert len(http.calls) == 3  # release, asset, checksums


# --------------------------------------------------------------------------
# Checksum failure: error, no apply
# --------------------------------------------------------------------------

def test_checksum_failure_returns_error_and_never_applies(monkeypatch, tmp_path):
    wrong = hashlib.sha256(b'a different payload').hexdigest()
    assert wrong != hashlib.sha256(PAYLOAD).hexdigest()
    http = FakeHTTP({
        LATEST_URL: json.dumps(release_payload()).encode('utf-8'),
        ASSET_URL: PAYLOAD,
        SUMS_URL: sums_bytes(ASSET_NAME, wrong),
    })
    applied = []
    monkeypatch.setattr(updater.subprocess, 'Popen',
                        lambda *args, **kwargs: applied.append(args))
    stage = tmp_path / 'stage'
    payload = update_bridge.perform_update(http, **bridge_kwargs(dest_dir=stage))

    assert payload['error'] and 'Checksum mismatch' in payload['error']
    assert payload['verified'] is False and payload['downloaded'] is None
    assert payload['apply'] is None and payload['success'] is False
    assert applied == []
    assert [phase['executed'] for phase in payload['phases']] == [True, False, False, False]
    assert not list(stage.glob('.kaizen-download-*.part'))
    assert not (stage / ASSET_NAME).exists()


# --------------------------------------------------------------------------
# Human-readable verdicts (never claim a restart where nothing was applied)
# --------------------------------------------------------------------------

def test_human_output_check_only_says_no_installation(capsys):
    payload = update_bridge.perform_update(
        http_for(release_payload()), check_only=True, **bridge_kwargs())
    cli._print_update(payload)
    out = capsys.readouterr().out
    assert 'no installation was attempted' in out
    assert 'restart required' not in out


def test_human_output_no_asset_says_no_installation(capsys):
    other = {
        'name': 'Kaizen-0.2.0-macos-arm64.dmg',
        'browser_download_url': 'https://downloads.test/Kaizen-0.2.0-macos-arm64.dmg',
        'size': 3,
    }
    payload = update_bridge.perform_update(
        http_for(release_payload(assets=[other])), **bridge_kwargs())
    assert payload['update_available'] is False
    cli._print_update(payload)
    out = capsys.readouterr().out
    assert 'no installation was attempted' in out
    assert 'restart required' not in out


def test_human_output_checksum_failure_says_could_not_apply(capsys, tmp_path):
    http = good_http(ASSET_NAME)
    wrong = hashlib.sha256(b'different').hexdigest()
    http.responses[SUMS_URL] = sums_bytes(ASSET_NAME, wrong)
    payload = update_bridge.perform_update(
        http, **bridge_kwargs(dest_dir=tmp_path / 'stage'))
    assert payload['error'] and payload['apply'] is None
    cli._print_update(payload)
    out = capsys.readouterr().out
    assert 'update could not be applied' in out
    assert 'restart required' not in out


def test_human_output_restart_verdict_only_for_restart_required(capsys):
    applied = {
        'status': updater.Status.STARTED,
        'state': updater.UpdateState.RESTART_REQUIRED,
        'message': 'installer launched',
    }
    cli._print_update({'apply': applied, 'success': False,
                       'restart_instructions': 'restart_required: quit Kaizen'})
    assert 'restart required before the new version is verified' in capsys.readouterr().out

    failed = dict(applied, state=updater.UpdateState.FAILED,
                  status=updater.Status.FAILED)
    cli._print_update({'apply': failed, 'success': False,
                       'error': 'launch failed'})
    out = capsys.readouterr().out
    assert 'update could not be applied' in out
    assert 'restart required' not in out


# --------------------------------------------------------------------------
# Per-platform apply dispatch
# --------------------------------------------------------------------------

def test_macos_apply_dispatch_opens_verified_dmg(monkeypatch, tmp_path):
    name = 'Kaizen-0.2.0-macos-x86_64.dmg'
    seen = {}

    def fake_macos(path):
        seen['path'] = path
        return updater.ApplyResult(
            updater.Status.OPENED, 'opened verified installer', started=True,
            state=updater.UpdateState.RESTART_REQUIRED)

    monkeypatch.setattr(updater, 'apply_macos', fake_macos)
    payload = update_bridge.perform_update(
        good_http(name), platform='macos', frontend='macos', arch='x86_64',
        current='0.1.0', dest_dir=tmp_path / 'stage')

    assert seen['path'] == tmp_path / 'stage' / name
    assert payload['apply']['status'] == updater.Status.OPENED
    assert payload['apply']['started'] is True
    assert payload['success'] is False and payload['error'] is None
    assert [phase['executed'] for phase in payload['phases']] == [True, True, True, True]


def test_linux_appimage_dispatch_explicit_path_then_env(monkeypatch, tmp_path):
    name = 'Kaizen-0.2.0-linux-x86_64.AppImage'
    current = tmp_path / 'Kaizen.AppImage'
    current.write_bytes(b'old')
    seen = []

    def fake_appimage(new, image):
        seen.append((Path(new), Path(image)))
        return updater.ApplyResult(
            updater.Status.REPLACED, 'replaced', replaced=True,
            state=updater.UpdateState.RESTART_REQUIRED)

    monkeypatch.setattr(updater, 'apply_appimage', fake_appimage)
    http = good_http(name)

    stage1 = tmp_path / 'stage1'
    payload = update_bridge.perform_update(
        http, platform='linux', frontend='appimage', arch='x86_64',
        current='0.1.0', dest_dir=stage1, current_image_path=current)
    assert seen[0] == (stage1 / name, current)
    assert payload['apply']['status'] == updater.Status.REPLACED
    assert payload['success'] is False and payload['error'] is None

    monkeypatch.setenv('KAIZEN_CURRENT_APPIMAGE', str(current))
    stage2 = tmp_path / 'stage2'
    payload2 = update_bridge.perform_update(
        http, platform='linux', frontend='appimage', arch='x86_64',
        current='0.1.0', dest_dir=stage2)
    assert seen[1][1] == current  # env path is used when none was supplied
    assert payload2['error'] is None


def test_linux_appimage_without_current_image_is_honest(monkeypatch, tmp_path):
    monkeypatch.delenv('KAIZEN_CURRENT_APPIMAGE', raising=False)
    monkeypatch.delenv('APPIMAGE', raising=False)
    monkeypatch.setattr(update_bridge, '_detect_appimage_path', lambda: None)
    called = []
    monkeypatch.setattr(updater, 'apply_appimage',
                        lambda *a, **k: called.append(a))
    payload = update_bridge.perform_update(
        good_http('Kaizen-0.2.0-linux-x86_64.AppImage'),
        platform='linux', frontend='appimage', arch='x86_64',
        current='0.1.0', dest_dir=tmp_path / 'stage')

    assert 'Cannot apply AppImage' in payload['error']
    assert payload['apply'] is None and payload['success'] is False
    assert called == []
    # The download ran, but apply and cleanup were never reached.
    assert [phase['executed'] for phase in payload['phases']] == [True, True, False, False]


def test_cleanup_failure_is_reported_honestly(monkeypatch, tmp_path):
    monkeypatch.setattr(updater.subprocess, 'Popen',
                        lambda *a, **k: SimpleNamespace())

    def in_use(self, *args, **kwargs):
        raise OSError('file in use')

    monkeypatch.setattr(updater.Path, 'unlink', in_use)
    stage = tmp_path / 'stage'
    payload = update_bridge.perform_update(
        good_http(ASSET_NAME), **bridge_kwargs(dest_dir=stage))

    assert payload['cleanup']['removed'] == []
    assert any(ASSET_NAME in text and 'in use' in text
               for text in payload['cleanup']['failed'])
    assert payload['downloaded'] == str(stage / ASSET_NAME)  # still there
    assert payload['download_removed'] is False
    assert payload['ok'] is True
    assert [phase['executed'] for phase in payload['phases']] == [True, True, True, True]


# --------------------------------------------------------------------------
# FFmpeg options payload
# --------------------------------------------------------------------------

HELP_TEXT = (
    'Encoder libx265:\n'
    '  -crf <int> Quality control (from 0 to 63) (default 28)\n'
)


def test_ffmpeg_options_payload_is_readable(monkeypatch):
    seen = {}

    def fake_run(argv, **kwargs):
        seen['argv'] = argv
        return SimpleNamespace(returncode=0, stdout=HELP_TEXT, stderr='')

    monkeypatch.setattr(ffmpeg_options.subprocess, 'run', fake_run)
    payload = update_bridge.ffmpeg_options_payload(
        'Encoders', 'libx265', executable='ffmpeg')

    assert seen['argv'] == ['ffmpeg', '-hide_banner', '-h', 'encoder=libx265']
    assert payload['error'] is None and payload['success'] is True
    assert payload['count'] == 1
    assert payload['options'][0]['name'] == '-crf'
    assert payload['options'][0]['human_type'] == 'integer'
    assert payload['options'][0]['default'] == '28'
    assert 'Quality control' in payload['text']
    assert 'Flag legend' in payload['summary']
    assert 'Quality control' in payload['summary']


def test_ffmpeg_options_payload_reports_errors():
    # A component without a section is rejected locally, before any process runs.
    payload = update_bridge.ffmpeg_options_payload(None, 'libx265')
    assert payload['error'] and 'Name a section' in payload['error']
    assert payload['options'] == [] and payload['count'] == 0
    assert payload['success'] is False


def test_ffmpeg_options_payload_reports_launch_failure(monkeypatch):
    def fake_run(argv, **kwargs):
        raise OSError('missing ffmpeg')

    monkeypatch.setattr(ffmpeg_options.subprocess, 'run', fake_run)
    payload = update_bridge.ffmpeg_options_payload('Encoders', 'libx265')
    assert 'Could not run ffmpeg' in payload['error']
    assert payload['options'] == [] and payload['success'] is False


# --------------------------------------------------------------------------
# desktop_bridge early dispatch
# --------------------------------------------------------------------------

class NoStdin:
    """Any stdin access in a bridge mode is a hard failure (no blocking)."""

    def readline(self):
        raise AssertionError('update mode must not read the config line')

    def __iter__(self):
        raise AssertionError('update mode must not read stdin')


def test_desktop_bridge_update_mode_does_not_block_on_stdin(monkeypatch):
    seen = {}

    def fake_perform(http_get=None, **kwargs):
        seen.update(kwargs)
        return {'mode': 'update', 'check_only': kwargs.get('check_only'),
                'error': None, 'ok': True}

    monkeypatch.setattr(update_bridge, 'perform_update', fake_perform)
    out = io.StringIO()
    rc = desktop_bridge.main(argv=['--update', 'check'], stdin=NoStdin(), stdout=out)
    lines = out.getvalue().splitlines()
    assert rc == 0 and len(lines) == 1
    assert json.loads(lines[0])['check_only'] is True
    assert seen['check_only'] is True

    out_apply = io.StringIO()
    rc = desktop_bridge.main(argv=['--update', 'apply'], stdin=NoStdin(), stdout=out_apply)
    assert rc == 0 and len(out_apply.getvalue().splitlines()) == 1
    assert json.loads(out_apply.getvalue())['check_only'] is False
    assert seen['check_only'] is False


def test_desktop_bridge_ffmpeg_options_mode_does_not_block_on_stdin(monkeypatch):
    seen = {}

    def fake_payload(section, component, executable='ffmpeg'):
        seen.update(section=section, component=component, executable=executable)
        return {'mode': 'ffmpeg_options', 'text': 'ok', 'error': None}

    monkeypatch.setattr(update_bridge, 'ffmpeg_options_payload', fake_payload)
    out = io.StringIO()
    rc = desktop_bridge.main(
        argv=['--ffmpeg-options', '--section', 'Encoders', '--component', 'libx265'],
        stdin=NoStdin(), stdout=out)
    assert rc == 0 and len(out.getvalue().splitlines()) == 1
    assert json.loads(out.getvalue())['text'] == 'ok'
    assert seen == {'section': 'Encoders', 'component': 'libx265',
                    'executable': 'ffmpeg'}


# --------------------------------------------------------------------------
# CLI wiring
# --------------------------------------------------------------------------

def test_cli_update_check_json_shape(monkeypatch, capsys):
    seen = {}

    def fake_perform(http_get=None, **kwargs):
        seen.update(kwargs)
        return {
            'mode': 'check', 'current_version': '1.0.0',
            'latest_version': '1.1.0', 'update_available': True,
            'error': None, 'success': False, 'ok': True,
        }

    monkeypatch.setattr(cli.update_bridge, 'perform_update', fake_perform)
    rc = cli.main(['update', '--check', '--json'])
    assert rc == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload['update_available'] is True
    assert payload['error'] is None and payload['success'] is False
    assert seen['check_only'] is True


def test_cli_update_defaults_to_check_only_and_apply_is_explicit(monkeypatch, capsys):
    seen = {}

    def fake_perform(http_get=None, **kwargs):
        seen.update(kwargs)
        return {'error': None, 'mode': 'check'}

    monkeypatch.setattr(cli.update_bridge, 'perform_update', fake_perform)
    assert cli.main(['update', '--json']) == 0
    assert seen['check_only'] is True
    capsys.readouterr()
    assert cli.main(['update', '--apply', '--json']) == 0
    assert seen['check_only'] is False
    capsys.readouterr()
    assert cli.main(['update', '--check', '--json']) == 0
    assert seen['check_only'] is True  # --check is honored, not a no-op


def test_cli_encoding_parser_is_unchanged():
    args = cli.build_parser().parse_args(['in.mp4', '--config', 'cfg.json'])
    assert args.inputs == ['in.mp4'] and args.config == 'cfg.json'
