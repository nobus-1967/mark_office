"""Tests for Markdown-aware spell checking."""

from __future__ import annotations

import unittest
import unittest.mock

from mark_office.spellcheck import find_spelling_issues, mask_markdown, replace_issues
from mark_office.spellcheck_dialog import SpellCheckDialog


class FakeChecker:
    """Small test double implementing Spelling.Checker operations."""

    def __init__(self) -> None:
        """Initialize incorrect word + dictionary state."""
        self.added: list[str] = []
        self.ignored: list[str] = []
        self.language = "en_US"

    def check_word(self, word: str, _word_len: int = -1) -> bool:
        """Only ``wrold`` is misspelled."""
        return word.casefold() != "wrold"

    def list_corrections(self, word: str) -> list[str]:
        """Return one suggestion for ``wrold``."""
        return ["world", "wold"] if word.casefold() == "wrold" else []

    def add_word(self, word: str) -> None:
        """Record added word."""
        self.added.append(word)

    def ignore_word(self, word: str) -> None:
        """Record ignored word."""
        self.ignored.append(word)

    def get_language(self) -> str:
        """Return fake dictionary language."""
        return self.language

    def set_property(self, name: str, value: str) -> None:
        """Set fake property."""
        if name == "language":
            self.language = value


COMPLEX_MARKDOWN = """---
title: wrold
lang: en
---
# wrold heading {#wrold}

**wrold** *wrold* ~~wrold~~ ^^wrold^^ ==wrold== `wrold`

[wrold](https://www.example.com/wrold)
![wrold](wrold.png "wrold title")
[wrold]: #
[wrold]: https://www.example.com/wrold

[^wrold]: wrold
Text[^wrold]

| wrold | Other |
| :--- | ---: |
| wrold | x |

```python
wrold = 1
```

{:ru}wrold{:}
{私|wrold}
<!-- wrold -->
wrold
"""


class SpellcheckMaskingTests(unittest.TestCase):
    """Markdown constructs are not checked as spelling errors."""

    def test_markup_code_urls_yaml_and_comments_are_masked(self) -> None:
        """Only natural-language words remain for checker inspection."""
        issues = find_spelling_issues(COMPLEX_MARKDOWN, FakeChecker())
        wrold_issues = [issue for issue in issues if issue.word.casefold() == "wrold"]
        source_ranges = [COMPLEX_MARKDOWN[issue.start : issue.end] for issue in issues]
        self.assertTrue(all(text == "wrold" for text in source_ranges))
        self.assertGreater(len(wrold_issues), 0)

        contexts = [issue.context for issue in wrold_issues]
        self.assertTrue(any("# wrold heading" in context for context in contexts))
        self.assertTrue(any("**wrold**" in context for context in contexts))
        self.assertTrue(any("[wrold](" in context for context in contexts))
        self.assertTrue(any("![wrold]" in context for context in contexts))
        self.assertTrue(any("| wrold |" in context for context in contexts))
        self.assertTrue(any("[^wrold]: wrold" in context for context in contexts))

        masked = mask_markdown(COMPLEX_MARKDOWN)
        for excluded in (
            "title: wrold",
            "`wrold`",
            "https://www.example.com/wrold",
            "wrold.png",
            '"wrold title"',
            "[wrold]: #",
            "[wrold]: https://www.example.com/wrold",
            "wrold = 1",
            "<!-- wrold -->",
            "{:ru}",
            "{:}",
        ):
            self.assertNotIn(excluded, masked)

        wrold_count = sum(issue.word.casefold() == "wrold" for issue in issues)

        self.assertGreaterEqual(wrold_count, 12)
        self.assertNotIn("wrold = 1", masked)

    def test_source_offsets_are_preserved(self) -> None:
        """Masking replaces excluded content with spaces without shifting."""
        original = "A `code` **wrold** [x](y)"
        masked = mask_markdown(original)
        self.assertEqual(len(masked), len(original))
        issue = next(issue for issue in find_spelling_issues(original, FakeChecker()))
        self.assertEqual(original[issue.start : issue.end], issue.word)
        self.assertEqual(issue.word, "wrold")

    def test_case_and_unicode_words(self) -> None:
        """Unicode letters are scanned; digits + punctuation are not."""

        class RejectAll:
            """Reject every word."""

            def check_word(self, _word: str, _word_len: int = -1) -> bool:
                """Return False for every word."""
                return False

            def list_corrections(self, _word: str) -> list[str]:
                """No suggestions."""
                return []

        issues = find_spelling_issues(
            "Привет, world! 12345 snake_case can't élan", RejectAll()
        )
        words = [issue.word for issue in issues]
        self.assertIn("Привет", words)
        self.assertIn("world", words)
        self.assertIn("can't", words)
        self.assertIn("élan", words)
        self.assertNotIn("12345", words)


