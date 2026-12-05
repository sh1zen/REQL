"""Isolate HTML export tests from the network and the user's cache."""

from hashlib import sha256
from io import BytesIO
from pathlib import Path
from unittest import TestCase
from unittest.mock import Mock, patch

from memory.reporting import html_assets


VIEWER_BYTES = (
    b"/*! vis-network test viewer @version 10.1.5 */\n"
    b"globalThis.vis = {Network: class {}};\n"
    b"//# sourceMappingURL=vis-network.min.cjs.map\n"
)


def fake_viewer_download(test: TestCase, cache_path: Path) -> Mock:
    """Use a deterministic response at the HTTP boundary and a temporary cache."""
    overrides = patch.multiple(
        html_assets,
        _viewer_cache_path=lambda: cache_path,
        _VIEWER_SHA256=sha256(VIEWER_BYTES).hexdigest(),
    )
    http = patch.object(html_assets, "urlopen", side_effect=lambda *args, **kwargs: BytesIO(VIEWER_BYTES))
    overrides.start()
    test.addCleanup(overrides.stop)
    download = http.start()
    test.addCleanup(http.stop)
    return download
