"""Tests for Mark Office 1.1.1 (GTK4)."""

import os
import re
import subprocess
import sys
import tempfile
import unittest
import unittest.mock
from contextlib import suppress
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from mark_office.constants import (
    APP_NAME,
    CONVERT_FORMATS,
    EDITOR_FONT_STACK,
    RELEASE,
    VERSION,
)
from mark_office.helpers import (
    add_heading_ids,
    add_toc,
    cleanup_temp_html,
    cleanup_temp_md,
    clear_pending_text,
    ensure_cache_dir,
    get_converter,
    load_font,
    load_window_size,
    md_to_html,
    md_to_plain,
    regenerate_toc,
    remove_toc,
    save_font,
    save_window_size,
)
from mark_office.pdf_printer import (
    PDF_PRINTER_CHOICES,
    _pdf_html_path,
    detect_pdf_printers,
    find_pdf_printer,
    first_installed_pdf_printer,
    load_pdf_printer,
    load_pdf_printer_command,
    md_to_pdf,
    pdf_printer_command,
    pdf_printer_title,
    resolve_pdf_printer,
    save_pdf_printer,
)
from mark_office.window import _file_signature, conversion_settings


def _line_iter(buf, line: int):
    """Return a TextIter at the start of a 0-based *line* (GTK returns a tuple)."""
    _, it = buf.get_iter_at_line(line)
    return it


class _IsolatedConfigMixin:
    """Point mark_office's config and cache dirs at a temporary directory."""

    def setUp(self):
        """Redirect config and cache dirs to a fresh temporary directory."""
        import mark_office.helpers as mh

        self._orig = (mh.CONFIG_DIR, mh.SETTINGS_FILE, mh.CACHE_DIR)
        self._tmp = Path(tempfile.mkdtemp())
        mh.CONFIG_DIR = self._tmp / ".config"
        mh.SETTINGS_FILE = mh.CONFIG_DIR / "settings.json"
        mh.CACHE_DIR = self._tmp / ".cache"

    def tearDown(self):
        """Restore the original config and cache dirs."""
        import mark_office.helpers as mh

        mh.CONFIG_DIR, mh.SETTINGS_FILE, mh.CACHE_DIR = self._orig


class TestAppMetadata(unittest.TestCase):
    """Check the application's static metadata constants."""

    def test_app_name(self):
        """APP_NAME is 'Mark Office'."""
        self.assertEqual(APP_NAME, "Mark Office")

    def test_version(self):
        """VERSION matches the current release."""
        self.assertEqual(VERSION, "1.1.1")

    def test_release(self):
        """RELEASE reports the bundled `2026.12` release."""
        self.assertEqual(RELEASE, "2026.12")


class TestConvertFormats(unittest.TestCase):
    """Verify export choices and their extension/layout mapping."""

    def test_convert_formats(self):
        """HTML5 landscape is removed; PDF landscape remains."""
        self.assertEqual(
            list(CONVERT_FORMATS),
            [
                "HTML5 file (.html)",
                "Plain text file (.txt)",
                "PDF file portrait (.pdf)",
                "PDF file landscape (.pdf)",
            ],
        )

    def test_conversion_settings(self):
        """Each choice maps to the right extension and page layout."""
        expected = [
            (".html", "portrait"),
            (".txt", "portrait"),
            (".pdf", "portrait"),
            (".pdf", "landscape"),
        ]
        self.assertEqual(
            [conversion_settings(choice) for choice in CONVERT_FORMATS], expected
        )


class TestFontStorage(_IsolatedConfigMixin, unittest.TestCase):
    """Verify the editor font family and size persistence."""

    def test_default_font(self):
        """The default editor font is the monospace stack at size 14."""
        self.assertEqual(load_font(), (EDITOR_FONT_STACK, 14))

    def test_font_stack_css(self):
        """Saved stacks stay intact while a single family gains fallbacks."""
        from mark_office.editor import _css_font_stack

        self.assertEqual(
            _css_font_stack(EDITOR_FONT_STACK),
            '"Noto Sans Mono", "Liberation Mono", ui-monospace, monospace',
        )
        self.assertEqual(
            _css_font_stack("Monospace"), "Monospace, ui-monospace, monospace"
        )

    def test_save_and_load_font(self):
        """Saved font settings round-trip through settings.json."""
        save_font("Monospace", 18)
        self.assertEqual(load_font(), ("Monospace", 18))


class TestThemeStorage(_IsolatedConfigMixin, unittest.TestCase):
    """Verify fixed-light settings storage in settings.json."""

    def test_settings_json_drops_obsolete_mode(self):
        """Obsolete appearance mode is dropped without losing other settings."""
        import json

        import mark_office.helpers as mh

        mh.CONFIG_DIR.mkdir(parents=True, exist_ok=True)
        mh.SETTINGS_FILE.write_text(
            json.dumps({"mode": "dark", "window_width": 1234}),
            encoding="utf-8",
        )
        save_font("Mono", 16)
        data = json.loads(mh.SETTINGS_FILE.read_text(encoding="utf-8"))
        self.assertEqual(data["font_family"], "Mono")
        self.assertEqual(data["font_size"], 16)
        self.assertEqual(data["window_width"], 1234)
        self.assertNotIn("mode", data)


