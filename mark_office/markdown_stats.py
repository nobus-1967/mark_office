"""Detailed statistics for Markdown documents."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from mark_office.spellcheck import (
    _FOOTNOTE_REF_RE,
    _IMAGE_RE,
    _WORD_RE,
    _mask_code_and_front_matter,
    mask_markdown,
)


@dataclass
class MarkdownStats:
    """Extended Markdown word/document statistics."""

    words: int = 0
    selected_words: int = 0
    characters: int = 0
    characters_no_spaces: int = 0
    lines: int = 0
    paragraphs: int = 0
    sentences: int = 0
    headings: int = 0
    headings_by_level: dict[int, int] = field(default_factory=dict)
    links: int = 0
    images: int = 0
    tables: int = 0
    table_rows: int = 0
    table_cells: int = 0
    code_blocks: int = 0
    inline_code: int = 0
    footnote_references: int = 0
    footnote_definitions: int = 0
    reading_time_minutes: float = 0.0


_FOOTNOTE_DEF_RE = re.compile(r"(?m)^\[\^([^\]\s]+)\]:\s+(.*?)$")
_PLAIN_LINK_RE = re.compile(r"(?<!!)\[[^\]]+\]\([^)]+\)")
_HEADING_RE = re.compile(r"^\s*(#{1,6})\s+.+")
_TABLE_ROW_RE = re.compile(r"^\s*\|.*\|\s*$")
_ALIGNMENT_CELL_RE = re.compile(r"^:?-+:?$")
_HORIZONTAL_RULE_RE = re.compile(r"^(?:-{3,}|\*{3,}|_{3,})$")
_FENCE_RE = re.compile(r"^\s*```")


def _split_table_row(line: str) -> list[str]:
    """Split a simple pipe table row."""
    stripped = line.strip()
    if stripped.startswith("|"):
        stripped = stripped[1:]
    if stripped.endswith("|"):
        stripped = stripped[:-1]
    return stripped.split("|")


def _is_alignment_row(line: str) -> bool:
    """Return True when a table row contains only alignment markers."""
    cells = _split_table_row(line)
    return bool(cells) and all(
        _ALIGNMENT_CELL_RE.fullmatch(cell.strip()) for cell in cells
    )


def _is_footer_row(line: str) -> bool:
    """Return True when a table row contains only footer separators."""
    cells = _split_table_row(line)
    return bool(cells) and all(re.fullmatch(r"=+", cell.strip()) for cell in cells)


def _is_table_row(line: str) -> bool:
    """Return True for a leading/trailing pipe table row."""
    return bool(_TABLE_ROW_RE.match(line))


def _count_tables(lines: list[str]) -> tuple[int, int, int]:
    """Return table, content-row and cell counts."""
    tables = 0
    rows = 0
    cells = 0
    in_table = False

    for line in lines:
        if not _is_table_row(line):
            in_table = False
            continue
        if not in_table:
            tables += 1
            in_table = True
        if _is_alignment_row(line) or _is_footer_row(line):
            continue
        rows += 1
        cells += len(_split_table_row(line))

    return tables, rows, cells


def _count_code_blocks(text: str) -> int:
    """Count closed or unclosed fenced code blocks outside front matter."""
    in_code = False
    blocks = 0
    in_front_matter = bool(text.startswith("---\n")) or bool(text.startswith("---\r\n"))

    for line_index, line in enumerate(text.splitlines()):
        stripped = line.strip()
        if in_front_matter:
            if line_index > 0 and stripped in ("---", "..."):
                in_front_matter = False
            continue
        if _FENCE_RE.match(line):
            if in_code:
                in_code = False
            else:
                in_code = True
                blocks += 1
    return blocks


def _count_paragraphs(text: str) -> int:
    """Count non-empty prose/paragraph blocks outside code + front matter."""
    masked = "".join(_mask_code_and_front_matter(text))
    blocks = re.split(r"\n\s*\n", masked)
    count = 0
    for block in blocks:
        lines = [line.strip() for line in block.strip().splitlines() if line.strip()]
        if not lines:
            continue
        if all(_is_table_row(line) for line in lines):
            continue
        if len(lines) == 1:
            first = lines[0]
            if _HEADING_RE.match(first):
                continue
            if _HORIZONTAL_RULE_RE.fullmatch(first):
                continue
            if _FENCE_RE.match(first):
                continue
        count += 1
    return count


def _count_sentences(text: str) -> int:
    """Estimate sentence count in checkable prose."""
    prose = mask_markdown(text)
    count = 0
    for block in re.split(r"\n\s*\n", prose):
        lines = [line.strip() for line in block.strip().splitlines() if line.strip()]
        if not lines:
            continue
        if all(_is_table_row(line) for line in lines):
            continue
        cleaned_lines: list[str] = []
        for line in lines:
            line = re.sub(r"^#{1,6}\s+", "", line)
            line = re.sub(r"^(?:[-*+]|\d+\.)\s+", "", line)
            line = re.sub(r"^\[[ xX]\]\s+", "", line)
            line = re.sub(r"^:\s+", "", line)
            cleaned_lines.append(line)
        cleaned = " ".join(cleaned_lines)
        if not re.search(r"[^\W\d_]", cleaned, re.UNICODE):
            continue
        terminal = len(re.findall(r"[.!?。！？…]+", cleaned))
        count += terminal or 1
    return count


def markdown_stats(text: str, selected_text: str = "") -> MarkdownStats:
    """Return extended statistics for *text* + optional *selected_text*."""
    source_no_code = "".join(_mask_code_and_front_matter(text))
    checkable = mask_markdown(text)
    words = _WORD_RE.findall(checkable)
    selected_words = _WORD_RE.findall(mask_markdown(selected_text))
    headings_by_level = {level: 0 for level in range(1, 7)}

    tables, table_rows, table_cells = _count_tables(source_no_code.splitlines())

    for line in source_no_code.splitlines():
        heading = _HEADING_RE.match(line)
        if heading:
            level = len(heading.group(1))
            headings_by_level[level] += 1

    footnote_definitions = len(_FOOTNOTE_DEF_RE.findall(source_no_code))
    footnote_references = sum(
        1
        for match in _FOOTNOTE_REF_RE.finditer(source_no_code)
        if source_no_code[match.end() : match.end() + 1] != ":"
    )
    images = len(list(_IMAGE_RE.finditer(source_no_code)))
    links = len(list(_PLAIN_LINK_RE.finditer(source_no_code)))

    inline_code_source = re.sub(r"(?s)```.*?```", "", source_no_code)
    inline_code = len(re.findall(r"`[^`\n]+`", inline_code_source))

    word_count = len(words)
    return MarkdownStats(
        words=word_count,
        selected_words=len(selected_words),
        characters=len(text),
        characters_no_spaces=len(re.sub(r"\s+", "", text)),
        lines=len(text.splitlines()) if text else 0,
        paragraphs=_count_paragraphs(text),
        sentences=_count_sentences(text),
        headings=sum(headings_by_level.values()),
        headings_by_level=headings_by_level,
        links=links,
        images=images,
        tables=tables,
        table_rows=table_rows,
        table_cells=table_cells,
        code_blocks=_count_code_blocks(text),
        inline_code=inline_code,
        footnote_references=footnote_references,
        footnote_definitions=footnote_definitions,
        reading_time_minutes=round(word_count / 200, 1),
    )
