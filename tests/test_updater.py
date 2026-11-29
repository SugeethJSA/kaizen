# -*- coding: utf-8 -*-
"""Offline tests for kaizen.updater: HTTP is injected, never networked."""
from __future__ import annotations

import hashlib
import io
import json
import os
import subprocess
import sys
import urllib.error
import urllib.request
from email.message import Message
from pathlib import Path
from types import SimpleNamespace
from urllib.response import addinfourl

import pytest

import kaizen
from kaizen import updater

LATEST_URL = 'https://api.github.com/repos/SugeethJSA/kaizen/releases/latest'
LIST_URL = 'https://api.github.com/repos/SugeethJSA/kaizen/releases'
SUMS_URL = 'https://downloads.test/SHA256SUMS.txt'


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


class FakeOpener:
    """Stand-in for the urllib opener: no sockets, just a callable handler."""

    def __init__(self, handler):
        self.handler = handler

    def open(self, request, timeout):
        return self.handler(request, timeout)


def asset_payload(version='0.2.0', suffix='windows-x64.exe'):
    name = f'Kaizen-{version}-{suffix}'
    return {'name': name, 'browser_download_url': f'https://downloads.test/{name}', 'size': 14}


def release_payload(version='0.2.0', *, prerelease=False, draft=False, assets=None):
    return {
        'tag_name': 'v' + version,
        'name': 'Kaizen ' + version,
        'body': '## Notes\n\n- details',
        'prerelease': prerelease,
        'draft': draft,
        'assets': assets if assets is not None else [asset_payload(version)],
    }


def http_for(payload):
    return FakeHTTP({LATEST_URL: json.dumps(payload).encode('utf-8')})


def sums_bytes(*entries):
    return ''.join(f'{digest}  {name}\n' for name, digest in entries).encode('utf-8')


def fake_sys(platform='win32', executable=r'C:\Program Files\Kaizen\Kaizen.exe', **extra):
    return SimpleNamespace(platform=platform, executable=executable, argv=[], **extra)


# --------------------------------------------------------------------------
# SemVer
# --------------------------------------------------------------------------

@pytest.mark.parametrize('value,expected', [
    ('1.2.3', (1, 2, 3, ())),
    ('v1.2.3', (1, 2, 3, ())),
    ('2.0.0-beta.1', (2, 0, 0, ('beta', '1'))),
])
def test_parse_semver(value, expected):
    assert updater.parse_semver(value) == expected


@pytest.mark.parametrize('value', [
    '1.2', 'v', '1.2.3+build', '1.2.3-01', '1.2.3-', '01.2.3', 123,
])
def test_parse_semver_rejects_invalid(value):
    with pytest.raises(updater.UpdateError):
        updater.parse_semver(value)


@pytest.mark.parametrize('first,second,expected', [
    ('1.2.3', '1.2.2', 1),
    ('1.2.3', 'v1.2.3', 0),
    ('1.2.3-beta', '1.2.3', -1),
    ('1.2.3-alpha.2', '1.2.3-alpha.10', -1),
    ('1.2.3-alpha.1', '1.2.3-beta', -1),
    ('1.3.0-rc.1', '1.2.9', 1),
])
def test_compare_versions(first, second, expected):
    assert updater.compare_versions(first, second) == expected


def test_is_newer_respects_prerelease_channel():
    assert updater.is_newer('1.2.4-beta.1', '1.2.3') is False
    assert updater.is_newer('1.2.4-beta.1', '1.2.3', include_prerelease=True) is True
    assert updater.is_newer('1.2.3', '1.2.3-beta.1') is True
    assert updater.is_newer('1.2.2', '1.2.3') is False


# --------------------------------------------------------------------------
# Detection and asset selection
# --------------------------------------------------------------------------

@pytest.mark.parametrize('name,expected', [
    ('win32', 'windows'), ('darwin', 'macos'), ('linux', 'linux'),
])
def test_detect_platform(monkeypatch, name, expected):
    monkeypatch.setattr(updater, 'sys', fake_sys(platform=name))
    assert updater.detect_platform() == expected


