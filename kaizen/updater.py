# -*- coding: utf-8 -*-
"""Honest, offline-testable auto-update core for Kaizen desktop releases.

Nothing in this module claims an installation succeeded: a silent Windows
launch is only *started*, a macOS installer is only *opened*, and an AppImage
is only *replaced*.  Installation is verified by the running app after a
restart.  Downloads are accepted only after their SHA256 matches
``SHA256SUMS.txt``; partial files are always discarded.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import platform
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Iterable, NamedTuple

import kaizen

DEFAULT_REPO = 'SugeethJSA/kaizen'
DEFAULT_API_BASE = 'https://api.github.com'
DEFAULT_TIMEOUT = 15.0
SUMS_NAME = 'SHA256SUMS.txt'
RESTART_REQUIRED = 'restart_required'
DOWNLOAD_CHUNK = 65536
DEFAULT_MAX_BYTES = 512 * 1024 * 1024  # hard ceiling for any downloaded body
JSON_MAX_BYTES = 8 * 1024 * 1024       # release metadata is small

VERSION_RE = re.compile(
    r'(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)'
    r'(?:-([0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*))?'
)
HEX64_RE = re.compile(r'^[0-9a-fA-F]{64}$')
SUMS_LINE_RE = re.compile(r'^\s*([0-9a-fA-F]{64})\s+(?:\*\s*)?(.+?)\s*$')

HttpGet = Callable[[str, dict[str, str], float], bytes]


class UpdateError(Exception):
    """An update operation could not be completed honestly."""


class Channel:
    STABLE = 'stable'
    PRERELEASE = 'prerelease'


class Platform:
    WINDOWS = 'windows'
    MACOS = 'macos'
    LINUX = 'linux'


class Status:
    """What actually happened (never 'installed' until the app verifies it)."""

    NOT_AVAILABLE = 'Not available'
    STARTED = 'started'
    OPENED = 'opened verified installer'
    REPLACED = 'replaced'
    ROLLED_BACK = 'rolled_back'
    FAILED = 'failed'


class UpdateState:
    IDLE = 'idle'
    CHECKING = 'checking'
    DOWNLOADING = 'downloading'
    VERIFYING = 'verifying'
    READY = 'ready'
    APPLYING = 'applying'
    RESTART_REQUIRED = RESTART_REQUIRED
    FAILED = 'failed'


class SemVer(NamedTuple):
    """Parsed SemVer; ``prerelease`` holds dot-separated identifiers."""

    major: int
    minor: int
    patch: int
    prerelease: tuple[str, ...] = ()


# --------------------------------------------------------------------------
# Version and environment detection
# --------------------------------------------------------------------------

def parse_semver(value: str) -> SemVer:
    """Parse X.Y.Z or X.Y.Z-prerelease, tolerating a leading ``v`` on tags.

    Numeric prerelease identifiers may not have leading zeroes (the same rule
    as ``tools/release/metadata.py``).  Build metadata is deliberately absent.
    """
    if not isinstance(value, str):
        raise UpdateError('Version must be a string')
    text = value.strip()
    if text[:1] in ('v', 'V'):
        text = text[1:]
    match = VERSION_RE.fullmatch(text)
    if not match:
        raise UpdateError(f'Invalid SemVer: {value!r}')
    identifiers = tuple(match.group(4).split('.')) if match.group(4) else ()
    if any(part.isdigit() and len(part) > 1 and part.startswith('0') for part in identifiers):
        raise UpdateError(f'Invalid SemVer (leading zero in prerelease): {value!r}')
    return SemVer(int(match.group(1)), int(match.group(2)), int(match.group(3)), identifiers)


def _precedence_key(value: str | SemVer) -> tuple:
    parsed = parse_semver(value) if isinstance(value, str) else value
    # A stable release outranks any prerelease with the same X.Y.Z.
    if parsed.prerelease:
        parts = tuple((0, int(part)) if part.isdigit() else (1, part) for part in parsed.prerelease)
        prerelease_key: tuple = (0, parts)
    else:
        prerelease_key = (1,)
    return (parsed.major, parsed.minor, parsed.patch, prerelease_key)


def compare_versions(first: str, second: str) -> int:
    """Return -1, 0 or 1 for the SemVer precedence of two version strings."""
    left, right = _precedence_key(first), _precedence_key(second)
    return (left > right) - (left < right)


def is_newer(candidate: str, current: str, include_prerelease: bool = False) -> bool:
    """True only when candidate has higher precedence and is an allowed channel."""
    if compare_versions(candidate, current) <= 0:
        return False
    if parse_semver(candidate).prerelease and not include_prerelease:
        return False
    return True


def detect_platform() -> str:
    name = sys.platform.lower()
    if name.startswith('win'):
        return Platform.WINDOWS
    if name == 'darwin':
        return Platform.MACOS
    if name.startswith('linux'):
        return Platform.LINUX
    raise UpdateError(f'Unsupported platform: {sys.platform}')


def detect_arch() -> str:
    machine = platform.machine().strip().lower()
    if machine in ('x86_64', 'amd64', 'x64'):
        return 'x86_64'
    if machine in ('arm64', 'aarch64'):
        return 'arm64'
    return machine or 'unknown'


def detect_frontend() -> str:
    """Identify which packaged frontend is running (or ``cli`` for source)."""
    system = detect_platform()
    override = os.environ.get('KAIZEN_FRONTEND', '').strip().lower()
    if system == Platform.WINDOWS:
        executable = Path(sys.executable).name.lower()
        if override in ('gtk', 'gnome', 'gnome-windows') or 'gnome' in executable:
            return 'gnome-windows'
        return 'winui'
    if system == Platform.MACOS:
        return 'macos'
    if override in ('cli', 'headless'):
        return 'cli'
    if override == 'appimage' or os.environ.get('APPIMAGE') or getattr(sys, 'frozen', False):
        return 'appimage'
    return 'gtk'


def detect_channel() -> str:
    try:
        return Channel.PRERELEASE if parse_semver(current_version()).prerelease else Channel.STABLE
    except UpdateError:
        return Channel.STABLE


def _manifest_dirs() -> list[Path]:
    dirs: list[Path] = []
    bundle = getattr(sys, '_MEIPASS', None)
    if bundle:
        dirs.append(Path(bundle))
    app_dir = os.environ.get('KAIZEN_APP_DIR', '').strip()
    if app_dir:
        dirs.append(Path(app_dir))
    dirs.append(Path.cwd())
    dirs.append(Path(sys.executable).resolve().parent)
    # kaizen/updater.py -> repository/application root.
    dirs.append(Path(__file__).resolve().parent.parent)
    unique: list[Path] = []
    for directory in dirs:
        if directory not in unique:
            unique.append(directory)
    return unique


def current_version() -> str:
    """Resolve the running app version without ever inventing one."""
    override = os.environ.get('KAIZEN_APP_VERSION', '').strip()
    if override:
        return override
    for directory in _manifest_dirs():
        for filename in ('kaizen-release.json', 'release.json'):
            manifest = directory / filename
            if not manifest.is_file():
                continue
            try:
                data = json.loads(manifest.read_text(encoding='utf-8-sig'))
                version = data.get('version') if isinstance(data, dict) else None
                if not isinstance(version, str) or not version.strip():
                    continue
                parse_semver(version)  # reject junk rather than inventing a version
                return version.strip()
            except (OSError, ValueError, UnicodeError, UpdateError):
                continue
    # No fabricated fallback: an unknown version is reported as unavailable.
    return getattr(kaizen, '__version__', Status.NOT_AVAILABLE)


# --------------------------------------------------------------------------
# GitHub Releases data
# --------------------------------------------------------------------------

@dataclass(frozen=True)
class Asset:
    name: str
    url: str
    size: int | None = None
    digest: str | None = None


@dataclass(frozen=True)
class Release:
    tag: str
    version: str
    name: str
    notes: str
    prerelease: bool
    draft: bool
    assets: tuple[Asset, ...] = ()

    @classmethod
    def from_github(cls, payload: dict) -> Release:
        if not isinstance(payload, dict):
            raise UpdateError('Release payload is not an object')
        tag = payload.get('tag_name')
        if not isinstance(tag, str) or not tag.strip():
            raise UpdateError('Release payload has no tag_name')
        tag = tag.strip()
        version = tag[1:] if tag[:1] in ('v', 'V') else tag
        parse_semver(version)
        raw_assets = payload.get('assets', [])
        if not isinstance(raw_assets, list):
            raise UpdateError('Release assets is not a list')
        assets: list[Asset] = []
        for item in raw_assets:
            if not isinstance(item, dict):
                continue
            name = item.get('name')
            if not isinstance(name, str) or not name:
                continue
            url = item.get('browser_download_url') or item.get('url') or ''
            size = item.get('size')
            size = int(size) if isinstance(size, (int, float)) and size >= 0 else None
            digest = item.get('digest')
            if not isinstance(digest, str):
                digest = None
            assets.append(Asset(name=name, url=str(url), size=size, digest=digest))
        return cls(
            tag=tag,
            version=version,
            name=str(payload.get('name') or tag),
            notes=str(payload.get('body') or ''),
            prerelease=bool(payload.get('prerelease', False)),
            draft=bool(payload.get('draft', False)),
            assets=tuple(assets),
        )


@dataclass(frozen=True)
class UpdateCheck:
    current_version: str
    latest_version: str
    update_available: bool
    release: Release | None = None
    selected_asset: Asset | None = None
    reason: str = ''


@dataclass(frozen=True)
class PlanStep:
    order: int
    action: str
    detail: str
    state: str = UpdateState.IDLE
    phases: tuple[str, ...] = ()


@dataclass(frozen=True)
class UpdatePlan:
    check: UpdateCheck
    steps: tuple[PlanStep, ...]
    restart_instructions: str
    rollback_notes: str
    state: str = UpdateState.READY

    def __iter__(self):
        return iter(self.steps)


@dataclass
class ApplyResult:
    """A factual report: ``success`` means *verified installed*, never assumed."""

    status: str
    message: str
    started: bool = False
    replaced: bool = False
    success: bool = False
    argv: list[str] = field(default_factory=list)
    path: Path | None = None
    backup: Path | None = None
    state: str = UpdateState.APPLYING


class CleanupReport(list[str]):
    """Removed staging names, plus items that could not be removed."""

    def __init__(self, removed: Iterable[str], failed: Iterable[str]):
        super().__init__(removed)
        self.failed: list[str] = list(failed)


def _github_headers() -> dict[str, str]:
    headers = {
        'User-Agent': f'Kaizen/{current_version()}',
        'Accept': 'application/vnd.github+json',
        'X-GitHub-Api-Version': '2022-11-28',
    }
    token = os.environ.get('KAIZEN_GITHUB_TOKEN', '').strip()
    if token:
        headers['Authorization'] = f'Bearer {token}'
    return headers


def _require_https(url: str, purpose: str) -> urllib.parse.SplitResult:
    """Reject anything that is not a named https URL."""
    parsed = urllib.parse.urlsplit(str(url))
    if parsed.scheme != 'https' or not parsed.hostname:
        raise UpdateError(f'{purpose} must be an https URL: {url!r}')
    return parsed


def _is_api_url(url: str, api_base: str) -> bool:
    """True only for URLs on the API origin (and optional path prefix)."""
    try:
        target = urllib.parse.urlsplit(str(url))
        base = urllib.parse.urlsplit(str(api_base))
        same_port = target.port == base.port
    except ValueError:
        return False
    if (target.scheme != 'https' or not target.hostname
            or target.hostname != base.hostname or not same_port):
        return False
    prefix = base.path.rstrip('/')
    return not prefix or target.path == prefix or target.path.startswith(prefix + '/')


def _headers_for_api(url: str, api_base: str) -> dict[str, str]:
    """Attach the Bearer token only when talking to the configured API origin."""
    headers = _github_headers()
    if not _is_api_url(url, api_base):
        headers.pop('Authorization', None)
    return headers


def _same_origin(first: str, second: str) -> bool:
    try:
        left, right = urllib.parse.urlsplit(str(first)), urllib.parse.urlsplit(str(second))
        return (left.scheme == right.scheme and left.hostname == right.hostname
                and left.port == right.port)
    except ValueError:
        return False


def _strip_credentials(headers: dict[str, str]) -> dict[str, str]:
    """Remove the Bearer header and any header carrying the configured token."""
    token = os.environ.get('KAIZEN_GITHUB_TOKEN', '').strip()
    safe: dict[str, str] = {}
    for key, value in headers.items():
        if key.lower() == 'authorization':
            continue
        if token and token in str(value):
            continue
        safe[key] = value
    return safe


class _CredentialSafeRedirect(urllib.request.HTTPRedirectHandler):
    """Cross-origin redirects must not inherit API credentials."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        redirected = super().redirect_request(req, fp, code, msg, headers, newurl)
        if redirected is None:
            return None
        _require_https(newurl, 'Redirect URL')
        if not _same_origin(newurl, req.get_full_url()):
            redirected.headers = _strip_credentials(redirected.headers)
            redirected.unredirected_hdrs = _strip_credentials(redirected.unredirected_hdrs)
        return redirected


