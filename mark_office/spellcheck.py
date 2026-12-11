"""Markdown-aware spell checking built on libspelling when available."""

from __future__ import annotations

import contextlib
import ctypes
import re
from dataclasses import dataclass
from typing import Protocol

_DICTIONARY_CALLBACK = ctypes.CFUNCTYPE(
    None,
    ctypes.c_char_p,
    ctypes.c_char_p,
    ctypes.c_char_p,
    ctypes.c_char_p,
    ctypes.c_void_p,
)
_ENCHANT_LIBRARY_NAMES = (
    "libenchant-2.so.2",
    "libenchant-2.so",
    "libenchant.so.2",
    "libenchant.so",
    "libenchant-2.dylib",
    "libenchant.dylib",
    "libenchant-2.dll",
)


def installed_dictionary_languages() -> list[str]:
    """Return sorted unique dictionary language tags exposed by Enchant."""
    enchant = None
    for library_name in _ENCHANT_LIBRARY_NAMES:
        try:
            enchant = ctypes.CDLL(library_name)
            break
        except OSError:
            continue
    if enchant is None:
        return []

    languages: list[str] = []

    def on_dictionary(
        lang_tag, _provider_name, _provider_desc, _provider_file, _user_data
    ) -> None:
        """Collect a non-empty dictionary language tag."""
        if lang_tag:
            languages.append(lang_tag.decode("utf-8", "replace"))

    callback = _DICTIONARY_CALLBACK(on_dictionary)
    broker = None
    try:
        enchant.enchant_broker_init.restype = ctypes.c_void_p
        enchant.enchant_broker_init.argtypes = []
        enchant.enchant_broker_free.restype = None
        enchant.enchant_broker_free.argtypes = [ctypes.c_void_p]
        enchant.enchant_broker_list_dicts.restype = None
        enchant.enchant_broker_list_dicts.argtypes = [
            ctypes.c_void_p,
            _DICTIONARY_CALLBACK,
            ctypes.c_void_p,
        ]
        broker = enchant.enchant_broker_init()
        if not broker:
            return []
        enchant.enchant_broker_list_dicts(broker, callback, None)
    except (AttributeError, OSError, TypeError, ValueError):
        pass
    finally:
        if broker:
            with contextlib.suppress(AttributeError, OSError, TypeError, ValueError):
                enchant.enchant_broker_free(broker)
    return sorted(set(languages), key=str.casefold)


@dataclass(frozen=True)
class SpellIssue:
    """One misspelled word with source offsets and suggestions."""

    word: str
    start: int
    end: int
    suggestions: list[str]
    context: str


class SpellCheckerProtocol(Protocol):
    """Subset of ``Spelling.Checker`` used by Mark Office."""

    def check_word(self, word: str, word_len: int = -1) -> bool:
        """Return True when *word* is correctly spelled."""

    def list_corrections(self, word: str) -> list[str] | None:
        """Return spelling suggestions for *word*."""


_WORD_RE = re.compile(r"[^\W\d_]+(?:['’\-][^\W\d_]+)*", re.UNICODE)
_CODE_SPAN_RE = re.compile(r"`[^`\n]+`")
_IMAGE_RE = re.compile(r"!\[([^\]]*)\]\((.*?)(?:\s+[\"\']([^\"\']*)[\"\'])?\)")
_LINK_RE = re.compile(r"\[([^\]]+)\]\(([^)]+)\)")
_LANGUAGE_MARKER_RE = re.compile(r"\{\:\s*[a-zA-Z0-9-]+\}")
_LANGUAGE_CLOSE_RE = re.compile(r"\{\:\}")
_HEADER_ID_RE = re.compile(r"\s*\{#[^{}]*\}")
_HEADER_ID_PAREN_RE = re.compile(r"\s*\(#[^)]*\)")
_RUBY_RE = re.compile(r"\{([^{}:|]+)\|([^}]+)\}")
_FOOTNOTE_REF_RE = re.compile(r"\[\^([^\]\s]+)\]")
_HTML_ENTITY_RE = re.compile(r"&[a-zA-Z0-9#]+;")
_HIDDEN_COMMENT_RE = re.compile(r"(?m)^\s*\[[^\]]+\]:\s*#\s*$")


def _blank_span(masked: list[str], start: int, end: int) -> None:
    """Replace a source range with spaces, retaining newlines + offsets."""
    for i in range(start, end):
        if masked[i] != "\n":
            masked[i] = " "


def _mask_pattern(masked: list[str], pattern: re.Pattern[str]) -> None:
    """Blank every match of *pattern* in currently unmasked source."""
    current = "".join(masked)
    for match in list(pattern.finditer(current)):
        _blank_span(masked, match.start(), match.end())


def _mask_images(masked: list[str]) -> None:
    """Check image alt text but exclude image markers, source + title."""
    current = "".join(masked)
    for match in list(_IMAGE_RE.finditer(current)):
        _blank_span(masked, match.start(), match.start(1))
        _blank_span(masked, match.end(1), match.end())


def _mask_links(masked: list[str]) -> None:
    """Keep link labels but exclude link destinations + titles."""
    current = "".join(masked)
    for match in list(_LINK_RE.finditer(current)):
        _blank_span(masked, match.start(2), match.end(2))


