"""Core AST-aware Python and heading/fence-aware Markdown chunk splitter."""
import ast
import hashlib
import re
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple


HEADING_RE = re.compile(r"^(#{1,6})\s+(.+?)\s*#*\s*$")
FENCE_RE = re.compile(r"^\s*(```+|~~~+)")


class SplitterError(ValueError):
    """Raised on invalid chunk splitting configuration or unsupported inputs."""


@dataclass(frozen=True)
class SplitConfig:
    """Token budget, overlap, and breadcrumb configuration for document chunking."""

    max_tokens: int = 240
    overlap_lines: int = 2
    chars_per_token: float = 4.0
    include_breadcrumbs: bool = True

    def __post_init__(self) -> None:
        if self.max_tokens < 24:
            raise SplitterError("max_tokens must be >= 24")
        if self.overlap_lines < 0:
            raise SplitterError("overlap_lines must be >= 0")
        if self.chars_per_token <= 0:
            raise SplitterError("chars_per_token must be > 0")


@dataclass(frozen=True)
class DocumentChunk:
    """Semantic chunk with breadcrumbs, exact line range, and SHA-256 digest."""

    chunk_id: str
    index: int
    doc_type: str
    source_path: str
    breadcrumbs: Tuple[str, ...]
    symbol_or_heading: str
    start_line: int
    end_line: int
    estimated_tokens: int
    content: str
    sha256: str

    def to_dict(self) -> Dict[str, Any]:
        return {
            "chunk_id": self.chunk_id,
            "index": self.index,
            "doc_type": self.doc_type,
            "source_path": self.source_path,
            "breadcrumbs": list(self.breadcrumbs),
            "symbol_or_heading": self.symbol_or_heading,
            "start_line": self.start_line,
            "end_line": self.end_line,
            "estimated_tokens": self.estimated_tokens,
            "content": self.content,
            "sha256": self.sha256,
        }