def test_detect_platform_rejects_unknown(monkeypatch):
    monkeypatch.setattr(updater, 'sys', fake_sys(platform='plan9'))
    with pytest.raises(updater.UpdateError):
        updater.detect_platform()


@pytest.mark.parametrize('machine,expected', [
    ('AMD64', 'x86_64'), ('x86_64', 'x86_64'), ('aarch64', 'arm64'), ('arm64', 'arm64'),
])
def test_detect_arch(monkeypatch, machine, expected):
    monkeypatch.setattr(updater.platform, 'machine', lambda: machine)
    assert updater.detect_arch() == expected


def test_detect_frontend(monkeypatch, tmp_path):
    monkeypatch.delenv('KAIZEN_FRONTEND', raising=False)
    monkeypatch.delenv('APPIMAGE', raising=False)
    monkeypatch.setattr(updater, 'sys', fake_sys())
    assert updater.detect_frontend() == 'winui'
    monkeypatch.setattr(updater, 'sys', fake_sys(executable=str(tmp_path / 'Kaizen-GNOME.exe')))
    assert updater.detect_frontend() == 'gnome-windows'
    monkeypatch.setattr(updater, 'sys', fake_sys(platform='darwin'))
    assert updater.detect_frontend() == 'macos'
    monkeypatch.setattr(updater, 'sys', fake_sys(platform='linux'))
    assert updater.detect_frontend() == 'gtk'
    monkeypatch.setenv('APPIMAGE', str(tmp_path / 'Kaizen.AppImage'))
    assert updater.detect_frontend() == 'appimage'
    monkeypatch.setenv('KAIZEN_FRONTEND', 'cli')
    assert updater.detect_frontend() == 'cli'


ASSETS = tuple(updater.Asset(f'Kaizen-0.2.0-{suffix}', 'https://downloads.test/x')
               for suffix in ('windows-x64.exe', 'windows-gnome-x64.exe',
                              'linux-x86_64.AppImage', 'macos-x86_64.dmg', 'macos-arm64.dmg'))


@pytest.mark.parametrize('system,frontend,arch,expected', [
    ('windows', 'winui', 'x86_64', 'Kaizen-0.2.0-windows-x64.exe'),
    ('windows', 'gnome-windows', 'x86_64', 'Kaizen-0.2.0-windows-gnome-x64.exe'),
    ('linux', 'appimage', 'x86_64', 'Kaizen-0.2.0-linux-x86_64.AppImage'),
    ('linux', 'gtk', 'x86_64', 'Kaizen-0.2.0-linux-x86_64.AppImage'),
    ('macos', 'macos', 'x86_64', 'Kaizen-0.2.0-macos-x86_64.dmg'),
    ('macos', 'macos', 'arm64', 'Kaizen-0.2.0-macos-arm64.dmg'),
    ('windows', 'winui', 'arm64', None),
    ('linux', 'appimage', 'arm64', None),
    ('plan9', 'cli', 'x86_64', None),
])
def test_select_asset(system, frontend, arch, expected):
    selected = updater.select_asset(ASSETS, system, frontend, '0.2.0', arch)
    assert (selected.name if selected else None) == expected


def test_select_asset_honest_when_asset_missing():
    assert updater.select_asset((), 'windows', 'winui', '0.2.0', 'x86_64') is None
    assert updater.select_asset(ASSETS, 'windows', 'winui', 'v0.2.0', 'x86_64').name == \
        'Kaizen-0.2.0-windows-x64.exe'


# --------------------------------------------------------------------------
# GitHub release fetching and checking
# --------------------------------------------------------------------------