# Built once: urllib follows redirects with the headers of the original request.
_OPENER = urllib.request.build_opener(_CredentialSafeRedirect())


def _default_http_get(url: str, headers: dict[str, str], timeout: float,
                      max_bytes: int = DEFAULT_MAX_BYTES) -> bytes:
    """Read a response in bounded chunks; never buffer an unbounded body."""
    if not isinstance(max_bytes, int) or isinstance(max_bytes, bool) or max_bytes < 0:
        raise UpdateError('max_bytes must be a non-negative integer')
    request = urllib.request.Request(url, headers=dict(headers), method='GET')
    try:
        with _OPENER.open(request, timeout=timeout) as response:
            chunks: list[bytes] = []
            total = 0
            while True:
                block = response.read(DOWNLOAD_CHUNK)
                if not block:
                    break
                total += len(block)
                if total > max_bytes:
                    raise UpdateError(
                        f'Download exceeds the {max_bytes} byte limit for {url}')
                chunks.append(block)
            return b''.join(chunks)
    except UpdateError:
        raise
    except urllib.error.HTTPError as exc:
        raise UpdateError(f'HTTP {exc.code} from GitHub') from exc
    except (urllib.error.URLError, OSError) as exc:
        raise UpdateError(f'Network error: {exc}') from exc


