# -*- coding: utf-8 -*-
"""GTK page for honest, non-blocking desktop updates.

Importing this module performs no network, process or stdin work.  The updater
bridge is imported lazily inside :func:`build_updates`; every call to it runs on
a daemon thread and the result is delivered back to GTK with ``GLib.idle_add``.
The UI never claims an installation finished: apply status and restart
instructions are shown exactly as the updater core reported them.
"""
from __future__ import annotations

import inspect
import threading

from . import updater


def _text(value) -> str:
    return '' if value is None else str(value)


def _size_text(value) -> str:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return 'unknown'
    return f'{int(value):,} bytes'


def _status_text(payload: dict) -> str:
    """A brief, factual status line; never 'installed' unless payload verified it."""
    error = _text(payload.get('error')).strip()
    if error:
        if payload.get('check_only'):
            return f'Not available. Update check failed: {error}'
        return f'Update failed: {error}'
    if payload.get('check_only'):
        latest = _text(payload.get('latest_version')) or updater.Status.NOT_AVAILABLE
        if payload.get('update_available'):
            return f'Update available: {latest}. Review the details, then download and install.'
        if latest == updater.Status.NOT_AVAILABLE:
            reason = _text(payload.get('reason')).strip() or 'No release information was returned.'
            return reason if reason.lower().startswith('not available') else f'Not available. {reason}'
        return f'Already up to date ({_text(payload.get("current_version")) or "unknown"}).'
    apply = payload.get('apply')
    if isinstance(apply, dict) and apply:
        if apply.get('success'):
            return 'The updater reports a verified installation. Restart if prompted.'
        return ('Update started or file replaced; installation is NOT verified. '
                'Follow the restart instructions below.')
    return 'No apply result was reported.'


def _apply_status_text(apply: dict) -> str:
    status = _text(apply.get('status')).strip() or 'unknown'
    explanations = {
        updater.Status.STARTED: 'installer launched, not installed yet',
        updater.Status.OPENED: 'installer opened, approval and install still needed',
        updater.Status.REPLACED: 'file replaced, new version not verified until restart',
        updater.Status.ROLLED_BACK: 'previous version restored',
        updater.Status.FAILED: 'failed',
        updater.Status.NOT_AVAILABLE: 'Not available',
    }
    suffix = explanations.get(status)
    return f'{status} ({suffix})' if suffix else status


def _details_text(payload: dict | None) -> str:
    """Turn one bridge payload into readable evidence, with no invented values."""
    if not isinstance(payload, dict) or not payload:
        return ('No update information yet. Use "Check for updates" to contact GitHub, '
                'or enable automatic checks above. Checks are read-only.')
    lines = [
        f'Current version: {_text(payload.get("current_version")) or "unknown"}',
        f'Latest version: {_text(payload.get("latest_version")) or updater.Status.NOT_AVAILABLE}',
        f"Update available: {'yes' if payload.get('update_available') else 'no'}",
    ]
    reason = _text(payload.get('reason')).strip()
    if reason:
        lines.append(f'Reason: {reason}')
    asset = payload.get('asset')
    if isinstance(asset, dict) and asset:
        lines.append(f'Release asset: {_text(asset.get("name")) or "unknown"}')
        lines.append(f'Asset size: {_size_text(asset.get("size"))}')
        digest = _text(asset.get('digest')).strip()
        if digest:
            lines.append(f'Release-provided digest: {digest}')
    else:
        lines.append('Release asset: none selected')
    lines.append('Checksum verification against SHA256SUMS.txt: '
                 + ('passed' if payload.get('verified') else 'not completed'))
    lines.append(f'Downloaded artifact: {_text(payload.get("downloaded")) or "none"}')
    note = _text(payload.get('download_note')).strip()
    if note:
        lines.append(f'Artifact note: {note}')
    phases = payload.get('phases')
    if isinstance(phases, list) and phases:
        lines.append('Steps:')
        for phase in phases:
            if not isinstance(phase, dict):
                continue
            flag = 'done' if phase.get('executed') else 'not run'
            lines.append(f'  - {_text(phase.get("action"))}: {flag} '
                         f'({_text(phase.get("state")) or "unknown"})')
    apply = payload.get('apply')
    if isinstance(apply, dict) and apply:
        lines.append(f'Apply status: {_apply_status_text(apply)}')
        lines.append(f'Apply state: {_text(apply.get("state")) or "unknown"}')
        message = _text(apply.get('message')).strip()
        if message:
            lines.append(f'Apply message: {message}')
        lines.append('Installation verified: '
                     + ('yes' if apply.get('success') else 'no - verify after restart'))
    else:
        lines.append('Apply status: not started')
    restart = _text(payload.get('restart_instructions')).strip()
    if restart:
        lines.append(f'Restart instructions: {restart}')
    rollback = _text(payload.get('rollback_notes')).strip()
    if rollback:
        lines.append(f'Rollback notes: {rollback}')
    cleanup = payload.get('cleanup')
    if isinstance(cleanup, dict):
        removed = [str(item) for item in (cleanup.get('removed') or [])]
        failed = [str(item) for item in (cleanup.get('failed') or [])]
        if removed or failed:
            lines.append('Staging cleanup: removed=' + (', '.join(removed) or 'none')
                         + '; failed=' + (', '.join(failed) or 'none'))
    error = _text(payload.get('error')).strip()
    if error:
        lines.append(f'Error: {error}')
    return '\n'.join(lines)