def test_fetch_latest_release_headers_and_token(monkeypatch):
    monkeypatch.delenv('KAIZEN_GITHUB_TOKEN', raising=False)
    http = http_for(release_payload())
    release = updater.fetch_latest_release(http)
    assert release.version == '0.2.0' and release.tag == 'v0.2.0'
    assert release.notes.startswith('## Notes')
    assert release.assets[0].name == 'Kaizen-0.2.0-windows-x64.exe'
    url, headers, timeout = http.calls[0]
    assert url == LATEST_URL and timeout == updater.DEFAULT_TIMEOUT
    assert headers['Accept'] == 'application/vnd.github+json'
    assert headers['User-Agent'].startswith('Kaizen/')
    assert 'Authorization' not in headers
    monkeypatch.setenv('KAIZEN_GITHUB_TOKEN', 'test-token')
    updater.fetch_latest_release(http)
    assert http.calls[1][1]['Authorization'] == 'Bearer test-token'


def test_fetch_latest_release_includes_prereleases_and_filters_drafts():
    response = [
        release_payload('9.9.9', draft=True),
        release_payload('0.3.0-beta.1', prerelease=True),
        release_payload('0.2.0'),
        {'tag_name': 'broken'},
    ]
    http = FakeHTTP({LIST_URL: json.dumps(response).encode('utf-8')})
    release = updater.fetch_latest_release(http, include_prerelease=True)
    assert release.version == '0.3.0-beta.1' and release.prerelease is True
    assert http.calls[0][0] == LIST_URL


@pytest.mark.parametrize('blob', [b'not json', json.dumps({'tag_name': 'broken'}).encode()])
def test_fetch_latest_release_honest_errors(blob):
    with pytest.raises(updater.UpdateError):
        updater.fetch_latest_release(FakeHTTP({LATEST_URL: blob}))


def test_fetch_latest_release_rejects_prerelease_on_stable_channel():
    payload = release_payload('0.3.0-beta.1', prerelease=True)
    with pytest.raises(updater.UpdateError):
        updater.fetch_latest_release(http_for(payload))


def test_check_for_update_available():
    http = http_for(release_payload(assets=[asset_payload('0.2.0')]))
    check = updater.check_for_update(http, platform='windows', frontend='winui',
                                     arch='x86_64', current='0.1.0')
    assert check.update_available is True
    assert check.latest_version == '0.2.0'
    assert check.selected_asset.name == 'Kaizen-0.2.0-windows-x64.exe'
    assert 'available' in check.reason


def test_check_for_update_no_matching_asset_is_honest():
    http = http_for(release_payload(assets=[asset_payload('0.2.0', 'macos-arm64.dmg')]))
    check = updater.check_for_update(http, platform='windows', frontend='winui',
                                     arch='x86_64', current='0.1.0')
    assert check.update_available is False and check.selected_asset is None
    assert updater.Status.NOT_AVAILABLE in check.reason


def test_check_for_update_offline_is_honest():
    http = FakeHTTP({LATEST_URL: OSError('offline')})
    check = updater.check_for_update(http, platform='windows', frontend='winui',
                                     arch='x86_64', current='0.1.0')
    assert check.latest_version == updater.Status.NOT_AVAILABLE
    assert check.update_available is False and check.release is None
    assert 'offline' in check.reason


def test_check_for_update_already_current():
    check = updater.check_for_update(http_for(release_payload()), platform='windows',
                                     frontend='winui', arch='x86_64', current='0.2.0')
    assert check.update_available is False and 'up to date' in check.reason


# --------------------------------------------------------------------------
# Checksums and staged downloads
# --------------------------------------------------------------------------

def test_parse_sha256sums():
    digest = 'a' * 64
    other = 'ABCDEF0123456789ABCDEF0123456789ABCDEF0123456789ABCDEF0123456789'
    text = (f'{digest}  Kaizen-0.2.0-windows-x64.exe\n'
            f'{other} *./Kaizen-0.2.0-linux-x86_64.AppImage\n'
            '# a comment\nmalformed line\n\\escaped name\n')
    parsed = updater.parse_sha256sums(text)
    assert parsed == {
        'Kaizen-0.2.0-windows-x64.exe': digest,
        'Kaizen-0.2.0-linux-x86_64.AppImage': other.lower(),
    }
    assert updater.parse_sha256sums(b'') == {}


