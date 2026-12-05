"""Get verified browser assets for standalone HTML exports."""
from __future__ import annotations

from hashlib import sha256
from http.client import HTTPException
from importlib.resources import files
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from urllib.request import urlopen

from ..domain.exceptions import StorageError
from ..storage.adapters.store_lock import exclusive_store_lock


_VIEWER_VERSION = "10.1.5"
_VIEWER_URL = f"https://cdn.jsdelivr.net/npm/vis-network@{_VIEWER_VERSION}/standalone/umd/vis-network.min.cjs"
_VIEWER_SHA256 = "4cf963baa5e519b851fe80b0fa4045f0d1090b175009f0ecfad7a326713b940b"
_VIEWER_MAX_BYTES = 1 << 20
_VIEWER_DOWNLOAD_TIMEOUT = 15


def _viewer_cache_path() -> Path:
    if os.name == "nt":
        override = os.environ.get("LOCALAPPDATA")
        default = Path.home() / "AppData" / "Local"
    elif sys.platform == "darwin":
        override = None
        default = Path.home() / "Library" / "Caches"
    else:
        override = os.environ.get("XDG_CACHE_HOME")
        default = Path.home() / ".cache"
    root = Path(override) if override and Path(override).is_absolute() else default
    return root / "reql" / "viewer" / f"vis-network-{_VIEWER_VERSION}.min.cjs"


def _load_viewer(path: Path) -> bytes:
    try:
        with path.open("rb") as cached:
            data = cached.read(_VIEWER_MAX_BYTES + 1)
    except FileNotFoundError:
        data = b""
    if sha256(data).hexdigest() == _VIEWER_SHA256:
        return data

    try:
        with urlopen(_VIEWER_URL, timeout=_VIEWER_DOWNLOAD_TIMEOUT) as response:
            data = response.read(_VIEWER_MAX_BYTES + 1)
    except (OSError, HTTPException) as exc:
        raise OSError(
            f"Cannot download vis-network {_VIEWER_VERSION}. "
            f"Check access to {_VIEWER_URL} and retry the HTML export: {exc}"
        ) from exc
    if sha256(data).hexdigest() != _VIEWER_SHA256:
        raise OSError(f"vis-network {_VIEWER_VERSION} failed SHA-256 verification. Retry the HTML export.")

    with TemporaryDirectory(prefix=".vis-network-", dir=path.parent) as directory:
        temporary = Path(directory) / path.name
        temporary.write_bytes(data)
        temporary.replace(path)
    return data


def vis_network_script() -> str:
    """Embed the cached or freshly downloaded viewer and its license notices."""
    path = _viewer_cache_path()
    try:
        with exclusive_store_lock(path, timeout_seconds=2 * _VIEWER_DOWNLOAD_TIMEOUT):
            script = _load_viewer(path).decode("utf-8")
    except StorageError as exc:
        raise OSError(f"Cannot lock the HTML viewer cache at {path}: {exc}") from exc
    script = script.removesuffix("//# sourceMappingURL=vis-network.min.cjs.map\n")
    notices = files("memory.reporting").joinpath("html_viewer_notices.txt").read_text(encoding="utf-8")
    return f"/*\n{notices}*/\n{script}"