def _fetch_bytes(getter: HttpGet, url: str, headers: dict[str, str], timeout: float,
                 max_bytes: int | None = None) -> bytes:
    """Call an injected transport, reporting network failures honestly."""
    try:
        if max_bytes is not None and getter is _default_http_get:
            return getter(url, headers, timeout, max_bytes=max_bytes)
        return getter(url, headers, timeout)
    except UpdateError:
        raise
    except OSError as exc:
        raise UpdateError(f'Network error: {exc}') from exc


def _decode_json(blob: bytes | str, url: str):
    if isinstance(blob, bytes):
        text = blob.decode('utf-8', errors='replace')
    elif isinstance(blob, str):
        text = blob
    else:
        raise UpdateError(f'Expected bytes from {url}')
    try:
        return json.loads(text)
    except (ValueError, TypeError) as exc:
        raise UpdateError(f'Malformed JSON from {url}') from exc


def fetch_latest_release(
    http_get: HttpGet | None = None,
    repo: str = DEFAULT_REPO,
    api_base: str = DEFAULT_API_BASE,
    include_prerelease: bool = False,
    timeout: float = DEFAULT_TIMEOUT,
) -> Release:
    """Fetch the newest usable GitHub release; raise UpdateError on any failure."""
    getter = http_get or _default_http_get
    if not callable(getter):
        raise UpdateError('http_get must be callable')
    base = api_base.rstrip('/')
    url = (f'{base}/repos/{repo}/releases' if include_prerelease
           else f'{base}/repos/{repo}/releases/latest')
    _require_https(url, 'GitHub API URL')
    if not _is_api_url(url, api_base):
        raise UpdateError('GitHub API URL does not match api_base')
    headers = _headers_for_api(url, api_base)
    blob = _fetch_bytes(getter, url, headers, timeout, max_bytes=JSON_MAX_BYTES)
    payload = _decode_json(blob, url)
    if include_prerelease:
        if not isinstance(payload, list):
            raise UpdateError('GitHub releases response is not a list')
        candidates: list[Release] = []
        for item in payload:
            try:
                release = Release.from_github(item)
            except UpdateError:
                continue
            if not release.draft:
                candidates.append(release)
        if not candidates:
            raise UpdateError('No published release found')
        candidates.sort(key=lambda release: _precedence_key(release.version), reverse=True)
        return candidates[0]
    release = Release.from_github(payload)
    if release.draft or release.prerelease:
        raise UpdateError('Latest published release is a draft or prerelease')
    return release