def test_verify_checksum(tmp_path):
    target = tmp_path / 'installer.exe'
    target.write_bytes(b'installer-data')
    digest = hashlib.sha256(b'installer-data').hexdigest()
    assert updater.verify_checksum(target, digest) is True
    assert updater.verify_checksum(target, '0' * 64) is False
    with pytest.raises(updater.UpdateError):
        updater.verify_checksum(target, 'not-a-hash')


def test_fetch_and_verify_success(tmp_path):
    payload = b'installer-data'
    digest = hashlib.sha256(payload).hexdigest()
    http = FakeHTTP({
        'https://downloads.test/Kaizen-0.2.0-windows-x64.exe': payload,
        SUMS_URL: sums_bytes(('Kaizen-0.2.0-windows-x64.exe', digest)),
    })
    staged = tmp_path / 'staging'
    result = updater.fetch_and_verify(
        updater.Asset('Kaizen-0.2.0-windows-x64.exe',
                      'https://downloads.test/Kaizen-0.2.0-windows-x64.exe', len(payload)),
        staged, http, SUMS_URL,
    )
    assert result == staged / 'Kaizen-0.2.0-windows-x64.exe'
    assert result.read_bytes() == payload
    assert not list(staged.glob('.kaizen-download-*.part'))
    assert len(http.calls) == 2


ASSET_NAME = 'Kaizen-0.2.0-windows-x64.exe'
ASSET_URL = 'https://downloads.test/Kaizen-0.2.0-windows-x64.exe'
PAYLOAD = b'installer-data'


def _staged_asset():
    return updater.Asset(ASSET_NAME, ASSET_URL, len(PAYLOAD))


def test_fetch_and_verify_checksum_mismatch_end_to_end(tmp_path):
    """A wrong digest under the real asset name must be reported as a mismatch."""
    wrong = hashlib.sha256(b'a different payload').hexdigest()
    assert wrong != hashlib.sha256(PAYLOAD).hexdigest()
    http = FakeHTTP({ASSET_URL: PAYLOAD, SUMS_URL: sums_bytes((ASSET_NAME, wrong))})
    staged = tmp_path / 'staging'
    with pytest.raises(updater.UpdateError, match='Checksum mismatch') as caught:
        updater.fetch_and_verify(_staged_asset(), staged, http, SUMS_URL)
    assert ASSET_NAME in str(caught.value)
    assert not (staged / ASSET_NAME).exists()
    assert not list(staged.glob('.kaizen-download-*.part'))


@pytest.mark.parametrize('sums_name,expected_size', [
    ('some-other-file', None),      # no checksum entry for the asset
    (ASSET_NAME, 999),              # size mismatch (checked before hash)
])
def test_fetch_and_verify_fails_closed(tmp_path, sums_name, expected_size):
    correct = hashlib.sha256(PAYLOAD).hexdigest()
    http = FakeHTTP({ASSET_URL: PAYLOAD,
                     SUMS_URL: sums_bytes((sums_name, correct))})
    staged = tmp_path / 'staging'
    with pytest.raises(updater.UpdateError):
        updater.fetch_and_verify(_staged_asset(), staged, http, SUMS_URL,
                                 expected_size=expected_size)
    assert not (staged / ASSET_NAME).exists()
    assert not list(staged.glob('.kaizen-download-*.part'))


def test_fetch_and_verify_rejects_unsafe_asset_name(tmp_path):
    asset = updater.Asset('../evil.exe', 'https://downloads.test/evil')
    with pytest.raises(updater.UpdateError):
        updater.fetch_and_verify(asset, tmp_path, FakeHTTP({}), SUMS_URL)
    assert not (tmp_path.parent / 'evil.exe').exists()


def test_api_token_goes_only_to_the_api_origin(monkeypatch):
    monkeypatch.setenv('KAIZEN_GITHUB_TOKEN', 'secret')
    http = http_for(release_payload())
    updater.fetch_latest_release(http)
    assert http.calls[0][1]['Authorization'] == 'Bearer secret'
    download_headers = updater._headers_for_api(ASSET_URL, updater.DEFAULT_API_BASE)
    assert 'Authorization' not in download_headers


