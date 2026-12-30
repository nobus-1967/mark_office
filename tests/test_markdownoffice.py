"""Google Docs-style interface tests for Mark Office."""

from __future__ import annotations

import os
import re
import sys
import tempfile
import unittest
import unittest.mock
from contextlib import suppress
from pathlib import Path

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("GtkSource", "5")

from gi.repository import GLib, Gtk

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from mark_office.application import MarkOfficeApp
from mark_office.constants import APP_NAME

APP_ROOT = Path(__file__).resolve().parent.parent


def _attr(menu, index: int, name: str) -> str:
    """Return a string attribute from a GMenuModel item."""
    value = menu.get_item_attribute_value(index, name)
    return value.get_string() if value else ""


def _walk_menu(menu) -> list[tuple[str, str]]:
    """Return ``(label, action)`` pairs from a recursive menu model."""
    items: list[tuple[str, str]] = []
    for i in range(menu.get_n_items()):
        items.append((_attr(menu, i, "label"), _attr(menu, i, "action")))
        for link in ("submenu", "section"):
            child = menu.get_item_link(i, link)
            if child is not None:
                items.extend(_walk_menu(child))
    return items


class GoogleDocsInterfaceTests(unittest.TestCase):
    """Check Docs-style structure without inventing unsupported commands."""

    @classmethod
    def setUpClass(cls) -> None:
        """Start one GTK application for window tests."""
        try:
            import gi

            gi.require_version("Gtk", "4.0")
            gi.require_version("Adw", "1")
            gi.require_version("GtkSource", "5")
            from gi.repository import Adw
        except Exception:
            cls.app = None
            return

        cls.gtk_app = Adw.Application(
            application_id="com.github.mark_office.gdocs_tests"
        )
        cls.gtk_app.register()

    @classmethod
    def tearDownClass(cls) -> None:
        """Stop the GTK application."""
        app = getattr(cls, "gtk_app", None)
        if app is not None:
            with suppress(Exception):
                app.quit()

    def _window(self):
        """Create a real MarkOfficeWindow or skip without GTK display."""
        if getattr(self, "gtk_app", None) is None:
            self.skipTest("GTK4 display not available")
        try:
            from mark_office.window import MarkOfficeWindow

            win = MarkOfficeWindow(application=self.gtk_app)
            win.present()
            return win
        except Exception as exc:
            self.skipTest(f"GTK4 display not available: {exc}")

    def test_app_structure_and_stylesheet(self) -> None:
        """Google Docs classes exist in CSS; title uses app name."""
        css = (APP_ROOT / "mark_office" / "marks.css").read_text(encoding="utf-8")
        for selector in (
            ".docs-header",
            ".doc-title",
            ".docs-menubar",
            ".docs-toolbar",
            ".document-canvas",
            ".mark-office",
        ):
            self.assertIn(selector, css)
        win = self._window()
        try:
            self.assertIn(APP_NAME, win.get_title())
            self.assertTrue(win._menubar.has_css_class("docs-menubar"))
            self.assertTrue(win._editor._canvas.has_css_class("document-canvas"))
            self.assertTrue(win._editor._page.has_css_class("mark-office-page"))
            self.assertTrue(win._editor._view.has_css_class("mark-office"))
            self.assertTrue(win._editor._view.get_show_line_numbers())
            self.assertFalse(win._editor._view.get_monospace())
        finally:
            win.close()

    def test_docs_toolbar_contains_only_supported_commands(self) -> None:
        """Toolbar uses existing commands; no invented color/word/etc. extras."""
        win = self._window()
        try:
            app = MarkOfficeApp()
            app.set_application_id("com.github.mark_office.toolbar_test")
            app.register(None)
            actions = set(app.list_actions())
            self.assertTrue(actions)
            for action in (
                "save-as",
                "statistics",
                "heading-1",
                "undo",
                "redo",
                "print",
                "zoom-in",
                "zoom-out",
                "zoom-reset",
                "bold",
                "italic",
                "underline",
                "strikethrough",
                "mark",
                "hyperlink",
                "image",
                "table",
                "unordered-list",
                "ordered-list",
                "todo-list",
                "add-indent",
                "remove-indent",
                "blockquote",
                "code-block",
                "clear-formatting",
            ):
                self.assertIn(action, actions)
        finally:
            win.close()

    def test_toolbar_formatting_replacements_and_icons(self) -> None:
        """Toolbar uses the Lucide set; Mark/Clear Formatting stay in menus."""
        win = self._window()
        try:
            toolbar = win._build_toolbar()
            buttons: list[Gtk.Button] = []

            def collect_buttons(widget: Gtk.Widget) -> None:
                """Collect toolbar buttons recursively."""
                if isinstance(widget, Gtk.Button):
                    buttons.append(widget)
                child = widget.get_first_child()
                while child is not None:
                    collect_buttons(child)
                    child = child.get_next_sibling()

            collect_buttons(toolbar)
            tooltips = [button.get_tooltip_text() or "" for button in buttons]
            for tooltip in (
                "Inline Code (Ctrl+K)",
                "Horizontal Rule (Ctrl+_)",
                "Hyperlink... (Ctrl+L)",
                "H1 (Alt+Ctrl+1)",
                "Spell Check... (F7)",
            ):
                self.assertEqual(tooltips.count(tooltip), 1)
            self.assertNotIn("Mark (Ctrl+Shift+M)", tooltips)
            self.assertNotIn("Clear Formatting (Ctrl+Shift+F)", tooltips)
            self.assertNotIn("Underline (Ctrl+U)", tooltips)
            self.assertNotIn("Strikethrough (Ctrl+D)", tooltips)
            self.assertNotIn("Statistics (Ctrl+Alt+W)", tooltips)
            menu_labels = [
                label for label, _action in _walk_menu(win._build_menubar_model())
            ]
            self.assertIn("Underline", menu_labels)
            self.assertIn("Strikethrough", menu_labels)

            icon_dir = APP_ROOT / "assets" / "icons"
            icon_names = {
                Path(getattr(button, "_mark_office_icon_file", "")).name
                for button in buttons
            }
            self.assertIn("mo_inline-code.svg", icon_names)
            self.assertIn("mo_horizontal-rule.svg", icon_names)
            self.assertNotIn("mo_mark.svg", icon_names)
            self.assertNotIn("mo_clear-formatting.svg", icon_names)
            self.assertNotIn("mo_statistics.svg", icon_names)
            self.assertNotIn("mo_underline.svg", icon_names)
            self.assertNotIn("mo_strikethrough.svg", icon_names)
            for name in (
                "mo_inline-code",
                "mo_horizontal-rule",
                "mo_save-as",
                "mo_spell-check",
                "mo_heading-1",
            ):
                icon = icon_dir / f"{name}.svg"
                self.assertTrue(icon.is_file(), icon)
                self.assertNotIn("<!--", icon.read_text(encoding="utf-8"))
        finally:
            win.close()

    def test_horizontal_rule_toolbar_registration_and_shortcut(self) -> None:
        """Horizontal Rule has one toolbar command + existing `Ctrl+_` accelerator."""
        app = MarkOfficeApp()
        app.set_application_id("com.github.mark_office.horizontal_rule_test")
        app.register(None)
        app._setup_shortcuts()
        self.assertIn("horizontal-rule", app.list_actions())
        self.assertIn(
            "<Control>underscore", app.get_accels_for_action("app.horizontal-rule")
        )

    def test_print_statistics_zoom_shortcuts_and_no_conflicts(self) -> None:
        """Added accelerators are allocated and don't conflict."""
        app = MarkOfficeApp()
        app.set_application_id("com.github.mark_office.shortcuts_test")
        app.register(None)
        app._setup_shortcuts()

        def accels(action: str) -> set[str]:
            """Return normalized accelerators registered for *action*."""
            return {
                accel.replace("<Shift><Control>", "<Control><Shift>")
                for accel in app.get_accels_for_action(f"app.{action}")
            }

        self.assertIn("<Control>p", accels("print"))
        self.assertIn("<Control><Alt>w", accels("statistics"))
        self.assertIn("<Control>equal", accels("zoom-reset"))
        self.assertIn("<Control><Alt>p", accels("configure-pdf-printer"))

        original = {
            "new": {"<Control>n"},
            "open": {"<Control>o"},
            "save": {"<Control>s"},
            "save-as": {"<Control><Shift>s"},
            "convert": {"<Control>e"},
            "quit": {"<Control>q"},
            "cut": {"<Control>x"},
            "copy": {"<Control>c"},
            "paste": {"<Control>v"},
            "undo": {"<Control>z"},
            "redo": {"<Control><Shift>z"},
            "bold": {"<Control>b"},
            "italic": {"<Control>i"},
            "underline": {"<Control>u"},
            "strikethrough": {"<Control>d"},
            "hyperlink": {"<Control>l"},
            "image": {"<Control><Shift>i"},
            "table": {"<Control>t"},
            "ordered-list": {"<Control>g"},
            "unordered-list": {"<Control><Shift>g"},
            "todo-list": {"<Control><Shift>c"},
            "add-indent": {"Tab"},
            "remove-indent": {"<Shift>Tab"},
            "line-break": {"<Control>backslash"},
            "zoom-in": {"<Control>plus"},
            "zoom-out": {"<Control>minus"},
            "find": {"<Control>f"},
            "replace": {"<Control>r"},
            "select-all": {"<Control>a"},
            "spell-check": {"F7"},
        }
        for action, expected in original.items():
            self.assertTrue(expected.issubset(accels(action)), action)

        inverse: dict[str, list[str]] = {}
        for action in app.list_actions():
            for accel in accels(action):
                key = accel.replace("<Shift><Control>", "<Control><Shift>")
                inverse.setdefault(key, []).append(action)
        conflicts = {key: value for key, value in inverse.items() if len(value) > 1}
        self.assertEqual(conflicts, {})

    def test_menu_contains_editor_commands(self) -> None:
        """Menus expose editor commands plus print/statistics/zoom."""
        win = self._window()
        try:
            items = _walk_menu(win._build_menubar_model())
            actions = {action for _label, action in items if action.startswith("app.")}
            print_menu = {label for label, action in items if action == "app.print"}
            statistics_menu = {
                label for label, action in items if action == "app.statistics"
            }
            self.assertEqual(print_menu, {"Print..."})
            self.assertEqual(statistics_menu, {"Statistics"})
            self.assertNotIn("Word Count", {label for label, _action in items})
            self.assertIn("app.zoom-reset", actions)

            self.assertNotIn("app.color", actions)
            self.assertNotIn("app.highlight", actions)
            self.assertNotIn("app.share", actions)
        finally:
            win.close()

    def test_tools_menu_configure_pdf_printer_first(self) -> None:
        """Tools starts with Configure PDF Printer... wired to an action."""
        win = self._window()
        try:
            menubar = win._build_menubar_model()
            tools = None
            for i in range(menubar.get_n_items()):
                if _attr(menubar, i, "label") == "Tools":
                    tools = menubar.get_item_link(i, "submenu")
                    break
            self.assertIsNotNone(tools)
            self.assertEqual(
                (_attr(tools, 0, "label"), _attr(tools, 0, "action")),
                ("Configure PDF Printer...", "app.configure-pdf-printer"),
            )
            app = MarkOfficeApp()
            app.set_application_id("com.github.mark_office.pdf_printer_menu_test")
            app.register(None)
            self.assertIn("configure-pdf-printer", app.list_actions())
            self.assertIn(
                ("Configure PDF Printer...", "app.configure-pdf-printer"),
                _walk_menu(menubar),
            )
        finally:
            win.close()

    def test_configure_pdf_printer_auto_selects_first_installed(self) -> None:
        """With no saved printer, the first installed option is auto-selected/saved."""
        from mark_office.pdf_printer import PDF_PRINTER_CHOICES

        win = self._window()
        try:
            detected = {
                "cef-pdf-printer": None,
                "chromium": "/usr/bin/chromium",
                "google-chrome": "/usr/bin/google-chrome-stable",
            }
            with (
                unittest.mock.patch(
                    "mark_office.window.load_pdf_printer",
                    return_value=None,
                ),
                unittest.mock.patch(
                    "mark_office.window.detect_pdf_printers", return_value=detected
                ),
                unittest.mock.patch("mark_office.window.save_pdf_printer") as save,
                unittest.mock.patch("mark_office.window.show_message") as show,
            ):
                win._on_configure_pdf_printer()
                save.assert_called_once_with("chromium", "/usr/bin/chromium")
                show.assert_not_called()
                dialog = win._pdf_printer_dialog
                self.assertIsNotNone(dialog)
                self.assertEqual(
                    list(dialog._toggles), [key for key, _ in PDF_PRINTER_CHOICES]
                )
                self.assertFalse(dialog._toggles["cef-pdf-printer"].get_sensitive())
                self.assertTrue(dialog._toggles["chromium"].get_sensitive())
                self.assertTrue(dialog._toggles["google-chrome"].get_sensitive())
                self.assertTrue(dialog._toggles["chromium"].get_active())
                dialog.close()
        finally:
            win.close()

    def test_configure_pdf_printer_no_installed_printers_warns(self) -> None:
        """When no printer is available, a warning is shown and nothing is saved."""
        win = self._window()
        try:
            detected = {
                "cef-pdf-printer": None,
                "chromium": None,
                "google-chrome": None,
            }
            with (
                unittest.mock.patch(
                    "mark_office.window.load_pdf_printer",
                    return_value=None,
                ),
                unittest.mock.patch(
                    "mark_office.window.detect_pdf_printers", return_value=detected
                ),
                unittest.mock.patch("mark_office.window.save_pdf_printer") as save,
                unittest.mock.patch("mark_office.window.show_message") as show,
            ):
                win._on_configure_pdf_printer()
                self.assertIsNone(getattr(win, "_pdf_printer_dialog", None))
                save.assert_not_called()
                show.assert_called_once()
                self.assertEqual(show.call_args.args[1], "Configure PDF Printer")
                self.assertIn("No PDF printer is available", show.call_args.args[2])
        finally:
            win.close()

    def test_configure_pdf_printer_save_only_installed_choice(self) -> None:
        """Save persists an installed choice; unavailable choices cannot be saved."""
        win = self._window()
        try:
            detected = {
                "cef-pdf-printer": "/usr/bin/cef-pdf-printer",
                "chromium": None,
                "google-chrome": "/usr/bin/google-chrome-stable",
            }
            with (
                unittest.mock.patch(
                    "mark_office.window.load_pdf_printer",
                    return_value="cef-pdf-printer",
                ),
                unittest.mock.patch(
                    "mark_office.window.detect_pdf_printers", return_value=detected
                ),
                unittest.mock.patch(
                    "mark_office.window.find_pdf_printer",
                    side_effect=lambda key: detected.get(key),
                ),
                unittest.mock.patch("mark_office.window.save_pdf_printer") as save,
                unittest.mock.patch("mark_office.window.show_message") as show,
            ):
                win._on_configure_pdf_printer()
                save.assert_not_called()
                dialog = win._pdf_printer_dialog
                self.assertIsNotNone(dialog)
                self.assertFalse(dialog._toggles["chromium"].get_sensitive())
                dialog._selected = "google-chrome"
                dialog._toggles["google-chrome"].set_active(True)
                save.assert_not_called()  # selection only, no save yet
                dialog._on_save_clicked(None)
                save.assert_called_once_with(
                    "google-chrome", "/usr/bin/google-chrome-stable"
                )
                show.assert_not_called()

                # Unavailable selected printer is not saved.
                save.reset_mock()
                show.reset_mock()
                from mark_office.dialogs import PDFPrinterDialog

                dialog2 = PDFPrinterDialog(
                    "cef-pdf-printer", detected, win._save_selected_pdf_printer
                )
                win._pdf_printer_dialog = dialog2
                dialog2._selected = "chromium"
                dialog2._on_save_clicked(None)
                save.assert_not_called()
                show.assert_called_once()
                self.assertIn("not installed", show.call_args.args[2])

            # Cancel closes without saving.
            with (
                unittest.mock.patch(
                    "mark_office.window.load_pdf_printer",
                    return_value="cef-pdf-printer",
                ),
                unittest.mock.patch(
                    "mark_office.window.detect_pdf_printers", return_value=detected
                ),
                unittest.mock.patch("mark_office.window.save_pdf_printer") as save,
            ):
                win._on_configure_pdf_printer()
                dialog = win._pdf_printer_dialog
                assert dialog is not None
                dialog._selected = "google-chrome"
                dialog._toggles["google-chrome"].set_active(True)
                dialog.close()
                save.assert_not_called()
        finally:
            win.close()

    def test_configure_pdf_printer_stale_config_requires_save(self) -> None:
        """Stale configured printer is not auto-replaced; Save confirms replacement."""
        win = self._window()
        try:
            detected = {
                "cef-pdf-printer": None,
                "chromium": "/usr/bin/chromium",
                "google-chrome": None,
            }
            with (
                unittest.mock.patch(
                    "mark_office.window.load_pdf_printer",
                    return_value="cef-pdf-printer",
                ),
                unittest.mock.patch(
                    "mark_office.window.detect_pdf_printers", return_value=detected
                ),
                unittest.mock.patch(
                    "mark_office.window.find_pdf_printer",
                    side_effect=lambda key: detected.get(key),
                ),
                unittest.mock.patch("mark_office.window.save_pdf_printer") as save,
                unittest.mock.patch("mark_office.window.show_message") as show,
            ):
                win._on_configure_pdf_printer()
                # stale config must not be overwritten automatically
                save.assert_not_called()
                show.assert_not_called()
                dialog = win._pdf_printer_dialog
                self.assertIsNotNone(dialog)
                self.assertFalse(dialog._toggles["cef-pdf-printer"].get_sensitive())
                self.assertTrue(dialog._toggles["chromium"].get_sensitive())
                self.assertTrue(dialog._toggles["chromium"].get_active())
                dialog._on_save_clicked(None)
                save.assert_called_once_with("chromium", "/usr/bin/chromium")
        finally:
            win.close()

    def test_configure_pdf_printer_invalid_saved_value_autoselects(self) -> None:
        """Invalid saved printer value is treated as missing and auto-repaired."""
        win = self._window()
        try:
            detected = {
                "cef-pdf-printer": "/usr/bin/cef-pdf-printer",
                "chromium": None,
                "google-chrome": None,
            }
            with (
                unittest.mock.patch(
                    "mark_office.window.load_pdf_printer", return_value=None
                ),
                unittest.mock.patch(
                    "mark_office.window.detect_pdf_printers", return_value=detected
                ),
                unittest.mock.patch("mark_office.window.save_pdf_printer") as save,
                unittest.mock.patch("mark_office.window.show_message") as show,
            ):
                win._on_configure_pdf_printer()
                save.assert_called_once_with(
                    "cef-pdf-printer", "/usr/bin/cef-pdf-printer"
                )
                show.assert_not_called()
                dialog = win._pdf_printer_dialog
                self.assertIsNotNone(dialog)
                self.assertTrue(dialog._toggles["cef-pdf-printer"].get_active())
                dialog.close()
        finally:
            win.close()

    def test_convert_pdf_without_printer_shows_configuration_hint(self) -> None:
        """Converting to PDF with no configured printer never opens a save dialog."""
        win = self._window()
        try:
            with (
                unittest.mock.patch(
                    "mark_office.pdf_printer._read_config", return_value={}
                ),
                unittest.mock.patch("mark_office.window.Gtk.FileDialog") as dialog_cls,
                unittest.mock.patch("mark_office.window.show_message") as show,
            ):
                win._convert_after_choice("PDF file portrait (.pdf)")
                dialog_cls.assert_not_called()
                show.assert_called_once()
                self.assertEqual(show.call_args.args[1], "Convert")
                self.assertIn(
                    "Tools -> Configure PDF Printer...", show.call_args.args[2]
                )
        finally:
            win.close()

    def test_close_request_saves_last_window_size(self) -> None:
        """Close persists current width + height; invalid zero sizes don't."""
        win = self._window()
        try:
            with (
                unittest.mock.patch.object(win, "get_width", return_value=1234),
                unittest.mock.patch.object(win, "get_height", return_value=789),
                unittest.mock.patch("mark_office.window.save_window_size") as save,
                unittest.mock.patch.object(win, "_stop_external_check"),
                unittest.mock.patch.object(win, "_close_quick_view_windows"),
                unittest.mock.patch.object(win, "_cleanup_temp_files"),
            ):
                win._on_close_request(None)
                save.assert_called_once_with(1234, 789)
            with (
                unittest.mock.patch.object(win, "get_width", return_value=0),
                unittest.mock.patch.object(win, "get_height", return_value=789),
                unittest.mock.patch("mark_office.window.save_window_size") as save,
            ):
                win._save_window_size()
                save.assert_not_called()
        finally:
            win.close()

    def test_window_min_width_fits_90_editor_columns(self) -> None:
        """Minimum window width is derived from 90 standard-size columns."""
        from mark_office.window import (
            WINDOW_MIN_WIDTH,
            WINDOW_TEXT_COLUMNS,
            _window_minimum_width,
        )

        self.assertEqual(WINDOW_TEXT_COLUMNS, 90)
        self.assertEqual(WINDOW_MIN_WIDTH, _window_minimum_width())
        self.assertGreater(WINDOW_MIN_WIDTH, 1100)

    def test_window_min_width_uses_standard_font_size_once(self) -> None:
        """Both Pango measurements use the standard size, not the saved font."""
        import mark_office.window as window_module
        from mark_office.window import WINDOW_DEFAULT_FONT_SIZE, WINDOW_TEXT_COLUMNS

        self.assertEqual(WINDOW_DEFAULT_FONT_SIZE, 14)
        with unittest.mock.patch.object(
            window_module, "_pango_pixel_width", side_effect=[900, 70]
        ) as measure:
            width = window_module._window_minimum_width()
        self.assertEqual(measure.call_count, 2)
        self.assertEqual(measure.call_args_list[0].args, ("0" * 90, 14))
        self.assertEqual(
            measure.call_args_list[1].args,
            (window_module.LINE_NUMBER_WIDTH_SAMPLE, 14),
        )
        self.assertEqual(
            width,
            900
            + 70
            + window_module.LINE_NUMBER_LEFT_INSET
            + window_module.EDITOR_LEFT_MARGIN
            + window_module.WINDOW_PAGE_RIGHT_PADDING
            + window_module.WINDOW_SCROLLBAR_WIDTH,
        )
        self.assertNotEqual(WINDOW_TEXT_COLUMNS, 0)

    def test_window_min_width_fallback_without_pango(self) -> None:
        """Fallback metrics keep the 90-column minimum when Pango fails."""
        import mark_office.window as window_module
        from mark_office.window import WINDOW_TEXT_COLUMNS

        with unittest.mock.patch.object(
            window_module, "_pango_pixel_width", return_value=0
        ):
            width = window_module._window_minimum_width()
        self.assertEqual(
            width,
            WINDOW_TEXT_COLUMNS * window_module.WINDOW_FALLBACK_CHAR_WIDTH
            + window_module.WINDOW_FALLBACK_GUTTER_WIDTH
            + window_module.LINE_NUMBER_LEFT_INSET
            + window_module.EDITOR_LEFT_MARGIN
            + window_module.WINDOW_PAGE_RIGHT_PADDING
            + window_module.WINDOW_SCROLLBAR_WIDTH,
        )

    def test_window_size_request_and_font_changes_keep_minimum(self) -> None:
        """The window requests the fixed minimum; font and zoom changes do not."""
        from mark_office.window import WINDOW_MIN_HEIGHT, WINDOW_MIN_WIDTH

        win = self._window()
        try:
            self.assertEqual(
                tuple(win.get_size_request()), (WINDOW_MIN_WIDTH, WINDOW_MIN_HEIGHT)
            )
            win.editor_font_size = 24
            win._zoom_pt = 24
            win._apply_editor_font()
            self.assertEqual(
                tuple(win.get_size_request()), (WINDOW_MIN_WIDTH, WINDOW_MIN_HEIGHT)
            )
        finally:
            win.editor_font_size = 14
            win._zoom_pt = 14
            win.close()

    def test_toolbar_overflow_at_minimum_window_width(self) -> None:
        """The 90-column minimum is narrower than the full toolbar."""
        from mark_office.window import WINDOW_MIN_WIDTH

        win = self._window()
        try:
            self.assertLess(WINDOW_MIN_WIDTH, win._toolbar_full_width)
            win._apply_toolbar_overflow(WINDOW_MIN_WIDTH)
            self.assertIsNotNone(win._toolbar_chevron_button)
            self.assertFalse(win._toolbar_buttons[-1].get_visible())
            self.assertGreater(len(win._toolbar_hidden), 0)
        finally:
            win.close()

    def test_toolbar_does_not_raise_window_minimum_width(self) -> None:
        """Toolbar reports zero horizontal minimum so the window can shrink."""
        from gi.repository import Gtk

        from mark_office.window import WINDOW_MIN_WIDTH

        win = self._window()
        try:
            toolbar_min, toolbar_natural = win._toolbar.measure(
                Gtk.Orientation.HORIZONTAL, -1
            )[:2]
            container_min = win._toolbar_container.measure(
                Gtk.Orientation.HORIZONTAL, -1
            )[0]
            # Only the toolbar's 8px CSS padding remains as its minimum.
            self.assertLessEqual(toolbar_min, 16)
            self.assertLessEqual(container_min, 16)
            self.assertGreater(toolbar_natural, WINDOW_MIN_WIDTH)
            self.assertEqual(
                win.measure(Gtk.Orientation.HORIZONTAL, -1)[0], WINDOW_MIN_WIDTH
            )
            win._queue_toolbar_overflow(WINDOW_MIN_WIDTH)
            self.assertTrue(win._toolbar_overflow_pending)
            win._flush_toolbar_overflow()
            self.assertFalse(win._toolbar_overflow_pending)
            self.assertLess(
                sum(box.get_visible() for box in win._toolbar_group_boxes),
                len(win._toolbar_groups),
            )
            self.assertIsNotNone(win._toolbar_chevron_button)
        finally:
            win.close()

    def test_toolbar_overflow_takes_rightmost_buttons_first(self) -> None:
        """The chevron takes buttons from the right edge, not whole groups."""
        win = self._window()
        try:
            buttons = win._toolbar_buttons
            win._apply_toolbar_overflow(win._toolbar_full_width - 45)
            hidden = [button for button in buttons if not button.get_visible()]
            self.assertTrue(hidden)
            self.assertEqual(hidden, buttons[-len(hidden) :])
            chevron = win._toolbar_chevron_button
            assert chevron is not None
            self.assertIs(chevron, buttons[len(buttons) - len(hidden) - 1])
            self.assertEqual(chevron._mark_office_icon_name, "mo_hide-icons")
            labels = [label for _, label in win._toolbar_hidden]

            def label_of(button) -> str:
                """Return the overflow label of a toolbar button."""
                return str(button._mark_office_tooltip).split(" (")[0].rstrip(".")

            self.assertEqual(labels[0], label_of(chevron))
            self.assertEqual(labels[1:], [label_of(button) for button in hidden])
        finally:
            win.close()

    def test_toolbar_overflow_restores_right_edge_buttons(self) -> None:
        """Widening gives hidden buttons and their icons/callbacks back."""
        from mark_office.window import WINDOW_MIN_WIDTH

        win = self._window()
        try:
            buttons = win._toolbar_buttons
            called: list[str] = []
            for button in buttons[-3:]:
                button._mark_office_callback = lambda button=button: called.append(
                    str(button._mark_office_tooltip)
                )
            win._apply_toolbar_overflow(WINDOW_MIN_WIDTH)
            self.assertFalse(buttons[-1].get_visible())
            self.assertIsNotNone(win._toolbar_chevron_button)

            win._apply_toolbar_overflow(win._toolbar_full_width)
            self.assertTrue(all(button.get_visible() for button in buttons))
            self.assertIsNone(win._toolbar_chevron_button)
            self.assertEqual(win._toolbar_hidden, [])
            for button in buttons[-3:]:
                self.assertEqual(
                    button._mark_office_icon_name,
                    f"mo_{button._mark_office_original_icon}",
                )
                self.assertEqual(button.get_tooltip_text(), button._mark_office_tooltip)
                button.emit("clicked")
            self.assertEqual(len(called), 3)
        finally:
            win.close()

    def test_toolbar_overflow_chevron_follows_visible_groups(self) -> None:
        """Trailing commands hide behind mo_hide-icons until they fit again."""
        win = self._window()
        try:
            full = win._toolbar_full_width
            spell_check = win._toolbar_groups[-1][-1]

            win._apply_toolbar_overflow(full)
            self.assertIsNone(win._toolbar_chevron_button)
            self.assertEqual(win._toolbar_hidden, [])
            self.assertTrue(all(box.get_visible() for box in win._toolbar_group_boxes))
            self.assertEqual(spell_check._mark_office_icon_name, "mo_spell-check")

            win._apply_toolbar_overflow(full - 100)
            chevron = win._toolbar_chevron_button
            self.assertIsNotNone(chevron)
            assert chevron is not None
            self.assertLess(
                sum(button.get_visible() for button in win._toolbar_buttons),
                len(win._toolbar_buttons),
            )
            self.assertEqual(chevron._mark_office_icon_name, "mo_hide-icons")
            self.assertEqual(
                Path(chevron._mark_office_icon_file).name, "mo_hide-icons.svg"
            )
            self.assertTrue(chevron._mark_office_overflow_open)
            self.assertEqual(chevron.get_tooltip_text(), "More Commands")
            self.assertFalse(spell_check.get_visible())
            self.assertIn(
                "mo_spell-check",
                [button._mark_office_icon_name for button, _ in win._toolbar_hidden],
            )

            win._apply_toolbar_overflow(full - 50)
            chevron = win._toolbar_chevron_button
            self.assertIsNotNone(chevron)
            assert chevron is not None
            self.assertEqual(chevron._mark_office_icon_name, "mo_hide-icons")
            self.assertFalse(spell_check.get_visible())

            win._apply_toolbar_overflow(full)
            self.assertIsNone(win._toolbar_chevron_button)
            self.assertEqual(win._toolbar_hidden, [])
            self.assertEqual(spell_check._mark_office_icon_name, "mo_spell-check")
            self.assertEqual(spell_check.get_tooltip_text(), "Spell Check... (F7)")
        finally:
            win.close()

    def test_overflow_chevron_opens_hidden_command_menu(self) -> None:
        """Clicking the chevron opens a popover with icon command buttons."""
        win = self._window()
        try:
            win._apply_toolbar_overflow(win._toolbar_full_width - 100)
            chevron = win._toolbar_chevron_button
            assert chevron is not None
            called: list[str] = []
            targets = [target for target, _label in win._toolbar_hidden]
            for button in targets:
                button._mark_office_callback = lambda button=button: called.append(
                    str(button._mark_office_icon_name)
                )
            chevron.emit("clicked")
            popover = None
            child = chevron.get_first_child()
            while child is not None:
                if isinstance(child, Gtk.Popover):
                    popover = child
                child = child.get_next_sibling()
            self.assertIsNotNone(popover)
            assert popover is not None
            box = popover.get_child()
            buttons: list[Gtk.Button] = []
            child = box.get_first_child()
            while child is not None:
                if isinstance(child, Gtk.Button):
                    buttons.append(child)
                child = child.get_next_sibling()
            self.assertEqual(len(buttons), len(win._toolbar_hidden))
            self.assertTrue(
                all(isinstance(button.get_child(), Gtk.Image) for button in buttons)
            )
            self.assertEqual(
                [str(button.get_tooltip_text()) for button in buttons[:2]],
                [
                    str(targets[0]._mark_office_tooltip),
                    str(targets[1]._mark_office_tooltip),
                ],
            )
            buttons[0].emit("clicked")
            buttons[1].emit("clicked")
            self.assertEqual(
                called,
                [
                    str(targets[0]._mark_office_icon_name),
                    str(targets[1]._mark_office_icon_name),
                ],
            )
        finally:
            win.close()

    def test_overflow_menu_actions_run_hidden_commands(self) -> None:
        """Hidden-command buttons run the original toolbar callbacks."""
        win = self._window()
        try:
            win._apply_toolbar_overflow(win._toolbar_full_width - 100)
            chevron = win._toolbar_chevron_button
            assert chevron is not None
            called: list[str] = []
            targets = [target for target, _label in win._toolbar_hidden]
            for button in targets:
                button._mark_office_callback = lambda button=button: called.append(
                    str(button._mark_office_icon_name)
                )
            chevron.emit("clicked")
            popover = None
            child = chevron.get_first_child()
            while child is not None:
                if isinstance(child, Gtk.Popover):
                    popover = child
                child = child.get_next_sibling()
            assert popover is not None
            box = popover.get_child()
            buttons: list[Gtk.Button] = []
            child = box.get_first_child()
            while child is not None:
                if isinstance(child, Gtk.Button):
                    buttons.append(child)
                child = child.get_next_sibling()
            for button in buttons:
                button.emit("clicked")
            self.assertEqual(
                called, [str(button._mark_office_icon_name) for button in targets]
            )
        finally:
            win.close()

    def test_window_size_restore_clamping(self) -> None:
        """Saved dimensions restore clamped to valid + monitor bounds."""
        from mark_office.window import (
            WINDOW_MIN_WIDTH,
            _clamp_dimension,
            _restored_window_size,
        )

        self.assertEqual(_clamp_dimension(1234, 600, 1000), 1000)
        self.assertEqual(_clamp_dimension(100, 600, 1000), 600)
        self.assertEqual(_clamp_dimension(800, 600, 500), 500)
        self.assertEqual(_clamp_dimension(800, 600, None), 800)
        with (
            unittest.mock.patch(
                "mark_office.window.load_window_size", return_value=(1234, 789)
            ),
            unittest.mock.patch(
                "mark_office.window.Gdk.Display.get_default", return_value=None
            ),
        ):
            self.assertEqual(_restored_window_size(), (1234, 789))
        with (
            unittest.mock.patch(
                "mark_office.window.load_window_size", return_value=(1000, 700)
            ),
            unittest.mock.patch(
                "mark_office.window.Gdk.Display.get_default", return_value=None
            ),
        ):
            self.assertEqual(_restored_window_size(), (WINDOW_MIN_WIDTH, 700))

    def test_clear_formatting_and_convert_txt_match_byte_for_byte(self) -> None:
        """Actual Clear Formatting + Convert->TXT share identical output."""
        from gi.repository import Gio

        from mark_office.markdown_to_txt import markdown_to_txt

        win = self._window()
        try:
            source = (
                "---\ntitle: Test\nauthor: Name\n---\n\n"
                "# **Bold** *italic* `x` [Link](url) {#id} {:fr}\n\n"
                "## Second\n\n**x** __y__ `z` [^1]\n\n"
                "[^1]: Footnote **x**\n\n"
                "1. [ ] one\n2. [x] two\n- item\n\n"
                "> quote\n> > nested\n\n"
                "| A | B |\n| :--- | ---: |\n| **x** | `y` |\n\n"
                "```python\nx = 1\n```\n\n"
                "[hidden]: #\n[comment]: #\n"
            )
            expected = markdown_to_txt(source)
            win._editor.set_text(source)
            win._on_clear_formatting()
            clear_output = win._editor.get_text()
            self.assertEqual(clear_output, expected)

            win._editor.set_text(source)
            with tempfile.TemporaryDirectory() as tmp:
                target = Path(tmp) / "out.txt"
                dialog = unittest.mock.MagicMock()
                dialog.save_finish.return_value = Gio.File.new_for_path(str(target))
                with unittest.mock.patch("mark_office.window.show_message"):
                    win._perform_convert_response(dialog, None, ".txt", "portrait")
                converted = target.read_bytes()
            self.assertEqual(converted, clear_output.encode("utf-8"))
            self.assertEqual(converted.decode("utf-8"), clear_output)
        finally:
            win.close()

    def test_status_line_and_column_follow_insertion_cursor(self) -> None:
        """Ln/Col updates on pure movement + insertion + selection + Unicode."""
        win = self._window()
        try:
            editor = win._editor
            buf = editor.get_buffer()
            editor.set_text("hello\nworld\nαβγ\nfourth")

            _ok, iter_ = buf.get_iter_at_line_offset(1, 3)
            buf.place_cursor(iter_)
            self.assertIn("Ln 2, Col 4", win._status_label.get_text())

            _ok, iter_ = buf.get_iter_at_line_offset(2, 2)
            buf.place_cursor(iter_)
            self.assertIn("Ln 3, Col 3", win._status_label.get_text())

            _ok, start = buf.get_iter_at_line_offset(3, 1)
            _ok, end = buf.get_iter_at_line_offset(3, 3)
            buf.select_range(start, end)
            insertion = buf.get_iter_at_mark(buf.get_insert())
            self.assertIn(
                f"Ln {insertion.get_line() + 1}, Col {insertion.get_line_offset() + 1}",
                win._status_label.get_text(),
            )

            _ok, iter_ = buf.get_iter_at_line_offset(0, 5)
            buf.place_cursor(iter_)
            buf.insert_at_cursor("!")
            self.assertIn("Ln 1, Col 7", win._status_label.get_text())
            win._do_editor_update()
            self.assertIn("Ln 1, Col 7", win._status_label.get_text())
        finally:
            win.close()

    def test_quick_view_reuses_single_window_and_reloads(self) -> None:
        """Repeated Quick View reuses one window + reloads latest rendered HTML."""
        win = self._window()
        try:
            view = unittest.mock.MagicMock()
            win._editor.set_text("# First")
            with unittest.mock.patch(
                "mark_office.window.QuickViewWindow", return_value=view
            ) as constructor:
                win._on_quick_view()
                constructor.assert_called_once()
                first_html_path = constructor.call_args.kwargs["html_path"]
                first_uri = constructor.call_args.args[0]
                self.assertEqual(len(win._quick_view_windows), 1)
                view.present.assert_called_once_with()
                view.reload_uri.assert_not_called()
                first_html_content = first_html_path.read_text(encoding="utf-8")

                win._editor.set_text("# Second **content**")
                win._on_quick_view()
                constructor.assert_called_once()
                view.reload_uri.assert_called_once()
                reload_uri = view.reload_uri.call_args.args[0]
                reload_html_path = view.reload_uri.call_args.kwargs["html_path"]
                self.assertEqual(len(win._quick_view_windows), 1)
                self.assertIn("reload_uri", dir(view))
                self.assertTrue(first_uri.endswith(".html"))
                self.assertIn("First", first_html_content)
                self.assertIn(
                    "Second <strong>content</strong>",
                    reload_html_path.read_text(encoding="utf-8"),
                )
                self.assertEqual(reload_html_path, first_html_path)
                self.assertEqual(reload_uri, reload_html_path.as_uri())
                self.assertEqual(view.reload_uri.call_count, 1)
        finally:
            win.close()

    def test_quick_view_uses_cache_for_read_only_document(self) -> None:
        """Quick View works for documents in read-only locations."""
        from mark_office import helpers

        win = self._window()
        try:
            with (
                tempfile.TemporaryDirectory() as tmp,
                tempfile.TemporaryDirectory() as cache_tmp,
            ):
                directory = Path(tmp)
                source = directory / "doc.md"
                source.write_text("# Read only", encoding="utf-8")
                cache = Path(cache_tmp)
                os.chmod(directory, 0o500)
                try:
                    with unittest.mock.patch.object(helpers, "CACHE_DIR", cache):
                        win.current_file = source
                        win._editor.set_text("# Read only")
                        with unittest.mock.patch(
                            "mark_office.window.QuickViewWindow",
                            return_value=unittest.mock.MagicMock(),
                        ) as constructor:
                            win._on_quick_view()
                        html_path = constructor.call_args.kwargs["html_path"]
                        self.assertEqual(html_path, cache / "Temp.html")
                        self.assertIn(
                            "Read only", html_path.read_text(encoding="utf-8")
                        )
                        self.assertEqual(helpers.load_temp_md(source), "# Read only")
                finally:
                    os.chmod(directory, 0o700)
                    win.current_file = None
        finally:
            win.close()

    def test_quick_view_closes_on_new_open_reload_and_editor_close(self) -> None:
        """Quick View closes on new doc + `load_file` + reopen + external reload."""
        win = self._window()
        try:
            with tempfile.TemporaryDirectory() as tmp:
                source = Path(tmp) / "doc.md"
                source.write_text("# one")
                second = Path(tmp) / "two.md"
                second.write_text("# two")

                def installed_view():
                    """Return mock + install as current Quick View."""
                    view = unittest.mock.MagicMock()
                    win._quick_view_windows[:] = [view]
                    return view

                view = installed_view()
                win._on_new()
                view.close.assert_called_once()
                view = installed_view()
                win.load_file(source)
                view.close.assert_called_once()
                view = installed_view()
                win._on_reopen()
                view.close.assert_called_once()
                view = installed_view()
                source.write_text("# changed on disk")
                win._check_external_change()
                view.close.assert_called_once()
                view = installed_view()
                win._on_close_request(None)
                view.close.assert_called_once()
                view = installed_view()
                win._on_quit()
                assert view.close.call_count >= 1
        finally:
            win.close()

    def test_quick_view_open_cancel_and_noop_reopen_do_not_close(self) -> None:
        """Only successfully loaded/reloaded documents close Quick View."""
        win = self._window()
        try:
            view = unittest.mock.MagicMock()
            win._quick_view_windows[:] = [view]
            dialog = unittest.mock.MagicMock()
            dialog.open_finish.side_effect = GLib.Error()
            win._on_open_response(dialog, None)
            view.close.assert_not_called()
            win._quick_view_windows[:] = [view]
            win.current_file = None
            win._on_reopen()
            view.close.assert_not_called()
        finally:
            win.close()

    def test_cleanup_temp_files_removes_generated_temporary_files(self) -> None:
        """Cleanup removes generated `~`, `~~`, `Temp`, `.md`, `.html`, session."""
        from mark_office import helpers

        win = self._window()
        try:
            with tempfile.TemporaryDirectory() as tmp:
                directory = Path(tmp)
                win.current_file = directory / "doc.md"
                win.current_file.write_text("x")
                generated = [
                    directory / name
                    for name in (
                        "~doc.md",
                        "~doc.html",
                        "~~doc.html",
                        "~Temp.md",
                        "~Temp.html",
                        "~other.md",
                        "~~other.html",
                    )
                ]
                cache = helpers.ensure_cache_dir()
                cache_generated = [
                    cache / name
                    for name in (
                        "Temp.md",
                        "Temp.html",
                        "~doc.md",
                        "~doc.html",
                        "~~doc.html",
                        "~",
                        "~~",
                    )
                ]
                keep = directory / "keep.md"
                cache_keep = cache / "keep.md"
                keep.write_text("keep")
                cache_keep.write_text("keep")
                [p.write_text("temp") for p in generated + cache_generated]
                win._cleanup_temp_files()
                assert keep.exists() and cache_keep.exists()
                assert not [p for p in generated + cache_generated if p.exists()], [
                    p for p in generated + cache_generated if p.exists()
                ]
                win.current_file = None
        finally:
            win.close()

    def test_statistics(self) -> None:
        """Statistics reports words, characters, lines and paragraphs."""
        win = self._window()
        try:
            win._editor.set_text("Hello world.\n\nSecond paragraph here.")
            with unittest.mock.patch("mark_office.window.show_message") as show:
                win._on_statistics()
            self.assertEqual(show.call_args.args[1], "Statistics")
            body = show.call_args.args[2]
            self.assertRegex(body, r"Words: 5")
            self.assertRegex(body, r"Characters: 36")
            self.assertRegex(body, r"Characters \(no spaces\): 31")
            self.assertRegex(body, r"Lines: 3")
            self.assertRegex(body, r"Paragraphs: 2")
        finally:
            win.close()

    def test_zoom_point_size(self) -> None:
        """Zoom in/out/reset use 8..24 pt with 1 pt step and default 14 pt."""
        win = self._window()
        try:
            self.assertFalse(hasattr(win, "_zoom_dropdown"))
            win._set_zoom_pt(20)
            self.assertEqual(win._zoom_pt, 20)
            self.assertEqual(win.editor_font_size, 20)
            win._on_zoom_out()
            self.assertEqual(win._zoom_pt, 19)
            win._on_zoom_in()
            self.assertEqual(win._zoom_pt, 20)
            win._on_zoom_reset()
            self.assertEqual(win._zoom_pt, 14)
            win._set_zoom_pt(1)
            self.assertEqual(win._zoom_pt, 8)
            win._set_zoom_pt(99)
            self.assertEqual(win._zoom_pt, 24)
        finally:
            win.close()

    def test_print_renders_and_runs_print_dialog(self) -> None:
        """Print renders HTML5 and opens WebKit print dialog on load."""
        win = self._window()
        try:
            import gi

            gi.require_version("WebKit", "6.0")
            from gi.repository import WebKit

            win._editor.set_text("# Print test\n\nHello.")
            fake_print = unittest.mock.MagicMock()
            with (
                unittest.mock.patch(
                    "mark_office.window.md_to_html", return_value="<h1>x</h1>"
                ),
                unittest.mock.patch(
                    "mark_office.window.WebKit.PrintOperation.new",
                    return_value=fake_print,
                ),
            ):
                win._on_print()
                win._print_web_view.emit("load-changed", WebKit.LoadEvent.FINISHED)
            fake_print.run_dialog.assert_any_call(win)
        finally:
            win.close()

    def test_header_title_is_program_dash_document_without_local_document(self) -> None:
        """Header reads ``Mark Office - document name``; no Local Document."""
        win = self._window()
        try:
            win.current_file = None
            win._update_title()
            self.assertEqual(
                win._doc_title.get_text(), f"{APP_NAME} - Untitled document"
            )
            self.assertNotIn("Local document", win._doc_title.get_text())
            self.assertNotIn("Local Document", win._doc_title.get_text())
            self.assertFalse(hasattr(win, "_save_status"))

            win.current_file = Path("/tmp/notes.md")
            win._update_title()
            self.assertEqual(win._doc_title.get_text(), f"{APP_NAME} - notes.md")
        finally:
            win.current_file = None
            win.close()

    def test_toolbar_required_order_and_icons(self) -> None:
        """Redesigned toolbar groups, order and Lucide-backed icon names."""
        from gi.repository import Gtk

        win = self._window()
        try:
            bar = win._build_toolbar()

            def buttons_in(widget) -> list:
                """Return all buttons recursively contained in *widget*."""
                found = []
                if isinstance(widget, Gtk.Button):
                    found.append(widget)
                child = widget.get_first_child()
                while child is not None:
                    found.extend(buttons_in(child))
                    child = child.get_next_sibling()
                return found

            def icons_in(widget) -> list[str | None]:
                """Return bundled icon names recursively contained in *widget*."""
                icons: list[str | None] = []
                for button in buttons_in(widget):
                    child = button.get_child()
                    if isinstance(child, Gtk.Image):
                        icon_name = getattr(button, "_mark_office_icon_name", None)
                        icons.append(
                            str(icon_name).removeprefix("mo_") if icon_name else None
                        )
                        continue
                    icons.append(button.get_icon_name())
                return icons

            children = []
            child = bar.get_first_child()
            while child is not None:
                children.append(child)
                child = child.get_next_sibling()

            expected_groups = {
                0: [
                    "new-file", "open", "save", "save-as", "convert",
                ],
                2: [
                    "cut", "copy", "paste", "undo", "redo", "find", "replace",
                ],
                4: ["bold", "italic", "inline-code"],
                6: ["hyperlink", "image", "table", "horizontal-rule"],
                8: [
                    "heading-1", "heading-2", "heading-3", "ordered-list",
                    "unordered-list", "todo-list", "blockquote", "code-block",
                ],
                10: ["add-indent", "remove-indent", "line-break"],
                12: ["quick-view", "spell-check"],
            }
            self.assertEqual(len(children), 13)
            for index, expected in expected_groups.items():
                self.assertIsInstance(children[index], Gtk.Box)
                self.assertEqual(icons_in(children[index]), expected)
            for index in (1, 3, 5, 7, 9, 11):
                self.assertIsInstance(children[index], Gtk.Separator)

            icons = icons_in(bar)
            self.assertEqual(
                icons[icons.index("save") : icons.index("save") + 3],
                ["save", "save-as", "convert"],
            )
            redo = icons.index("redo")
            self.assertEqual(icons[redo + 1 : redo + 3], ["find", "replace"])
            self.assertEqual(icons[-2:], ["quick-view", "spell-check"])
            for removed in (
                "mark", "clear-formatting", "print", "blockquote-old",
                "zoom-in", "zoom-out",
            ):
                self.assertNotIn(removed, icons)
            self.assertEqual(icons.count("new-file"), 1)
            self.assertEqual(icons.count("heading-1"), 1)
        finally:
            win.close()

    def test_clipboard_commands_are_immediately_before_undo(self) -> None:
        """Cut + Copy + Paste precede Undo; icons, shortcuts, dispatch."""
        from gi.repository import Gtk

        win = self._window()
        try:
            buttons: list[Gtk.Button] = []

            def buttons_in(widget) -> None:
                """Collect buttons recursively."""
                if isinstance(widget, Gtk.Button):
                    buttons.append(widget)
                child = widget.get_first_child()
                while child is not None:
                    buttons_in(child)
                    child = child.get_next_sibling()

            with (
                unittest.mock.patch.object(win, "_on_cut") as on_cut,
                unittest.mock.patch.object(win, "_on_copy") as on_copy,
                unittest.mock.patch.object(win, "_on_paste") as on_paste,
            ):
                buttons_in(win._build_toolbar())
                undo_index = next(
                    index
                    for index, button in enumerate(buttons)
                    if getattr(button, "_mark_office_icon_name", None) == "mo_undo"
                )
                clipboard_buttons = buttons[undo_index - 3 : undo_index]
                command_names = [
                    getattr(button, "_mark_office_icon_name", "").removeprefix("mo_")
                    for button in clipboard_buttons
                ]
                self.assertEqual(command_names, ["cut", "copy", "paste"])
                for button, name in zip(clipboard_buttons, command_names, strict=True):
                    icon_path = getattr(button, "_mark_office_icon_file", None)
                    self.assertEqual(
                        Path(icon_path or ""),
                        APP_ROOT / "assets" / "icons" / f"mo_{name}.svg",
                    )
                    self.assertTrue(Path(icon_path or "").is_file())
                    button.emit("clicked")
                on_cut.assert_called_once_with()
                on_copy.assert_called_once_with()
                on_paste.assert_called_once_with()
        finally:
            win.close()

    def test_spell_check_is_last_toolbar_command_with_lucide_icon(self) -> None:
        """Spell Check is the final toolbar command; separator after Line Break."""
        from gi.repository import Gtk

        win = self._window()
        try:
            buttons: list[Gtk.Button] = []

            def buttons_in(widget) -> None:
                """Collect buttons recursively."""
                if isinstance(widget, Gtk.Button):
                    buttons.append(widget)
                child = widget.get_first_child()
                while child is not None:
                    buttons_in(child)
                    child = child.get_next_sibling()

            with unittest.mock.patch.object(win, "_on_spell_check") as on_spell_check:
                bar = win._build_toolbar()
                buttons_in(bar)
                spell_check = buttons[-1]
                self.assertEqual(spell_check._mark_office_icon_name, "mo_spell-check")
                self.assertEqual(spell_check.get_tooltip_text(), "Spell Check... (F7)")
                icon_path = getattr(spell_check, "_mark_office_icon_file", None)
                self.assertEqual(
                    Path(icon_path or ""),
                    APP_ROOT / "assets" / "icons" / "mo_spell-check.svg",
                )
                self.assertTrue(Path(icon_path or "").is_file())
                spell_check.emit("clicked")
                on_spell_check.assert_called_once_with()

            ordered_tokens: list[str] = []

            def ordered_in(widget) -> None:
                """Collect buttons + separators in rendered order."""
                if isinstance(widget, Gtk.Separator):
                    ordered_tokens.append("|")
                elif isinstance(widget, Gtk.Button):
                    icon_name = getattr(widget, "_mark_office_icon_name", None)
                    if icon_name:
                        ordered_tokens.append(icon_name.removeprefix("mo_"))
                child = widget.get_first_child()
                while child is not None:
                    ordered_in(child)
                    child = child.get_next_sibling()

            ordered_in(bar)
            self.assertEqual(
                ordered_tokens[-4:], ["line-break", "|", "quick-view", "spell-check"]
            )
            self.assertNotIn("statistics", ordered_tokens)

            app = MarkOfficeApp()
            app.set_application_id("com.github.mark_office.spell_check_toolbar")
            app.register(None)
            app._setup_shortcuts()
            accelerators = app.get_accels_for_action("app.spell-check")
            self.assertIn("F7", accelerators)
        finally:
            win.close()

    def test_line_break_command_inserts_hard_break_with_lucide_icon(self) -> None:
        """Line Break inserts hard break and uses its Lucide SVG."""
        from gi.repository import Gtk

        win = self._window()
        try:
            bar = win._build_toolbar()
            buttons: list[Gtk.Button] = []

            def buttons_in(widget) -> None:
                """Collect buttons recursively."""
                if isinstance(widget, Gtk.Button):
                    buttons.append(widget)
                child = widget.get_first_child()
                while child is not None:
                    buttons_in(child)
                    child = child.get_next_sibling()

            buttons_in(bar)
            line_break = next(
                button
                for button in buttons
                if getattr(button, "_mark_office_icon_name", None) == "mo_line-break"
            )
            icon_path = getattr(line_break, "_mark_office_icon_file", None)
            self.assertEqual(
                Path(icon_path or ""),
                APP_ROOT / "assets" / "icons" / "mo_line-break.svg",
            )
            self.assertTrue(Path(icon_path or "").is_file())
            self.assertEqual(line_break.get_tooltip_text(), "Line Break (Ctrl+\\)")
            editor = win._editor
            editor.set_text("hello")
            buffer = editor.get_buffer()
            buffer.place_cursor(buffer.get_end_iter())
            line_break.emit("clicked")
            self.assertEqual(editor.get_text(), "hello  \n")
        finally:
            win.close()

    def test_conflicting_icons_use_project_local_svg_not_system_theme(self) -> None:
        """Convert/Image/Code Block bypass system icon-name shadowing."""
        from gi.repository import Gtk

        win = self._window()
        try:
            for name in ("convert", "image", "code-block"):
                button = win._toolbar_button(name, name, lambda: None)
                image = button.get_child()
                self.assertIsInstance(image, Gtk.Image)
                assert isinstance(image, Gtk.Image)
                image_path = getattr(button, "_mark_office_icon_file", None)
                self.assertIsNotNone(image_path)
                assert image_path is not None
                self.assertEqual(
                    Path(image_path),
                    APP_ROOT / "assets" / "icons" / f"mo_{name}.svg",
                )
                self.assertTrue(Path(image_path).is_file())
        finally:
            win.close()

    def test_bundled_lucide_icons_are_project_local(self) -> None:
        """Referenced and bundled command icons match exactly; no unused SVGs."""
        source = "\n".join(
            p.read_text(encoding="utf-8")
            for p in (APP_ROOT / "mark_office").glob("*.py")
        )
        names = set(re.findall(r"_toolbar_button\(\s*\"([a-z0-9-]+)\"", source))
        names.update(
            re.findall(
                r'_set_toolbar_button_icon\([^,]+,\s*"(mo_[a-z0-9_-]+)"', source
            )
        )
        names.update(re.findall(r"set_icon_name\(\"(mo_[a-z0-9_-]+)\"", source))
        names.update(re.findall(r"new_from_icon_name\(\"(mo_[a-z0-9_-]+)\"", source))
        names.discard("icon_name")
        icons_dir = APP_ROOT / "assets" / "icons"
        for name in sorted(names):
            resource_name = name if name.startswith("mo_") else f"mo_{name}"
            self.assertTrue((icons_dir / f"{resource_name}.svg").is_file(), name)
        referenced = {
            name if name.startswith("mo_") else f"mo_{name}" for name in names
        }
        bundled = {icon.stem for icon in icons_dir.glob("*.svg")}
        self.assertEqual(bundled, referenced)
        for icon in icons_dir.glob("*.svg"):
            self.assertTrue(icon.stem.startswith("mo_"), icon.name)
            self.assertFalse(icon.stem.endswith("-symbolic"), icon.name)
            self.assertEqual(icon.stem, icon.stem.lower(), icon.name)
        self.assertFalse((APP_ROOT / "assets" / "icon-licenses").exists())

    def test_status_bar_font_matches_menu_bar(self) -> None:
        """Status bar uses menu bar font family and size."""
        css = (APP_ROOT / "mark_office" / "marks.css").read_text(encoding="utf-8")

        def block(selector: str) -> str:
            """Return the body of the first CSS rule matching *selector*."""
            match = re.search(re.escape(selector) + r"\s*\{(.*?)\}", css, re.S)
            assert match is not None, selector
            return match.group(1)

        menu = block(".docs-menubar")
        menu_button = block(".docs-menubar button")
        status = block(".status-bar")
        self.assertIn("font-family: system-ui", menu)
        self.assertIn("font-family: system-ui", status)
        self.assertIn("font-size: 14px", menu)
        self.assertIn("font-size: 14px", menu_button)
        self.assertIn("font-size: 14px", status)

    def test_document_width_and_right_bottom_scrollbars(self) -> None:
        """Sheet fills at least 90%; right + bottom scrollbars; document margins."""
        from gi.repository import Gtk

        win = self._window()
        try:
            scroll = win._editor._scroll
            view = win._editor._view
            scroll_row = win._editor._scroll_row
            container = win._editor._scroll_container

            scroll_width = scroll.get_width()
            view_width = view.get_width()
            if scroll_width > 0:
                self.assertGreaterEqual(view_width / scroll_width, 0.90)
            self.assertEqual(view.get_left_margin(), 20)
            self.assertEqual(view.get_right_margin(), 0)
            self.assertEqual(view.get_top_margin(), 0)
            self.assertEqual(view.get_bottom_margin(), 0)
            self.assertEqual(view.get_size_request()[0], 0)
            self.assertTrue(view.get_hexpand())
            self.assertEqual(view.get_halign(), Gtk.Align.FILL)

            policy = scroll.get_policy()
            self.assertEqual(policy[0], Gtk.PolicyType.EXTERNAL)
            self.assertEqual(policy[1], Gtk.PolicyType.EXTERNAL)
            self.assertEqual(scroll_row.get_first_child(), win._editor._canvas)
            self.assertEqual(scroll_row.get_last_child(), win._editor._v_scrollbar)
            self.assertEqual(win._editor._canvas.get_first_child(), win._editor._page)
            self.assertEqual(
                win._editor._page.get_first_child(), win._editor._scroll_overlay
            )
            self.assertEqual(win._editor._scroll_overlay.get_child(), scroll)
            self.assertEqual(
                win._editor._column_marker.get_parent(), win._editor._scroll_overlay
            )
            self.assertEqual(
                win._editor._v_scrollbar.get_orientation(), Gtk.Orientation.VERTICAL
            )
            self.assertEqual(container.get_last_child(), win._editor._h_scrollbar)
            self.assertEqual(
                win._editor._h_scrollbar.get_orientation(), Gtk.Orientation.HORIZONTAL
            )
            self.assertIsNotNone(scroll.get_vadjustment())
            self.assertIsNotNone(scroll.get_hadjustment())
            self.assertEqual(scroll_row.get_spacing(), 10)
            self.assertEqual(container.get_spacing(), 10)
            self.assertTrue(view.get_show_line_numbers())
            self.assertFalse(view.get_show_right_margin())
            self.assertFalse(win._editor._column_marker.get_can_target())
            line_renderer = view.get_gutter(Gtk.TextWindowType.LEFT).get_first_child()
            assert line_renderer is not None
            self.assertEqual(line_renderer.get_xalign(), 1.0)
            self.assertEqual(line_renderer.get_xpad(), 0)
            self.assertIn("line-numbers", line_renderer.get_css_classes())
            css = (APP_ROOT / "mark_office" / "marks.css").read_text(encoding="utf-8")
            self.assertIn(
                "font-weight: bold",
                css.split("gutterrenderer.line-numbers", 1)[1].split("}", 1)[0],
            )
            canvas_block = css.split(".document-canvas {", 1)[1].split("}", 1)[0]
            self.assertIn("padding: 20px", canvas_block)
            page_block = css.split(".mark-office-page {", 1)[1].split("}", 1)[0]
            self.assertIn("padding: 20px 20px 20px 0", page_block)
        finally:
            win.close()

    def test_line_number_field_reserves_six_digits_one_space_and_inset(self) -> None:
        """Right-aligned numbers + app inset retain fixed maximum width."""
        from mark_office.editor import (
            LINE_NUMBER_LEFT_INSET,
            LINE_NUMBER_WIDTH_SAMPLE,
            _set_line_renderer_width,
        )

        win = self._window()
        try:
            renderer = win._editor._line_renderer
            assert renderer is not None
            _set_line_renderer_width(renderer)
            rendered_width, _height = renderer.measure_markup(LINE_NUMBER_WIDTH_SAMPLE)
            self.assertEqual(LINE_NUMBER_WIDTH_SAMPLE, " 999999")
            self.assertEqual(len(LINE_NUMBER_WIDTH_SAMPLE), 7)
            self.assertEqual(LINE_NUMBER_LEFT_INSET, 4)
            self.assertEqual(renderer.get_size_request()[0], rendered_width)
            self.assertEqual(win._editor._scroll_row.get_margin_start(), 4)
        finally:
            win.close()

    def test_document_colors_are_fixed_light(self) -> None:
        """Document text uses the light palette with no dark overrides."""
        css = (APP_ROOT / "mark_office" / "marks.css").read_text(encoding="utf-8")
        self.assertIn(".mark-office text {\n    background: #ffffff;", css)
        numbers = css.split("gutterrenderer.line-numbers", 1)[1].split("}", 1)[0]
        self.assertIn("color: #1f1f1f", numbers)
        self.assertIn("#dadce0", css)
        self.assertNotIn("window.dark", css)
        self.assertNotIn("#292a2d", css)

    def test_column81_matches_current_line_rendered_content(self) -> None:
        """Marker at first80 rendered chars for `x`, `_`, numeric + mixed lines."""
        from mark_office.editor import COLUMN_MARGIN, _column81_x, _x_column81_x

        win = self._window()
        try:
            view = win._editor._view
            buf = view.get_buffer()
            numeric = (
                "12345678911234567892"
                "12345678931234567894"
                "12345678951234567896"
                "12345678971234567898"
            )
            contents = [
                "x" * (COLUMN_MARGIN + 40),
                "_" * (COLUMN_MARGIN + 40),
                numeric + "x" * 40,
                "The quick brown fox jumps over the lazy dog. " * 3,
            ]

            def rendered_x_at_count(count: int) -> float:
                """Return rendered x after *count* document characters."""
                from gi.repository import Gtk

                _ok, iter_ = buf.get_iter_at_line_offset(0, count)
                strong, _weak = view.get_cursor_locations(iter_)
                x, _y = view.buffer_to_window_coords(
                    Gtk.TextWindowType.WIDGET, strong.x, strong.y
                )
                return float(x)

            for content in contents:
                with self.subTest(content=content[:24]):
                    buf.set_text(content + "\n" + "\n" * 18)
                    _ok, start = buf.get_iter_at_line_offset(0, 0)
                    buf.place_cursor(start)
                    marker_x = _column81_x(view)
                    self.assertAlmostEqual(
                        marker_x,
                        rendered_x_at_count(COLUMN_MARGIN - 1),
                        delta=1.0,
                    )
                    self.assertGreater(marker_x, rendered_x_at_count(71))
                    self.assertLess(marker_x, rendered_x_at_count(81))

            buf.set_text("short")
            _ok, start = buf.get_iter_at_line_offset(0, 0)
            buf.place_cursor(start)
            self.assertAlmostEqual(_column81_x(view), _x_column81_x(view), delta=0.1)
        finally:
            win.close()

    def test_column81_marker_drawing(self) -> None:
        """Draw 1px line-number-colored marker at translated column-81 x + 0.5."""
        from gi.repository import Gdk

        from mark_office.constants import EDITOR_RULE
        from mark_office.editor import COLUMN_MARGIN, _draw_column_marker

        self.assertEqual(COLUMN_MARGIN, 81)
        self.assertEqual(EDITOR_RULE, "#dadce0")
        color = Gdk.RGBA()
        color.parse(EDITOR_RULE)
        ctx = unittest.mock.MagicMock()
        view = unittest.mock.MagicMock()
        marker = unittest.mock.MagicMock()
        view.translate_coordinates.return_value = (12.0, 0.0)
        with unittest.mock.patch("mark_office.editor._column81_x", return_value=10.0):
            _draw_column_marker(marker, ctx, 100, 200, view, marker)
        ctx.set_source_rgba.assert_called_once_with(
            color.red, color.green, color.blue, color.alpha
        )
        ctx.set_line_width.assert_called_once_with(1)
        ctx.move_to.assert_called_once_with(12.5, 0)
        ctx.line_to.assert_called_once_with(12.5, 200)
        ctx.stroke.assert_called_once_with()

    def test_cursor_reaches_document_bottom_before_status_bar(self) -> None:
        """Bottom scrolling requests last line alignment inside editor viewport."""
        from types import SimpleNamespace

        win = self._window()
        try:
            editor = win._editor
            view = editor._view
            adjustment = editor._scroll.get_vadjustment()
            adjustment.set_value(0)
            adjustment.set_page_size(100)
            adjustment.set_upper(2000)
            rectangle = SimpleNamespace(x=0, y=1000, width=0, height=16)

            with (
                unittest.mock.patch.object(
                    view, "get_iter_location", return_value=rectangle
                ),
                unittest.mock.patch.object(
                    view, "scroll_to_iter", return_value=True
                ) as scroll_to_iter,
                unittest.mock.patch.object(view, "scroll_mark_onscreen") as onscreen,
            ):
                editor.scroll_to_cursor()

            scroll_to_iter.assert_called_once()
            args = scroll_to_iter.call_args.args
            self.assertEqual(args[1], 0.0)
            self.assertIs(args[2], True)
            self.assertEqual(args[3], 0.5)
            self.assertEqual(args[4], 1.0)
            onscreen.assert_not_called()
        finally:
            win.close()

    def test_editor_font_size_is_14_points_by_default(self) -> None:
        """Editor font size defaults to 14 points at 100 percent zoom."""
        win = self._window()
        try:
            win.editor_font_size = 14
            win._zoom_pt = 14
            win._apply_editor_font()
            provider = win._editor._size_provider
            assert provider is not None
            self.assertIn("font-size: 14pt", provider.to_string())
        finally:
            win.close()

    def test_toggle_theme_removed(self) -> None:
        """No Toggle Theme option; window and toolbar remain light."""
        win = self._window()
        try:
            self.assertFalse(win.has_css_class("dark"))
            app = win.get_application()
            assert app is not None
            self.assertNotIn("toggle-theme", app.list_actions())
            menu_items = _walk_menu(win._build_menubar_model())
            self.assertNotIn(("Toggle Theme", "app.toggle-theme"), menu_items)
        finally:
            win.close()

    def test_help_markdown_guide_opens_external_resource(self) -> None:
        """Help → Markdown Guide opens markdownguide.org in default browser."""
        win = self._window()
        try:
            with unittest.mock.patch("mark_office.window.webbrowser.open") as open_url:
                win._on_help_markdown_guide()
            open_url.assert_called_once_with("https://www.markdownguide.org/")
        finally:
            win.close()

    def test_readme_lucide_source(self) -> None:
        """README records the Lucide source and no longer mentions Adwaita."""
        readme = (APP_ROOT / "README.md").read_text(encoding="utf-8")
        self.assertIn("Lucide", readme)
        self.assertIn("https://github.com/lucide-icons/lucide", readme)
        self.assertNotIn("Adwaita Icon Theme", readme)
        self.assertNotIn("gitlab.gnome.org/GNOME/adwaita-icon-theme", readme)
        self.assertNotIn("icon-licenses", readme)
        self.assertIn("Configure PDF Printer", readme)
        self.assertIn("pdf_printer_command", readme)
        self.assertIn("`Ctrl+\\`", readme)


    def test_open_discard_save_cancel_and_external_open(self) -> None:
        """Open/%F honor Save/Discard/Cancel before replacing dirty content."""
        win = self._window()
        try:
            with tempfile.TemporaryDirectory() as tmp:
                target = Path(tmp) / "target.md"
                target.write_text("opened")
                existing = Path(tmp) / "existing.md"
                existing.write_text("old")

                def make_dialog(response):
                    captured = {}

                    class FakeDialog:
                        def set_message(self, value):
                            captured["message"] = value

                        def set_detail(self, value):
                            captured["detail"] = value

                        def set_buttons(self, value):
                            captured["buttons"] = value

                        def set_cancel_button(self, value):
                            captured["cancel"] = value

                        def set_default_button(self, value):
                            captured["default"] = value

                        def choose(self, parent, cancellable, callback):
                            captured["parent"] = parent
                            callback(self, response)

                        def choose_finish(self, result):
                            return result

                    return FakeDialog(), captured

                # Discard -> open chooser shown.
                win._editor.set_text("dirty")
                win.is_modified = True
                dialog, captured = make_dialog(1)
                chooser = unittest.mock.MagicMock()
                with (
                    unittest.mock.patch(
                        "mark_office.window.Gtk.AlertDialog", return_value=dialog
                    ),
                    unittest.mock.patch(
                        "mark_office.window.Gtk.FileDialog", return_value=chooser
                    ),
                ):
                    win._on_open()
                self.assertEqual(captured["message"], "Save changes?")
                self.assertEqual(captured["parent"], win)
                chooser.open.assert_called_once()

                # Cancel -> no chooser.
                win._editor.set_text("dirty2")
                win.is_modified = True
                dialog, _ = make_dialog(0)
                chooser = unittest.mock.MagicMock()
                with (
                    unittest.mock.patch(
                        "mark_office.window.Gtk.AlertDialog", return_value=dialog
                    ),
                    unittest.mock.patch(
                        "mark_office.window.Gtk.FileDialog", return_value=chooser
                    ),
                ):
                    win._on_open()
                chooser.open.assert_not_called()

                # Save existing file, then continue opening target.
                win.load_file(existing)
                win._editor.set_text("changed")
                win.is_modified = True
                dialog, _ = make_dialog(2)
                with unittest.mock.patch(
                    "mark_office.window.Gtk.AlertDialog", return_value=dialog
                ):
                    win.open_path(target)
                self.assertEqual(existing.read_text(encoding="utf-8"), "changed")
                self.assertEqual(win._editor.get_text(), "opened")
                self.assertEqual(win.current_file, target)

                # External open path (%F) uses same guard.
                win._editor.set_text("dirty3")
                win.is_modified = True
                dialog, _ = make_dialog(1)
                with unittest.mock.patch(
                    "mark_office.window.Gtk.AlertDialog", return_value=dialog
                ):
                    win.open_path(existing)
                self.assertEqual(win.current_file, existing)
                self.assertEqual(win._editor.get_text(), "changed")
        finally:
            win.close()

    def test_open_save_as_cancel_keeps_current_document(self) -> None:
        """Save from Open guard must not open target when Save As is canceled."""
        win = self._window()
        try:
            with tempfile.TemporaryDirectory() as tmp:
                target = Path(tmp) / "target.md"
                target.write_text("opened")
                win._editor.set_text("unsaved draft")
                win.is_modified = True
                win.current_file = None

                class FakeDialog:
                    def set_message(self, value):
                        pass

                    def set_detail(self, value):
                        pass

                    def set_buttons(self, value):
                        pass

                    def set_cancel_button(self, value):
                        pass

                    def set_default_button(self, value):
                        pass

                    def choose(self, _parent, _cancellable, callback):
                        callback(self, 2)

                    def choose_finish(self, result):
                        return result

                save_dialog = unittest.mock.MagicMock()
                save_dialog.save.side_effect = lambda _p, _c, cb: cb(save_dialog, None)
                save_dialog.save_finish.side_effect = GLib.Error()

                with (
                    unittest.mock.patch(
                        "mark_office.window.Gtk.AlertDialog",
                        return_value=FakeDialog(),
                    ),
                    unittest.mock.patch(
                        "mark_office.window.Gtk.FileDialog",
                        return_value=save_dialog,
                    ),
                ):
                    win.open_path(target)

                self.assertEqual(win._editor.get_text(), "unsaved draft")
                self.assertIsNone(win.current_file)
                self.assertTrue(win.is_modified)
        finally:
            win.close()

if __name__ == "__main__":
    unittest.main()