def accepts_check_only(checker) -> bool:
    """Support both checker(check_only=...) and simple checker() test doubles."""
    try:
        parameters = inspect.signature(checker).parameters.values()
    except (TypeError, ValueError):
        return True
    return any(parameter.name == 'check_only'
               or parameter.kind == inspect.Parameter.VAR_KEYWORD
               for parameter in parameters)


def install_enabled(payload, busy: bool = False) -> bool:
    """Install is offered only for a found asset and never while a job runs."""
    if busy or not isinstance(payload, dict) or payload.get('error'):
        return False
    return bool(payload.get('update_available')) and bool(payload.get('asset'))


def is_stale(generation: int, current_generation: int) -> bool:
    """True when a worker result belongs to an older, already-superseded request."""
    return generation != current_generation


def build_updates(checker=None, *, auto_check=False, on_auto_check_changed=None):
    """Build the Updates page.

    ``checker`` defaults to :func:`kaizen.update_bridge.perform_update` and is
    injectable for tests.  ``on_auto_check_changed(enabled)`` lets the caller
    persist the switch; it is called only for real user toggles.

    The returned widget also exposes ``check_for_updates()`` so the application
    can schedule periodic checks without reaching into internal widgets.
    """
    from gi.repository import Adw, GLib, Gtk

    if checker is None:
        from . import update_bridge
        checker = update_bridge.perform_update
    if not callable(checker):
        raise TypeError('checker must be callable')
    with_keyword = accepts_check_only(checker)

    page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16,
                   margin_top=24, margin_bottom=24, margin_start=24, margin_end=24)
    page.add_css_class('kaizen-page')
    title = Gtk.Label(label='Updates', xalign=0)
    title.add_css_class('title-1')
    page.append(title)
    intro = Gtk.Label(
        label=('Check for a newer Kaizen release. Checks only read GitHub release '
               'metadata; nothing is downloaded until you choose to install. '
               'Installers are launched and AppImages are replaced, not verified '
               'as installed until the new version starts.'),
        xalign=0, wrap=True)
    intro.set_max_width_chars(72)
    intro.add_css_class('dim-label')
    page.append(intro)

    group = Adw.PreferencesGroup(
        title='Automatic checks',
        description='Off by default. When enabled, GitHub is checked about once an hour.')
    switch = Adw.SwitchRow(title='Check for updates automatically',
                           subtitle='A check is read-only; installing always needs your confirmation.')
    switch.set_active(bool(auto_check))

    def toggled(*_):
        if on_auto_check_changed is not None:
            on_auto_check_changed(switch.get_active())

    switch.connect('notify::active', toggled)
    group.add(switch)
    page.append(group)

    actions = Gtk.Box(spacing=8, halign=Gtk.Align.START)
    check_button = Gtk.Button(label='Check for updates')
    check_button.set_tooltip_text('Read release metadata only; no download or install.')
    install_button = Gtk.Button(label='Download & install update')
    install_button.add_css_class('suggested-action')
    install_button.set_sensitive(False)
    install_button.set_tooltip_text(
        'Enabled only after a check finds a matching release asset. '
        'Installation is not verified until you restart Kaizen.')
    actions.append(check_button)
    actions.append(install_button)
    page.append(actions)

    status = Gtk.Label(label='No update information yet.', xalign=0, wrap=True, selectable=True)
    page.append(status)
    error_label = Gtk.Label(label='', xalign=0, wrap=True, selectable=True)
    error_label.add_css_class('kaizen-update-error')
    error_label.set_visible(False)
    page.append(error_label)
    details = Gtk.TextView(editable=False, monospace=False, wrap_mode=Gtk.WrapMode.WORD_CHAR)
    details.get_buffer().set_text(_details_text(None))
    scroll = Gtk.ScrolledWindow(vexpand=True, min_content_height=220,
                                hscrollbar_policy=Gtk.PolicyType.NEVER)
    scroll.set_child(details)
    page.append(scroll)

    state = {'generation': 0, 'payload': None, 'busy': False}

    def refresh_buttons():
        check_button.set_sensitive(not state['busy'])
        install_button.set_sensitive(install_enabled(state['payload'], state['busy']))

    def show(payload, check_only):
        state['payload'] = payload
        if not isinstance(payload, dict):
            payload = {'ok': False, 'error': 'Updater returned an invalid result.',
                       'check_only': check_only}
        message = _text(payload.get('error')).strip()
        error_label.set_text('Error: ' + message if message else '')
        error_label.set_visible(bool(message))
        status.set_text(_status_text(payload))
        details.get_buffer().set_text(_details_text(payload))
        refresh_buttons()

    def finish(generation, check_only, payload):
        if is_stale(generation, state['generation']):
            return False  # a newer request owns the widgets now
        state['busy'] = False
        show(payload, check_only)
        return False

    def request(check_only):
        state['generation'] += 1
        generation = state['generation']
        state['busy'] = True
        state['payload'] = None
        check_button.set_sensitive(False)
        install_button.set_sensitive(False)
        error_label.set_visible(False)
        error_label.set_text('')
        details.get_buffer().set_text('')
        status.set_text('Checking for updates…' if check_only else 'Downloading and applying update…')

        def work():
            try:
                payload = checker(check_only=check_only) if with_keyword else checker()
            except Exception as exc:  # network, filesystem or injected test error
                payload = {'ok': False, 'check_only': check_only,
                           'error': f'{type(exc).__name__}: {exc}'}
            GLib.idle_add(finish, generation, check_only, payload)

        threading.Thread(target=work, daemon=True).start()

    check_button.connect('clicked', lambda *_: request(True))
    install_button.connect('clicked', lambda *_: request(False))
    page.check_for_updates = lambda: request(True)
    page.is_busy = lambda: bool(state['busy'])
    return page