class TestWindowSizeStorage(_IsolatedConfigMixin, unittest.TestCase):
    """Verify last window size persistence + validation."""

    def test_default_when_missing(self):
        """Missing size uses default window dimensions."""
        self.assertEqual(load_window_size(), (1100, 700))

    def test_roundtrip_preserves_font_and_other_settings(self):
        """Window size + font family/size share settings.json safely."""
        import mark_office.helpers as mh

        save_font("Monospace", 18)
        save_window_size(1234, 789)
        self.assertEqual(load_window_size(), (1234, 789))
        self.assertEqual(load_font(), ("Monospace", 18))
        data = mh._read_config()
        self.assertNotIn("mode", data)
        self.assertEqual(data["font_family"], "Monospace")
        self.assertEqual(data["font_size"], 18)
        self.assertEqual(data["window_width"], 1234)
        self.assertEqual(data["window_height"], 789)

    def test_invalid_saved_size_falls_back(self):
        """Corrupt/nonpositive saved dimensions cannot break startup."""
        import mark_office.helpers as mh

        mh._write_config(
            window_width=-10,
            window_height="not-a-number",
            font_size="bad",
            font_family="",
        )
        self.assertEqual(load_window_size(), (1100, 700))
        self.assertEqual(load_font(), (EDITOR_FONT_STACK, 14))
        mh._write_config(window_width=True, window_height=0)
        self.assertEqual(load_window_size(), (1100, 700))

    def test_invalid_save_does_not_overwrite_valid_size(self):
        """Only positive integer dimensions are written."""
        save_window_size(1234, 789)
        save_window_size(0, 100)
        save_window_size(100, -1)
        save_window_size(1.5, 100)
        self.assertEqual(load_window_size(), (1234, 789))


class TestCacheDir(_IsolatedConfigMixin, unittest.TestCase):
    """Verify the cache directory helper."""

    def test_ensure_cache_dir(self):
        """ensure_cache_dir creates the cache directory."""
        path = ensure_cache_dir()
        self.assertTrue(path.exists())
        self.assertTrue(path.is_dir())


