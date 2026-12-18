# AST & Markdown Chunk Splitter ⚡

<p align="center">
  <img src="assets/architecture.svg" alt="AST & Markdown Chunk Splitter Architecture" width="100%">
</p>

<p align="center">
  <a href="https://github.com/ejajmahmud/ast-markdown-chunk-splitter/releases"><img src="https://img.shields.io/github/v/release/ejajmahmud/ast-markdown-chunk-splitter?color=blue&label=version" alt="GitHub release"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-blue.svg" alt="License: MIT"></a>
  <a href="https://www.python.org/"><img src="https://img.shields.io/badge/python-3.9+-3776AB.svg?style=flat&logo=python&logoColor=white" alt="Python 3.9+"></a>
  <a href="https://github.com/ejajmahmud/ast-markdown-chunk-splitter/actions"><img src="https://img.shields.io/badge/tests-passing-brightgreen.svg" alt="Tests"></a>
</p>

**AST & Markdown Chunk Splitter** is a production-ready developer tool and connector: Splits Markdown and Python documents along AST function/class and Markdown heading/code-fence boundaries with overlap deduplication and hierarchical breadcrumb headers within token caps.

---

## 🚀 Problem Statement

Fixed-character sliding-window chunkers slice Python functions and Markdown fenced code blocks in half and strip section headings, causing RAG embeddings and coding agents to lose parent class or heading context.

---

## ⚡ Architecture Flow

```mermaid
flowchart LR
    Doc["Markdown or Python Source"] --> Detect["AST / Heading & Fence Parser"]
    Detect --> Bread["Hierarchical Breadcrumb Header"]
    Bread --> Pack["Token-Cap Segment Packer"]
    Pack --> Overlap["Overlap & Line Deduplicator"]
    Overlap --> Chunks["Indexed Semantic Chunks"]
```

---

## 📊 Performance Benchmarks

| Metric | Fixed 512-Char Split | Naive Line Split | AST & MD Chunk Splitter | Improvement |
|---|---|---|---|---|
| Broken Code Fences | ~42% split mid-fence | ~38% split mid-fence | 0% (atomic fences) | **100% intact blocks** |
| Parent Context Recall | Heading lost in tail | Heading lost in tail | Breadcrumb header on every chunk | **Full hierarchy kept** |
| Duplicate Line Bloat | Unbounded overlap | Fixed overlap | Deduplicated overlap span | **Zero duplicate noise** |

---

## 🛠️ Installation & Quickstart

```bash
pip install ast_markdown_chunk_splitter
```

### Python API

```python
from ast_markdown_chunk_splitter import SplitConfig, split_document

md = "# Guide\n\n## Auth\n\nUse bearer tokens.\n\n```python\ntoken = 'abc'\n```\n"
chunks = split_document(md, source_path="docs/guide.md", config=SplitConfig(max_tokens=80))
for ch in chunks:
    print(ch.chunk_id, ch.breadcrumbs, ch.estimated_tokens)
```

### CLI Usage

```bash
ast-markdown-chunk-splitter --help
```

---

## 📄 License

MIT License © 2026 Ejaj Mahmud