def test_fetch_and_verify_never_sends_token_to_asset_or_sums(monkeypatch, tmp_path):
    monkeypatch.setenv('KAIZEN_GITHUB_TOKEN', 'secret')
    digest = hashlib.sha256(PAYLOAD).hexdigest()
    responses = {ASSET_URL: PAYLOAD, SUMS_URL: sums_bytes((ASSET_NAME, digest))}
    http = FakeHTTP(responses)
    assert updater.fetch_and_verify(_staged_asset(), tmp_path / 'stage', http, SUMS_URL).is_file()
    for _, headers, _ in http.calls:
        assert 'Authorization' not in headers
    # Even an explicitly supplied bearer header is stripped.
    injected = FakeHTTP(responses)
    updater.fetch_and_verify(_staged_asset(), tmp_path / 'stage2', injected, SUMS_URL,
                             headers={'Authorization': 'Bearer injected'})
    for _, headers, _ in injected.calls:
        assert 'Authorization' not in headers


@pytest.mark.parametrize('asset_url,sums_url', [
    ('http://downloads.test/Kaizen-0.2.0-windows-x64.exe', SUMS_URL),
    (ASSET_URL, 'http://downloads.test/SHA256SUMS.txt'),
    ('https://other.test/Kaizen-0.2.0-windows-x64.exe', SUMS_URL),
])
def test_fetch_and_verify_rejects_untrusted_urls(tmp_path, asset_url, sums_url):
    asset = updater.Asset(ASSET_NAME, asset_url)
    with pytest.raises(updater.UpdateError):
        updater.fetch_and_verify(asset, tmp_path, FakeHTTP({}), sums_url)


def test_fetch_latest_release_rejects_non_https_api_base():
    with pytest.raises(updater.UpdateError, match='https'):
        updater.fetch_latest_release(FakeHTTP({}), api_base='http://api.github.com')


# --------------------------------------------------------------------------
# Staging and apply operations
# --------------------------------------------------------------------------

def test_staging_dir_and_cleanup(monkeypatch, tmp_path):
    target = tmp_path / 'updates'
    monkeypatch.setenv('KAIZEN_UPDATE_DIR', str(target))
    assert updater.staging_dir() == target and target.is_dir()
    (target / 'old.exe').write_bytes(b'x')
    subdirectory = target / 'sub'
    subdirectory.mkdir()
    (subdirectory / 'keep.bin').write_bytes(b'k')
    removed = updater.cleanup_staging(target, keep=[subdirectory / 'keep.bin'])
    assert removed == ['old.exe']
    assert (subdirectory / 'keep.bin').exists()


def test_cleanup_staging_reports_deletion_failures(monkeypatch, tmp_path):
    target = tmp_path / 'updates'
    target.mkdir()
    (target / 'locked.bin').write_bytes(b'x')
    monkeypatch.setattr(updater.Path, 'unlink',
                        lambda self, *args, **kwargs: (_ for _ in ()).throw(OSError('locked')))
    report = updater.cleanup_staging(target)
    assert list(report) == []
    assert report.failed and 'locked.bin' in report.failed[0]


def test_apply_windows_inno_is_honest_about_starting(monkeypatch, tmp_path):
    installer = tmp_path / 'setup.exe'
    installer.write_bytes(b'installer')
    calls = {}

    class FakePopen:
        def __init__(self, argv, **kwargs):
            calls['argv'] = argv
            calls['kwargs'] = kwargs

    monkeypatch.setattr(updater.subprocess, 'Popen', FakePopen)
    result = updater.apply_windows_inno(installer, tmp_path)
    assert calls['argv'] == [str(installer), '/SILENT', '/SUPPRESSMSGBOXES', '/NORESTART',
                             '/CLOSEAPPLICATIONS', '/RESTARTAPPLICATIONS']
    expected_flags = (getattr(subprocess, 'CREATE_NEW_PROCESS_GROUP', 0)
                      | getattr(subprocess, 'DETACHED_PROCESS', 0))
    assert calls['kwargs']['creationflags'] == expected_flags
    assert calls['kwargs']['cwd'] == str(tmp_path)
    assert result.started is True and result.success is False
    assert 'not verified' in result.message