class ReplacementTests(unittest.TestCase):
    """Corrections touch only checkable occurrences."""

    def test_replace_all_reverse_order_and_code_untouched(self) -> None:
        """Replace matching checkable words without rewriting code."""
        try:
            import gi

            gi.require_version("GtkSource", "5")
            from gi.repository import GtkSource
        except Exception as exc:
            self.skipTest(f"GTK source unavailable: {exc}")

        class Editor:
            """Minimal editor wrapper around GtkSource.Buffer."""

            def __init__(self, text: str) -> None:
                """Create buffer."""
                self.buf = GtkSource.Buffer()
                self.buf.set_text(text)

            def get_buffer(self):
                """Return buffer."""
                return self.buf

            def get_text(self) -> str:
                """Return source."""
                return self.buf.get_text(
                    self.buf.get_start_iter(), self.buf.get_end_iter(), False
                )

        editor = Editor("**wrold** `wrold` wrold [wrold](wrold)")
        checker = FakeChecker()
        issues = [
            issue
            for issue in find_spelling_issues(editor.get_text(), checker)
            if issue.word == "wrold"
        ]
        replace_issues(editor, issues, "world")
        output = editor.get_text()
        self.assertIn("**world**", output)
        self.assertIn("`wrold`", output)
        self.assertIn(" world ", output)
        self.assertIn("[world](wrold)", output)


class SpellCheckDialogTests(unittest.TestCase):
    """GTK dialog actions operate on current checkable source."""

    def test_dialog_replace_skip_dictionary_ignore_and_language(self) -> None:
        """Dialog exposes correction controls + dictionary operations."""
        try:
            import gi

            gi.require_version("Gtk", "4.0")
            gi.require_version("Adw", "1")
            gi.require_version("GtkSource", "5")
            from gi.repository import Adw, GtkSource

            app = Adw.Application(
                application_id="com.github.mark_office.spellcheck_test"
            )
            app.register()
        except Exception as exc:
            self.skipTest(f"GTK unavailable: {exc}")

        class Editor:
            """Minimal editor."""

            def __init__(self, text: str = "wrold `wrold` wrold") -> None:
                """Initialize source."""
                self.buf = GtkSource.Buffer()
                self.buf.set_text(text)

            def get_buffer(self):
                """Return buffer."""
                return self.buf

            def get_text(self) -> str:
                """Return source."""
                return self.buf.get_text(
                    self.buf.get_start_iter(), self.buf.get_end_iter(), False
                )

            def focus(self) -> None:
                """Focus no-op."""

        editor = Editor()
        dialog = SpellCheckDialog(editor, FakeChecker())
        self.assertGreater(len(dialog._issues), 0)
        self.assertEqual(dialog._issues[0].suggestions, ["world", "wold"])

        first_word = dialog._issues[0].word
        dialog._replacement.set_text("world")
        dialog._on_replace()
        self.assertNotIn(first_word, editor.get_text().split("`")[0])
        dialog.force_close()

        editor2 = Editor("wrold wrold `wrold`")
        checker2 = FakeChecker()
        dialog2 = SpellCheckDialog(editor2, checker2)
        dialog2._replacement.set_text("world")
        dialog2._on_replace_all()
        self.assertIn("world world `wrold`", editor2.get_text())
        dialog2.force_close()

        editor3 = Editor("wrold")
        checker3 = FakeChecker()
        dialog3 = SpellCheckDialog(editor3, checker3)
        first = dialog3._issues[0].word
        dialog3._on_add_dictionary()
        self.assertIn(first, checker3.added)
        dialog3.force_close()

        editor4 = Editor("wrold")
        checker4 = FakeChecker()
        dialog4 = SpellCheckDialog(editor4, checker4)
        first = dialog4._issues[0].word
        dialog4._on_ignore()
        self.assertIn(first, checker4.ignored)
        dialog4.force_close()

        checker5 = FakeChecker()
        with unittest.mock.patch(
            "mark_office.spellcheck_dialog.installed_dictionary_languages",
            return_value=["ru_RU", "en_US", "ru_RU"],
        ):
            dialog5 = SpellCheckDialog(editor, checker5)
        from gi.repository import Gtk

        self.assertIsInstance(dialog5._language, Gtk.DropDown)
        model = dialog5._language.get_model()
        assert model is not None
        rendered_languages = [
            model.get_string(index) for index in range(model.get_n_items())
        ]
        self.assertEqual(rendered_languages, ["en_US", "ru_RU"])
        self.assertEqual(rendered_languages[dialog5._language.get_selected()], "en_US")
        dialog5._language.set_selected(rendered_languages.index("ru_RU"))
        dialog5._on_language()
        self.assertEqual(checker5.language, "ru_RU")
        dialog5.force_close()
        app.quit()


if __name__ == "__main__":
    unittest.main()
