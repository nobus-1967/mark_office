"""Convert markdown2html5-base Markdown to plain-text (TXT) output.

The converter intentionally performs a *formatting-preserving-content* strip:
Markdown markup is removed while words, links, list numbering, tables and source
text remain.  It implements Mark Office's TXT output rules independently of
HTML conversion.

Notable output rules
-------------------
* `-`x80 YAML Front Matter; `*`x80 horizontal rules; `-`x80 code bottom;
* code top `-` run shortened for ` language`, total width 80;
* comments ``[text]: #`` -> ``/* text */``;
* setext headings (H1 uses ``=``; H2--H6 use ``-``);
* ordered, unordered, todo and definition lists;
* table separator rows keep `---`; alignment markers are removed;
* normal links are kept, images keep only alt text + source;
* generated TOC blocks are removed;
* inline code is wrapped in square brackets;
* language markers, header IDs, backslashes and other inline markup are removed.
"""

from __future__ import annotations

import re

WIDTH = 80
RULE_80 = "*" * WIDTH
YAML_80 = "-" * WIDTH
CODE_80 = "-" * WIDTH
QUOTE_INDENT = "    "

TOC_BEGIN = "[TOC: Begin]: #"
TOC_END = "[TOC: End]: #"

_HEADING_RE = re.compile(r"^(#{1,6})\s+(.*?)\s*$")
_COMMENT_RE = re.compile(r"^\[(.+)\]:\s+#\s*$")
_ORDERED_RE = re.compile(r"^(\d+)\.\s+(.*)$")
_UNORDERED_RE = re.compile(r"^(?:\*|-|\+)\s+(.*)$")
_DEFINITION_RE = re.compile(r"^:\s+(.*)$")
_TABLE_ROW_RE = re.compile(r"^\|.*\|$")
_HORIZONTAL_RULE_RE = re.compile(r"^(?:-{3,}|\*{3,}|_{3,})$")

_FOOTNOTE_REF_RE = re.compile(r"\[\^([^\]\s]+)\]")
_FOOTNOTE_DEF_RE = re.compile(r"^\[\^([^\]\s]+)\]:\s+(.*)$")
_RUBY_RE = re.compile(r"\{([^{}:|]+)\|([^}]+)\}")
_LANGUAGE_MARKER_RE = re.compile(r"\{\:\s*[a-zA-Z0-9-]+\}")
_LANGUAGE_CLOSE_RE = re.compile(r"\{\:\}")
_HEADER_ID_RE = re.compile(r"\s*\{#[^{}]*\}")
_HEADER_ID_PAREN_RE = re.compile(r"\s*\(#[^)]*\)\s*$")
_HTML_TAG_RE = re.compile(r"</?[a-zA-Z][^>]*>")
_LEADING_LANGUAGE_MARKER_RE = re.compile(r"^\{\:\s*[a-zA-Z0-9-]+\}\s+", re.UNICODE)


_CODE_SPAN_RE = re.compile(r"`([^`\n]+)`")

_IMAGE_RE = re.compile(r"!\[([^\]]*)\]\((.*?)(?:\s+[\"\']([^\"\']*)[\"\'])?\)")

_LINK_DEST_RE = re.compile(r"\[([^\]]+)\]\(([^)]+)\)")


_INLINE_STRIP_RULES: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"\*\*\*(.*?)\*\*\*"), r"\1"),
    (re.compile(r"(?<![\w\\])___(?=\S)(.+?)(?<=\S)___(?!\w)"), r"\1"),
    (re.compile(r"\^\^\^(.*?)\^\^\^"), r"\1"),
    (re.compile(r"\*\*(.*?)\*\*"), r"\1"),
    (re.compile(r"(?<![\w\\])__(?=\S)(.+?)(?<=\S)__(?!\w)"), r"\1"),
    (re.compile(r"~~(.*?)~~"), r"\1"),
    (re.compile(r"==(.*?)=="), r"\1"),
    (re.compile(r"\^\^(.*?)\^\^"), r"\1"),
    (re.compile(r"\*(.*?)\*"), r"\1"),
    (re.compile(r"(?<![\w\\])_(?=\S)(.+?)(?<=\S)_(?!\w)"), r"\1"),
    (re.compile(r"\~(.*?)\~"), r"\1"),
    (re.compile(r"\^(.*?)\^"), r"\1"),
)

_ALIGNMENT_CELL_RE = re.compile(r"^:?-+:?$")


def _remove_language_markers(text: str) -> str:
    """Remove ``{:lang}`` / ``{:}`` language markers."""
    text = _LANGUAGE_MARKER_RE.sub("", text)
    return _LANGUAGE_CLOSE_RE.sub("", text)


