# -*- coding: utf-8 -*-
"""Honest orchestration for the updater and FFmpeg options.

This module wires the already-committed core modules (``kaizen.updater`` and
``kaizen.ffmpeg_options``) together for the CLI, the frozen engine and the
native desktop frontends.  It deliberately does *not* reimplement the core.

Nothing here claims an installation finished.  A Windows installer is only
*launched*, a macOS DMG is only *opened*, and an AppImage is only *replaced*;
the running app verifies the new version after a restart.  Consequently the
``success`` key is True only when the updater core itself reports a verified
install (which these unsigned builds never do until the next run).

Importing this module performs no network, process or stdin work.  All I/O
happens inside the explicit entry points below.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

from . import ffmpeg_options, updater


def _asset_payload(asset) -> dict | None:
    """JSON-safe description of the selected release asset (or None)."""
    if asset is None:
        return None
    return {
        'name': asset.name,
        'url': asset.url,
        'size': asset.size,
        'digest': asset.digest,
    }


def _phases(plan, *, executed_actions=()) -> list[dict]:
    """Plan steps with an explicit ``executed`` flag (never imply work done).

    Only the actions actually reached are marked; the caller updates the flags
    as the orchestration progresses. A plan is a description of intent, not a
    record of work, so nothing is marked executed merely because it was planned.
    """
    done = set(executed_actions)
    return [
        {
            'order': step.order,
            'action': step.action,
            'detail': step.detail,
            'state': step.state,
            'phases': list(step.phases),
            'executed': step.action in done,
        }
        for step in plan.steps
    ]


def _mark_phase(phases: list[dict], action: str) -> None:
    """Record that a planned action really ran (idempotent)."""
    for phase in phases:
        if phase['action'] == action:
            phase['executed'] = True


def _cleanup_payload(report) -> dict:
    return {
        'removed': list(report),
        'failed': list(getattr(report, 'failed', [])),
    }


def _apply_payload(result) -> dict:
    """Reflect an ApplyResult exactly; never upgrade 'started' to 'installed'."""
    return {
        'status': result.status,
        'message': result.message,
        'started': bool(result.started),
        'replaced': bool(result.replaced),
        'success': bool(result.success),
        'state': result.state,
        'path': str(result.path) if result.path else None,
        'backup': str(result.backup) if result.backup else None,
        'argv': list(result.argv),
    }


def _default_sums_url(asset_url: str) -> str:
    """Match updater.plan_update's checksum URL derivation."""
    return (f'{asset_url.rsplit("/", 1)[0]}/{updater.SUMS_NAME}'
            if '/' in asset_url else updater.SUMS_NAME)


def _detect_appimage_path() -> Path | None:
    """Locate the running AppImage without inventing a path or version."""
    candidates = [
        os.environ.get('KAIZEN_CURRENT_APPIMAGE'),
        os.environ.get('APPIMAGE'),
    ]
    argv0 = sys.argv[0] if sys.argv else ''
    if argv0 and str(argv0).lower().endswith('.appimage'):
        candidates.append(argv0)
    for value in candidates:
        if not value:
            continue
        path = Path(value)
        if path.is_file():
            return path
    return None


def _apply(asset, staged: Path, system: str, app_dir, current_image_path):
    """Dispatch to the single honest apply method for this platform."""
    if system == updater.Platform.WINDOWS:
        return updater.apply_windows_inno(staged, app_dir, restart=True)
    if system == updater.Platform.MACOS:
        return updater.apply_macos(staged)
    if system == updater.Platform.LINUX:
        image = current_image_path or _detect_appimage_path()
        if image is None:
            raise updater.UpdateError(
                'Cannot apply AppImage: no current image was found. '
                'Set KAIZEN_CURRENT_APPIMAGE to the running AppImage path.'
            )
        return updater.apply_appimage(staged, image)
    raise updater.UpdateError(f'No supported apply method for platform {system!r}')