class TestEditor(_IsolatedConfigMixin, unittest.TestCase):
    """Behavioral tests that instantiate the real GTK4 application."""

    def setUp(self):
        """Isolate config dirs, then instantiate the GTK4 app window."""
        import gi

        gi.require_version("Gtk", "4.0")
        gi.require_version("GtkSource", "5")

        super().setUp()
        try:
            from gi.repository import Adw, GLib

            self._app = Adw.Application(
                application_id=f"com.github.mark_office.test.t{id(self)}"
            )
            self._app.register()
            from mark_office.window import MarkOfficeWindow

            self.app = MarkOfficeWindow(application=self._app)
            self.app.present()
            GLib.idle_add(lambda: None)
        except Exception:
            self.skipTest("GTK4 display not available")

    def tearDown(self):
        """Close the window, release the app and restore config dirs."""
        if hasattr(self, "app"):
            with suppress(Exception):
                self.app.close()
        if hasattr(self, "_app"):
            with suppress(Exception):
                self._app.quit()
        super().tearDown()

    def test_title(self):
        """The window title contains the application name."""
        self.assertIn(APP_NAME, self.app.get_title())

    def test_editor_font_family_size_and_shortcut_persistence(self):
        """Editor Font saves + reloads family + size; Ctrl+Alt+F registered."""
        import gi

        gi.require_version("Pango", "1.0")
        from gi.repository import Pango

        dialog = unittest.mock.MagicMock()
        dialog.choose_font_finish.return_value = Pango.FontDescription.from_string(
            "Monospace 18"
        )
        self.app._on_editor_font_response(dialog, None)
        self.assertEqual(load_font(), ("Monospace", 18))
        self.assertEqual(self.app._editor_font_family, "Monospace")
        self.assertEqual(self.app.editor_font_size, 18)
        from mark_office.application import MarkOfficeApp

        shortcut_app = MarkOfficeApp()
        shortcut_app.set_application_id("com.github.mark_office.font_shortcut_test")
        shortcut_app.register(None)
        shortcut_app._setup_shortcuts()
        accelerators = shortcut_app.get_accels_for_action("app.editor-font")
        self.assertIn("<Control><Alt>f", accelerators)

    def test_editor_font_dialog_is_monospace_only(self):
        """Editor Font dialog filters to monospace families and uses first one."""
        import gi

        gi.require_version("Gtk", "4.0")
        gi.require_version("Pango", "1.0")
        from gi.repository import Gtk, Pango

        from mark_office.window import _first_font_family, _is_monospace_font

        dialog = unittest.mock.MagicMock()
        self.app._editor_font_family = '"Noto Sans Mono", "Liberation Mono", monospace'
        with unittest.mock.patch("mark_office.window.Gtk.FontDialog") as dialog_cls:
            dialog_cls.return_value = dialog
            self.app._on_editor_font()

        dialog.set_filter.assert_called_once()
        font_filter = dialog.set_filter.call_args.args[0]
        self.assertIsInstance(font_filter, Gtk.CustomFilter)
        description = dialog.choose_font.call_args.args[1]
        self.assertEqual(description.get_family(), "Noto Sans Mono")
        self.assertEqual(_first_font_family(""), "monospace")
        self.assertEqual(
            _first_font_family("'DejaVu Sans Mono', monospace"), "DejaVu Sans Mono"
        )

        family = unittest.mock.MagicMock(spec=Pango.FontFamily)
        family.is_monospace.return_value = True
        self.assertTrue(_is_monospace_font(family))
        family.is_monospace.return_value = False
        self.assertFalse(_is_monospace_font(family))
        face = unittest.mock.MagicMock(spec=Pango.FontFace)
        face.get_family.return_value = family
        self.assertFalse(_is_monospace_font(face))
        self.assertTrue(_is_monospace_font(object()))

    def test_heading(self):
        """Applying a heading level prefixes the line with ## ."""
        self.app._editor.set_text("text")
        self.app._on_heading(2)
        self.assertTrue(self.app._editor.get_text().startswith("## "))

    def test_paragraph(self):
        """Applying a paragraph removes the heading marker."""
        self.app._editor.set_text("## title")
        self.app._on_paragraph()
        self.assertFalse(self.app._editor.get_text().startswith("## "))

    def test_ordered_list(self):
        """Applying an ordered list prefixes the line with '1. '."""
        self.app._editor.set_text("item")
        with unittest.mock.patch(
            "mark_office.window.OrderedListDialog",
            return_value=unittest.mock.MagicMock(),
        ) as mock_dlg:
            self.app._on_ordered_list()
            callback = mock_dlg.call_args.args[0]
            callback(1)
        self.assertTrue(self.app._editor.get_text().startswith("1. "))

    def test_unordered_list(self):
        """Applying an unordered list prefixes the line with '- '."""
        self.app._editor.set_text("item")
        self.app._on_unordered_list()
        self.assertTrue(self.app._editor.get_text().startswith("- "))

    def test_todo_list(self):
        """Todo List adds/updates the [ ]/[x] marker on list items only."""
        cases = (
            ("- task", False, "- [ ] task"),
            ("- task", True, "- [x] task"),
            ("* task", False, "* [ ] task"),
            ("1. task", False, "1. [ ] task"),
            ("- [ ] task", True, "- [x] task"),
            ("1. [x] task", False, "1. [ ] task"),
            ("[x] task", False, "[ ] task"),
            ("task", False, "task"),
        )
        for text, checked, expected in cases:
            self.app._editor.set_text(text)
            with unittest.mock.patch(
                "mark_office.window.TodoListDialog",
                return_value=unittest.mock.MagicMock(),
            ) as mock_dlg:
                self.app._on_todo_list()
                callback = mock_dlg.call_args.args[0]
                callback(checked)
            self.assertEqual(self.app._editor.get_text(), expected, msg=(text, checked))

    def test_blockquote(self):
        """Applying a blockquote prefixes the line with '> '."""
        self.app._editor.set_text("quote")
        self.app._on_blockquote()
        self.assertTrue(self.app._editor.get_text().startswith("> "))

    def test_code_block_selection(self):
        """Code Block fences a selection, otherwise wraps the current line."""
        self.app._editor.set_text("code: x = 1")
        self.app._editor.select_all()
        with unittest.mock.patch(
            "mark_office.window.ask_string",
            return_value=None,
        ) as mock_ask:
            self.app._on_code_block()
            callback = mock_ask.call_args.args[3]
            callback("python")
        self.assertEqual(self.app._editor.get_text(), "```python\ncode: x = 1\n```")

        self.app._editor.set_text("plain text")
        with unittest.mock.patch(
            "mark_office.window.ask_string",
            return_value=None,
        ) as mock_ask:
            self.app._on_code_block()
            callback = mock_ask.call_args.args[3]
            callback("")
        self.assertEqual(self.app._editor.get_text(), "```\nplain text\n```")

    def test_wrap_selection(self):
        """Wrapping a selection surrounds it with the given marker."""
        self.app._editor.set_text("word")
        self.app._editor.select_all()
        self.app._wrap_selection("**")
        self.assertEqual(self.app._editor.get_text(), "**word**")

    def test_table(self):
        """Applying a table-row insert puts a pipe row on the next line."""
        self.app._editor.set_text("Header")
        with unittest.mock.patch(
            "mark_office.window.TableRowDialog",
            return_value=unittest.mock.MagicMock(),
        ) as mock_dlg:
            self.app._on_add_table_row()
            callback = mock_dlg.call_args.args[0]
            callback(3)
        self.assertEqual(self.app._editor.get_text(), "Header\n| Cell | Cell | Cell |")

    def test_table_dialog_spins(self):
        """Table dialog spin buttons are usable and build the expected pattern."""
        from mark_office.dialogs import TableDialog

        callback = unittest.mock.MagicMock()
        dlg = TableDialog(callback)
        self.assertEqual(dlg._cols_spin.get_adjustment().get_step_increment(), 1)
        self.assertEqual(dlg._rows_spin.get_adjustment().get_step_increment(), 1)
        self.assertGreater(dlg._cols_spin.get_climb_rate(), 0)
        dlg._cols_spin.set_value(3)
        dlg._rows_spin.set_value(3)
        with unittest.mock.patch.object(dlg, "close", dlg.force_close):
            dlg._on_insert()
        text = callback.call_args.args[0]
        self.assertIn("| Header | Header | Header |", text)
        self.assertIn("| --- | --- | --- |", text)
        self.assertEqual(text.count("| Cell | Cell | Cell |"), 3)
        self.assertIn("| Footer | Footer | Footer |", text)

    def test_table_align_insert(self):
        """Alignment marker inserts at the cursor when no marker cell is set."""
        self.app._apply_table_align(":---")
        self.assertEqual(self.app._editor.get_text(), ":---")
        self.app._editor.set_text("old")
        self.app._editor.select_all()
        self.app._apply_table_align(":---:")
        self.assertEqual(self.app._editor.get_text(), ":---:")

    def test_table_align_change_cell(self):
        """Alignment marker changes the marker cell under the cursor."""
        row = "| :--- | :---: | ---: |"
        self.app._editor.set_text(row)
        buf = self.app._editor.get_buffer()
        _, cursor = buf.get_iter_at_line(0)
        cursor.forward_chars(17)
        buf.place_cursor(cursor)
        self.app._apply_table_align(":---:")
        self.assertEqual(self.app._editor.get_text(), "| :--- | :---: | :---: |")

    def test_table_align_center_dialog_default(self):
        """The Table Alignment dialog defaults to the ``---`` (none) option."""
        from mark_office.dialogs import TableAlignDialog

        callback = unittest.mock.MagicMock()
        dlg = TableAlignDialog(callback)
        with unittest.mock.patch.object(dlg, "close", dlg.force_close):
            dlg._on_ok()
        self.assertEqual(callback.call_args.args[0], "---")

    def test_balance_table(self):
        """Balance Table pads every row to equal column widths."""
        table = (
            "| Name       | Age |\n"
            "| :---       | :---: |\n"
            "| Alice      | 30 |\n"
            "| Bob        | 25 |"
        )
        self.app._editor.set_text(table)
        _, cursor = self.app._editor.get_buffer().get_iter_at_line(2)
        self.app._editor.get_buffer().place_cursor(cursor)
        self.app._on_balance_table()
        expected = (
            "| Name  | Age   |\n"
            "| :---  | :---: |\n"
            "| Alice | 30    |\n"
            "| Bob   | 25    |\n"
        )
        self.assertEqual(self.app._editor.get_text(), expected)
        self.assertEqual(
            len(self.app._editor.get_line_text(1).split("|")),
            len(self.app._editor.get_line_text(4).split("|")),
        )

    def test_line_up_single(self):
        """Line Up swaps a single line with the one above."""
        self.app._editor.set_text("first\nsecond\nthird")
        self.app._editor.get_buffer().place_cursor(
            _line_iter(self.app._editor.get_buffer(), 1)
        )
        self.app._on_line_up()
        self.assertEqual(self.app._editor.get_text(), "second\nfirst\nthird")

    def test_line_down_single(self):
        """Line Down swaps a single line with the one below."""
        self.app._editor.set_text("first\nsecond\nthird")
        self.app._editor.get_buffer().place_cursor(
            _line_iter(self.app._editor.get_buffer(), 0)
        )
        self.app._on_line_down()
        self.assertEqual(self.app._editor.get_text(), "second\nfirst\nthird")

    def test_line_up_selection(self):
        """Line Up moves a multi-line selection block up."""
        self.app._editor.set_text("first\nsecond\nthird\nfourth")
        buf = self.app._editor.get_buffer()
        buf.select_range(_line_iter(buf, 1), _line_iter(buf, 3))
        self.app._on_line_up()
        self.assertEqual(self.app._editor.get_text(), "second\nthird\nfirst\nfourth")

    def test_line_down_selection(self):
        """Line Down moves a multi-line selection block down."""
        self.app._editor.set_text("first\nsecond\nthird\nfourth")
        buf = self.app._editor.get_buffer()
        buf.select_range(_line_iter(buf, 0), _line_iter(buf, 2))
        self.app._on_line_down()
        self.assertEqual(self.app._editor.get_text(), "third\nfirst\nsecond\nfourth")

    def test_line_up_boundary(self):
        """Line Up cannot move selection past the first line."""
        self.app._editor.set_text("first\nsecond")
        buf = self.app._editor.get_buffer()
        buf.select_range(_line_iter(buf, 0), _line_iter(buf, 1))
        self.app._on_line_up()
        self.assertEqual(self.app._editor.get_text(), "first\nsecond")

    def test_line_down_boundary(self):
        """Line Down cannot move selection past the last line."""
        self.app._editor.set_text("first\nsecond")
        buf = self.app._editor.get_buffer()
        buf.select_range(_line_iter(buf, 1), _line_iter(buf, 2))
        self.app._on_line_down()
        self.assertEqual(self.app._editor.get_text(), "first\nsecond")

    def test_add_indent_single(self):
        """Add Indent prefixes the current line with two spaces."""
        self.app._editor.set_text("text")
        self.app._on_add_indent()
        self.assertEqual(self.app._editor.get_text(), "  text")

    def test_remove_indent_single(self):
        """Remove Indent strips up to two leading spaces."""
        self.app._editor.set_text("    text")
        self.app._on_remove_indent()
        self.assertEqual(self.app._editor.get_text(), "  text")

    def test_add_indent_selection(self):
        """Add Indent indents all selected lines."""
        self.app._editor.set_text("first\nsecond\nthird")
        buf = self.app._editor.get_buffer()
        buf.select_range(_line_iter(buf, 0), _line_iter(buf, 3))
        self.app._on_add_indent()
        self.assertEqual(self.app._editor.get_text(), "  first\n  second\n  third")

    def test_remove_indent_selection(self):
        """Remove Indent strips spaces from all selected lines."""
        self.app._editor.set_text("  first\n    second\n third")
        buf = self.app._editor.get_buffer()
        buf.select_range(_line_iter(buf, 0), _line_iter(buf, 3))
        self.app._on_remove_indent()
        self.assertEqual(self.app._editor.get_text(), "first\n  second\nthird")

    def test_format_table_block(self):
        """The table block formatter pads columns and aligns the right border."""
        from mark_office.window import _format_table_block

        lines = ["| a | bbb |", "| :--- | :---: |", "| x | y |"]
        formatted = _format_table_block(lines)
        self.assertEqual(
            formatted,
            ["| a    | bbb   |", "| :--- | :---: |", "| x    | y     |"],
        )
        widths = {len(line) for line in formatted}
        self.assertEqual(widths, {len(formatted[0])})

    def test_zoom_in_out(self):
        """Zoom in increases point size, zoom out restores it."""
        size = self.app._zoom_pt
        self.app._on_zoom_in()
        self.assertEqual(self.app._zoom_pt, min(24, size + 1))
        self.app._on_zoom_out()
        self.assertEqual(self.app._zoom_pt, size)

    def test_zoom_point_size_and_reset(self):
        """Zoom size clamps to 8..24 pt and reset returns to 14 pt."""
        self.app._set_zoom_pt(20)
        self.assertEqual(self.app._zoom_pt, 20)
        self.app._on_zoom_reset()
        self.assertEqual(self.app._zoom_pt, 14)
        self.app._set_zoom_pt(1)
        self.assertEqual(self.app._zoom_pt, 8)
        self.app._set_zoom_pt(99)
        self.assertEqual(self.app._zoom_pt, 24)
        self.assertEqual(self.app.editor_font_size, 24)

    def test_toggle_theme_removed(self):
        """Toggle Theme is removed and the window stays in light mode."""
        self.assertFalse(self.app.has_css_class("dark"))
        application = self.app.get_application()
        assert application is not None
        self.assertNotIn("toggle-theme", application.list_actions())
        self.assertFalse(hasattr(self.app, "_on_toggle_theme"))

    def test_md_to_plain(self):
        """md_to_plain delegates to the separate Markdown->TXT module."""
        text = md_to_plain("# Title\n\nSome **bold** and [link](https://x.com).")
        self.assertIn("Title", text)
        self.assertIn("Some bold and [link](https://x.com).", text)

    def test_md_to_html_convert(self):
        """md_to_html produces HTML5 heading markup."""
        self.app._editor.set_text("# Hello")
        html = md_to_html(self.app._editor.get_text())
        self.assertIn("<h1", html)

    def test_md_to_html_empty_document(self):
        """md_to_html renders an empty editor as a styled blank page."""
        html = md_to_html("")
        self.assertIn("<!doctype html>", html)
        self.assertIn("<style>", html)
        self.assertIn("<body>", html)
        self.assertIn(
            'data-orientation="landscape"', md_to_html("", page_layout="landscape")
        )

    def test_md_to_html_page_layout(self):
        """md_to_html selects portrait or landscape print CSS."""
        portrait = md_to_html("# Hello")
        landscape = md_to_html("# Hello", page_layout="landscape")
        self.assertIn("<style>", portrait)
        self.assertFalse(re.search(r'<html[^>]*data-orientation="landscape"', portrait))
        self.assertIsNotNone(
            re.search(r'<html[^>]*data-orientation="landscape"', landscape)
        )

    def test_editor_text_roundtrip(self):
        """Editor text writes to a file and reads back unchanged."""
        tmp = Path(tempfile.mkdtemp()) / "doc.md"
        self.app._editor.set_text("hello world")
        tmp.write_text(self.app._editor.get_text(), encoding="utf-8")
        self.assertEqual(tmp.read_text(encoding="utf-8"), "hello world")

    def test_quick_view(self):
        """Quick view renders HTML5 output with embedded CSS."""
        self.app._editor.set_text("# Hello")
        with unittest.mock.patch(
            "mark_office.window.QuickViewWindow",
            return_value=unittest.mock.MagicMock(),
        ) as mock_view:
            self.app._on_quick_view()
        html = (ensure_cache_dir() / "Temp.html").read_text(encoding="utf-8")
        self.assertIn("<h1", html)
        self.assertIn("<style>", html)
        self.assertEqual(
            mock_view.call_args.kwargs["html_path"], ensure_cache_dir() / "Temp.html"
        )