def _remove_leading_language_marker(text: str) -> str:
    """Remove a block-level ``{:lang}`` marker at the start of *text*."""
    return _LEADING_LANGUAGE_MARKER_RE.sub("", text, count=1).lstrip()


def _remove_header_ids(text: str) -> str:
    """Remove ``{#id}`` header IDs; also accept legacy ``(#id)`` suffixes."""
    text = _HEADER_ID_RE.sub("", text)
    return _HEADER_ID_PAREN_RE.sub("", text)


def _remove_header_id_from_heading(text: str) -> str:
    """Remove trailing header IDs from heading content."""
    return _remove_header_ids(text).rstrip()


def _split_table_row(line: str) -> list[str]:
    """Split a simple Markdown pipe row into cells."""
    stripped = line.strip()
    if stripped.startswith("|"):
        stripped = stripped[1:]
    if stripped.endswith("|"):
        stripped = stripped[:-1]
    return stripped.split("|")


def _is_table_row(line: str) -> bool:
    """Return True for a simple leading/trailing pipe table row."""
    return bool(_TABLE_ROW_RE.match(line.strip()))


def _is_alignment_row(line: str) -> bool:
    """Return True when every table cell is a Markdown alignment marker."""
    cells = _split_table_row(line)
    return bool(cells) and all(
        _ALIGNMENT_CELL_RE.fullmatch(cell.strip()) for cell in cells
    )


def _is_footer_row(line: str) -> bool:
    """Return True when every table cell is a footer separator (``===``)."""
    cells = _split_table_row(line)
    return bool(cells) and all(re.fullmatch(r"=+", cell.strip()) for cell in cells)


def _is_todo(rest: str) -> tuple[str, str]:
    """Extract a leading todo marker, returning ``(rest, marker)``."""
    if rest.startswith("[ ] "):
        return rest[4:], "[ ] "
    if rest.startswith("[x] ") or rest.startswith("[X] "):
        return rest[4:], "[x] "
    return rest, ""


def _strip_inline(text: str) -> str:
    """Remove inline Markdown markup while preserving visible content."""
    text = _remove_language_markers(text)
    code_spans: dict[str, str] = {}

    def protect_code(match: re.Match[str]) -> str:
        """Protect inline-code contents while other markup is removed."""
        key = f"\x00CODE{len(code_spans)}\x00"
        code_spans[key] = match.group(1)
        return key

    text = _CODE_SPAN_RE.sub(protect_code, text)

    def replace_image(match: re.Match[str]) -> str:
        """Convert an image to ``[alt](source)`` and discard any title."""
        alt = _strip_inline(match.group(1)).strip()
        source = match.group(2).strip()
        return f"[{alt}]({source})"

    text = _IMAGE_RE.sub(replace_image, text)

    link_dests: dict[str, str] = {}

    def protect_link_dest(match: re.Match[str]) -> str:
        """Protect link destinations from inline markup stripping."""
        key = f"\x00LINK{len(link_dests)}\x00"
        link_dests[key] = match.group(2)
        return f"[{match.group(1)}]({key})"

    text = _LINK_DEST_RE.sub(protect_link_dest, text)
    text = _FOOTNOTE_REF_RE.sub(r"[\1]", text)
    text = _RUBY_RE.sub(r"\1(\2)", text)

    for pattern, replacement in _INLINE_STRIP_RULES:
        previous = None

        while previous != text:
            previous = text
            text = pattern.sub(replacement, text)

    text = _HTML_TAG_RE.sub("", text)
    text = _remove_language_markers(text)
    text = _remove_header_ids(text)

    for key, value in link_dests.items():
        text = text.replace(key, value)
    for key, value in code_spans.items():
        value = _remove_language_markers(value)
        value = value.replace("\\", "")
        text = text.replace(key, f"[{value}]")

    text = text.replace("\\", "")
    return text


def _render_table_row(line: str) -> str:
    """Strip inline markup in table cells while retaining pipe rows."""
    cells = _split_table_row(line)
    rendered = [_strip_inline(cell.strip()).strip() for cell in cells]
    return "| " + " | ".join(rendered) + " |"


def _render_alignment_row(line: str) -> str:
    """Render a table separator row with unaligned `---` cells."""
    cells = _split_table_row(line)
    return "| " + " | ".join(["---"] * len(cells)) + " |"


def _render_footer_row(line: str) -> str:
    """Render a table footer separator without applying inline stripping."""
    cells = _split_table_row(line)
    return "| " + " | ".join(["==="] * len(cells)) + " |"


def _render_heading(level: int, content: str) -> list[str]:
    """Render title + `=`/`-` underline matching Markdown-stripped title."""
    content = _remove_header_id_from_heading(content.strip())
    content = _remove_language_marker_from_heading(content)
    title = _strip_inline(content).strip()
    underline_char = "=" if level == 1 else "-"
    underline_len = len(title)
    if underline_len == 0:
        return [""]
    return [title, underline_char * underline_len]