def test_apply_windows_inno_failure_is_honest(monkeypatch, tmp_path):
    installer = tmp_path / 'setup.exe'
    installer.write_bytes(b'installer')

    def boom(*args, **kwargs):
        raise OSError('launch failed')

    monkeypatch.setattr(updater.subprocess, 'Popen', boom)
    result = updater.apply_windows_inno(installer)
    assert result.status == updater.Status.FAILED and result.started is False
    assert result.success is False and 'launch failed' in result.message


def test_apply_appimage_replaces_with_backup(tmp_path):
    current = tmp_path / 'Kaizen.AppImage'
    current.write_bytes(b'old')
    new = tmp_path / 'Kaizen-0.2.0-linux-x86_64.AppImage'
    new.write_bytes(b'new')
    result = updater.apply_appimage(new, current)
    assert result.status == updater.Status.REPLACED and result.replaced is True
    assert result.success is False and result.backup == tmp_path / 'Kaizen.AppImage.bak'
    assert current.read_bytes() == b'new'
    assert (tmp_path / 'Kaizen.AppImage.bak').read_bytes() == b'old'


def test_apply_appimage_restores_backup_on_failure(monkeypatch, tmp_path):
    current = tmp_path / 'Kaizen.AppImage'
    current.write_bytes(b'old')
    new = tmp_path / 'new.AppImage'
    new.write_bytes(b'new')
    monkeypatch.setattr(updater.os, 'replace', lambda *a, **k: (_ for _ in ()).throw(OSError('replace failed')))
    result = updater.apply_appimage(new, current)
    assert result.status == updater.Status.ROLLED_BACK and result.replaced is False
    assert result.success is False and current.read_bytes() == b'old'
    assert (tmp_path / 'Kaizen.AppImage.bak').read_bytes() == b'old'


def test_apply_appimage_chmod_and_restore_double_failure(monkeypatch, tmp_path):
    current = tmp_path / 'Kaizen.AppImage'
    current.write_bytes(b'old')
    new = tmp_path / 'new.AppImage'
    new.write_bytes(b'new')
    real_copy2 = updater.shutil.copy2
    calls = {'count': 0}

    def flaky_copy2(source, target):
        calls['count'] += 1
        if calls['count'] == 2:  # the rollback copy, after the backup succeeded
            raise OSError('restore failed')
        return real_copy2(source, target)

    monkeypatch.setattr(updater.shutil, 'copy2', flaky_copy2)
    monkeypatch.setattr(updater.Path, 'chmod',
                        lambda self, mode: (_ for _ in ()).throw(OSError('chmod failed')))
    result = updater.apply_appimage(new, current)
    assert result.status == updater.Status.FAILED
    assert result.replaced is False and result.success is False
    assert 'rollback failed' in result.message and 'NOT restored' in result.message
    assert current.read_bytes() == b'new'  # new file is in place; report is honest


def test_apply_macos_opens_without_claiming_silent_install(monkeypatch, tmp_path):
    dmg = tmp_path / 'Kaizen-0.2.0-macos-arm64.dmg'
    dmg.write_bytes(b'dmg')
    calls = {}
    monkeypatch.setattr(updater.subprocess, 'run',
                        lambda argv, **kwargs: calls.setdefault('argv', argv))
    result = updater.apply_macos(dmg)
    assert calls['argv'] == ['open', str(dmg)]
    assert result.status == updater.Status.OPENED and result.started is True
    assert result.success is False
    assert 'not verified' in result.message and 'not notarized' in result.message


def test_apply_macos_failure_is_honest(monkeypatch, tmp_path):
    dmg = tmp_path / 'Kaizen.dmg'
    dmg.write_bytes(b'dmg')
    monkeypatch.setattr(updater.subprocess, 'run', lambda *a, **k: (_ for _ in ()).throw(OSError('no open')))
    result = updater.apply_macos(dmg)
    assert result.status == updater.Status.FAILED and result.success is False


# --------------------------------------------------------------------------
# Plan and version resolution
# --------------------------------------------------------------------------

