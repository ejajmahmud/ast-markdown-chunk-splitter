"""Unit tests for ast-markdown-chunk-splitter."""
import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from ast_markdown_chunk_splitter import (
    SplitConfig,
    SplitterError,
    split_document,
    split_markdown,
    split_python,
)
from ast_markdown_chunk_splitter.cli import main as cli_main


class TestAstMarkdownChunkSplitter(unittest.TestCase):
    def test_markdown_keeps_code_fence_atomic_and_tracks_breadcrumbs(self) -> None:
        md = (
            "# System\n\n"
            "Intro.\n\n"
            "## Setup\n\n"
            "```bash\n"
            "echo step1\n"
            "echo step2\n"
            "echo step3\n"
            "```\n\n"
            "## Verify\n\n"
            "Check exit code 0.\n"
        )
        chunks = split_markdown(md, source_path="guide.md", config=SplitConfig(max_tokens=45))
        self.assertGreaterEqual(len(chunks), 2)
        fence_chunks = [c for c in chunks if "```bash" in c.content]
        self.assertEqual(len(fence_chunks), 1)
        self.assertIn("echo step3\n```", fence_chunks[0].content)
        self.assertEqual(fence_chunks[0].breadcrumbs, ("System", "Setup"))

    def test_python_splits_oversized_class_along_method_boundaries(self) -> None:
        src = (
            "class Engine:\n"
            "    def method_one(self, x: int) -> int:\n"
            "        y = x + 1\n"
            "        z = y * 2\n"
            "        return z\n\n"
            "    def method_two(self, name: str) -> str:\n"
            "        cleaned = name.strip().lower()\n"
            "        return f'ok:{cleaned}'\n"
        )
        chunks = split_python(src, source_path="engine.py", config=SplitConfig(max_tokens=42, overlap_lines=1))
        self.assertGreaterEqual(len(chunks), 2)
        crumbs = [c.breadcrumbs for c in chunks]
        self.assertIn(("Engine", "method_one"), crumbs)
        self.assertIn(("Engine", "method_two"), crumbs)
        for c in chunks:
            self.assertLessEqual(c.estimated_tokens, 42)

    def test_overlap_deduplication_avoids_identical_line_echo(self) -> None:
        md = "# A\n\nline1\nline2\n\n# B\n\nline2\nline3\n"
        chunks = split_markdown(md, source_path="a.md", config=SplitConfig(max_tokens=30, overlap_lines=2))
        self.assertGreaterEqual(len(chunks), 2)
        # Ensure consecutive duplicate line2 is not echoed twice at start of second chunk
        second_lines = chunks[1].content.splitlines()
        self.assertLessEqual(second_lines.count("line2"), 1)

    def test_invalid_python_syntax_raises_splitter_error(self) -> None:
        with self.assertRaises(SplitterError):
            split_python("def broken(:\n    pass\n")

    def test_unsupported_doc_type_raises_splitter_error(self) -> None:
        with self.assertRaises(SplitterError):
            split_document("hello", doc_type="rst")

    def test_cli_demo_and_input(self) -> None:
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = cli_main(["--demo", "--max-tokens", "90"])
        self.assertEqual(rc, 0)
        parsed = json.loads(buf.getvalue())
        self.assertTrue(parsed["demo"])
        self.assertEqual(len(parsed["documents"]), 2)

        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "sample.py"
            p.write_text("def greet(name: str) -> str:\n    return f'hi {name}'\n", encoding="utf-8")
            out = io.StringIO()
            with redirect_stdout(out):
                rc2 = cli_main(["--input", str(p)])
            self.assertEqual(rc2, 0)
            res = json.loads(out.getvalue())
            self.assertEqual(res["chunk_count"], 1)
            self.assertEqual(res["chunks"][0]["breadcrumbs"], ["greet"])
