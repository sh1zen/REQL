"""Exercise the shared viewer cache through both HTML exporters."""

from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier
from unittest import TestCase
from urllib.error import URLError

from html_export_helpers import VIEWER_BYTES, fake_viewer_download
from memory.pipeline import ProjectPipeline
from memory.reporting.html_graph import write_graph_html
from memory.reporting.project_pipeline import write_pipeline_html, write_pipeline_mermaid


class HTMLAssetsTests(TestCase):
    def setUp(self) -> None:
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name).resolve()
        self.cache = self.root / "viewer" / "vis-network.min.cjs"
        self.download = fake_viewer_download(self, self.cache)
        self.pipeline = ProjectPipeline(project={"name": "Test project"}, summary="", basis={})

    def test_graph_and_pipeline_share_a_verified_cache_and_embed_the_viewer(self) -> None:
        write_pipeline_mermaid(self.pipeline, self.root / "pipeline.mmd")
        self.download.assert_not_called()
        self.assertFalse(self.cache.exists())

        graph = write_graph_html({}, self.root / "graph.html")
        self.assertEqual(self.cache.read_bytes(), VIEWER_BYTES)
        self.download.assert_called_once()
        self.download.side_effect = URLError("offline")
        pipeline = write_pipeline_html(self.pipeline, self.root / "pipeline.html")
        self.download.assert_called_once()

        for report in (graph, pipeline):
            html = report.read_text(encoding="utf-8")
            self.assertIn("globalThis.vis =", html)
            self.assertIn("@egjs/hammerjs@2.0.17", html)
            self.assertNotIn("<script src=", html)
            self.assertNotIn("sourceMappingURL", html)

    def test_rejects_bad_download_and_recovers_a_corrupted_cache(self) -> None:
        report = self.root / "graph.html"
        self.download.side_effect = [BytesIO(b"invalid"), BytesIO(VIEWER_BYTES), BytesIO(VIEWER_BYTES)]
        with self.assertRaisesRegex(OSError, "failed SHA-256 verification"):
            write_graph_html({}, report)
        self.assertFalse(report.exists())
        self.assertFalse(self.cache.exists())

        write_graph_html({}, report)
        self.cache.write_bytes(b"corrupt")
        write_graph_html({}, report)
        self.assertEqual(self.cache.read_bytes(), VIEWER_BYTES)
        self.assertEqual(self.download.call_count, 3)

    def test_cold_cache_offline_failure_leaves_existing_report_intact(self) -> None:
        report = self.root / "pipeline.html"
        report.write_text("existing report", encoding="utf-8")
        self.download.side_effect = URLError("offline")
        with self.assertRaisesRegex(OSError, "Check access .* and retry the HTML export"):
            write_pipeline_html(self.pipeline, report)
        self.assertEqual(report.read_text(encoding="utf-8"), "existing report")
        self.assertFalse(self.cache.exists())

    def test_concurrent_first_exports_share_one_download(self) -> None:
        start = Barrier(2, timeout=5)

        def export(number: int) -> Path:
            start.wait()
            return write_graph_html({}, self.root / f"graph-{number}.html")

        with ThreadPoolExecutor(max_workers=2) as executor:
            reports = list(executor.map(export, (1, 2)))
        self.assertEqual(reports[0].read_bytes(), reports[1].read_bytes())
        self.assertEqual(self.cache.read_bytes(), VIEWER_BYTES)
        self.download.assert_called_once()
