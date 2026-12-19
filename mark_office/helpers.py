"""Helper utilities for Mark Office.

Resources, configuration, caching, temp files, markdown conversion and the
table of contents generator.
"""

from __future__ import annotations

import contextlib
import json
import os
import re
import subprocess
import sys
from pathlib import Path

from mark_office.constants import (
    CACHE_DIR,
    CONFIG_DIR,
    EDITOR_FONT_STACK,
    TEMP_MD,
    THEME_FILE,
)
from mark_office.markdown_to_html5 import MarkdownToHTML
from mark_office.markdown_to_txt import markdown_to_txt


def resource_path(relative: str) -> str:
    """Return an absolute path for a bundled resource (PyInstaller aware)."""
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base, relative)


def _read_config() -> dict:
    """Read theme.json as a dict, falling back to an empty config."""
    with contextlib.suppress(OSError, ValueError, TypeError):
        data = json.loads(THEME_FILE.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            return data
    return {}


def _write_config(**updates) -> None:
    """Merge *updates* into theme.json, ignoring write failures."""
    with contextlib.suppress(OSError, TypeError, ValueError):
        CONFIG_DIR.mkdir(parents=True, exist_ok=True)
        data = _read_config()
        data.pop("mode", None)
        data.update(updates)
        THEME_FILE.write_text(json.dumps(data, indent=2), encoding="utf-8")


def remove_legacy_theme_mode() -> None:
    """Remove obsolete appearance mode while preserving other settings."""
    _write_config()


def load_font() -> tuple[str, int]:
    """Load saved editor font family and size from theme.json.

    Returns ``(family, size)`` or the default monospace stack at size 14.
    The saved size is clamped to the supported 8..24 pt editor range.
    """
    data = _read_config()
    family_value = data.get("font_family", EDITOR_FONT_STACK)
    family = (
        family_value
        if isinstance(family_value, str) and family_value.strip()
        else EDITOR_FONT_STACK
    )
    size = _positive_int(data.get("font_size", 14), 14)
    return family, max(8, min(24, size))


def save_font(family: str, size: int) -> None:
    """Save the editor font family and size to theme.json preserving other settings."""
    _write_config(font_family=family, font_size=size)


def _positive_int(value, default: int) -> int:
    """Return a positive integer *value*, or *default* for invalid data."""
    if isinstance(value, bool):
        return default
    if isinstance(value, int) and value > 0:
        return value
    return default


def load_window_size(
    default_width: int = 1100, default_height: int = 700
) -> tuple[int, int]:
    """Load saved last window width + height from theme.json."""
    data = _read_config()
    width = _positive_int(data.get("window_width"), default_width)
    height = _positive_int(data.get("window_height"), default_height)
    return width, height


def save_window_size(width: int, height: int) -> None:
    """Save current last window width + height, preserving other settings."""
    if isinstance(width, bool) or isinstance(height, bool):
        return
    if not isinstance(width, int) or not isinstance(height, int):
        return
    if width <= 0 or height <= 0:
        return
    _write_config(window_width=width, window_height=height)


def ensure_cache_dir() -> Path:
    """Create and return ~/.cache/mark_office."""
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    return CACHE_DIR


def _can_write_to(document: Path) -> bool:
    """Return ``True`` when temp files can be created next to *document*.

    Documents opened from read-only locations (for example the read-only
    AppImage mount) must use the cache directory instead of writing next to
    the source file.
    """
    directory = document.parent
    return directory.is_dir() and os.access(directory, os.W_OK)


def get_temp_md_path(current_file: Path | None) -> Path:
    """Return the temp Markdown file path based on current_file.

    - No file saved yet: ~/.cache/mark_office/Temp.md
    - File saved/opened: <dir>/~<name>.md
    - Read-only location: ~/.cache/mark_office/Temp.md
    """
    if current_file is not None and _can_write_to(current_file):
        return current_file.parent / f"~{current_file.name}"
    return ensure_cache_dir() / TEMP_MD


def get_temp_html_path(current_file: Path | None) -> Path:
    """Return the temp HTML file path for quick viewing.

    - No file saved yet: ~/.cache/mark_office/Temp.html
    - File saved/opened: <dir>/~<stem>.html
    - Read-only location: ~/.cache/mark_office/Temp.html
    """
    if current_file is not None and _can_write_to(current_file):
        return current_file.parent / f"~{current_file.stem}.html"
    return ensure_cache_dir() / "Temp.html"


def save_temp_md(text: str, current_file: Path | None) -> None:
    """Save text to the temp Markdown file."""
    path = get_temp_md_path(current_file)
    path.write_text(text, encoding="utf-8")


def load_temp_md(current_file: Path | None) -> str | None:
    """Load text from the temp Markdown file. Returns None if not found."""
    path = get_temp_md_path(current_file)
    try:
        return path.read_text(encoding="utf-8") if path.exists() else None
    except Exception:
        return None


def save_temp_html(html: str, current_file: Path | None) -> Path:
    """Save HTML content to temp file and return the path."""
    path = get_temp_html_path(current_file)
    path.write_text(html, encoding="utf-8")
    return path


def _delete_tilde_files(directory: Path, suffix: str) -> None:
    """Delete generated `~` + `~~` temporary files in directory (best effort)."""
    with contextlib.suppress(Exception):
        if directory.exists():
            for f in directory.iterdir():
                if not f.is_file():
                    continue
                if f.name in ("~", "~~") or (
                    f.name.startswith("~") and f.name.endswith(suffix)
                ):
                    f.unlink()


def cleanup_temp_md(directory: Path) -> None:
    """Delete temporary Markdown files (~*.md) in the given directory."""
    _delete_tilde_files(directory, ".md")


def cleanup_temp_html(directory: Path) -> None:
    """Delete temporary HTML files (~*.html) in the given directory."""
    _delete_tilde_files(directory, ".html")


def clear_pending_text() -> None:
    """Delete the cached unsaved-buffer file used for session restore."""
    (ensure_cache_dir() / TEMP_MD).unlink(missing_ok=True)


_converter: MarkdownToHTML | None = None


def get_converter() -> MarkdownToHTML:
    """Return the singleton MarkdownToHTML converter (lazy initialisation)."""
    global _converter
    if _converter is None:
        _converter = MarkdownToHTML()
    return _converter


def md_to_html(text: str, *, page_layout: str = "portrait") -> str:
    """Convert Markdown *text* to styled HTML5 using built-in `markdown_to_html5`.

    ``page_layout`` is ``"portrait"`` (default) or ``"landscape"`` and selects
    the matching print CSS; every document embeds its styles. Empty input
    produces a styled blank page instead of an empty string.
    """
    converter = get_converter()
    html = converter.convert(text, page_layout=page_layout)
    if html:
        return html
    return converter.empty_document(page_layout)


def _pdf_html_path(output: Path, source_file: Path | None) -> Path:
    """Return a free temporary HTML path for Chromium PDF printing."""
    if source_file is None:
        directory, stem = output.parent, "document"
    else:
        directory, stem = source_file.parent.resolve(), source_file.stem
    path = directory / f"{stem}.html"
    if not path.exists():
        return path
    alternate = directory / f"~~{stem}.html"
    if alternate.exists():
        raise FileExistsError(f"Temporary HTML file already exists: {alternate}")
    return alternate


def md_to_pdf(
    text: str,
    path: str,
    *,
    source_file: Path | None = None,
    page_layout: str = "portrait",
) -> None:
    """Save Markdown *text* as PDF via a temporary HTML5 file printed by Chromium."""
    output = Path(path).resolve()
    html_path = _pdf_html_path(output, source_file)
    try:
        html_path.write_text(
            md_to_html(text, page_layout=page_layout), encoding="utf-8"
        )
        subprocess.run(
            [
                "chromium",
                "--headless",
                "--no-pdf-header-footer",
                f"--print-to-pdf={output}",
                str(html_path),
            ],
            check=True,
            capture_output=True,
            text=True,
        )
    except FileNotFoundError as exc:
        raise RuntimeError("Chromium is required for PDF export") from exc
    except subprocess.CalledProcessError as exc:
        message = exc.stderr.strip() or exc.stdout.strip()
        raise RuntimeError(
            message or f"Chromium failed with code {exc.returncode}"
        ) from exc
    finally:
        html_path.unlink(missing_ok=True)


def md_to_plain(text: str) -> str:
    """Convert Markdown to TXT using :mod:`mark_office.markdown_to_txt`."""
    return markdown_to_txt(text)


TOC_BEGIN_MARKER = "[TOC: Begin]: #"
TOC_END_MARKER = "[TOC: End]: #"
TOC_HEADING_LABEL = "Table of Contents"

_TOC_HEADING_RE = re.compile(r"^(#{1,6})\s+(.*?)\s*$")
_TOC_ID_RE = re.compile(r"\s*\{#[^{}]*\}\s*$")
_TOC_ID_TEXT_RE = re.compile(r"\{#([^{}]*)\}\s*$")
_AUTO_ID_RE = re.compile(r"h\d+-\d+")


def _find_toc_block(lines: list[str], fold_lead: bool = True) -> tuple[int, int] | None:
    """Return the ``[begin, end]`` line indices of the TOC block in *lines*.

    The block spans from the ``[TOC: Begin]: #`` marker to the ``[TOC: End]: #``
    marker plus its separating ``***`` rule and one following blank line. When
    *fold_lead* is set, one adjacent blank line before the marker is included
    too. Returns None when no marker pair is found.
    """
    begin = next(
        (i for i, ln in enumerate(lines) if ln.rstrip() == TOC_BEGIN_MARKER), None
    )
    if begin is None:
        return None
    if fold_lead and begin > 0 and not lines[begin - 1].strip():
        begin -= 1
    end = next(
        (
            i
            for i in range(begin + 1, len(lines))
            if lines[i].rstrip() == TOC_END_MARKER
        ),
        None,
    )
    if end is None:
        return None
    j = end + 1
    if j < len(lines) and not lines[j].strip():
        j += 1
    if j < len(lines) and lines[j].strip() == "***":
        end = j
        j += 1
        if j < len(lines) and not lines[j].strip():
            end = j
    return begin, end


def _process_headings(
    lines: list[str],
    refresh_auto: bool,
    skip: tuple[int, int] | None = None,
) -> tuple[list[tuple[int, str, str]], int | None]:
    """Assign heading IDs in-place and return TOC entries and the H1 anchor.

    Skips headings between *skip* (a ``(begin, end)`` line range, e.g. an
    existing TOC block). Level 1 headings get no ID and are not listed; the
    returned anchor is the line *after* the first Level 1 heading. Existing IDs
    are kept (and reused in TOC links); auto IDs ``#hX-Y`` are renumbered when
    *refresh_auto* is True.
    """
    counters: dict[int, int] = {}
    entries: list[tuple[int, str, str]] = []
    insert_idx: int | None = None
    in_fence = False
    for i, line in enumerate(lines):
        if skip is not None and skip[0] <= i <= skip[1]:
            continue
        if line.strip().startswith("```"):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        m = _TOC_HEADING_RE.match(line)
        if not m:
            continue
        level = len(m.group(1))
        if insert_idx is None and level == 1:
            insert_idx = i + 1
        if level < 2:
            continue
        counters[level] = counters.get(level, 0) + 1
        title = _TOC_ID_RE.sub("", m.group(2)).strip()
        existing = _TOC_ID_TEXT_RE.search(line)
        if existing is not None:
            hid = existing.group(1).strip() or f"h{level}"
            if refresh_auto and _AUTO_ID_RE.fullmatch(hid):
                hid = f"h{level}-{counters[level]}"
                lines[i] = _TOC_ID_RE.sub("", line) + f" {{#{hid}}}"
        else:
            hid = f"h{level}-{counters[level]}"
            lines[i] = line.rstrip() + f" {{#{hid}}}"
        entries.append((level, title, hid))
    return entries, insert_idx


def _toc_block_text(
    entries: list[tuple[int, str, str]], heading: str = TOC_HEADING_LABEL
) -> str:
    """Build the marked TOC block text (title, links, separator) for *entries*."""
    lines = [TOC_BEGIN_MARKER, "", f"## {heading} {{#toc}}", ""]
    for _, title, hid in entries:
        lines.append(f"- [{title}](#{hid})")
    lines.extend(["", TOC_END_MARKER, "", "***"])
    return "\n".join(lines)


def _insert_toc(
    lines: list[str],
    entries,
    anchor: int | None,
    heading: str | None = None,
) -> list[str]:
    """Insert the TOC block into *lines* after *anchor*, front matter or start.

    The block owns its blank padding (one line before the marker and one line
    after the ``***`` rule), so inserts and replacements are spacing-stable.
    """
    if not entries:
        return lines
    if anchor is None:
        if lines and lines[0].strip() == "---":
            closing = next(
                (i for i in range(1, len(lines)) if lines[i].strip() == "---"), None
            )
            anchor = closing + 1 if closing is not None else len(lines)
        else:
            anchor = 0
    block = _toc_block_text(entries, heading or TOC_HEADING_LABEL).split("\n")
    if anchor == 0:
        block.append("")
        lines[anchor:anchor] = block
        return lines
    block = [""] + block + [""]
    if anchor < len(lines) and not lines[anchor].strip():
        lines[anchor : anchor + 1] = block
    else:
        lines[anchor:anchor] = block
    return lines


def remove_toc(text: str) -> str:
    """Return *text* without the auto-generated table of contents block.

    Heading IDs are left untouched.
    """
    lines = text.split("\n")
    block = _find_toc_block(lines, fold_lead=False)
    if block is None:
        return text
    begin, end = block
    del lines[begin : end + 1]
    return "\n".join(lines)


def add_toc(text: str, heading: str | None = None) -> str:
    """Return *text* with a table of contents inserted after an existing one is removed.

    Level-2+ headings are assigned ``{#hX-Y}`` IDs (only when missing), and a
    ``## <heading> {#toc}`` block with ``- [Text](#hX-Y)`` links is inserted
    after the first Level 1 heading, else at the document start after any YAML
    front matter. *heading* defaults to ``Table of Contents``. The block is
    separated from the following text by ``***``.
    """
    lines = text.split("\n")
    block = _find_toc_block(lines)
    if block is not None:
        del lines[block[0] : block[1] + 1]
    entries, anchor = _process_headings(lines, refresh_auto=False)
    return "\n".join(_insert_toc(lines, entries, anchor, heading))


def regenerate_toc(text: str, heading: str | None = None) -> str:
    """Return *text* with the TOC rebuilt and auto ``#hX-Y`` headings renumbered.

    *heading* sets the ``## <heading> {#toc}`` title, defaulting to
    ``Table of Contents``.
    """
    lines = text.split("\n")
    block = _find_toc_block(lines)
    if block is not None:
        del lines[block[0] : block[1] + 1]
    entries, anchor = _process_headings(lines, refresh_auto=True)
    return "\n".join(_insert_toc(lines, entries, anchor, heading))


def add_heading_ids(text: str) -> str:
    """Return *text* with ``{#hX-Y}`` IDs added to level-2+ headings that lack one.

    The TOC block (if present) and Level 1 headings are left untouched.
    """
    lines = text.split("\n")
    skip = _find_toc_block(lines)
    _process_headings(lines, refresh_auto=False, skip=skip)
    return "\n".join(lines)
