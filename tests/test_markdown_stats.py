"""Tests for extended Markdown statistics."""

from __future__ import annotations

import unittest
import unittest.mock

from mark_office.markdown_stats import markdown_stats

COMPLEX = """---
title: Example
author: Jane
---

# Main title

A first sentence. Another sentence! Short question?

## Section one {#id}

This has **bold**, *italic*, `inline code`, a [link](https://example.com) and
![image](image.png "title"). Footnote reference[^1].

- [ ] todo
- [x] done
- bullet
1. numbered

Term
: definition

```python
x = 1
y = 2
```

| H1 | H2 |
| :--- | ---: |
| a | b |
|===|===|
| c | d |

[^1]: Footnote sentence.

{:ru}Some text{:} {私|わたし}
"""


class MarkdownStatsTests(unittest.TestCase):
    """Detailed word/document counts ignore Markdown syntax where appropriate."""

    def test_extended_counts(self) -> None:
        """Words, blocks, links, tables, code, footnotes and headings."""
        stats = markdown_stats(COMPLEX, "two selected words")
        self.assertEqual(stats.selected_words, 3)
        self.assertGreater(stats.words, 30)
        self.assertNotIn("https", repr(stats))
        self.assertEqual(stats.characters, len(COMPLEX))
        self.assertEqual(stats.characters_no_spaces, len("".join(COMPLEX.split())))
        self.assertEqual(stats.lines, len(COMPLEX.splitlines()))
        self.assertGreater(stats.paragraphs, 5)
        self.assertGreater(stats.sentences, 5)
        self.assertEqual(stats.headings, 2)
        self.assertEqual(stats.headings_by_level[1], 1)
        self.assertEqual(stats.headings_by_level[2], 1)
        self.assertEqual(stats.headings_by_level[3], 0)
        self.assertEqual(stats.headings_by_level[4], 0)
        self.assertEqual(stats.headings_by_level[5], 0)
        self.assertEqual(stats.headings_by_level[6], 0)
        self.assertEqual(stats.links, 1)
        self.assertEqual(stats.images, 1)
        self.assertEqual(stats.tables, 1)
        self.assertEqual(stats.table_rows, 3)
        self.assertEqual(stats.table_cells, 6)
        self.assertEqual(stats.code_blocks, 1)
        self.assertEqual(stats.inline_code, 1)
        self.assertEqual(stats.footnote_references, 1)
        self.assertEqual(stats.footnote_definitions, 1)
        self.assertGreater(stats.reading_time_minutes, 0)
        self.assertAlmostEqual(stats.reading_time_minutes, stats.words / 200, places=1)

    def test_markdown_markup_does_not_inflate_words(self) -> None:
        """Markup, URLs, code, IDs and metadata are not counted as words."""
        minimal = markdown_stats("plain")
        marked = markdown_stats("---\ntitle: Extra Words Here\n---\n\nplain")
        self.assertEqual(minimal.words, marked.words)
        self.assertEqual(markdown_stats("**plain**").words, 1)
        self.assertEqual(markdown_stats("`plain`").words, 0)
        self.assertEqual(markdown_stats("[plain](https://example.com/x)").words, 1)
        self.assertEqual(markdown_stats('![plain](x.png "title words")').words, 1)
        self.assertEqual(markdown_stats("# plain {#id}").words, 1)

    def test_empty_document(self) -> None:
        """Empty documents produce zero statistics."""
        stats = markdown_stats("")
        for name in (
            "words",
            "selected_words",
            "characters",
            "characters_no_spaces",
            "lines",
            "paragraphs",
            "sentences",
            "headings",
            "links",
            "images",
            "tables",
            "table_rows",
            "table_cells",
            "code_blocks",
            "inline_code",
            "footnote_references",
            "footnote_definitions",
        ):
            self.assertEqual(getattr(stats, name), 0, name)
        self.assertEqual(stats.reading_time_minutes, 0.0)


class StatisticsDialogTests(unittest.TestCase):
    """App Statistics uses extended stats."""

    def test_statistics_dialog_extended_output(self) -> None:
        """All extended fields are shown."""
        try:
            import gi

            gi.require_version("Gtk", "4.0")
            gi.require_version("Adw", "1")
            gi.require_version("GtkSource", "5")
            gi.require_version("WebKit", "6.0")
            from gi.repository import Adw

            app = Adw.Application(
                application_id="com.github.mark_office.statistics_test"
            )
            app.register()
            from mark_office.window import MarkOfficeWindow

            win = MarkOfficeWindow(application=app)
            win.present()
        except Exception as exc:
            self.skipTest(f"GTK unavailable: {exc}")

        try:
            win._editor.set_text(COMPLEX)
            win._editor.get_buffer().select_range(
                win._editor.get_buffer().get_start_iter(),
                win._editor.get_buffer().get_start_iter(),
            )
            with unittest.mock.patch("mark_office.window.show_message") as show:
                win._on_statistics()
            body = show.call_args.args[2]
            for field in (
                "Words:",
                "Selected words:",
                "Characters:",
                "Characters (no spaces):",
                "Lines:",
                "Paragraphs:",
                "Sentences:",
                "Headings:",
                "H1:",
                "H2:",
                "H3:",
                "H4:",
                "H5:",
                "H6:",
                "Links:",
                "Images:",
                "Tables:",
                "Table rows:",
                "Table cells:",
                "Code blocks:",
                "Inline code:",
                "Footnote references:",
                "Footnote definitions:",
                "Reading time:",
            ):
                self.assertIn(field, body)
        finally:
            win.close()
            app.quit()


if __name__ == "__main__":
    unittest.main()