def select_asset(
    assets: Iterable[Asset | dict],
    platform: str,
    frontend: str,
    version: str,
    arch: str,
) -> Asset | None:
    """Return the exact release asset for this install, or None honestly."""
    system = (platform or '').lower()
    front = (frontend or '').lower()
    machine = (arch or '').lower()
    base = version[1:] if version[:1] in ('v', 'V') else version
    if system == Platform.WINDOWS:
        if machine not in ('x86_64', 'amd64', 'x64'):
            return None
        if front in ('winui', 'cli'):
            name = f'Kaizen-{base}-windows-x64.exe'
        elif front in ('gnome-windows', 'gnome', 'gtk'):
            name = f'Kaizen-{base}-windows-gnome-x64.exe'
        else:
            return None
    elif system == Platform.LINUX:
        if machine not in ('x86_64', 'amd64', 'x64'):
            return None
        name = f'Kaizen-{base}-linux-x86_64.AppImage'
    elif system == Platform.MACOS:
        if machine in ('arm64', 'aarch64'):
            name = f'Kaizen-{base}-macos-arm64.dmg'
        elif machine in ('x86_64', 'amd64', 'x64'):
            name = f'Kaizen-{base}-macos-x86_64.dmg'
        else:
            return None
    else:
        return None
    for asset in assets or ():
        if isinstance(asset, dict):
            asset = Asset(
                name=str(asset.get('name') or ''),
                url=str(asset.get('url') or asset.get('browser_download_url') or ''),
                size=asset.get('size'),
                digest=asset.get('digest'),
            )
        if asset.name == name:
            return asset
    return None


