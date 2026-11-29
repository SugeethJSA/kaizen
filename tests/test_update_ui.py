"""Pure, PyGObject-free checks for the GTK update page's honest reporting.

Everything imported here works on stdlib Python: ``gi`` is only imported inside
``build_updates`` and no test constructs a widget or touches the network.
"""
import pytest

from kaizen import update_bridge, update_ui, updater
from kaizen.gui import load_ui_state, merge_ui_state, parse_ui_state, save_ui_state


BANNED_COMPLETION_CLAIMS = (
    'installed successfully', 'installation complete', 'install complete',
    'installation finished', 'install finished', 'is installed',
)


def _offline_get(*_args, **_kwargs):
    raise OSError('offline test')


def _check_payload(**changes):
    """A check-only payload with the keys update_bridge.perform_update returns."""
    payload = {
        'mode': 'check', 'type': 'update', 'check_only': True,
        'current_version': '2.0.0', 'latest_version': '2.1.0',
        'update_available': True,
        'reason': 'Newer release 2.1.0 available.',
        'asset': {'name': 'Kaizen-2.1.0-linux-x86_64.AppImage',
                  'url': 'https://example.invalid/asset', 'size': 1024,
                  'digest': 'sha256:' + 'a' * 64},
        'phases': [{'order': 1, 'action': 'check', 'detail': 'checked',
                    'state': 'checking', 'phases': [], 'executed': True}],
        'state': 'idle', 'verified': False, 'downloaded': None,
        'apply': None, 'restart_instructions': 'No restart needed.',
        'rollback_notes': 'No changes were made.',
        'cleanup': {'removed': [], 'failed': []},
        'error': None, 'success': False, 'ok': True,
    }
    payload.update(changes)
    return payload


def _apply_payload(**changes):
    """An apply payload whose installer only started (never verified)."""
    payload = _check_payload(
        mode='apply', check_only=False, state=updater.UpdateState.RESTART_REQUIRED,
        verified=True, downloaded='/tmp/Kaizen-2.1.0.AppImage',
        apply={
            'status': updater.Status.STARTED,
            'message': 'Installer launched silently; installation is not verified.',
            'started': True, 'replaced': False, 'success': False,
            'state': updater.UpdateState.RESTART_REQUIRED, 'path': '/tmp/installer.exe',
            'backup': None, 'argv': [],
        },
        restart_instructions='restart_required: quit Kaizen; the installer restarts it.',
        rollback_notes='Uninstall this version in Windows Settings > Apps.',
        success=False, ok=True,
    )
    payload.update(changes)
    return payload


def test_bridge_payload_shape_is_supported():
    """The fake data mirrors the real bridge's keys, produced fully offline."""
    payload = update_bridge.perform_update(_offline_get, check_only=True)
    expected = {'ok', 'error', 'update_available', 'latest_version', 'reason',
                'asset', 'phases', 'verified', 'downloaded', 'apply',
                'restart_instructions', 'rollback_notes', 'cleanup',
                'state', 'success', 'check_only'}
    assert expected.issubset(payload)
    assert payload['update_available'] is False
    # An offline check is reported by the bridge through reason/latest_version,
    # not through the error key; both are reflected honestly in the status.
    assert 'Not available' in update_ui._status_text(payload)
    assert 'offline test' in update_ui._status_text(payload)


def test_check_only_text_never_claims_install_completed():
    payload = _check_payload()
    status = update_ui._status_text(payload)
    details = update_ui._details_text(payload)
    assert 'Update available: 2.1.0' in status
    assert 'Apply status: not started' in details
    assert 'Installation verified: no' not in details  # no apply happened at all
    for text in (status, details):
        lowered = text.lower()
        assert not any(claim in lowered for claim in BANNED_COMPLETION_CLAIMS)


def test_started_apply_text_never_claims_install_completed():
    payload = _apply_payload()
    status = update_ui._status_text(payload)
    details = update_ui._details_text(payload)
    assert 'NOT verified' in status
    assert 'started (installer launched, not installed yet)' in details
    assert 'Installation verified: no - verify after restart' in details
    assert 'Restart instructions: restart_required:' in details
    assert 'Rollback notes:' in details
    for text in (status, details):
        lowered = text.lower()
        assert not any(claim in lowered for claim in BANNED_COMPLETION_CLAIMS)


def test_only_verified_success_may_say_verified():
    payload = _apply_payload(success=True,
                             apply=dict(_apply_payload()['apply'], success=True))
    status = update_ui._status_text(payload)
    details = update_ui._details_text(payload)
    assert 'verified installation' in status
    assert 'Installation verified: yes' in details


def test_install_button_gating():
    payload = _check_payload()
    assert update_ui.install_enabled(payload) is True
    assert update_ui.install_enabled(payload, busy=True) is False
    assert update_ui.install_enabled(dict(payload, update_available=False)) is False
    assert update_ui.install_enabled(dict(payload, asset=None)) is False
    assert update_ui.install_enabled(dict(payload, error='Network error')) is False
    assert update_ui.install_enabled(None) is False
    assert update_ui.install_enabled({}) is False


def test_checker_signature_detection():
    def no_args():
        return {}

    def keyword_only(*, check_only=False):
        return {}

    def named(check_only=False):
        return {}

    def unrelated(value=1):
        return {}

    assert update_ui.accepts_check_only(no_args) is False
    assert update_ui.accepts_check_only(unrelated) is False
    assert update_ui.accepts_check_only(keyword_only) is True
    assert update_ui.accepts_check_only(named) is True
    assert update_ui.accepts_check_only(lambda *a, **kw: {}) is True


def test_stale_generation_is_discarded():
    assert update_ui.is_stale(1, 2) is True   # superseded result
    assert update_ui.is_stale(2, 2) is False  # current result


def test_ui_json_helpers_preserve_keys_and_tolerate_bad_json(tmp_path):
    assert parse_ui_state('{"introduced": true, "auto_check": true}') == {
        'introduced': True, 'auto_check': True}
    assert parse_ui_state('{not json') == {}
    assert parse_ui_state('[]') == {}
    assert parse_ui_state(None) == {}
    assert merge_ui_state({'introduced': True}, auto_check=False) == {
        'introduced': True, 'auto_check': False}

    path = tmp_path / 'kaizen' / 'ui.json'
    path.parent.mkdir(parents=True)
    path.write_text('{"introduced": true}', encoding='utf-8')
    assert save_ui_state(path, auto_check=True) == {
        'introduced': True, 'auto_check': True}
    assert load_ui_state(path) == {'introduced': True, 'auto_check': True}

    path.write_text('broken{', encoding='utf-8')
    assert save_ui_state(path, introduced=True) == {'introduced': True}
    assert load_ui_state(path) == {'introduced': True}


@pytest.mark.parametrize('payload', [_check_payload(), _apply_payload()])
def test_details_are_readable_multiline_text(payload):
    details = update_ui._details_text(payload)
    assert 'Current version: 2.0.0' in details
    assert 'Latest version: 2.1.0' in details
    assert 'Reason:' in details
    assert 'Release asset:' in details
    assert 'Checksum verification against SHA256SUMS.txt:' in details
    assert details.count('\n') >= 8