def perform_update(
    http_get=None,
    *,
    check_only: bool = False,
    repo: str = updater.DEFAULT_REPO,
    api_base: str = updater.DEFAULT_API_BASE,
    include_prerelease: bool = False,
    timeout: float = updater.DEFAULT_TIMEOUT,
    platform: str | None = None,
    frontend: str | None = None,
    arch: str | None = None,
    current: str | None = None,
    dest_dir: str | Path | None = None,
    sums_url: str | None = None,
    app_dir: str | Path | None = None,
    current_image_path: str | Path | None = None,
) -> dict:
    """Check, and optionally download, verify and apply, a desktop release.

    Returns a JSON-serializable report.  ``ok`` means the orchestration itself
    completed without a fatal error; ``success`` means an installation was
    *actually verified* and is therefore False for launched installers and
    replaced AppImages until the new version runs.
    """
    payload = {
        'mode': 'check' if check_only else 'apply',
        'type': 'update',
        'platform': platform,
        'frontend': frontend,
        'arch': arch,
        'check_only': bool(check_only),
        'current_version': None,
        'latest_version': updater.Status.NOT_AVAILABLE,
        'update_available': False,
        'reason': '',
        'asset': None,
        'phases': [],
        'state': updater.UpdateState.IDLE,
        'verified': False,
        'downloaded': None,
        'download_removed': False,
        'download_note': None,
        'apply': None,
        'restart_instructions': '',
        'rollback_notes': '',
        'cleanup': {'removed': [], 'failed': []},
        'error': None,
        'success': False,
        'ok': False,
    }
    try:
        system = platform or updater.detect_platform()
        front = frontend or updater.detect_frontend()
        machine = arch or updater.detect_arch()
        payload.update({'platform': system, 'frontend': front, 'arch': machine})

        plan = updater.plan_update(
            http_get, repo=repo, api_base=api_base,
            include_prerelease=include_prerelease, timeout=timeout,
            platform=system, frontend=front, arch=machine, current=current,
            dest_dir=dest_dir, sums_url=sums_url, app_dir=app_dir,
            current_image_path=current_image_path,
        )
        check = plan.check
        payload.update({
            'current_version': check.current_version,
            'latest_version': check.latest_version,
            'update_available': check.update_available,
            'reason': check.reason,
            'asset': _asset_payload(check.selected_asset),
            # The check step has just run; every later step is unexecuted until
            # the code below actually reaches it.
            'phases': _phases(plan, executed_actions=('check',)),
            'state': plan.state,
            'restart_instructions': plan.restart_instructions,
            'rollback_notes': plan.rollback_notes,
        })
        if check_only or not check.update_available:
            payload['state'] = updater.UpdateState.IDLE if check_only else plan.state
            payload['ok'] = True
            return payload

        asset = check.selected_asset
        assert asset is not None  # check_for_update guarantees this
        target = Path(dest_dir) if dest_dir is not None else updater.staging_dir()
        staged = updater.fetch_and_verify(
            asset, target, http_get, sums_url or _default_sums_url(asset.url),
            expected_size=asset.size, timeout=timeout,
        )
        payload['downloaded'] = str(staged)
        payload['verified'] = True
        payload['state'] = updater.UpdateState.READY
        _mark_phase(payload['phases'], 'download+verify')

        result = _apply(asset, staged, system, app_dir, current_image_path)
        _mark_phase(payload['phases'], 'apply')
        payload['apply'] = _apply_payload(result)
        payload['state'] = result.state
        payload['success'] = bool(result.success)

        failed = result.state == updater.UpdateState.FAILED
        if failed:
            # Keep the verified asset so the user can retry without downloading
            # it again; report the interruption instead of hiding it.
            keep = [staged] if staged.is_file() else []
        else:
            keep = []
        report = updater.cleanup_staging(target, keep=keep)
        _mark_phase(payload['phases'], 'cleanup')
        payload['cleanup'] = _cleanup_payload(report)

        # A path to a file that no longer exists is not useful evidence. Report
        # honestly where the verified artifact went instead of dangling a path.
        removed = staged.name in payload['cleanup']['removed']
        if removed or not staged.is_file():
            payload['download_removed'] = True
            payload['download_note'] = (
                'Verified artifact removed during staging cleanup.'
                if removed else 'Verified artifact moved into the installed location.'
            )
            payload['downloaded'] = None
        payload['error'] = result.message if failed else None
        payload['ok'] = not failed
        return payload
    except (updater.UpdateError, OSError, ValueError) as exc:
        payload['error'] = f'{type(exc).__name__}: {exc}'
        payload['state'] = updater.UpdateState.FAILED
        payload['success'] = False
        payload['ok'] = False
        return payload