class TestTempFileCleanup(unittest.TestCase):
    """Verify targeted deletion of temporary ~*.md and ~*.html files."""

    def _make_dir(self) -> Path:
        """Create a temp directory with mixed tilde and plain files."""
        d = Path(tempfile.mkdtemp())
        (d / "~doc.md").write_text("x", encoding="utf-8")
        (d / "~doc.html").write_text("x", encoding="utf-8")
        (d / "~notes").write_text("x", encoding="utf-8")
        (d / "doc.md").write_text("x", encoding="utf-8")
        return d

    def test_cleanup_temp_md_only(self):
        """cleanup_temp_md removes ~*.md but keeps other files."""
        d = self._make_dir()
        cleanup_temp_md(d)
        self.assertFalse((d / "~doc.md").exists())
        self.assertTrue((d / "~doc.html").exists())
        self.assertTrue((d / "~notes").exists())
        self.assertTrue((d / "doc.md").exists())

    def test_cleanup_temp_html_only(self):
        """cleanup_temp_html removes ~*.html but keeps other files."""
        d = self._make_dir()
        cleanup_temp_html(d)
        self.assertFalse((d / "~doc.html").exists())
        self.assertTrue((d / "~doc.md").exists())
        self.assertTrue((d / "~notes").exists())

    def test_temp_paths_fall_back_for_read_only_directory(self):
        """Read-only documents keep temp files in the cache directory."""
        import mark_office.helpers as mh

        with (
            tempfile.TemporaryDirectory() as tmp,
            tempfile.TemporaryDirectory() as cache_tmp,
        ):
            directory = Path(tmp)
            source = directory / "doc.md"
            source.write_text("x", encoding="utf-8")
            cache = Path(cache_tmp)
            with unittest.mock.patch.object(mh, "CACHE_DIR", cache):
                os.chmod(directory, 0o500)
                try:
                    self.assertEqual(mh.get_temp_md_path(source), cache / "Temp.md")
                    self.assertEqual(mh.get_temp_html_path(source), cache / "Temp.html")
                    mh.save_temp_md("text", source)
                    self.assertEqual(
                        (cache / "Temp.md").read_text(encoding="utf-8"), "text"
                    )
                    self.assertEqual(
                        mh.save_temp_html("<p>x</p>", source), cache / "Temp.html"
                    )
                finally:
                    os.chmod(directory, 0o700)
                self.assertEqual(mh.get_temp_md_path(source), directory / "~doc.md")
                self.assertEqual(mh.get_temp_html_path(source), directory / "~doc.html")

    def test_clear_pending_text(self):
        """clear_pending_text removes the cached unsaved-buffer file."""
        import mark_office.helpers as mh

        directory = Path(tempfile.mkdtemp())
        pending = directory / "Temp.md"
        pending.write_text("old", encoding="utf-8")
        with unittest.mock.patch.object(mh, "CACHE_DIR", directory):
            clear_pending_text()
        self.assertFalse(pending.exists())

    def test_file_signature_tracks_changes(self):
        """_file_signature changes when a file is modified on disk."""
        path = Path(tempfile.mkdtemp()) / "doc.md"
        path.write_text("x", encoding="utf-8")
        before = _file_signature(path)
        path.write_text("changed contents", encoding="utf-8")
        self.assertNotEqual(_file_signature(path), before)