def check_for_update(
    http_get: HttpGet | None = None,
    *,
    repo: str = DEFAULT_REPO,
    api_base: str = DEFAULT_API_BASE,
    include_prerelease: bool = False,
    timeout: float = DEFAULT_TIMEOUT,
    platform: str | None = None,
    frontend: str | None = None,
    arch: str | None = None,
    current: str | None = None,
) -> UpdateCheck:
    """Check for a usable newer release, returning honest status data offline too."""
    current_version_value = current or current_version()
    try:
        parse_semver(current_version_value)
    except UpdateError:
        return UpdateCheck(
            current_version_value or Status.NOT_AVAILABLE, Status.NOT_AVAILABLE, False,
            reason=f'{Status.NOT_AVAILABLE}: current version is unknown '
                   f'({current_version_value!r}); refusing to guess.',
        )
    system = platform or detect_platform()
    front = frontend or detect_frontend()
    machine = arch or detect_arch()
    try:
        release = fetch_latest_release(http_get, repo, api_base, include_prerelease, timeout)
    except UpdateError as exc:
        return UpdateCheck(
            current_version_value, Status.NOT_AVAILABLE, False,
            reason=f'{Status.NOT_AVAILABLE}: {exc}',
        )
    asset = select_asset(release.assets, system, front, release.version, machine)
    newer = is_newer(release.version, current_version_value,
                     include_prerelease=include_prerelease or release.prerelease)
    if not newer:
        return UpdateCheck(current_version_value, release.version, False, release, asset,
                           'Already up to date.')
    if asset is None:
        return UpdateCheck(
            current_version_value, release.version, False, release, None,
            f'Newer release {release.version} found, but no matching asset for '
            f'{system}/{front}/{machine}. Not available.',
        )
    return UpdateCheck(current_version_value, release.version, True, release, asset,
                       f'Newer release {release.version} available.')


# --------------------------------------------------------------------------
# Checksums and staged download
# --------------------------------------------------------------------------

def parse_sha256sums(text: str | bytes) -> dict[str, str]:
    """Parse ``SHA256SUMS.txt`` into ``{filename: lowercase_hex}``."""
    if isinstance(text, bytes):
        text = text.decode('utf-8', errors='replace')
    result: dict[str, str] = {}
    for line in (text or '').splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith('#') or stripped.startswith('\\'):
            continue
        match = SUMS_LINE_RE.match(line)
        if not match:
            continue
        name = match.group(2).strip()
        if name.startswith('./'):
            name = name[2:]
        result[name] = match.group(1).lower()
    return result