def _option_payload(option) -> dict:
    return {
        'name': option.name,
        'human_type': option.human_type,
        'raw_type': option.raw_type,
        'section': option.section,
        'description': option.description,
        'default': option.default,
        'default_human': option.default_human,
        'range_human': option.range_human,
        'flags': option.flags,
        'flags_human': list(option.flags_human),
        'flags_text': option.flags_text,
        'choices': [
            {'value': value, 'description': description, 'default': bool(is_default)}
            for value, description, is_default in option.choices
        ],
        'since': option.since,
        'deprecated': option.deprecated,
        'or_use': option.or_use,
        'notes': option.notes,
        'raw_line': option.raw_line,
    }


def ffmpeg_options_payload(section, component, executable: str = 'ffmpeg') -> dict:
    """Read FFmpeg's own help text and return readable, honest JSON data."""
    payload = {
        'mode': 'ffmpeg_options',
        'type': 'ffmpeg-options',
        'section': section,
        'component': component,
        'executable': executable,
        'text': '',
        'summary': '',
        'options': [],
        'count': 0,
        'notes': [],
        'error': None,
        'success': False,
    }
    try:
        help_data = ffmpeg_options.from_ffmpeg(
            executable or 'ffmpeg', section=section or None,
            component=component or None,
        )
    except (ValueError, RuntimeError, OSError) as exc:
        payload['error'] = f'{type(exc).__name__}: {exc}'
        return payload
    payload['text'] = help_data.render()
    payload['summary'] = help_data.summarize()
    payload['count'] = len(help_data)
    payload['notes'] = list(help_data.notes)
    payload['options'] = [_option_payload(option) for option in help_data]
    payload['success'] = True
    return payload


def dispatch(argv=None) -> dict:
    """Route the native engine's non-encoding flags to one entry point.

    ``--update`` defaults to check-only; ``--update apply`` (or the
    ``--apply`` flag) downloads, verifies and applies.  ``--ffmpeg-options``
    reads options from FFmpeg itself.  Unknown modes return an honest error dict.
    """
    args = list(sys.argv[1:] if argv is None else argv)

    def value_of(flag: str, default=None):
        if flag in args:
            index = args.index(flag)
            if index + 1 < len(args):
                return args[index + 1]
        return default

    if '--update' in args:
        # Both "--update check" and "--update apply" (and the --apply flag)
        # are accepted by the native frontends.
        apply_requested = ('--apply' in args
                           or (len(args) > args.index('--update') + 1
                               and args[args.index('--update') + 1] == 'apply'))
        return perform_update(
            check_only=not apply_requested,
            repo=value_of('--repo', updater.DEFAULT_REPO),
            include_prerelease='--include-prerelease' in args,
        )
    if '--ffmpeg-options' in args:
        return ffmpeg_options_payload(
            value_of('--section'), value_of('--component'),
            value_of('--executable', 'ffmpeg'),
        )
    return {
        'mode': 'unknown',
        'type': 'unknown',
        'error': f'No bridge mode found in argv: {args!r}',
        'success': False,
        'ok': False,
    }