class TestTableOfContents(unittest.TestCase):
    """Verify TOC generation: IDs, links, placement, removal and regeneration."""

    DOC = "# My Title\n\n## First 2\n\nText.\n\n## Second 2\n\n### Deep 3\n\nMore.\n"

    def test_add_toc_headings_numbered_and_ids_added(self):
        """Level-2+ headings get per-level ordinal IDs; H1 keeps no ID."""
        out = add_toc(self.DOC)
        self.assertIn("## First 2 {#h2-1}", out)
        self.assertIn("## Second 2 {#h2-2}", out)
        self.assertIn("### Deep 3 {#h3-1}", out)
        self.assertNotIn("# My Title {#", out)

    def test_toc_placed_after_first_h1(self):
        """The TOC block sits right after the first Level 1 heading."""
        out = add_toc(self.DOC)
        self.assertLess(out.index("## Table of Contents"), out.index("## First 2"))
        self.assertTrue(out.startswith("# My Title\n\n[TOC: Begin]: #"))

    def test_toc_link_format_and_indent(self):
        """Links list headings in order; deeper levels are not indented."""
        out = add_toc(self.DOC)
        self.assertIn("- [First 2](#h2-1)", out)
        self.assertIn("- [Second 2](#h2-2)", out)
        self.assertIn("- [Deep 3](#h3-1)", out)

    def test_toc_hr_separator(self):
        """The TOC block ends with an *** rule followed by the document."""
        out = add_toc(self.DOC)
        self.assertIn("[TOC: End]: #\n\n***\n", out)

    def test_toc_without_h1_goes_to_start(self):
        """Without an H1 the TOC block is inserted at the document start."""
        out = add_toc("## A\n\n## B\n")
        self.assertTrue(
            out.startswith("[TOC: Begin]: #\n\n## Table of Contents {#toc}")
        )
        self.assertIn("## A {#h2-1}", out)
        self.assertIn("## B {#h2-2}", out)

    def test_toc_after_yaml_front_matter(self):
        """With no H1 and YAML front matter, the TOC follows the closing ---."""
        doc = "---\ntitle: X\n---\n\n## A\n"
        out = add_toc(doc)
        self.assertTrue(out.startswith("---\ntitle: X\n---\n\n[TOC: Begin]: #"))

    def test_existing_ids_reused(self):
        """An existing header ID is kept and reused in the TOC link."""
        out = add_toc(self.DOC)
        out2 = add_toc(out)
        self.assertEqual(out.count("## First 2 {#h2-1}"), 1)
        self.assertIn("- [First 2](#h2-1)", out2)

    def test_regenerate_renumbers_auto_ids(self):
        """Regenerate refreshes hX-Y ordinals even without deletions."""
        out = regenerate_toc(add_toc(self.DOC))
        self.assertIn("### Deep 3 {#h3-1}", out)
        self.assertIn("- [Second 2](#h2-2)", out)

    def test_remove_toc_keeps_ids(self):
        """Removing the TOC block keeps the heading IDs from earlier."""
        out = remove_toc(add_toc(self.DOC))
        self.assertNotIn("[TOC: Begin]", out)
        self.assertNotIn("## Table of Contents", out)
        self.assertIn("## First 2 {#h2-1}", out)

    def test_add_ids_only_skips_h1_and_toc(self):
        """IDs-only mode numbers level-2+ headings and ignores the TOC block."""
        full = add_toc(self.DOC)
        out = add_heading_ids(full)
        self.assertIn("## Table of Contents {#toc}", out)
        self.assertNotIn("# My Title {#", out)
        self.assertIn("## First 2 {#h2-1}", out)

    def test_code_fenced_headings_ignored(self):
        """Headings inside fenced code blocks get no ID and no TOC entry."""
        doc = "## Real\n\n```markdown\n## Fake\n```\n"
        out = add_toc(doc)
        self.assertIn("## Real {#h2-1}", out)
        self.assertNotIn("## Fake {#", out)
        self.assertIn("- [Real](#h2-1)", out)