def sha256_file(path: str | Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open('rb') as stream:
        for block in iter(lambda: stream.read(65536), b''):
            digest.update(block)
    return digest.hexdigest()


def verify_checksum(path: str | Path, expected_hex: str) -> bool:
    """Compare a file's SHA256 to a 64-digit hex string (never guess a hash)."""
    if not isinstance(expected_hex, str) or not HEX64_RE.fullmatch(expected_hex.strip()):
        raise UpdateError('Expected checksum must be 64 hexadecimal digits')
    return hmac.compare_digest(sha256_file(path), expected_hex.strip().lower())


def _asset_fields(asset: Asset | dict) -> tuple[str, str, int | None]:
    if isinstance(asset, dict):
        name = str(asset.get('name') or '')
        url = str(asset.get('url') or asset.get('browser_download_url') or '')
        size = asset.get('size')
    else:
        name = getattr(asset, 'name', '')
        url = getattr(asset, 'url', '')
        size = getattr(asset, 'size', None)
    if not isinstance(name, str) or not name or Path(name).name != name:
        raise UpdateError('Asset name must be a plain filename')
    size = int(size) if isinstance(size, (int, float)) and size >= 0 else None
    return name, url, size


def fetch_and_verify(
    asset: Asset | dict,
    dest_dir: str | Path,
    http_get: HttpGet | None = None,
    sums_url: str | None = None,
    *,
    expected_size: int | None = None,
    timeout: float = DEFAULT_TIMEOUT,
    headers: dict[str, str] | None = None,
    max_bytes: int | None = None,
) -> Path:
    """Download to a temp file, verify size + SHA256, then atomically publish.

    A missing checksum entry, a size mismatch or a hash mismatch always deletes
    the partial file and raises UpdateError.  URLs must be https on one host,
    and the API token is never sent to asset or checksum endpoints.
    """
    name, url, asset_size = _asset_fields(asset)
    if not url:
        raise UpdateError(f'Asset {name} has no download URL')
    if not sums_url:
        sums_url = f'{url.rsplit("/", 1)[0]}/{SUMS_NAME}' if '/' in url else SUMS_NAME
    asset_origin = _require_https(url, 'Asset URL')
    sums_origin = _require_https(sums_url, 'SHA256SUMS URL')
    if asset_origin.hostname != sums_origin.hostname:
        raise UpdateError('Asset and SHA256SUMS URLs must use the same https host')
    getter = http_get or _default_http_get
    # Asset hosts are not API hosts: strip any caller-supplied bearer token
    # (and any other header carrying it).
    request_headers = _strip_credentials(headers or _github_headers())
    request_headers.setdefault('User-Agent', f'Kaizen/{current_version()}')
    wanted_size = expected_size if expected_size is not None else asset_size
    if max_bytes is None:
        limit = (DEFAULT_MAX_BYTES if wanted_size is None
                 else min(DEFAULT_MAX_BYTES, int(wanted_size) + 1))
    else:
        limit = int(max_bytes)
    if limit < 0:
        raise UpdateError('max_bytes must be non-negative')
    destination = Path(dest_dir)
    destination.mkdir(parents=True, exist_ok=True)
    fd, temporary_name = tempfile.mkstemp(prefix='.kaizen-download-', suffix='.part', dir=str(destination))
    partial = Path(temporary_name)
    try:
        payload = _fetch_bytes(getter, url, request_headers, timeout, max_bytes=limit)
        if isinstance(payload, str):
            payload = payload.encode('utf-8')
        if not isinstance(payload, bytes):
            raise UpdateError(f'Expected bytes for {name}')
        digest = hashlib.sha256()
        with os.fdopen(fd, 'wb') as stream:
            fd = -1
            for offset in range(0, len(payload), DOWNLOAD_CHUNK):
                chunk = payload[offset:offset + DOWNLOAD_CHUNK]
                stream.write(chunk)
                digest.update(chunk)
        if wanted_size is not None and len(payload) != int(wanted_size):
            raise UpdateError(f'Size mismatch for {name}: got {len(payload)}, expected {wanted_size}')
        sums = parse_sha256sums(_fetch_bytes(getter, sums_url, request_headers, timeout,
                                             max_bytes=JSON_MAX_BYTES))
        expected = sums.get(name)
        if not expected:
            raise UpdateError(f'No checksum entry for {name} in {SUMS_NAME}')
        if not hmac.compare_digest(digest.hexdigest(), expected):
            raise UpdateError(f'Checksum mismatch for {name}')
        final = destination / name
        os.replace(partial, final)
        return final
    except Exception:
        if fd != -1:
            try:
                os.close(fd)
            except OSError:
                pass
        try:
            partial.unlink(missing_ok=True)
        except OSError:
            pass
        raise


def staging_dir() -> Path:
    override = os.environ.get('KAIZEN_UPDATE_DIR', '').strip()
    if override:
        path = Path(override)
    else:
        system = detect_platform()
        if system == Platform.WINDOWS:
            local = os.environ.get('LOCALAPPDATA', '').strip()
            path = (Path(local) / 'Kaizen' / 'updates') if local else (
                Path.home() / 'AppData' / 'Local' / 'Kaizen' / 'updates')
        elif system == Platform.MACOS:
            path = Path.home() / 'Library' / 'Caches' / 'Kaizen' / 'updates'
        else:
            path = Path.home() / '.cache' / 'kaizen' / 'updates'
    path.mkdir(parents=True, exist_ok=True)
    return path


def cleanup_staging(path: str | Path | None = None,
                    keep: Iterable[str | Path] = ()) -> CleanupReport:
    """Remove staged artifacts; report removals and failures (never silently)."""
    root = Path(path) if path is not None else staging_dir()
    root = root.resolve()
    if not root.is_dir():
        return CleanupReport([], [])
    preserved = {Path(item).resolve() for item in keep}
    removed: list[str] = []
    failed: list[str] = []
    for item in root.iterdir():
        resolved = item.resolve()
        if resolved in preserved or any(path.is_relative_to(resolved) for path in preserved):
            continue
        try:
            if item.is_dir() and not item.is_symlink():
                shutil.rmtree(item)
            else:
                item.unlink()
            removed.append(item.name)
        except OSError as exc:
            failed.append(f'{item.name}: {exc}')
    return CleanupReport(removed, failed)


# --------------------------------------------------------------------------
# Honest per-platform apply operations
# --------------------------------------------------------------------------

def apply_windows_inno(installer_path: str | Path, app_dir: str | Path | None = None,
                       restart: bool = True) -> ApplyResult:
    """Launch a verified Inno Setup installer detached; never claim installation."""
    installer = Path(installer_path)
    if not installer.is_file():
        raise UpdateError(f'Installer not found: {installer}')
    argv = [str(installer), '/SILENT', '/SUPPRESSMSGBOXES', '/NORESTART',
            '/CLOSEAPPLICATIONS', '/RESTARTAPPLICATIONS']
    flags = getattr(subprocess, 'CREATE_NEW_PROCESS_GROUP', 0) | getattr(subprocess, 'DETACHED_PROCESS', 0)
    options: dict = {'creationflags': flags}
    if app_dir is not None:
        options['cwd'] = str(app_dir)
    try:
        subprocess.Popen(argv, **options)
    except OSError as exc:
        return ApplyResult(Status.FAILED, f'Could not launch installer: {exc}',
                           argv=argv, path=installer, state=UpdateState.FAILED)
    note = 'Kaizen should exit now. '
    note += ('The installer will restart it when finished.'
             if restart else 'Restart Kaizen manually when installation finishes.')
    return ApplyResult(
        Status.STARTED,
        'Installer launched silently; installation is not verified. ' + note,
        started=True, argv=argv, path=installer, state=UpdateState.RESTART_REQUIRED,
    )


def apply_appimage(image_path: str | Path, current_image_path: str | Path) -> ApplyResult:
    """Back up, atomically replace and mark executable; restore backup on failure."""
    new_image = Path(image_path)
    current = Path(current_image_path)
    if not new_image.is_file():
        raise UpdateError(f'New AppImage not found: {new_image}')
    if not current.is_file():
        raise UpdateError(f'Current AppImage not found: {current}')
    backup = Path(str(current) + '.bak')
    try:
        if backup.exists():
            backup.unlink()
        shutil.copy2(current, backup)
    except OSError as exc:
        return ApplyResult(Status.FAILED, f'Could not back up current AppImage: {exc}',
                           path=current, state=UpdateState.FAILED)
    try:
        os.replace(new_image, current)
    except OSError as exc:
        try:
            shutil.copy2(backup, current)
            return ApplyResult(Status.ROLLED_BACK,
                               f'Replacement failed ({exc}); previous AppImage restored.',
                               path=current, backup=backup, state=UpdateState.FAILED)
        except OSError as rollback_error:
            return ApplyResult(Status.FAILED,
                               f'Replacement failed ({exc}) and rollback failed ({rollback_error}).',
                               path=current, backup=backup, state=UpdateState.FAILED)
    try:
        current.chmod(current.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    except OSError as exc:
        try:
            shutil.copy2(backup, current)
        except OSError as rollback_error:
            return ApplyResult(
                Status.FAILED,
                f'Could not mark AppImage executable ({exc}) and rollback failed '
                f'({rollback_error}); the previous AppImage was NOT restored.',
                path=current, backup=backup, state=UpdateState.FAILED,
            )
        return ApplyResult(Status.ROLLED_BACK,
                           f'Could not mark AppImage executable ({exc}); previous AppImage restored.',
                           path=current, backup=backup, state=UpdateState.FAILED)
    return ApplyResult(
        Status.REPLACED,
        'New AppImage is in place and executable; restart Kaizen to load it. '
        'Installation is not verified until the new version runs.',
        replaced=True, path=current, backup=backup, state=UpdateState.RESTART_REQUIRED,
    )


def apply_macos(dmg_path: str | Path) -> ApplyResult:
    """Open a verified DMG; ad-hoc signed apps require user approval, not silent install."""
    dmg = Path(dmg_path)
    if not dmg.is_file():
        raise UpdateError(f'DMG not found: {dmg}')
    argv = ['open', str(dmg)]
    try:
        completed = subprocess.run(argv, check=False, capture_output=True, timeout=30)
    except (OSError, subprocess.SubprocessError) as exc:
        return ApplyResult(Status.FAILED, f'Could not open macOS installer: {exc}',
                           argv=argv, path=dmg, state=UpdateState.FAILED)
    if getattr(completed, 'returncode', 0):
        return ApplyResult(Status.FAILED, 'The macOS installer could not be opened.',
                           argv=argv, path=dmg, state=UpdateState.FAILED)
    return ApplyResult(
        Status.OPENED,
        'Opened verified installer; macOS Gatekeeper/user approval is required. '
        'This ad-hoc signed, not notarized build has no silent install. '
        'Installation is not verified.',
        started=True, argv=argv, path=dmg, state=UpdateState.RESTART_REQUIRED,
    )


def plan_update(
    http_get: HttpGet | None = None,
    *,
    repo: str = DEFAULT_REPO,
    api_base: str = DEFAULT_API_BASE,
    include_prerelease: bool = False,
    timeout: float = DEFAULT_TIMEOUT,
    platform: str | None = None,
    frontend: str | None = None,
    arch: str | None = None,
    current: str | None = None,
    dest_dir: str | Path | None = None,
    sums_url: str | None = None,
    app_dir: str | Path | None = None,
    current_image_path: str | Path | None = None,
) -> UpdatePlan:
    """Build an ordered, honest plan; it performs no network or file operations."""
    check = check_for_update(http_get, repo=repo, api_base=api_base,
                             include_prerelease=include_prerelease, timeout=timeout,
                             platform=platform, frontend=frontend, arch=arch, current=current)
    system = platform or detect_platform()
    steps = [PlanStep(1, 'check',
                      f'{check.current_version} -> {check.latest_version}: {check.reason}',
                      state=UpdateState.CHECKING)]
    if not check.update_available:
        return UpdatePlan(check, tuple(steps), 'No restart needed.', 'No changes were made.',
                          state=UpdateState.IDLE)
    asset = check.selected_asset
    assert asset is not None  # guaranteed by check_for_update
    target = Path(dest_dir) if dest_dir is not None else staging_dir()
    sums = sums_url or ((f'{asset.url.rsplit("/", 1)[0]}/{SUMS_NAME}')
                        if asset.url else SUMS_NAME)
    steps.append(PlanStep(
        2, 'download+verify',
        f'Download {asset.name} into {target}, check size and SHA256 against {sums}, '
        'and delete partial files on any mismatch.',
        state=UpdateState.VERIFYING,
        phases=(UpdateState.DOWNLOADING, UpdateState.VERIFYING),
    ))
    if system == Platform.WINDOWS:
        steps.append(PlanStep(
            3, 'apply',
            f'Launch verified {asset.name} detached with /SILENT /SUPPRESSMSGBOXES '
            '/NORESTART /CLOSEAPPLICATIONS /RESTARTAPPLICATIONS; the app exits and '
            'the installer restarts it; installation is not verified by this step.',
            state=UpdateState.APPLYING,
        ))
        restart = f'{RESTART_REQUIRED}: quit Kaizen; the installer restarts it when finished.'
        rollback = 'Uninstall this version in Windows Settings > Apps and reinstall the previous build.'
    elif system == Platform.MACOS:
        steps.append(PlanStep(
            3, 'apply',
            f'Open verified {asset.name} with `open`; user approval is required. '
            'This ad-hoc signed, not notarized build has no silent install.',
            state=UpdateState.APPLYING,
        ))
        restart = f'{RESTART_REQUIRED}: approve the installer and relaunch Kaizen.'
        rollback = 'Move the previous Kaizen.app back from Trash if the new build fails.'
    elif system == Platform.LINUX:
        steps.append(PlanStep(
            3, 'apply',
            f'Back up {current_image_path or "the current AppImage"} to .bak, atomically '
            f'replace it with {asset.name}, then chmod +x.',
            state=UpdateState.APPLYING,
        ))
        restart = f'{RESTART_REQUIRED}: relaunch Kaizen from the replaced AppImage.'
        rollback = 'Restore the .bak file over the AppImage if the new build fails.'
    else:
        steps.append(PlanStep(3, 'apply', 'No supported apply method for this platform.',
                              state=UpdateState.FAILED))
        restart = 'No restart instructions.'
        rollback = 'No changes were made.'
    steps.append(PlanStep(
        4, 'cleanup',
        f'Clear leftover downloads in {target} after the new version runs; '
        'keep the AppImage .bak until the new version is verified.',
        state=UpdateState.RESTART_REQUIRED,
    ))
    return UpdatePlan(check, tuple(steps), restart, rollback, state=UpdateState.RESTART_REQUIRED)