def _remove_language_marker_from_heading(text: str) -> str:
    """Remove a block language marker at the start of a heading."""
    return re.sub(r"^\{\:\s*[a-zA-Z0-9-]+\}\s*", "", text)


def _remove_toc_blocks(lines: list[str]) -> list[str]:
    """Remove generated TOC blocks, honoring fenced code blocks."""
    out: list[str] = []
    in_code = False
    skipping = False
    remove_hr_after = False

    for line in lines:
        stripped = line.strip()
        is_fence = stripped.startswith("```")

        if skipping:
            if stripped == TOC_END:
                skipping = False
                remove_hr_after = True
            continue

        if remove_hr_after:
            if not stripped:
                continue
            remove_hr_after = False
            if stripped == "***":
                continue

        if not in_code and stripped == TOC_BEGIN:
            skipping = True
            continue

        out.append(line)
        if is_fence:
            in_code = not in_code

    return out


def _render_code_open(language: str) -> str:
    """Render an opening code fence as an 80-character hyphen line."""
    language = language.strip()
    language = _remove_language_markers(language)
    suffix = f" {language}" if language else ""
    hyphens = max(0, WIDTH - len(suffix))
    return "-" * hyphens + suffix


def markdown_to_txt(text: str) -> str:
    """Convert *text* from markdown2html5-base Markdown to plain TXT."""
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    lines = text.split("\n")
    output: list[str] = []

    index = 0

    if lines and lines[0].strip() == "---":
        closing = next(
            (i for i in range(1, len(lines)) if lines[i].strip() in ("---", "...")),
            None,
        )
        if closing is not None:
            output.append(YAML_80)
            output.extend(lines[1:closing])
            output.append(YAML_80)
            index = closing + 1

    remaining = _remove_toc_blocks(lines[index:])
    in_code = False

    for raw_line in remaining:
        line = raw_line.lstrip()
        stripped = line.strip()

        if in_code:
            if stripped.startswith("```"):
                output.append(CODE_80)
                in_code = False
            else:
                output.append(
                    _remove_language_markers(raw_line.lstrip()).replace("\\", "")
                )
            continue

        line = _remove_leading_language_marker(line)
        stripped = line.strip()

        if stripped.startswith("```"):
            output.append(_render_code_open(stripped[3:].strip()))
            in_code = True
            continue

        if not stripped:
            output.append("")
            continue

        comment = _COMMENT_RE.match(stripped)
        if comment:
            body = _strip_inline(comment.group(1)).strip()
            output.append(f"/* {body} */")
            continue

        heading = _HEADING_RE.match(stripped)
        if heading:
            output.extend(_render_heading(len(heading.group(1)), heading.group(2)))
            continue

        if _is_table_row(stripped):
            if _is_alignment_row(stripped):
                output.append(_render_alignment_row(stripped))
            elif _is_footer_row(stripped):
                output.append(_render_footer_row(stripped))
            else:
                output.append(_render_table_row(stripped))
            continue

        ordered = _ORDERED_RE.match(stripped)
        if ordered:
            number, rest = ordered.groups()
            rest, todo = _is_todo(rest)
            rendered = _strip_inline(rest).lstrip()
            output.append(f"{number}. {todo}{rendered}")
            continue

        unordered = _UNORDERED_RE.match(stripped)
        if unordered:
            rest = unordered.group(1)
            rest, todo = _is_todo(rest)
            rendered = _strip_inline(rest).lstrip()
            output.append(f"- {todo}{rendered}")
            continue

        footnote_def = _FOOTNOTE_DEF_RE.match(stripped)
        if footnote_def:
            name, definition = footnote_def.groups()
            output.append(f"[{name}]: {_strip_inline(definition).lstrip()}")
            continue

        definition = _DEFINITION_RE.match(stripped)
        if definition:
            output.append(f"- {_strip_inline(definition.group(1)).lstrip()}")
            continue

        if stripped.startswith(">"):
            rest = re.sub(r"^(?:>[ \t]*)+", "", stripped).lstrip()
            rest = _remove_language_markers(rest)
            rest = rest.lstrip()

            rest = re.sub(r"^#{1,6}\s+", "", rest)
            rendered = _strip_inline(rest).strip()
            output.append(QUOTE_INDENT + rendered)
            continue

        if _HORIZONTAL_RULE_RE.fullmatch(stripped):
            output.append(RULE_80)
            continue

        rendered = _strip_inline(line).lstrip()
        output.append(rendered)

    if in_code:
        output.append(CODE_80)

    while output and output[0] == "":
        output.pop(0)
    while output and output[-1] == "":
        output.pop()

    return ("\n".join(output).strip("\n") + "\n") if output else ""