class TestMarkdownConversion(unittest.TestCase):
    """Verify the Markdown converter is importable and functional."""

    def test_converter_importable(self):
        """get_converter returns a converter that emits HTML5 heading markup."""
        html = get_converter().convert("# Title")
        self.assertIn("<h1", html)


class TestPDFPrinterConfig(_IsolatedConfigMixin, unittest.TestCase):
    """Verify PDF printer choice persistence and executable detection."""

    def test_first_choice_is_cef_pdf_printer(self):
        """CEF PDF Printer is listed first as the recommended backend."""
        self.assertEqual(
            PDF_PRINTER_CHOICES,
            (
                ("cef-pdf-printer", "CEF PDF Printer"),
                ("chromium", "Chromium"),
                ("google-chrome", "Google Chrome"),
            ),
        )
        self.assertEqual(pdf_printer_title("cef-pdf-printer"), "CEF PDF Printer")

    def test_default_unset_and_roundtrip(self):
        """Printer+command unset by default and persist alongside other settings."""
        import mark_office.helpers as mh

        self.assertIsNone(load_pdf_printer())
        self.assertIsNone(load_pdf_printer_command())
        save_font("Monospace", 18)
        save_pdf_printer("cef-pdf-printer", "cef-pdf-printer")
        self.assertEqual(load_pdf_printer(), "cef-pdf-printer")
        self.assertEqual(load_pdf_printer_command(), "cef-pdf-printer")
        self.assertEqual(load_font(), ("Monospace", 18))
        data = mh._read_config()
        self.assertEqual(data["pdf_printer"], "cef-pdf-printer")
        self.assertEqual(data["pdf_printer_command"], "cef-pdf-printer")

    def test_invalid_value_is_ignored(self):
        """Unknown saved printer names do not break startup."""
        import json

        import mark_office.helpers as mh

        mh.CONFIG_DIR.mkdir(parents=True, exist_ok=True)
        mh.SETTINGS_FILE.write_text(
            json.dumps({"pdf_printer": "not-a-printer"}), encoding="utf-8"
        )
        self.assertIsNone(load_pdf_printer())
        save_pdf_printer("unknown", "unknown")
        self.assertIsNone(load_pdf_printer())

    def test_find_pdf_printer_probes_name_variants(self):
        """Distribution-specific binary names are resolved via shutil.which."""
        with (
            unittest.mock.patch(
                "mark_office.pdf_printer.shutil.which",
                side_effect=lambda name: "/usr/bin/google-chrome-stable"
                if name == "google-chrome-stable"
                else None,
            ),
            unittest.mock.patch(
                "mark_office.pdf_printer.Path.is_file", return_value=False
            ),
        ):
            self.assertEqual(
                find_pdf_printer("google-chrome"), "google-chrome-stable"
            )
            self.assertIsNone(find_pdf_printer("chromium"))
            self.assertIsNone(find_pdf_printer("cef-pdf-printer"))

    def test_resolve_pdf_printer_errors(self):
        """Missing configuration and missing executables produce actionable hints."""
        with self.assertRaisesRegex(RuntimeError, "Tools -> Configure PDF Printer"):
            resolve_pdf_printer()
        with unittest.mock.patch(
            "mark_office.pdf_printer.find_pdf_printer", return_value=None
        ):
            with self.assertRaisesRegex(RuntimeError, "Chromium is not installed"):
                resolve_pdf_printer("chromium")
            with self.assertRaisesRegex(RuntimeError, "cef-pdf-printer"):
                resolve_pdf_printer("cef-pdf-printer")

    def test_resolve_repairs_stale_command_when_printer_still_installed(self):
        """A stale saved command name is repaired by detecting an installed name."""
        save_pdf_printer("chromium", "chromium-old-missing")
        with (
            unittest.mock.patch(
                "mark_office.pdf_printer._is_executable", return_value=False
            ),
            unittest.mock.patch(
                "mark_office.pdf_printer.find_pdf_printer",
                return_value="chromium-browser",
            ),
        ):
            self.assertEqual(resolve_pdf_printer(), ("chromium", "chromium-browser"))
        self.assertEqual(load_pdf_printer_command(), "chromium-browser")

    def test_resolve_errors_when_saved_printer_was_removed(self):
        """A configured printer that is no longer installed gives an action hint."""
        save_pdf_printer("chromium", "chromium")
        with (
            unittest.mock.patch(
                "mark_office.pdf_printer._is_executable", return_value=False
            ),
            unittest.mock.patch(
                "mark_office.pdf_printer.find_pdf_printer", return_value=None
            ),self.assertRaisesRegex(RuntimeError, "Tools -> Configure PDF Printer")
        ):
            resolve_pdf_printer()

    def test_resolve_pdf_printer_returns_executable(self):
        """A configured and installed printer resolves to its executable."""
        save_pdf_printer("chromium", "chromium-browser")
        with unittest.mock.patch(
            "mark_office.pdf_printer._is_executable", return_value=True
        ):
            self.assertEqual(resolve_pdf_printer(), ("chromium", "chromium-browser"))


