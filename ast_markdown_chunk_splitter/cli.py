"""CLI entrypoint for ast-markdown-chunk-splitter."""
import argparse
import json
import sys
from pathlib import Path
from typing import List, Optional

from .core import SplitConfig, SplitterError, split_document


def _demo_docs() -> List[dict]:
    py_src = (
        "import json\n\n"
        "class Indexer:\n"
        "    def add_doc(self, doc_id: str, text: str) -> int:\n"
        "        tokens = text.split()\n"
        "        return len(tokens)\n\n"
        "    def search(self, query: str) -> list:\n"
        "        return [query.lower()]\n"
    )
    md_src = (
        "# Architecture\n\n"
        "Overview of ingestion.\n\n"
        "## Pipeline\n\n"
        "```python\n"
        "def run():\n"
        "    return 'ok'\n"
        "```\n\n"
        "## Deployment\n\n"
        "Run health checks after rollout.\n"
    )
    return [
        {"path": "indexer.py", "doc_type": "python", "content": py_src},
        {"path": "docs/arch.md", "doc_type": "markdown", "content": md_src},
    ]


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        prog="ast-markdown-chunk-splitter",
        description="Split Python and Markdown files along AST and heading/code-fence boundaries.",
    )
    parser.add_argument("--demo", action="store_true", help="Run built-in Python + Markdown chunking demo")
    parser.add_argument("--input", type=str, help="Path to .py, .md, or JSON bundle {source_path, doc_type, content}")
    parser.add_argument("--max-tokens", type=int, default=120, help="Maximum tokens per chunk")
    args = parser.parse_args(argv)

    try:
        cfg = SplitConfig(max_tokens=args.max_tokens)
        if args.demo:
            out = []
            for d in _demo_docs():
                chunks = split_document(d["content"], source_path=d["path"], doc_type=d["doc_type"], config=cfg)
                out.append({"source_path": d["path"], "chunks": [c.to_dict() for c in chunks]})
            print(json.dumps({"demo": True, "documents": out}, indent=2))
            return 0

        if not args.input:
            parser.error("Provide --input <file> or --demo")

        p = Path(args.input)
        if p.suffix.lower() == ".json":
            raw = json.loads(p.read_text(encoding="utf-8"))
            chunks = split_document(
                raw["content"],
                source_path=raw.get("source_path", p.name),
                doc_type=raw.get("doc_type", "auto"),
                config=cfg,
            )
        else:
            chunks = split_document(p.read_text(encoding="utf-8"), source_path=p.name, config=cfg)
    except (OSError, KeyError, ValueError, json.JSONDecodeError, SplitterError) as exc:
        print(json.dumps({"error": str(exc)}, indent=2), file=sys.stderr)
        return 1

    print(json.dumps({"chunk_count": len(chunks), "chunks": [c.to_dict() for c in chunks]}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
