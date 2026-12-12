"""Tests for vendored `mark_office.markdown_to_html5`."""

from __future__ import annotations

import unittest

from mark_office.helpers import md_to_html
from mark_office.markdown_to_html5 import MarkdownToHTML


def body(html: str) -> str:
    """Return document body content between `<body>` + `</body>`."""
    if not html:
        return ""
    return html.split("  <body>\n", 1)[1].rsplit("\n  </body>", 1)[0]


class MarkdownToHTML5Tests(unittest.TestCase):
    """Verify core + rendered conversion + app integration."""

    def setUp(self) -> None:
        """Create a fresh converter."""
        self.converter = MarkdownToHTML()

    def test_empty_and_headings(self) -> None:
        """Empty documents + H1-H6 + generated + explicit heading IDs."""
        self.assertEqual(self.converter.convert(""), "")
        self.assertEqual(self.converter.convert("   \n  "), "")
        self.assertEqual(
            body(self.converter.convert("# Hello")), '<h1 id="hello">Hello</h1>'
        )
        self.assertEqual(
            body(self.converter.convert("###### Six {#custom}")),
            '<h6 id="custom">Six</h6>',
        )

    def test_empty_document(self) -> None:
        """Empty documents render a complete styled page for Quick View."""
        empty = self.converter.empty_document()
        self.assertIn("<!doctype html>", empty)
        self.assertIn("<style>", empty)
        self.assertIn("<body>", empty)
        landscape = self.converter.empty_document("landscape")
        self.assertIn('data-orientation="landscape"', landscape)
        self.assertIn("<style>", md_to_html(""))
        self.assertIn("<body>", md_to_html(""))

    def test_inline_styles_and_escaping(self) -> None:
        """Bold italic strike mark underline + sub sup + escaped code + HTML."""
        rendered = body(
            self.converter.convert(
                "**bold** *italic* ~~strike~~ ==mark== ^^underline^^ ~sub~ ^sup^ "
                "`a<&` `<tag>`"
            )
        )
        self.assertIn("<strong>bold</strong>", rendered)
        self.assertIn("<em>italic</em>", rendered)
        self.assertIn("<s>strike</s>", rendered)
        self.assertIn("<mark>mark</mark>", rendered)
        self.assertIn("<u>underline</u>", rendered)
        self.assertIn("<sub>sub</sub>", rendered)
        self.assertIn("<sup>sup</sup>", rendered)
        self.assertIn("<code>a&lt;&amp;</code>", rendered)
        self.assertIn("<code>&lt;tag&gt;</code>", rendered)

    def test_links_images_and_footnotes(self) -> None:
        """Normal + internal links + titles + images + footnotes render."""
        rendered = body(
            self.converter.convert(
                '[label](https://e.com/a_(b) "Title") [x](#sec_one) '
                '![alt](image.png "Caption") Text[^1]\n\n[^1]: Footnote **x**'
            )
        )
        self.assertIn('<a href="https://e.com/a_(b)" title="Title">label</a>', rendered)
        self.assertIn('<a href="#sec_one">x</a>', rendered)
        self.assertIn('<img src="image.png" alt="alt" title="Caption">', rendered)
        self.assertIn("<figcaption>Caption</figcaption>", rendered)
        self.assertIn('class="footnote-ref"', rendered)
        self.assertIn("Footnote <strong>x</strong>", rendered)

    def test_nested_lists_and_todos(self) -> None:
        """Mixed + triple nested lists + tasks + ordered + unordered render."""
        rendered = body(
            self.converter.convert(
                "- Item\n  - [x] Done\n    - [ ] Todo\n  1. One\n    2. Two\n- Next"
            )
        )
        self.assertIn("<ul>", rendered)
        self.assertIn("<ol>", rendered)
        self.assertIn('<input type="checkbox" checked disabled> Done', rendered)
        self.assertIn('<input type="checkbox" disabled> Todo', rendered)
        self.assertEqual(rendered.count("<ul>"), 3)
        self.assertEqual(rendered.count("<ol>"), 2)
        self.assertIn("</li>\n</ul>", rendered)

    def test_tables_alignment_footer_and_language(self) -> None:
        """Tables + alignment + footer + cell inline + block language."""
        rendered = body(
            self.converter.convert(
                "{:ru} | A | B |\n"
                "| :--- | ---: |\n"
                "| **x** | `y` |\n"
                "|===|===|\n"
                "| f | g |"
            )
        )
        self.assertIn('<table lang="ru">', rendered)
        self.assertIn('style="text-align:left;"', rendered)
        self.assertIn('style="text-align:right;"', rendered)
        self.assertIn("<strong>x</strong>", rendered)
        self.assertIn("<code>y</code>", rendered)
        self.assertIn("<tfoot>", rendered)
        self.assertIn("<th", rendered)
        self.assertIn("<td", rendered)

    def test_blockquote_and_code_block(self) -> None:
        """Blockquote nesting + fenced code escaping + language labels."""
        rendered = body(
            self.converter.convert("> First\n>\n> Second\n\n```python\nx = a < b\n```")
        )
        self.assertIn("<blockquote>", rendered)
        self.assertIn("<p>First</p>", rendered)
        self.assertIn("<p>Second</p>", rendered)
        self.assertIn('<div class="code-lang">python</div>', rendered)
        self.assertIn("x = a &lt; b", rendered)

    def test_front_matter_and_orientation(self) -> None:
        """YAML metadata + portrait + landscape + full `DOCUMENT_CSS`."""
        source = (
            "---\n"
            "lang: ru\n"
            "title: My Document\n"
            "author: Jane Doe\n"
            "description: A test page\n"
            "keywords: one, two\n"
            "published: 2026-12-12\n"
            "---\n"
            "# Hello"
        )
        portrait = self.converter.convert(source)
        landscape = self.converter.convert(source, page_layout="landscape")
        self.assertIn('<html lang="ru">', portrait)
        self.assertIn('<html lang="ru" data-orientation="landscape">', landscape)
        self.assertIn("<title>My Document</title>", portrait)
        self.assertIn('<meta name="author" content="Jane Doe" />', portrait)
        self.assertIn('<meta name="description" content="A test page" />', portrait)
        self.assertIn('<meta name="keywords" content="one, two" />', portrait)
        self.assertIn('<meta name="published" content="2026-12-12" />', portrait)
        self.assertIn(MarkdownToHTML.DOCUMENT_CSS.rstrip("\n"), portrait)
        self.assertIn("@page landscape", MarkdownToHTML.DOCUMENT_CSS)

    def test_language_spans_and_ruby(self) -> None:
        """Block + inline language markers + ruby + typography render."""
        rendered = body(
            self.converter.convert("{:fr} Bonjour\n\n{:ru}x{:} {漢|かん} (c)")
        )
        self.assertIn('<p lang="fr">Bonjour</p>', rendered)
        self.assertIn('<span lang="ru">x</span>', rendered)
        self.assertIn("<ruby>漢<rp>(</rp><rt>かん</rt><rp>)</rp></ruby>", rendered)
        self.assertIn("&copy;", rendered)

    def test_line_breaks_horizontal_rule_and_comments(self) -> None:
        """Explicit breaks + horizontal rules + hidden comments render."""
        rendered = body(self.converter.convert("A  \nB\n\n***\n\n[x]: #"))
        self.assertIn("A<br />", rendered)
        self.assertIn("<hr>", rendered)
        self.assertIn("<!--x-->", rendered)

    def test_mark_office_md_to_html_uses_local_converter(self) -> None:
        """App `md_to_html` uses local converter + portrait + landscape CSS."""
        self.assertEqual(md_to_html("# Hello"), self.converter.convert("# Hello"))
        self.assertEqual(
            md_to_html("# Hello", page_layout="landscape"),
            self.converter.convert("# Hello", page_layout="landscape"),
        )


if __name__ == "__main__":
    unittest.main()