class TestPDFPrinterCommands(unittest.TestCase):
    """Verify the command lines built for every supported PDF printer."""

    def test_cef_pdf_printer_keeps_headers_and_selects_orientation(self):
        """CEF PDF Printer gets only the orientation flag, no --no-header-footer."""
        output = Path("/tmp/opencode/out.pdf")
        html = Path("/tmp/opencode/out.html")
        self.assertEqual(
            pdf_printer_command(
                "cef-pdf-printer", "/usr/bin/cef-pdf-printer", output, html
            ),
            [
                "/usr/bin/cef-pdf-printer",
                str(html),
                str(output),
                "--portrait",
            ],
        )
        self.assertEqual(
            pdf_printer_command(
                "cef-pdf-printer",
                "/usr/bin/cef-pdf-printer",
                output,
                html,
                "landscape",
            ),
            [
                "/usr/bin/cef-pdf-printer",
                str(html),
                str(output),
                "--landscape",
            ],
        )

    def test_browser_printers_use_headless_args(self):
        """Chromium and Google Chrome use the headless --print-to-pdf invocation."""
        output = Path("/tmp/opencode/out.pdf")
        html = Path("/tmp/opencode/out.html")
        for printer, executable in (
            ("chromium", "/usr/bin/chromium"),
            ("google-chrome", "/usr/bin/google-chrome-stable"),
        ):
            self.assertEqual(
                pdf_printer_command(printer, executable, output, html),
                [
                    executable,
                    "--headless",
                    "--no-pdf-header-footer",
                    f"--print-to-pdf={output}",
                    str(html),
                ],
            )


    def test_detect_and_first_installed(self):
        """Detection returns all keys and picks first installed in menu order."""
        with unittest.mock.patch(
            "mark_office.pdf_printer.find_pdf_printer",
            side_effect=lambda key: "/usr/bin/chromium" if key == "chromium" else None,
        ):
            detected = detect_pdf_printers()
            self.assertEqual(
                list(detected),
                ["cef-pdf-printer", "chromium", "google-chrome"],
            )
            self.assertEqual(
                first_installed_pdf_printer(detected),
                ("chromium", "/usr/bin/chromium"),
            )

    def test_md_to_pdf_errors_for_removed_configured_printer(self):
        """Bad/stale configured printer produces an actionable export error."""
        save_pdf_printer("chromium", "chromium-missing")
        with (
            unittest.mock.patch(
                "mark_office.pdf_printer._is_executable", return_value=False
            ),
            unittest.mock.patch(
                "mark_office.pdf_printer.find_pdf_printer", return_value=None
            ),self.assertRaisesRegex(RuntimeError, "Tools -> Configure PDF Printer")
        ):
            md_to_pdf("# Hello", "/tmp/out.pdf")