def test_plan_update_is_ordered_and_honest(tmp_path):
    http = http_for(release_payload())
    plan = updater.plan_update(http, platform='windows', frontend='winui', arch='x86_64',
                               current='0.1.0', dest_dir=tmp_path / 'staging')
    assert [step.action for step in plan] == ['check', 'download+verify', 'apply', 'cleanup']
    assert [step.order for step in plan] == [1, 2, 3, 4]
    assert [step.state for step in plan] == [
        updater.UpdateState.CHECKING, updater.UpdateState.VERIFYING,
        updater.UpdateState.APPLYING, updater.UpdateState.RESTART_REQUIRED,
    ]
    assert plan.steps[1].phases == (updater.UpdateState.DOWNLOADING,
                                    updater.UpdateState.VERIFYING)
    assert updater.RESTART_REQUIRED in plan.restart_instructions
    assert 'not verified' in plan.steps[2].detail
    assert plan.check.update_available is True


def test_plan_update_offline_has_no_fabricated_steps(tmp_path):
    plan = updater.plan_update(
        FakeHTTP({LATEST_URL: OSError('offline')}), platform='windows',
        frontend='winui', arch='x86_64', current='0.1.0', dest_dir=tmp_path,
    )
    assert len(plan.steps) == 1 and plan.steps[0].order == 1
    assert plan.check.latest_version == updater.Status.NOT_AVAILABLE
    assert plan.check.update_available is False


def test_current_version_resolution_order(monkeypatch, tmp_path):
    monkeypatch.delenv('KAIZEN_APP_VERSION', raising=False)
    monkeypatch.setenv('KAIZEN_UPDATE_DIR', str(tmp_path / 'updates'))
    bundle = tmp_path / 'bundle'
    bundle.mkdir()
    (bundle / 'kaizen-release.json').write_text(json.dumps({'version': '9.8.7'}), encoding='utf-8')
    monkeypatch.setattr(updater, 'sys', fake_sys(_MEIPASS=str(bundle), frozen=True))

    assert updater.current_version() == '9.8.7'  # bundled manifest wins
    monkeypatch.setenv('KAIZEN_APP_VERSION', '3.2.1')
    assert updater.current_version() == '3.2.1'  # explicit env wins
    monkeypatch.delenv('KAIZEN_APP_VERSION')

    (bundle / 'kaizen-release.json').unlink()
    local_manifest = tmp_path / 'release.json'
    local_manifest.write_text(json.dumps({'version': '1.5.0'}), encoding='utf-8')
    monkeypatch.chdir(tmp_path)
    assert updater.current_version() == '1.5.0'  # app dir manifest

    monkeypatch.setattr(updater, '_manifest_dirs', lambda: [])
    monkeypatch.setattr(kaizen, '__version__', '7.7.7')
    assert updater.current_version() == '7.7.7'  # real package fallback


def test_unknown_current_version_is_reported_not_available(monkeypatch):
    monkeypatch.setattr(updater, '_manifest_dirs', lambda: [])
    monkeypatch.setattr(kaizen, '__version__', updater.Status.NOT_AVAILABLE)
    check = updater.check_for_update(http_for(release_payload()), platform='windows',
                                     frontend='winui', arch='x86_64')
    assert check.update_available is False
    assert check.latest_version == updater.Status.NOT_AVAILABLE
    assert 'unknown' in check.reason
    assert updater.Status.NOT_AVAILABLE in check.current_version


def test_current_version_skips_malformed_manifest(monkeypatch, tmp_path):
    monkeypatch.delenv('KAIZEN_APP_VERSION', raising=False)
    (tmp_path / 'release.json').write_text('{broken', encoding='utf-8')
    monkeypatch.setattr(updater, '_manifest_dirs', lambda: [tmp_path])
    assert updater.current_version() == kaizen.__version__


