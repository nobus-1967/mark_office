r"""Convert Markdown to plain-text (TXT) output.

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
* internal `[label](#anchor)` links are reduced to their labels;
* inline code is wrapped in angle brackets;
* double angle brackets ``<<...>>`` are preserved;
* HTML entities and ``:smiley:`` codes are wrapped in angle brackets, except
  ``&sol;`` -> ``/`` and ``&bsol;`` -> ``\``;
* subscript ``H~2~O`` -> ``H2O``; superscript ``X^2^`` -> ``X^2``;
* language markers, header IDs + other inline markup are removed;
* remove one backslash per contiguous run, preserving Windows-like paths.
"""

from __future__ import annotations

import re

WIDTH = 80
RULE_80 = "*" * WIDTH
YAML_80 = "-" * WIDTH
CODE_80 = "-" * WIDTH
QUOTE_INDENT = "    "
LIST_INDENT = "    "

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
_DOUBLE_ANGLE_RE = re.compile(r"<<[^<>\n]+>>|<<<[^<>\n]+>>>")
_HTML_ENTITY_RE = re.compile(r"&(?:#[0-9]+|#x[0-9a-fA-F]+|[A-Za-z][A-Za-z0-9]+);")
_LITERAL_ENTITIES: dict[str, str] = {"&sol;": "/", "&bsol;": "\\"}
_SMILEY_CODE_RE = re.compile(r"(?<![A-Za-z0-9]):[A-Za-z0-9_+\-]+:(?![A-Za-z0-9])")
_LEADING_LANGUAGE_MARKER_RE = re.compile(r"^\{\:\s*[a-zA-Z0-9-]+\}\s+", re.UNICODE)


_CODE_SPAN_RE = re.compile(r"`([^`\n]+)`")

_IMAGE_RE = re.compile(r"!\[([^\]]*)\]\((.*?)(?:\s+[\"\']([^\"\']*)[\"\'])?\)")

_LINK_DEST_RE = re.compile(r"\[([^\]]+)\]\(([^)]+)\)")
_INTERNAL_LINK_RE = re.compile(r"(?<!!)\[([^\]]+)\]\(\s*#[^)]*\)")
_WINDOWS_PATH_RE = re.compile(r"\b[a-zA-Z]:\\[^\s<>|]+")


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
    (re.compile(r"\^(.*?)\^"), r"^\1"),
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


def _remove_first_backslash(text: str) -> str:
    """Remove one backslash per run, preserving Windows-like drive paths."""
    windows_paths: dict[str, str] = {}

    def protect_windows_path(match: re.Match[str]) -> str:
        """Protect a Windows-like path from backslash removal."""
        key = f"\x00WINDOWS{len(windows_paths)}\x00"
        windows_paths[key] = match.group(0)
        return key

    protected = _WINDOWS_PATH_RE.sub(protect_windows_path, text)
    protected = re.sub(r"\\+", lambda match: match.group(0)[1:], protected)
    for key, value in windows_paths.items():
        protected = protected.replace(key, value)
    return protected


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


def _leading_indent_width(raw_line: str) -> int:
    """Return leading spaces + tabs measured with four-column tabs."""
    leading = raw_line[: len(raw_line) - len(raw_line.lstrip(" \t"))]
    return len(leading.expandtabs(4))


def _advance_list_indent(indent: int, levels: list[int]) -> int:
    """Update source-indent levels + return output nesting depth."""
    if not levels:
        levels.append(indent)
        return 0
    if indent > levels[-1]:
        levels.append(indent)
    elif indent < levels[-1]:
        while len(levels) > 1 and indent < levels[-1]:
            levels.pop()
        if indent > levels[-1]:
            levels.append(indent)
        elif indent < levels[-1]:
            levels[:] = [indent]
    return len(levels) - 1


def _strip_inline(text: str) -> str:
    """Remove inline Markdown markup while preserving visible content."""
    text = _remove_language_markers(text)
    code_spans: dict[str, str] = {}
    protected_tokens: dict[str, str] = {}
    literal_tokens: dict[str, str] = {}

    def protect_code(match: re.Match[str]) -> str:
        """Protect inline-code contents while other markup is removed."""
        key = f"\x00CODE{len(code_spans)}\x00"
        code_spans[key] = match.group(1)
        return key

    def protect_token(value: str) -> str:
        """Protect a literal token from inline markup and HTML stripping."""
        key = f"\x00TOKEN{len(protected_tokens)}\x00"
        protected_tokens[key] = value
        return key

    def protect_literal(value: str) -> str:
        """Protect a visible entity character from backslash cleanup."""
        key = f"\x00LITERAL{len(literal_tokens)}\x00"
        literal_tokens[key] = value
        return key

    text = _CODE_SPAN_RE.sub(protect_code, text)
    text = _INTERNAL_LINK_RE.sub(r"\1", text)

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

    # Preserve double angle brackets and protect entities/smileys from stripping.
    text = _DOUBLE_ANGLE_RE.sub(lambda m: protect_token(m.group(0)), text)

    def replace_entity(match: re.Match[str]) -> str:
        """Wrap an entity in angle brackets, except visible slash/backslash."""
        entity = match.group(0)
        literal = _LITERAL_ENTITIES.get(entity)
        if literal is not None:
            return protect_literal(literal)
        return protect_token(f"<{entity}>")

    text = _HTML_ENTITY_RE.sub(replace_entity, text)
    text = _SMILEY_CODE_RE.sub(lambda m: protect_token(f"<{m.group(0)}>"), text)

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
    for key, value in protected_tokens.items():
        text = text.replace(key, value)
    for key, value in code_spans.items():
        value = _remove_language_markers(value)
        text = text.replace(key, f"<{value}>")

    text = _remove_first_backslash(text)
    for key, value in literal_tokens.items():
        text = text.replace(key, value)
    return text