class TestPDFConversion(_IsolatedConfigMixin, unittest.TestCase):
    """Verify the two-step HTML5-to-PDF export pipeline."""

    def setUp(self):
        """Create a source Markdown file and output path for each test."""
        super().setUp()
        self.directory = Path(tempfile.mkdtemp())
        self.source = self.directory / "report.md"
        self.source.write_text("# Hello", encoding="utf-8")
        self.output = self.directory / "report.pdf"
        self.html = self.directory / "report.html"

    def test_md_to_pdf_uses_chromium_and_removes_temp_html(self):
        """Chromium prints a temporary landscape HTML file that is then deleted."""
        observed = {}

        def fake_run(args, **_kwargs):
            """Capture Chromium arguments and inspect the temporary HTML."""
            observed["args"] = args
            html_path = Path(args[-1])
            observed["html"] = html_path.read_text(encoding="utf-8")
            observed["exists"] = html_path.exists()
            return unittest.mock.MagicMock()

        with (
            unittest.mock.patch(
                "mark_office.pdf_printer.find_pdf_printer",
                return_value="/usr/bin/chromium",
            ),
            unittest.mock.patch(
                "mark_office.pdf_printer.subprocess.run", side_effect=fake_run
            ) as run,
        ):
            md_to_pdf(
                "# Hello",
                str(self.output),
                source_file=self.source,
                page_layout="landscape",
                printer="chromium",
            )

        run.assert_called_once()
        args = observed["args"]
        self.assertEqual(
            args,
            [
                "/usr/bin/chromium",
                "--headless",
                "--no-pdf-header-footer",
                f"--print-to-pdf={self.output.resolve()}",
                str(self.html),
            ],
        )
        self.assertTrue(observed["exists"])
        self.assertIn("<h1", observed["html"])
        self.assertIn('data-orientation="landscape"', observed["html"])
        self.assertFalse(self.html.exists())

    def test_md_to_pdf_uses_cef_printer_from_settings(self):
        """Saved CEF PDF Printer setting drives the export without header disable."""
        save_pdf_printer("cef-pdf-printer", "cef-pdf-printer")
        observed = {}

        def fake_run(args, **_kwargs):
            """Capture the CEF command and its temporary HTML input."""
            observed["args"] = args
            observed["html"] = Path(args[1]).read_text(encoding="utf-8")
            return unittest.mock.MagicMock()

        with (
            unittest.mock.patch(
                "mark_office.pdf_printer._is_executable", return_value=True
            ),
            unittest.mock.patch(
                "mark_office.pdf_printer.subprocess.run", side_effect=fake_run
            ) as run,
        ):
            md_to_pdf(
                "# Hello",
                str(self.output),
                source_file=self.source,
                page_layout="portrait",
            )

        run.assert_called_once()
        self.assertEqual(
            observed["args"],
            [
                "cef-pdf-printer",
                str(self.html),
                str(self.output.resolve()),
                "--portrait",
            ],
        )
        self.assertIn("<h1", observed["html"])

    def test_md_to_pdf_requires_configured_printer(self):
        """Unconfigured export fails with an actionable configuration hint."""
        with self.assertRaisesRegex(RuntimeError, "Tools -> Configure PDF Printer"):
            md_to_pdf("# Hello", str(self.output), source_file=self.source)
        self.assertFalse(self.html.exists())

    def test_md_to_pdf_cleans_html_after_printer_failure(self):
        """A failed PDF run still removes the temporary HTML file."""
        error = subprocess.CalledProcessError(
            1, "chromium", output="", stderr="print failed"
        )
        with (
            unittest.mock.patch(
                "mark_office.pdf_printer.find_pdf_printer",
                return_value="/usr/bin/chromium",
            ),
            unittest.mock.patch(
                "mark_office.pdf_printer.subprocess.run", side_effect=error
            ),
            self.assertRaisesRegex(RuntimeError, "print failed"),
        ):
            md_to_pdf(
                "# Hello",
                str(self.output),
                source_file=self.source,
                printer="chromium",
            )
        self.assertFalse(self.html.exists())

    def test_md_to_pdf_uses_fallback_temp_name(self):
        """A colliding HTML export is preserved; PDF uses ~~name.html instead."""
        self.html.write_text("user data", encoding="utf-8")
        fallback = self.directory / "~~report.html"
        observed = {}

        def fake_run(args, **_kwargs):
            """Capture temporary HTML path and existence for Chromium."""
            html_path = Path(args[-1])
            observed["path"] = html_path
            observed["exists"] = html_path.exists()
            return unittest.mock.MagicMock()

        with (
            unittest.mock.patch(
                "mark_office.pdf_printer.find_pdf_printer",
                return_value="/usr/bin/chromium",
            ),
            unittest.mock.patch(
                "mark_office.pdf_printer.subprocess.run", side_effect=fake_run
            ),
        ):
            md_to_pdf(
                "# Hello",
                str(self.output),
                source_file=self.source,
                printer="chromium",
            )

        self.assertEqual(observed["path"], fallback)
        self.assertTrue(observed["exists"])
        self.assertFalse(fallback.exists())
        self.assertEqual(self.html.read_text(encoding="utf-8"), "user data")

    def test_md_to_pdf_keeps_existing_fallback_html(self):
        """If both temp names exist, neither is overwritten or deleted."""
        fallback = self.directory / "~~report.html"
        self.html.write_text("user data", encoding="utf-8")
        fallback.write_text("fallback data", encoding="utf-8")
        with (
            unittest.mock.patch(
                "mark_office.pdf_printer.find_pdf_printer",
                return_value="/usr/bin/chromium",
            ),
            self.assertRaises(FileExistsError),
        ):
            md_to_pdf(
                "# Hello",
                str(self.output),
                source_file=self.source,
                printer="chromium",
            )
        self.assertEqual(self.html.read_text(encoding="utf-8"), "user data")
        self.assertEqual(fallback.read_text(encoding="utf-8"), "fallback data")

    def test_pdf_html_path_collision(self):
        """PDF export falls back to a ~~-prefixed HTML file when needed."""
        self.html.write_text("user data", encoding="utf-8")
        fallback = self.directory / "~~report.html"
        self.assertEqual(_pdf_html_path(self.output, self.source), fallback)
        fallback.write_text("fallback data", encoding="utf-8")
        with self.assertRaises(FileExistsError):
            _pdf_html_path(self.output, self.source)


if __name__ == "__main__":
    unittest.main()