def _estimate_tokens(text: str, chars_per_token: float) -> int:
    if not text:
        return 0
    return max(1, int((len(text) + chars_per_token - 1) // chars_per_token))


def _format_breadcrumb(source_path: str, breadcrumbs: Tuple[str, ...], doc_type: str) -> str:
    parts = [p for p in (source_path, *breadcrumbs) if p]
    prefix = "# " if doc_type == "python" else "<!-- "
    suffix = "" if doc_type == "python" else " -->"
    return f"{prefix}Breadcrumb: {' > '.join(parts)}{suffix}"


def _dedup_overlap_lines(prev_lines: List[str], next_lines: List[str], max_overlap: int) -> List[str]:
    """Compute deduplicated overlap prefix from prev_lines without duplicating lines in next_lines."""
    if max_overlap <= 0 or not prev_lines or not next_lines:
        return []
    tail = prev_lines[-max_overlap:]
    next_nonempty = {ln for ln in next_lines if ln.strip()}
    cleaned: List[str] = []
    for idx, line in enumerate(tail):
        if tail[idx:] == next_lines[: len(tail) - idx]:
            break
        if line.strip() and line not in next_nonempty:
            cleaned.append(line)
    return cleaned


def _finalize_chunks(
    blocks: List[Tuple[Tuple[str, ...], str, int, int, List[str]]],
    doc_type: str,
    source_path: str,
    cfg: SplitConfig,
) -> List[DocumentChunk]:
    """Pack atomic blocks into token-capped chunks with deduplicated overlap and breadcrumbs."""
    if not blocks:
        return []

    raw_chunks: List[Tuple[Tuple[str, ...], str, int, int, List[str]]] = []
    cur_crumbs: Optional[Tuple[str, ...]] = None
    cur_label = ""
    cur_start = 1
    cur_end = 1
    cur_lines: List[str] = []

    def _chunk_tokens(crumbs: Tuple[str, ...], body_lines: List[str]) -> int:
        header = _format_breadcrumb(source_path, crumbs, doc_type) + "\n" if cfg.include_breadcrumbs else ""
        return _estimate_tokens(header + "\n".join(body_lines), cfg.chars_per_token)

    def _flush() -> None:
        nonlocal cur_crumbs, cur_label, cur_start, cur_end, cur_lines
        if cur_lines and cur_crumbs is not None:
            raw_chunks.append((cur_crumbs, cur_label, cur_start, cur_end, list(cur_lines)))
        cur_crumbs = None
        cur_label = ""
        cur_lines = []

    for crumbs, label, s_line, e_line, b_lines in blocks:
        # If single atomic block exceeds max_tokens, split by lines while keeping header budget
        if _chunk_tokens(crumbs, b_lines) > cfg.max_tokens:
            _flush()
            header_tok = (
                _estimate_tokens(_format_breadcrumb(source_path, crumbs, doc_type) + "\n", cfg.chars_per_token)
                if cfg.include_breadcrumbs
                else 0
            )
            body_cap = max(8, cfg.max_tokens - header_tok)
            slice_lines: List[str] = []
            slice_start = s_line
            for offset, ln in enumerate(b_lines):
                cand = slice_lines + [ln]
                if slice_lines and _estimate_tokens("\n".join(cand), cfg.chars_per_token) > body_cap:
                    raw_chunks.append((crumbs, label, slice_start, slice_start + len(slice_lines) - 1, list(slice_lines)))
                    slice_lines = [ln]
                    slice_start = s_line + offset
                else:
                    slice_lines = cand
            if slice_lines:
                raw_chunks.append((crumbs, label, slice_start, s_line + len(b_lines) - 1, slice_lines))
            continue

        if cur_crumbs is None:
            cur_crumbs = crumbs
            cur_label = label
            cur_start = s_line
            cur_end = e_line
            cur_lines = list(b_lines)
        elif cur_crumbs == crumbs and _chunk_tokens(cur_crumbs, cur_lines + b_lines) <= cfg.max_tokens:
            cur_lines.extend(b_lines)
            cur_end = e_line
        else:
            _flush()
            cur_crumbs = crumbs
            cur_label = label
            cur_start = s_line
            cur_end = e_line
            cur_lines = list(b_lines)

    _flush()

    out: List[DocumentChunk] = []
    prev_body: List[str] = []
    for idx, (crumbs, label, s_line, e_line, body_lines) in enumerate(raw_chunks):
        overlap = _dedup_overlap_lines(prev_body, body_lines, cfg.overlap_lines) if idx > 0 else []
        header_line = _format_breadcrumb(source_path, crumbs, doc_type) if cfg.include_breadcrumbs else ""
        # Ensure adding overlap never breaches max_tokens
        cand_body = overlap + body_lines
        rendered_lines = ([header_line] if header_line else []) + cand_body
        if _estimate_tokens("\n".join(rendered_lines), cfg.chars_per_token) > cfg.max_tokens:
            cand_body = body_lines
            rendered_lines = ([header_line] if header_line else []) + cand_body

        text = "\n".join(rendered_lines)
        est = _estimate_tokens(text, cfg.chars_per_token)
        digest = hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]
        out.append(
            DocumentChunk(
                chunk_id=f"{source_path}#chunk-{idx}",
                index=idx,
                doc_type=doc_type,
                source_path=source_path,
                breadcrumbs=crumbs,
                symbol_or_heading=label,
                start_line=s_line,
                end_line=e_line,
                estimated_tokens=est,
                content=text,
                sha256=digest,
            )
        )
        prev_body = body_lines

    return out


def split_python(
    source: str,
    source_path: str = "module.py",
    config: Optional[SplitConfig] = None,
) -> List[DocumentChunk]:
    """Split Python source along AST class, method, and function boundaries."""
    cfg = config or SplitConfig()
    if not source.strip():
        return []
    lines = source.splitlines()
    try:
        tree = ast.parse(source, filename=source_path)
    except SyntaxError as exc:
        raise SplitterError(f"Invalid Python syntax in {source_path}: line {exc.lineno}: {exc.msg}") from exc

    blocks: List[Tuple[Tuple[str, ...], str, int, int, List[str]]] = []
    cursor = 1

    def _emit_gap(start: int, end: int, crumbs: Tuple[str, ...], label: str) -> None:
        if start <= end:
            seg = lines[start - 1 : end]
            if any(ln.strip() for ln in seg):
                blocks.append((crumbs, label, start, end, seg))

    for node in tree.body:
        start = getattr(node, "lineno", cursor)
        decos = getattr(node, "decorator_list", [])
        if decos:
            start = min([start] + [getattr(d, "lineno", start) for d in decos])
        end = getattr(node, "end_lineno", start) or start

        _emit_gap(cursor, start - 1, ("<module>",), "<module>")

        if isinstance(node, ast.ClassDef):
            cls_lines = lines[start - 1 : end]
            header_tok = _estimate_tokens(_format_breadcrumb(source_path, (node.name,), "python") + "\n", cfg.chars_per_token)
            if _estimate_tokens("\n".join(cls_lines), cfg.chars_per_token) + header_tok <= cfg.max_tokens:
                blocks.append(((node.name,), node.name, start, end, cls_lines))
            else:
                # Split oversized class into class header + individual methods
                methods = [c for c in node.body if isinstance(c, (ast.FunctionDef, ast.AsyncFunctionDef))]
                if not methods:
                    blocks.append(((node.name,), node.name, start, end, cls_lines))
                else:
                    first_m_start = min(
                        [methods[0].lineno] + [d.lineno for d in methods[0].decorator_list]
                    )
                    _emit_gap(start, first_m_start - 1, (node.name,), f"{node.name} (header)")
                    m_cursor = first_m_start
                    for m in methods:
                        m_start = min([m.lineno] + [d.lineno for d in m.decorator_list])
                        m_end = getattr(m, "end_lineno", m_start) or m_start
                        _emit_gap(m_cursor, m_start - 1, (node.name,), node.name)
                        blocks.append(((node.name, m.name), f"{node.name}.{m.name}", m_start, m_end, lines[m_start - 1 : m_end]))
                        m_cursor = m_end + 1
                    _emit_gap(m_cursor, end, (node.name,), node.name)
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            blocks.append(((node.name,), node.name, start, end, lines[start - 1 : end]))
        else:
            _emit_gap(start, end, ("<module>",), "<module>")

        cursor = end + 1

    _emit_gap(cursor, len(lines), ("<module>",), "<module>")
    return _finalize_chunks(blocks, "python", source_path, cfg)


def split_markdown(
    source: str,
    source_path: str = "README.md",
    config: Optional[SplitConfig] = None,
) -> List[DocumentChunk]:
    """Split Markdown along heading hierarchies while keeping fenced code blocks intact."""
    cfg = config or SplitConfig()
    if not source.strip():
        return []
    lines = source.splitlines()

    heading_stack: List[Tuple[int, str]] = []
    blocks: List[Tuple[Tuple[str, ...], str, int, int, List[str]]] = []

    buf: List[str] = []
    buf_start = 1
    in_fence: Optional[str] = None

    def _current_crumbs() -> Tuple[str, ...]:
        return tuple(title for _, title in heading_stack) or ("<root>",)

    def _flush_buf(end_line: int) -> None:
        nonlocal buf
        if buf and any(ln.strip() for ln in buf):
            crumbs = _current_crumbs()
            blocks.append((crumbs, crumbs[-1], buf_start, end_line, list(buf)))
        buf = []

    i = 0
    while i < len(lines):
        lineno = i + 1
        line = lines[i]
        fence_m = FENCE_RE.match(line)
        if fence_m:
            marker = fence_m.group(1)[0]
            if in_fence is None:
                # Flush prose before code fence so fence stays an atomic block
                _flush_buf(lineno - 1)
                in_fence = marker
                buf_start = lineno
                buf = [line]
                i += 1
                continue
            elif in_fence == marker:
                buf.append(line)
                in_fence = None
                _flush_buf(lineno)
                buf_start = lineno + 1
                i += 1
                continue

        if in_fence is None:
            h_m = HEADING_RE.match(line)
            if h_m:
                _flush_buf(lineno - 1)
                level = len(h_m.group(1))
                title = h_m.group(2).strip()
                while heading_stack and heading_stack[-1][0] >= level:
                    heading_stack.pop()
                heading_stack.append((level, title))
                buf_start = lineno
                buf = [line]
                i += 1
                continue

        if not buf:
            buf_start = lineno
        buf.append(line)
        i += 1

    _flush_buf(len(lines))
    return _finalize_chunks(blocks, "markdown", source_path, cfg)


def split_document(
    source: str,
    source_path: str = "document.md",
    doc_type: str = "auto",
    config: Optional[SplitConfig] = None,
) -> List[DocumentChunk]:
    """Dispatch document splitting to Python AST or Markdown heading/fence splitter."""
    mode = doc_type.lower()
    if mode == "auto":
        mode = "python" if source_path.lower().endswith(".py") else "markdown"
    if mode == "python":
        return split_python(source, source_path=source_path, config=config)
    if mode == "markdown":
        return split_markdown(source, source_path=source_path, config=config)
    raise SplitterError(f"Unsupported doc_type: {doc_type}")