def _mask_reference_definitions(masked: list[str]) -> None:
    """Remove reference-link definitions from checkable prose."""
    current = "".join(masked)
    pattern = re.compile(r"(?m)^\[(?!\^)[^\]]+\]:\s+\S+.*$")
    for match in list(pattern.finditer(current)):
        _blank_span(masked, match.start(), match.end())


def _mask_footnote_definitions(masked: list[str]) -> None:
    """Remove footnote identifiers from definitions, retaining their text."""
    current = "".join(masked)
    pattern = re.compile(r"(?m)^\[\^([^\]\s]+)\]:\s*")
    for match in list(pattern.finditer(current)):
        _blank_span(masked, match.start(), match.end())


def _mask_code_and_front_matter(text: str) -> list[str]:
    """Return masked source with code + YAML replaced but offsets retained."""
    masked = list(text)
    lines = text.splitlines(keepends=True)
    position = 0
    in_code = False

    front_matter = bool(lines) and lines[0].strip() == "---"
    for line_index, line in enumerate(lines):
        line_start = position
        line_end = line_start + len(line)
        position = line_end
        stripped = line.strip()

        if front_matter:
            _blank_span(masked, line_start, line_end)
            if line_index > 0 and stripped in ("---", "..."):
                front_matter = False
            continue

        if in_code:
            _blank_span(masked, line_start, line_end)
            if stripped.startswith("```"):
                in_code = False
            continue

        if stripped.startswith("```"):
            _blank_span(masked, line_start, line_end)
            in_code = True

    return masked


def mask_markdown(text: str) -> str:
    """Mask Markdown constructs which are not natural-language spell checking."""
    masked = _mask_code_and_front_matter(text)

    _mask_pattern(masked, _CODE_SPAN_RE)
    _mask_images(masked)
    _mask_links(masked)
    _mask_pattern(masked, _HIDDEN_COMMENT_RE)
    _mask_reference_definitions(masked)
    _mask_footnote_definitions(masked)
    _mask_pattern(masked, _FOOTNOTE_REF_RE)
    _mask_pattern(masked, _LANGUAGE_MARKER_RE)
    _mask_pattern(masked, _LANGUAGE_CLOSE_RE)
    _mask_pattern(masked, _HEADER_ID_RE)
    _mask_pattern(masked, _HEADER_ID_PAREN_RE)
    _mask_pattern(masked, _RUBY_RE)
    _mask_pattern(masked, _HTML_ENTITY_RE)
    _mask_pattern(masked, re.compile(r"<!--.*?-->", re.S))
    _mask_pattern(masked, re.compile(r"</?[a-zA-Z][^>]*>"))
    _mask_pattern(
        masked,
        re.compile(r"(?m)^(\s*(?:[-*+]|\d+\.)\s+)\[[ xX]\]"),
    )

    return "".join(masked)


def _context(text: str, start: int, end: int, radius: int = 36) -> str:
    """Return a compact context string around a match."""
    left = max(0, start - radius)
    right = min(len(text), end + radius)
    return " ".join(text[left:right].replace("\n", " ").split())


def _suggestions(checker: SpellCheckerProtocol, word: str) -> list[str]:
    """Return unique corrections without accidentally returning *word* itself."""
    try:
        corrections = checker.list_corrections(word) or []
    except Exception:
        corrections = []
    suggestions: list[str] = []
    for correction in corrections:
        correction = str(correction).strip()
        if correction and correction not in suggestions:
            suggestions.append(correction)
    return suggestions


def find_spelling_issues(text: str, checker: SpellCheckerProtocol) -> list[SpellIssue]:
    """Return misspellings in prose while ignoring Markdown-only constructs."""
    masked = mask_markdown(text)
    issues: list[SpellIssue] = []
    for match in _WORD_RE.finditer(masked):
        word = match.group(0)
        try:
            correctly_spelled = checker.check_word(word, -1)
        except TypeError:
            correctly_spelled = checker.check_word(word)
        if correctly_spelled:
            continue
        issues.append(
            SpellIssue(
                word=word,
                start=match.start(),
                end=match.end(),
                suggestions=_suggestions(checker, word),
                context=_context(text, match.start(), match.end()),
            )
        )
    return issues


def replace_issue(editor, issue: SpellIssue, replacement: str) -> None:
    """Replace one issue in a GtkSource buffer as a single undoable action."""
    buf = editor.get_buffer()
    start = buf.get_iter_at_offset(issue.start)
    end = buf.get_iter_at_offset(issue.end)
    buf.begin_user_action()
    buf.delete(start, end)
    buf.insert(start, replacement, -1)
    buf.end_user_action()


def replace_issues(editor, issues: list[SpellIssue], replacement: str) -> None:
    """Replace issue ranges in reverse source order as one user operation."""
    buf = editor.get_buffer()
    buf.begin_user_action()
    for issue in sorted(issues, key=lambda item: item.start, reverse=True):
        start = buf.get_iter_at_offset(issue.start)
        end = buf.get_iter_at_offset(issue.end)
        buf.delete(start, end)
        buf.insert(start, replacement, -1)
    buf.end_user_action()


def default_checker():
    """Return ``Spelling.Checker`` or ``None`` when libspelling is unavailable."""
    try:
        import gi

        gi.require_version("Spelling", "1")
        from gi.repository import Spelling

        return Spelling.Checker.get_default()
    except (ImportError, ValueError, AttributeError):
        return None