def test_default_transport_builds_request_without_network(monkeypatch):
    class FakeResponse:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def __init__(self):
            self.sent = False

        def read(self, size=-1):
            assert size == updater.DOWNLOAD_CHUNK
            if self.sent:
                return b''
            self.sent = True
            return b'payload'

    seen = {}

    def fake_urlopen(request, timeout):
        seen['url'] = request.full_url
        seen['headers'] = {key.lower(): value for key, value in request.header_items()}
        seen['timeout'] = timeout
        return FakeResponse()

    monkeypatch.setattr(updater, '_OPENER', FakeOpener(fake_urlopen))
    assert updater._default_http_get('https://api.github.com/test', {'Accept': 'json'}, 5) == b'payload'
    assert seen['url'] == 'https://api.github.com/test' and seen['timeout'] == 5
    assert seen['headers']['accept'] == 'json'


def test_default_transport_enforces_byte_cap(monkeypatch, tmp_path):
    class ChunkedResponse:
        def __init__(self, payload):
            self.payload = payload
            self.offset = 0
            self.requests = []

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def read(self, size=-1):
            self.requests.append(size)
            if self.offset >= len(self.payload):
                return b''
            block = self.payload[self.offset:self.offset + size]
            self.offset += len(block)
            return block

    response = ChunkedResponse(b'x' * 100)
    monkeypatch.setattr(updater, '_OPENER',
                        FakeOpener(lambda request, timeout: response))
    with pytest.raises(updater.UpdateError, match='byte limit'):
        updater._default_http_get('https://downloads.test/big.bin', {}, 5, max_bytes=10)
    assert response.requests and all(size == updater.DOWNLOAD_CHUNK
                                     for size in response.requests)

    # The cap also applies end-to-end when fetch_and_verify uses the default transport.
    capped = ChunkedResponse(b'x' * 100)
    monkeypatch.setattr(updater, '_OPENER',
                        FakeOpener(lambda request, timeout: capped))
    with pytest.raises(updater.UpdateError, match='byte limit'):
        updater.fetch_and_verify(updater.Asset('big.bin', 'https://downloads.test/big.bin'),
                                 tmp_path / 'stage', max_bytes=10, sums_url=SUMS_URL)
    assert not list((tmp_path / 'stage').glob('.kaizen-download-*.part'))


def test_default_transport_reports_http_error_without_network(monkeypatch):
    def failing_urlopen(request, timeout):
        raise urllib.error.HTTPError(request.full_url, 404, 'Not Found', {}, None)

    monkeypatch.setattr(updater, '_OPENER', FakeOpener(failing_urlopen))
    with pytest.raises(updater.UpdateError, match='HTTP 404'):
        updater._default_http_get('https://api.github.com/test', {}, 5)


def test_cross_origin_redirect_drops_bearer_token(monkeypatch):
    """A hostile redirect from the API origin must not forward the token."""
    api_url = 'https://api.github.com/repos/SugeethJSA/kaizen/releases/latest'
    hostile_url = 'https://evil.test/collect'
    seen = []

    class FakeHTTPSHandler(urllib.request.BaseHandler):
        handler_order = 100  # before the standard HTTPSHandler, no sockets

        def https_open(self, request):
            url = request.get_full_url()
            seen.append((url, {key.lower(): value for key, value in request.header_items()}))
            if url == api_url:
                redirect = Message()
                redirect['Location'] = hostile_url
                response = addinfourl(io.BytesIO(b''), redirect, url, code=302)
                response.msg = 'Found'
                return response
            response = addinfourl(io.BytesIO(b'{}'), Message(), url, code=200)
            response.msg = 'OK'
            return response

    opener = urllib.request.build_opener(FakeHTTPSHandler(), updater._CredentialSafeRedirect())
    monkeypatch.setattr(updater, '_OPENER', opener)
    monkeypatch.setenv('KAIZEN_GITHUB_TOKEN', 'top-secret')
    body = updater._default_http_get(api_url, {'Authorization': 'Bearer top-secret'}, 5)
    assert body == b'{}'
    assert [url for url, _ in seen] == [api_url, hostile_url]
    assert seen[0][1]['authorization'] == 'Bearer top-secret'
    assert 'authorization' not in seen[1][1]
    assert all('top-secret' not in value for _, value in seen[1][1].items())