def _format_table_block(lines: list[str]) -> list[str]:
    """Reformat a Markdown table with equal-width columns + aligned borders."""
    rows = [line.split("|")[1:-1] for line in lines]
    ncols = max(len(row) for row in rows)
    padded_rows = [(row + [""] * ncols)[:ncols] for row in rows]
    widths = [
        max(len(row[column].strip()) for row in padded_rows) for column in range(ncols)
    ]
    output = []
    for row in padded_rows:
        cells = [row[column].strip().ljust(widths[column]) for column in range(ncols)]
        output.append("| " + " | ".join(cells) + " |")
    return output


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


def _render_table_block(lines: list[str]) -> list[str]:
    """Render + balance one contiguous Markdown table block."""
    rendered = []
    for line in lines:
        if _is_alignment_row(line):
            rendered.append(_render_alignment_row(line))
        elif _is_footer_row(line):
            rendered.append(_render_footer_row(line))
        else:
            rendered.append(_render_table_row(line))
    return _format_table_block(rendered)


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
    """Convert *text* from Markdown to plain TXT."""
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
    remaining_index = 0
    in_code = False
    list_indent_levels: list[int] = []

    while remaining_index < len(remaining):
        raw_line = remaining[remaining_index]
        line = raw_line.lstrip()
        stripped = line.strip()

        if in_code:
            if stripped.startswith("```"):
                output.append(CODE_80)
                in_code = False
            else:
                output.append(
                    _remove_first_backslash(_remove_language_markers(raw_line.lstrip()))
                )
            remaining_index += 1
            continue

        line = _remove_leading_language_marker(line)
        stripped = line.strip()

        if stripped.startswith("```"):
            output.append(_render_code_open(stripped[3:].strip()))
            in_code = True
            list_indent_levels.clear()
            remaining_index += 1
            continue

        if not stripped:
            output.append("")
            remaining_index += 1
            continue

        comment = _COMMENT_RE.match(stripped)
        if comment:
            body = _strip_inline(comment.group(1)).strip()
            output.append(f"/* {body} */")
            list_indent_levels.clear()
            remaining_index += 1
            continue

        heading = _HEADING_RE.match(stripped)
        if heading:
            output.extend(_render_heading(len(heading.group(1)), heading.group(2)))
            list_indent_levels.clear()
            remaining_index += 1
            continue

        if _is_table_row(stripped):
            table_lines = []
            while remaining_index < len(remaining):
                table_line = remaining[remaining_index].lstrip()
                if not _is_table_row(table_line):
                    break
                table_lines.append(table_line)
                remaining_index += 1
            output.extend(_render_table_block(table_lines))
            list_indent_levels.clear()
            continue

        ordered = _ORDERED_RE.match(line)
        if ordered:
            number, rest = ordered.groups()
            rest, todo = _is_todo(rest)
            rendered = _strip_inline(rest).lstrip()
            level = _advance_list_indent(
                _leading_indent_width(raw_line), list_indent_levels
            )
            output.append(f"{LIST_INDENT * level}{number}. {todo}{rendered}")
            remaining_index += 1
            continue

        unordered = _UNORDERED_RE.match(line)
        if unordered:
            rest = unordered.group(1)
            rest, todo = _is_todo(rest)
            rendered = _strip_inline(rest).lstrip()
            level = _advance_list_indent(
                _leading_indent_width(raw_line), list_indent_levels
            )
            output.append(f"{LIST_INDENT * level}- {todo}{rendered}")
            remaining_index += 1
            continue

        footnote_def = _FOOTNOTE_DEF_RE.match(stripped)
        if footnote_def:
            name, definition = footnote_def.groups()
            output.append(f"[{name}]: {_strip_inline(definition).lstrip()}")
            list_indent_levels.clear()
            remaining_index += 1
            continue

        definition = _DEFINITION_RE.match(stripped)
        if definition:
            output.append(f"- {_strip_inline(definition.group(1)).lstrip()}")
            list_indent_levels.clear()
            remaining_index += 1
            continue

        if stripped.startswith(">"):
            rest = re.sub(r"^(?:>[ \t]*)+", "", stripped).lstrip()
            rest = _remove_language_markers(rest)
            rest = rest.lstrip()

            rest = re.sub(r"^#{1,6}\s+", "", rest)
            rendered = _strip_inline(rest).strip()
            output.append(QUOTE_INDENT + rendered)
            list_indent_levels.clear()
            remaining_index += 1
            continue

        if _HORIZONTAL_RULE_RE.fullmatch(stripped):
            output.append(RULE_80)
            list_indent_levels.clear()
            remaining_index += 1
            continue

        rendered = _strip_inline(line).lstrip()
        output.append(rendered)
        list_indent_levels.clear()
        remaining_index += 1

    if in_code:
        output.append(CODE_80)

    while output and output[0] == "":
        output.pop(0)
    while output and output[-1] == "":
        output.pop()

    return ("\n".join(output).strip("\n") + "\n") if output else ""
