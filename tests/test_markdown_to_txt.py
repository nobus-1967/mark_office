"""Requirement-by-requirement tests for Markdown -> TXT export."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from mark_office.helpers import add_toc, md_to_plain
from mark_office.markdown_to_txt import (
    CODE_80,
    QUOTE_INDENT,
    RULE_80,
    WIDTH,
    YAML_80,
    markdown_to_txt,
)
from mark_office.window import _write_export


class MarkdownToTxtRequirements(unittest.TestCase):
    """Every numbered transformation in the TXT export specification."""

    def test_01_yaml_front_matter_remains_with_80_character_frames(self) -> None:
        """YAML remains; only opening/closing ``---`` become 80 ``-`` chars."""
        source = (
            "---\n"
            "lang: en\n"
            "title: My Document\n"
            "keywords: python, markdown, html5\n"
            "---\n\n"
            "# Body\n"
        )
        output = markdown_to_txt(source)
        lines = output.splitlines()
        self.assertEqual(lines[0], "-" * WIDTH)
        self.assertEqual(len(lines[0]), 80)
        self.assertEqual(
            lines[1:4],
            [
                "lang: en",
                "title: My Document",
                "keywords: python, markdown, html5",
            ],
        )
        self.assertEqual(lines[4], "-" * WIDTH)
        self.assertEqual(len(lines[4]), 80)
        self.assertEqual(YAML_80, "-" * 80)
        self.assertNotIn("\n---\n", output)
        self.assertNotIn("\n---\n", output.split("Body")[0])
        self.assertIn("keywords: python, markdown, html5", output)

    def test_01b_horizontal_rule_is_80_stars(self) -> None:
        """Horizontal rule ``***`` (and other Markdown HRs) -> 80 ``*``."""
        output = markdown_to_txt("before\n\n***\n\nafter")
        self.assertIn(RULE_80, output.splitlines())
        self.assertEqual(len(RULE_80), 80)
        self.assertEqual(RULE_80, "*" * 80)
        self.assertNotIn("\n***\n", output)
        self.assertIn(RULE_80, markdown_to_txt("***").splitlines())
        self.assertIn(RULE_80, markdown_to_txt("___").splitlines())
        self.assertIn(RULE_80, markdown_to_txt("---").splitlines())

    def test_02_comments_are_c_block_comments(self) -> None:
        """``[text]: #`` comments -> ``/* text */``."""
        output = markdown_to_txt("[hello world]: #")
        self.assertEqual(output.strip(), "/* hello world */")
        self.assertEqual(markdown_to_txt("[**hello**]: #").strip(), "/* hello */")

    def test_03_heading_underlines(self) -> None:
        """H1 uses ``=``; H2--H6 use ``-``; title + underline widths match."""
        output = markdown_to_txt(
            "# Title\n\n"
            "## Second\n\n"
            "### Third\n\n"
            "#### Fourth\n\n"
            "##### Fifth\n\n"
            "###### Sixth"
        ).splitlines()
        expected = [
            ("Title", "="),
            ("Second", "-"),
            ("Third", "-"),
            ("Fourth", "-"),
            ("Fifth", "-"),
            ("Sixth", "-"),
        ]
        i = 0
        for title, char in expected:
            self.assertEqual(output[i], title, output)
            self.assertEqual(output[i + 1], char * len(title), output)
            i += 3
        h1 = markdown_to_txt("# **Bold** title {#id}").splitlines()
        self.assertEqual(h1, ["Bold title", "=" * len("Bold title")])

    def test_03b_all_heading_underlines_match_markdown_stripped_titles(self) -> None:
        """H1 `=`, H2-H6 `-`; lengths match titles after Markdown removal."""
        source = "**Bold** *italic* `code` ~~strike~~ ==mark== ^^underline^^ {#id}"
        expected_title = "Bold italic <code> strike mark underline"
        for level in range(1, 7):
            with self.subTest(level=level):
                output = markdown_to_txt(f"{'#' * level} {source}").splitlines()
                self.assertEqual(output[0], expected_title)
                underline_char = "=" if level == 1 else "-"
                self.assertEqual(output[1], underline_char * len(expected_title))

    def test_04_ordered_unordered_todo_and_definition_lists(self) -> None:
        """List numbering/style/todo + definition lists."""
        output = markdown_to_txt(
            "1. first\n"
            "3. third\n"
            "2. [ ] undone ordered\n"
            "4. [X] done ordered\n"
            "- bullet\n"
            "* star\n"
            "+ plus\n"
            "- [ ] undone\n"
            "- [x] done\n"
            "- [X] done uppercase\n"
            "Term\n"
            ": Definition 1\n"
            ": Definition 2\n"
        )
        lines = output.splitlines()
        self.assertIn("1. first", lines)
        self.assertIn("3. third", lines)
        self.assertIn("2. [ ] undone ordered", lines)
        self.assertIn("4. [x] done ordered", lines)
        self.assertIn("- bullet", lines)
        self.assertIn("- star", lines)
        self.assertIn("- plus", lines)
        self.assertIn("- [ ] undone", lines)
        self.assertIn("- [x] done", lines)
        self.assertIn("- [x] done uppercase", lines)
        self.assertIn("Term", lines)
        term_index = lines.index("Term")
        self.assertEqual(lines[term_index + 1], "- Definition 1")
        self.assertEqual(lines[term_index + 2], "- Definition 2")
        self.assertNotIn("* star", lines)
        self.assertNotIn("+ plus", lines)
        self.assertNotIn(": Definition 1", lines)

    def test_04b_nested_lists_use_four_spaces_per_child_level(self) -> None:
        """Ordered + unordered children are indented one tab per level from parents."""
        output = markdown_to_txt(
            "- parent\n"
            "    - child\n"
            "        - grandchild\n"
            "    - sibling\n"
            "- next\n\n"
            "1. parent\n"
            "\t2. child\n"
            "\t\t3. grandchild\n"
            "\t4. sibling\n"
            "5. next\n\n"
            "- [ ] parent\n"
            "  - [x] child\n"
            "      - [ ] grandchild"
        ).splitlines()
        separator = output.index("") if "" in output else len(output)
        self.assertEqual(
            output[:separator],
            [
                "- parent",
                "    - child",
                "        - grandchild",
                "    - sibling",
                "- next",
            ],
        )
        ordered_start = separator + 1
        ordered_end = (
            output.index("", ordered_start)
            if "" in output[ordered_start:]
            else len(output)
        )
        self.assertEqual(
            output[ordered_start:ordered_end],
            [
                "1. parent",
                "    2. child",
                "        3. grandchild",
                "    4. sibling",
                "5. next",
            ],
        )
        self.assertEqual(
            output[ordered_end + 1 :],
            ["- [ ] parent", "    - [x] child", "        - [ ] grandchild"],
        )

    def test_05_table_alignment_row_becomes_plain_separator(self) -> None:
        """`:---`, `:---:`, `---:`, `---` -> plain `---`, cells preserved."""
        output = markdown_to_txt(
            "| A | B | C |\n| :--- | :---: | ---: |\n| x | y | z |"
        )
        lines = output.splitlines()
        self.assertEqual(lines[0], "| A   | B   | C   |")
        self.assertEqual(lines[1], "| --- | --- | --- |")
        self.assertEqual(lines[2], "| x   | y   | z   |")
        self.assertNotIn(":---", output)
        self.assertNotIn(":---:", output)
        self.assertNotIn("---:", output)

    def test_05c_tables_are_balanced_after_clearing(self) -> None:
        """Contiguous tables receive Balance Table column padding + border alignment."""
        source = "| a | bbb |\n| --- | --- |\n| x | y |"
        output = markdown_to_txt(source).splitlines()
        self.assertEqual(
            output,
            ["| a   | bbb |", "| --- | --- |", "| x   | y   |"],
        )
        self.assertEqual(len({len(line) for line in output}), 1)
        padded_source = (
            "| Name | Age |\n"
            "| --- | --- |\n"
            "| Alice | 30 |\n"
            "| Bob | 25 |\n"
            "| X | 1 |\n"
            "| TooMany |"
        )
        padded_output = markdown_to_txt(padded_source).splitlines()
        self.assertEqual(len({len(line) for line in padded_output}), 1)
        separator_cells = padded_output[1].strip("|").split("|")
        self.assertTrue(all(cell.strip() == "---" for cell in separator_cells))

    def test_05a_explicit_table_alignment_example(self) -> None:
        """`| :--- | :---: | ---: |` -> `| --- | --- | --- |`."""
        output = markdown_to_txt("| :--- | :---: | ---: |")
        self.assertEqual(output.strip(), "| --- | --- | --- |")

    def test_05b_table_footer_separator_is_not_mangled(self) -> None:
        """Markdown table footer ``===`` remains a footer separator."""
        output = markdown_to_txt(
            "| A | B |\n| --- | --- |\n| x | y |\n|===|===|\n| t | u |"
        )
        self.assertIn("| === | === |", output.splitlines())
        self.assertNotIn("| == | = |", output)

    def test_06_all_inline_markup_removed_and_inline_code_angle_brackets(self) -> None:
        """Bold/italic/underline/strike/sub/sup/mark/code etc. are stripped."""
        source = (
            "***bold italic*** **bold** __bold__ *italic* _italic_ "
            "^^underline^^ ~~strikethrough~~ ~subscript~ ^superscript^ "
            "==highlight== `inline code` <u>html underline</u> <strong>x</strong>"
        )
        output = markdown_to_txt(source).strip()
        self.assertEqual(
            output,
            "bold italic bold bold italic italic underline strikethrough "
            "subscript ^superscript highlight <inline code> html underline x",
        )
        self.assertIn("<inline code>", output)
        self.assertNotIn("[inline code]", output)
        self.assertNotIn("**", output)
        self.assertNotIn("__", output)
        self.assertNotIn("^^", output)
        self.assertNotIn("~~", output)
        self.assertNotIn("==", output)
        self.assertNotIn("<u>", output)
        self.assertNotIn("`inline code`", output)

    def test_06b_subscript_and_superscript_plain_text_forms(self) -> None:
        """Subscript removes markers; superscript keeps a leading caret."""
        self.assertEqual(markdown_to_txt("H~2~O").strip(), "H2O")
        self.assertEqual(markdown_to_txt("X^2^").strip(), "X^2")
        self.assertEqual(markdown_to_txt("E = mc^2^").strip(), "E = mc^2")
        self.assertEqual(markdown_to_txt("Area^2^ + H~2~O").strip(), "Area^2 + H2O")

    def test_06c_double_angles_entities_and_smileys_preserved(self) -> None:
        """Double angle brackets stay; entities/smileys become code tokens."""
        self.assertEqual(markdown_to_txt("<<a>>").strip(), "<<a>>")
        self.assertEqual(markdown_to_txt("<< hello >>").strip(), "<< hello >>")
        self.assertEqual(markdown_to_txt("&darr;").strip(), "<&darr;>")
        self.assertEqual(markdown_to_txt("&#8595;").strip(), "<&#8595;>")
        self.assertEqual(markdown_to_txt("&#x2193;").strip(), "<&#x2193;>")
        self.assertEqual(markdown_to_txt(":heart:").strip(), "<:heart:>")

        # Existing behavior remains: real/single-angle HTML tags are stripped.
        self.assertEqual(markdown_to_txt("<tag>text</tag>").strip(), "text")
        self.assertEqual(markdown_to_txt("<a>").strip(), "")

        # Avoid false positives in normal text.
        self.assertEqual(
            markdown_to_txt("time 10:30:45 maybe?").strip(), "time 10:30:45 maybe?"
        )
        self.assertEqual(markdown_to_txt("a & b").strip(), "a & b")

    def test_07_toc_block_between_markers_removed(self) -> None:
        """``[TOC: Begin]: #`` … ``[TOC: End]: #`` + content removed."""
        output = markdown_to_txt(
            "Before\n\n"
            "[TOC: Begin]: #\n\n"
            "## Table of Contents {#toc}\n\n"
            "- [A](#h2-1)\n"
            "- [B](#h2-2)\n\n"
            "[TOC: End]: #\n\n"
            "After"
        )
        self.assertNotIn("[TOC: Begin]: #", output)
        self.assertNotIn("[TOC: End]: #", output)
        self.assertNotIn("Table of Contents", output)
        self.assertNotIn("#h2-1", output)
        self.assertIn("Before", output)
        self.assertIn("After", output)

    def test_07b_actual_mark_editor_generated_toc_removed(self) -> None:
        """Remove a generated TOC, including its generated ``***`` markers."""
        output = markdown_to_txt(add_toc("# Title\n\n## A\n\n### B\n\nBody"))
        self.assertNotIn("[TOC: Begin]: #", output)
        self.assertNotIn("[TOC: End]: #", output)
        self.assertNotIn("Table of Contents", output)
        self.assertIn("A\n-", output)
        self.assertIn("B\n-", output)
        self.assertIn("Body", output)

    def test_07c_internal_anchor_links_are_reduced_to_labels(self) -> None:
        """Remove internal `(#anchor)` links without affecting other links + images."""
        output = markdown_to_txt(
            "# Title (#others)\n\n"
            "[Link](#others)\n"
            "[**Bold** + `x`](#anchor)\n"
            '[Titled](#anchor "Title")\n'
            "[Empty](#)\n\n"
            "[Web](https://example.com/#fragment)\n"
            "[Local](other.md#anchor)\n"
            "[Absolute](/#anchor)\n\n"
            "![Image](#image)\n\n"
            "`[Code](#nope)`\n\n"
            "```\n[Code block](#nope)\n```"
        )
        lines = output.splitlines()
        self.assertIn("Title", lines)
        self.assertNotIn("(#others)", output)
        self.assertIn("Link", lines)
        self.assertIn("Bold + <x>", lines)
        self.assertIn("Titled", lines)
        self.assertIn("Empty", lines)
        self.assertNotIn("[Link](#others)", output)
        self.assertNotIn("[**Bold** + `x`](#anchor)", output)
        self.assertIn("[Web](https://example.com/#fragment)", lines)
        self.assertIn("[Local](other.md#anchor)", lines)
        self.assertIn("[Absolute](/#anchor)", lines)
        self.assertIn("[Image](#image)", lines)
        self.assertIn("<[Code](#nope)>", lines)
        self.assertIn("[Code block](#nope)", lines)

    def test_08_normal_links_are_unchanged(self) -> None:
        """``[Markdown Guide](https://www.markdownguide.org/)`` is preserved."""
        link = "[Markdown Guide](https://www.markdownguide.org/)"
        output = markdown_to_txt(link).strip()
        self.assertEqual(output, link)
        output_with_markup = markdown_to_txt(f"**{link}**").strip()
        self.assertEqual(output_with_markup, link)
        titled = markdown_to_txt(
            '[Markdown Guide](https://www.markdownguide.org/ "Guide")'
        ).strip()
        self.assertEqual(
            titled, '[Markdown Guide](https://www.markdownguide.org/ "Guide")'
        )

    def test_09_footnote_references_lose_caret(self) -> None:
        """``[^1]`` -> ``[1]``; definitions retain numeric name sans caret."""
        output = markdown_to_txt("Text[^1] more[^1].\n\n[^1]: Definition.")
        self.assertNotIn("[^1]", output)
        self.assertIn("Text[1] more[1].", output)
        self.assertIn("[1]: Definition.", output)
        self.assertNotIn("[^1]:", output)
        self.assertEqual(markdown_to_txt("[^1]").strip(), "[1]")

    def test_10_header_ids_removed(self) -> None:
        """Remove ``{#id}`` / ``(#id)`` header IDs from headings."""
        output = markdown_to_txt(
            "# Title {#others}\n\n"
            "## Second {#id}\n\n"
            "### Third (#legacy)\n\n"
            "#### Fourth(#others)\n\n"
            "Text without header IDs."
        )

        self.assertTrue(output.startswith("Title\n====="), output)
        self.assertIn("Second\n-----", output)
        self.assertIn("Third\n-----", output)
        self.assertIn("Fourth\n------", output)
        self.assertNotIn("{#others}", output)
        self.assertNotIn("{#id}", output)
        self.assertNotIn("(#legacy)", output)
        self.assertNotIn("(#others)", output)
        heading_only = markdown_to_txt("# Title (#others)").splitlines()
        self.assertEqual(heading_only[0], "Title")

    def test_11_blockquotes_become_four_space_indent(self) -> None:
        """Remove ``>``; insert 4 spaces; nested/leading quote handling."""
        output = markdown_to_txt(
            "> quote one\n"
            "> **quote two**\n"
            "   > quote three\n"
            ">\n"
            "> quote four {:ru}\n"
            "> > nested\n\n"
            "plain"
        )
        lines = output.splitlines()
        self.assertIn(QUOTE_INDENT + "quote one", lines)
        self.assertIn(QUOTE_INDENT + "quote two", lines)
        self.assertIn(QUOTE_INDENT + "quote three", lines)
        self.assertIn(QUOTE_INDENT + "quote four", lines)
        self.assertIn(QUOTE_INDENT + "nested", lines)
        self.assertIn(QUOTE_INDENT, lines)
        self.assertNotIn("> quote one", output)
        self.assertNotIn("**", output)
        quote_lines = [line for line in lines if line.strip()]
        plain_index = lines.index("plain")
        for line in lines[:plain_index]:
            if line:
                self.assertTrue(line.startswith(QUOTE_INDENT), repr(line))
        self.assertEqual(QUOTE_INDENT, "    ")
        self.assertEqual(len(QUOTE_INDENT), 4)
        self.assertTrue(quote_lines)

    def test_12a_code_blocks_80_hyphen_both_sides_and_language_at_end(self) -> None:
        """Fences -> ``-`` x 80; first line shorter + `` lang`` totals 80."""
        output = markdown_to_txt("```python\nx = 1\nprint('x')\n```")
        lines = output.splitlines()
        self.assertEqual(len(lines[0]), WIDTH, lines[0])
        self.assertEqual(len(lines[-1]), WIDTH)
        self.assertEqual(lines[-1], CODE_80)
        self.assertEqual(lines[-1], "-" * 80)
        self.assertTrue(lines[0].endswith(" python"), lines[0])
        self.assertTrue(lines[0].startswith("-"), lines[0])
        self.assertEqual(lines[0].count("-") + len(" python"), WIDTH)
        self.assertEqual(lines[0].replace("-", "").strip(), "python")
        self.assertNotIn("```", output)
        self.assertIn("x = 1", lines)
        self.assertIn("print('x')", lines)

    def test_12b_code_block_without_language_full_80_hyphens(self) -> None:
        """No language -> 80 hyphens on first + last lines."""
        lines = markdown_to_txt("```\ncode\n```").splitlines()
        self.assertEqual(lines[0], "-" * 80)
        self.assertEqual(lines[-1], "-" * 80)
        self.assertEqual(len(lines[0]), 80)

    def test_12c_code_fence_language_suffix_exactly_fills_80(self) -> None:
        """Opening hyphen count = 80 - 1 - len(language); total = 80."""
        language = "python"
        lines = markdown_to_txt(f"```{language}\nx\n```").splitlines()
        self.assertEqual(len(lines[0]), 80)
        self.assertTrue(lines[0].endswith(f" {language}"))
        self.assertEqual(lines[0].count("-"), 80 - len(language) - 1)

    def test_12_language_markers_removed_everywhere(self) -> None:
        """``{:ru}`` / ``{:fr}`` / ``{:}`` removed in blocks + inline + table."""
        output = markdown_to_txt(
            "{:ru} Привет {:fr}texte{:} {:}\n"
            "{:de} # Title {:}\n"
            "{:es}- item {:}\n"
            "| {:ru} A {:} | B |\n| --- | --- |\n| {:fr}x{:} | y |"
        )
        self.assertNotIn("{:ru}", output)
        self.assertNotIn("{:fr}", output)
        self.assertNotIn("{:de}", output)
        self.assertNotIn("{:es}", output)
        self.assertNotIn("{:}", output)
        self.assertIn("Привет texte", output)
        self.assertIn("Title", output)
        self.assertIn("- item", output)

    def test_13_leading_whitespace_removed_except_quote_indent(self) -> None:
        """Leading blanks stripped; quotes get exactly four leading spaces."""
        output = markdown_to_txt(
            "   plain\n\tTabbed\n    - list\n   > quote\n```\n  code\n```"
        )
        lines = output.splitlines()
        self.assertIn("plain", lines)
        self.assertIn("Tabbed", lines)
        self.assertIn("- list", lines)
        self.assertIn(QUOTE_INDENT + "quote", lines)
        self.assertNotIn("   plain", output)
        self.assertNotIn("\tTabbed", output)
        for line in lines:
            if line == QUOTE_INDENT + "quote":
                self.assertTrue(line.startswith(QUOTE_INDENT))
                self.assertEqual(len(line) - len(line.lstrip(" ")), 4)
            elif line:
                self.assertFalse(line.startswith((" ", "\t")), repr(line))

    def test_14_furigana(self) -> None:
        """``{私|わたし}`` -> ``私(わたし)``."""
        output = markdown_to_txt("{私|わたし}").strip()
        self.assertEqual(output, "私(わたし)")
        output = markdown_to_txt("これは{私|わたし}です").strip()
        self.assertEqual(output, "これは私(わたし)です")

    def test_15_images_keep_only_alt_and_source(self) -> None:
        r"""Image ``![alt](src "title")`` -> ``[alt](src)``; title discarded."""
        source = (
            "![Markdown Image](mark_editor.png "
            '"Simple Markdown editor &ldquo;Mark&nbsp;Editor&rdquo;")'
        )
        output = markdown_to_txt(source).strip()
        self.assertEqual(output, "[Markdown Image](mark_editor.png)")
        self.assertNotIn("Simple Markdown editor", output)
        self.assertNotIn("&ldquo;", output)
        self.assertNotIn("&rdquo;", output)
        self.assertNotIn("&nbsp;", output)
        self.assertNotIn("![", output)
        self.assertEqual(
            markdown_to_txt("![Alt](image.png 'Title')").strip(),
            "[Alt](image.png)",
        )

    def test_16_first_backslash_per_contiguous_run_removed(self) -> None:
        """Remove one backslash per run; preserve remaining backslashes."""
        cases = (
            (r"a\b", "ab"),
            (r"a\\b", r"a\b"),
            (r"a\\\b", r"a\\b"),
            (r"a\\\\b", r"a\\\b"),
            (r"a\*c\_d\{e\}", "a*c_d{e}"),
        )
        for source, expected in cases:
            with self.subTest(source=source):
                self.assertEqual(markdown_to_txt(source).strip(), expected)
                self.assertEqual(
                    markdown_to_txt(f"`{source}`").strip(), f"<{expected}>"
                )
                fenced = markdown_to_txt(f"```\n{source}\n```").splitlines()
                self.assertEqual(fenced[1], expected)

    def test_16b_windows_like_paths_are_preserved(self) -> None:
        """Windows drive paths keep every backslash in Markdown→TXT."""
        for drive in ("A", "C", "D"):
            source = rf"{drive}:\Users\Имя\file.txt"
            with self.subTest(drive=drive):
                self.assertEqual(markdown_to_txt(source).strip(), source)
                self.assertEqual(markdown_to_txt(f"`{source}`").strip(), f"<{source}>")
                fenced = markdown_to_txt(f"```\n{source}\n```").splitlines()
                self.assertEqual(fenced[1], source)

    def test_16c_markdown_to_html5_is_unchanged_for_windows_paths(self) -> None:
        """Markdown→HTML5 preserves Windows-like paths; no HTML5 code changed."""
        from mark_office.helpers import md_to_html

        for drive in ("A", "C", "D"):
            source = rf"{drive}:\Users\Имя\file.txt"
            rendered_html = md_to_html(source)
            self.assertIn(source, rendered_html)
            self.assertNotIn("\x00WINDOWS", rendered_html)

    def test_16d_literal_slash_and_backslash_entities(self) -> None:
        r"""``&sol;`` -> ``/``, ``&bsol;`` -> ``\``; other entities stay ``<&...;>``."""
        cases = (
            ("&sol;", "/"),
            ("&bsol;", "\\"),
            ("Ctrl+&sol;", "Ctrl+/"),
            ("Ctrl+&bsol;", "Ctrl+\\"),
            ("a &sol; b &bsol; c", "a / b \\ c"),
            ("&bsol;&bsol;", "\\\\"),
        )
        for source, expected in cases:
            with self.subTest(source=source):
                self.assertEqual(markdown_to_txt(source).strip(), expected)
                self.assertNotIn("<&sol;>", expected)
                self.assertNotIn("<&bsol;>", expected)
        wrapped = (
            "&uarr;",
            "&darr;",
            "&nbsp;",
            "&ldquo;",
            "&rdquo;",
            "&#8595;",
            "&#x2193;",
        )
        for entity in wrapped:
            with self.subTest(entity=entity):
                self.assertEqual(markdown_to_txt(entity).strip(), f"<{entity}>")
        self.assertEqual(markdown_to_txt(":heart:").strip(), "<:heart:>")
        self.assertEqual(markdown_to_txt("<<a>>").strip(), "<<a>>")


class IntegrationTests(unittest.TestCase):
    """Convert + Clear Formatting call the separate converter."""

    def test_md_to_plain_alias(self) -> None:
        """``md_to_plain`` remains API-compatible and calls markdown_to_txt."""
        source = "# Hello\n\n**world**"
        self.assertEqual(md_to_plain(source), markdown_to_txt(source))

    def test_convert_txt_writes_markdown_to_txt_output(self) -> None:
        """File > Convert... plain text path uses separate TXT exporter."""
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "out.txt"
            _write_export(
                ".txt",
                "# Hello {#id}\n\n**world** `x`",
                target,
                None,
                "portrait",
            )
            output = target.read_text(encoding="utf-8")
            self.assertEqual(output, markdown_to_txt("# Hello {#id}\n\n**world** `x`"))
            self.assertIn("Hello\n=====", output)
            self.assertIn("world <x>", output)
            self.assertNotIn("**", output)
            self.assertNotIn("{#id}", output)

    def test_clear_formatting_uses_markdown_to_txt(self) -> None:
        """Editor Clear Formatting uses the same converter."""
        source = Path(__file__).resolve().parents[1] / "mark_office" / "window.py"
        text = source.read_text(encoding="utf-8")
        self.assertIn("cleaned = markdown_to_txt(text)", text)
        self.assertIn("_on_clear_formatting", text)


if __name__ == "__main__":
    unittest.main()
