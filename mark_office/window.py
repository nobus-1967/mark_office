"""Main application window (GTK4).

Builds the menubar and hamburger menus, hosts the editor and the status bar,
handles all document lifecycle (new/open/reopen/save/convert/quick view),
edit and formatting operations, font and settings persistence, the
table-of-contents generator, and the quick-view windows.
"""

from __future__ import annotations

import contextlib
import re
import sys
import webbrowser
from pathlib import Path

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
gi.require_version("GtkSource", "5")
gi.require_version("PangoCairo", "1.0")
gi.require_version("WebKit", "6.0")

from gi.repository import Gdk, Gio, GLib, Gtk, GtkSource, Pango, PangoCairo, WebKit

from mark_office.constants import (
    APP_NAME,
    CONVERT_FORMATS,
    EDITOR_FONT_STACK,
    EMOJIS,
    LANGUAGE_CODES,
    LANGUAGE_TAGS,
    RELEASE,
    SPECIAL_SIGNS,
    VERSION,
)
from mark_office.dialogs import (
    AboutDialog,
    ChoiceDialog,
    DateTimeDialog,
    DefinitionListDialog,
    FindDialog,
    FootnoteDialog,
    FuriganaDialog,
    HeaderLinkDialog,
    OrderedListDialog,
    PDFPrinterDialog,
    ReplaceDialog,
    TableAlignDialog,
    TableDialog,
    TableRowDialog,
    TOCDialog,
    TodoListDialog,
    YAMLFrontMatterDialog,
    ask_string,
    show_message,
)
from mark_office.editor import (
    EDITOR_LEFT_MARGIN,
    LINE_NUMBER_LEFT_INSET,
    LINE_NUMBER_WIDTH_SAMPLE,
    Editor,
)
from mark_office.helpers import (
    add_heading_ids,
    add_toc,
    cleanup_temp_html,
    cleanup_temp_md,
    clear_pending_text,
    ensure_cache_dir,
    load_font,
    load_window_size,
    md_to_html,
    regenerate_toc,
    remove_toc,
    resource_path,
    save_font,
    save_temp_html,
    save_temp_md,
    save_window_size,
)
from mark_office.markdown_to_txt import _format_table_block, markdown_to_txt
from mark_office.pdf_printer import (
    CONFIGURE_HINT,
    detect_pdf_printers,
    find_pdf_printer,
    first_installed_pdf_printer,
    load_pdf_printer,
    md_to_pdf,
    pdf_printer_install_hint,
    pdf_printer_title,
    resolve_pdf_printer,
    save_pdf_printer,
)
from mark_office.viewer import QuickViewWindow


def _strip_heading_marker(text: str) -> str:
    """Remove a leading Markdown heading marker (``#`` run) from *text*."""
    return re.sub(r"^#{1,6}\s*", "", text)


_TABLE_ALIGN_RE = re.compile(r"^:?--+:?$")

ZOOM_MIN_PT = 8
ZOOM_MAX_PT = 24
ZOOM_DEFAULT_PT = 14
ZOOM_STEP_PT = 1

WINDOW_DEFAULT_WIDTH = 1100
WINDOW_DEFAULT_HEIGHT = 700
WINDOW_MIN_HEIGHT = 400

TOOLBAR_SPACING = 2

WINDOW_TEXT_COLUMNS = 90
WINDOW_DEFAULT_FONT_SIZE = 14
WINDOW_PAGE_RIGHT_PADDING = 20
WINDOW_SCROLLBAR_WIDTH = 15
WINDOW_FALLBACK_CHAR_WIDTH = 11
WINDOW_FALLBACK_GUTTER_WIDTH = 77


def _first_font_family(family: str) -> str:
    """Return the first concrete family of a saved CSS font stack."""
    for part in family.split(","):
        name = part.strip().strip('"').strip("'")
        if name:
            return name
    return "monospace"


def _pango_pixel_width(text: str, size: int) -> int:
    """Return the width of *text* in the standard monospace font, in pixels."""
    try:
        context = Pango.Context.new()
        context.set_font_map(PangoCairo.font_map_get_default())
        layout = Pango.Layout.new(context)
        description = Pango.FontDescription.new()
        description.set_family(_first_font_family(EDITOR_FONT_STACK))
        description.set_size(size * Pango.SCALE)
        layout.set_font_description(description)
        layout.set_text(text, -1)
        return int(layout.get_pixel_size()[0])
    except Exception:
        return 0


def _window_minimum_width() -> int:
    """Return the fixed minimum width that fits 90 editor columns."""
    text_width = _pango_pixel_width(
        "0" * WINDOW_TEXT_COLUMNS, WINDOW_DEFAULT_FONT_SIZE
    )
    if text_width <= 0:
        text_width = WINDOW_TEXT_COLUMNS * WINDOW_FALLBACK_CHAR_WIDTH
    gutter_width = _pango_pixel_width(
        LINE_NUMBER_WIDTH_SAMPLE, WINDOW_DEFAULT_FONT_SIZE
    )
    if gutter_width <= 0:
        gutter_width = WINDOW_FALLBACK_GUTTER_WIDTH
    return (
        text_width
        + gutter_width
        + LINE_NUMBER_LEFT_INSET
        + EDITOR_LEFT_MARGIN
        + WINDOW_PAGE_RIGHT_PADDING
        + WINDOW_SCROLLBAR_WIDTH
    )


WINDOW_MIN_WIDTH = _window_minimum_width()


def _clamp_dimension(value: int, minimum: int, maximum: int | None = None) -> int:
    """Clamp *value* to minimum + optional maximum."""
    clamped = max(minimum, value)
    if maximum is not None and maximum > 0:
        upper = maximum
        lower = min(minimum, upper)
        clamped = max(lower, min(clamped, upper))
    return clamped


def _restored_window_size() -> tuple[int, int]:
    """Return saved last size clamped to valid + monitor bounds."""
    width, height = load_window_size(WINDOW_DEFAULT_WIDTH, WINDOW_DEFAULT_HEIGHT)
    max_width: int | None = None
    max_height: int | None = None
    display = Gdk.Display.get_default()
    if display is not None:
        monitors = display.get_monitors()
        if monitors is not None and monitors.get_n_items() > 0:
            monitor = monitors.get_item(0)
            if monitor is not None:
                geometry = monitor.get_geometry()
                max_width = geometry.width
                max_height = geometry.height
    return (
        _clamp_dimension(width, WINDOW_MIN_WIDTH, max_width),
        _clamp_dimension(height, WINDOW_MIN_HEIGHT, max_height),
    )


def _strip_list_marker(text: str) -> str:
    """Remove a leading ordered/unordered/todo/quote list marker from *text*."""
    return re.sub(r"^(\* \[[ xX]\]\s*|(\d+\.|\*|-|>)\s*)", "", text)


def _make_filter_store(*filters: Gtk.FileFilter) -> Gio.ListStore:
    """Return a ListStore of the given file filters."""
    store = Gio.ListStore.new(Gtk.FileFilter)
    for f in filters:
        store.append(f)
    return store


class _ToolbarLayoutManager(Gtk.LayoutManager):
    """Box layout that reports no horizontal minimum to the window.

    A normal ``GtkBox`` propagates the minimum width of all its buttons,
    which kept the window wider than the fixed 90-column minimum.  Overflow
    already hides trailing groups, so the toolbar itself must not constrain
    the window width; the delegate still performs the real layout.
    """

    def __init__(
        self,
        orientation: Gtk.Orientation,
        spacing: int,
        on_allocate=None,
    ) -> None:
        """Wrap a normal box layout with a zero horizontal minimum."""
        super().__init__()
        self._delegate = Gtk.BoxLayout()
        self._delegate.set_orientation(orientation)
        self._delegate.set_spacing(spacing)
        self._on_allocate = on_allocate

    def do_measure(self, widget, orientation, for_size):
        """Return a zero minimum horizontally; keep natural metrics intact."""
        minimum, natural, min_baseline, nat_baseline = self._delegate.measure(
            widget, orientation, for_size
        )
        if orientation == Gtk.Orientation.HORIZONTAL:
            return 0, natural, min_baseline, nat_baseline
        return minimum, natural, min_baseline, nat_baseline

    def do_allocate(self, widget, width, height, baseline):
        """Lay out visible toolbar children with the wrapped box layout."""
        self._delegate.allocate(widget, width, height, baseline)
        if self._on_allocate is not None and width > 0:
            GLib.idle_add(self._on_allocate, width)


def conversion_settings(choice: str) -> tuple[str, str]:
    """Map a Convert... format choice to ``(extension, page_layout)``."""
    if choice.startswith("HTML5"):
        ext = ".html"
    elif choice.startswith("Plain"):
        ext = ".txt"
    else:
        ext = ".pdf"
    page_layout = "landscape" if "landscape" in choice else "portrait"
    return ext, page_layout


def _write_export(
    ext: str, content: str, path: Path, source_file: Path | None, page_layout: str
) -> None:
    """Write Markdown *content* to *path* in the requested export format."""
    if ext == ".html":
        path.write_text(md_to_html(content, page_layout=page_layout), encoding="utf-8")
    elif ext == ".txt":
        path.write_text(markdown_to_txt(content), encoding="utf-8")
    else:
        md_to_pdf(content, str(path), source_file=source_file, page_layout=page_layout)


def _make_md_filters() -> Gio.ListStore:
    """Return a ListStore of file filters (Markdown docs and all files)."""
    md_filter = Gtk.FileFilter()
    md_filter.set_name("Markdown files")
    md_filter.add_pattern("*.md")
    md_filter.add_pattern("*.markdown")
    all_filter = Gtk.FileFilter()
    all_filter.set_name("All files")
    all_filter.add_pattern("*")
    return _make_filter_store(md_filter, all_filter)


def _file_signature(path: Path) -> tuple[int, int]:
    """Return the modification time and size used to detect disk changes."""
    stat = path.stat()
    return stat.st_mtime_ns, stat.st_size


def _is_monospace_font(item: object) -> bool:
    """Accept only monospace Pango families/faces in the font dialog."""
    if isinstance(item, Pango.FontFamily):
        family = item
    elif isinstance(item, Pango.FontFace):
        family = item.get_family()
    else:
        return True
    return bool(family.is_monospace())


class MarkOfficeWindow(Gtk.ApplicationWindow):
    """The main Mark Office application window."""

    def __init__(self, **kwargs) -> None:
        """Initialize the main editor window with saved settings."""
        super().__init__(**kwargs)
        self.set_title(APP_NAME)
        width, height = _restored_window_size()
        self.set_default_size(width, height)
        self.set_size_request(WINDOW_MIN_WIDTH, WINDOW_MIN_HEIGHT)

        self._editor_font_family, self.editor_font_size = load_font()
        self._zoom_pt = max(ZOOM_MIN_PT, min(ZOOM_MAX_PT, self.editor_font_size))
        self.current_file: Path | None = None
        self.is_modified = False
        self._idle_update_pending = False
        self._quick_view_windows: list[QuickViewWindow] = []
        self._file_signature: tuple[int, int] | None = None
        self._external_check_id: int | None = None

        self._build_ui()
        self._restore_pending_text()
        self._update_title()
        self.connect("close-request", self._on_close_request)
        self.connect("map", self._on_window_mapped)

    def _build_ui(self) -> None:
        """Assemble Google-Docs-style layout: header, menus, toolbar, page, status.

        Commands exposed in menus and on the toolbar use the editor actions
        registered by the application; keyboard shortcuts are unchanged.
        """
        header = Gtk.HeaderBar()
        header.add_css_class("docs-header")

        logo = Gtk.Image.new_from_icon_name("mo_app-logo")
        logo.add_css_class("doc-logo")
        header.pack_start(logo)

        title_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        title_box.set_valign(Gtk.Align.CENTER)
        self._doc_title = Gtk.Label(label=f"{APP_NAME} - Untitled document")
        self._doc_title.add_css_class("doc-title")
        self._doc_title.set_xalign(0.0)
        title_box.append(self._doc_title)
        header.set_title_widget(title_box)

        menu_model = self._build_menu_model()
        menu_btn = Gtk.MenuButton()
        menu_btn.set_menu_model(menu_model)
        menu_btn.set_icon_name("mo_menu")
        menu_btn.set_tooltip_text("Menu")
        header.pack_end(menu_btn)
        self.set_titlebar(header)

        vbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        vbox.set_vexpand(True)
        vbox.set_hexpand(True)

        menubar_model = self._build_menubar_model()
        self._menubar = Gtk.PopoverMenuBar.new_from_model(menubar_model)
        self._menubar.set_hexpand(True)
        self._menubar.add_css_class("docs-menubar")
        vbox.append(self._menubar)

        self._toolbar = self._build_toolbar()
        toolbar_scroll = Gtk.ScrolledWindow()
        toolbar_scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.NEVER)
        toolbar_scroll.set_min_content_width(0)
        toolbar_scroll.set_propagate_natural_width(False)
        toolbar_scroll.set_propagate_natural_height(True)
        toolbar_scroll.set_hexpand(True)
        toolbar_scroll.set_child(self._toolbar)
        self._toolbar_container = toolbar_scroll
        toolbar_scroll.connect("notify::width", self._on_toolbar_width_changed)
        vbox.append(toolbar_scroll)

        self._editor = Editor()
        self._editor.set_vexpand(True)
        self._editor.set_hexpand(True)
        vbox.append(self._editor)

        self._status_label = Gtk.Label(label="Ln 1, Col 1")
        self._status_label.set_xalign(1.0)
        self._status_label.set_margin_start(12)
        self._status_label.set_margin_end(12)
        self._status_label.set_margin_top(4)
        self._status_label.set_margin_bottom(4)
        self._status_label.add_css_class("status-bar")
        vbox.append(self._status_label)

        self.set_child(vbox)

        self._editor.set_font_family(self._editor_font_family)
        self._apply_editor_font()

        self._apply_light_theme()

        buf = self._editor.get_buffer()
        buf.connect("modified-changed", self._on_editor_modified)
        buf.connect("changed", self._on_editor_changed)
        buf.connect("cursor-moved", self._on_cursor_moved)

    def _set_toolbar_button_icon(self, button: Gtk.Button, icon_name: str) -> None:
        """Assign a bundled Lucide SVG (or a themed icon) to a toolbar button."""
        resource_name = (
            icon_name if icon_name.startswith("mo_") else f"mo_{icon_name}"
        )
        icon_file = (
            Path(__file__).resolve().parent.parent
            / "assets"
            / "icons"
            / f"{resource_name}.svg"
        )
        if icon_file.is_file():
            image = Gtk.Image.new_from_file(str(icon_file))
            image.set_pixel_size(16)
            button.set_child(image)
        else:
            button.set_icon_name(resource_name)
        button._mark_office_icon_name = resource_name
        button._mark_office_icon_file = str(icon_file) if icon_file.is_file() else ""

    def _toolbar_button(self, icon_name: str, tooltip: str, callback) -> Gtk.Button:
        """Create a flat icon button whose command can move into overflow."""
        btn = Gtk.Button()
        btn._mark_office_callback = callback
        btn._mark_office_tooltip = tooltip
        btn._mark_office_original_icon = icon_name
        btn._mark_office_overflow_open = False
        self._set_toolbar_button_icon(btn, icon_name)
        btn.set_tooltip_text(tooltip)
        btn.add_css_class("flat")
        btn.connect("clicked", self._on_toolbar_button_clicked)
        return btn

    def _on_toolbar_button_clicked(self, button: Gtk.Button) -> None:
        """Run a toolbar command or show hidden commands for the chevron."""
        if getattr(button, "_mark_office_overflow_open", False):
            self._show_toolbar_overflow_menu(button)
            return
        self._activate_toolbar_button(button)

    def _activate_toolbar_button(self, button: Gtk.Button) -> None:
        """Invoke the callback originally attached to a toolbar button."""
        callback = getattr(button, "_mark_office_callback", None)
        if callback is not None:
            callback()

    def _on_window_mapped(self, _window) -> None:
        """Apply toolbar overflow once the window has a real allocation."""
        self._on_toolbar_width_changed()

    def _queue_toolbar_overflow(self, width: int) -> None:
        """Coalesce toolbar allocation updates into one idle overflow pass."""
        if width == getattr(self, "_last_toolbar_width", 0):
            return
        self._pending_toolbar_width = width
        if self._toolbar_overflow_pending:
            return
        self._toolbar_overflow_pending = True
        GLib.idle_add(self._flush_toolbar_overflow)

    def _flush_toolbar_overflow(self) -> bool:
        """Apply the latest toolbar allocation width and clear the pending flag."""
        self._toolbar_overflow_pending = False
        self._last_toolbar_width = self._pending_toolbar_width
        self._on_toolbar_width_changed(self._pending_toolbar_width)
        return False

    def _on_toolbar_width_changed(self, *_args) -> None:
        """Recompute visible toolbar groups from the available width."""
        if getattr(self, "_toolbar_applying", False):
            return
        available = (
            _args[0]
            if _args and isinstance(_args[0], int)
            else getattr(self, "_toolbar_container", self._toolbar).get_width()
        )
        if available > 0:
            self._apply_toolbar_overflow(available)

    def _toolbar_group_width(self, index: int, visible_buttons: int) -> int:
        """Return natural width of the first *visible_buttons* of a group."""
        if visible_buttons <= 0:
            return 0
        buttons = self._toolbar_groups[index]
        width = sum(
            getattr(button, "_mark_office_toolbar_width", 0)
            for button in buttons[:visible_buttons]
        )
        width += max(0, visible_buttons - 1)
        return width + getattr(
            self._toolbar_group_boxes[index], "_mark_office_extra_width", 0
        )

    def _toolbar_width_with_hidden(self, hidden: int) -> int:
        """Return toolbar width with the last *hidden* buttons hidden."""
        if hidden <= 0:
            return getattr(self, "_toolbar_full_width", 0)
        visible = [len(group) for group in self._toolbar_groups]
        remaining = hidden
        for index in range(len(visible) - 1, -1, -1):
            take = min(remaining, visible[index])
            visible[index] -= take
            remaining -= take
        width = getattr(self, "_toolbar_padding_width", 0)
        children = 0
        for index, count in enumerate(visible):
            if count:
                width += self._toolbar_group_width(index, count)
                children += 1
            if index < len(visible) - 1 and count and visible[index + 1]:
                width += getattr(
                    self._toolbar_separators[index], "_mark_office_toolbar_width", 0
                )
                children += 1
        if children > 1:
            width += TOOLBAR_SPACING * (children - 1)
        return width

    def _clear_toolbar_chevron(self) -> None:
        """Restore the icon and tooltip of the previous overflow button."""
        button = self._toolbar_chevron_button
        if button is None:
            return
        button._mark_office_overflow_open = False
        self._set_toolbar_button_icon(button, str(button._mark_office_original_icon))
        button.set_tooltip_text(str(button._mark_office_tooltip))
        self._toolbar_chevron_button = None

    def _hidden_toolbar_commands(
        self, buttons: list[Gtk.Button]
    ) -> list[tuple[Gtk.Button, str]]:
        """Return ``(button, label)`` pairs for buttons hidden by overflow."""
        return [
            (button, str(button._mark_office_tooltip).split(" (")[0].rstrip("."))
            for button in buttons
        ]

    def _mark_toolbar_chevron(self, button: Gtk.Button) -> None:
        """Turn the rightmost visible button into the hidden-commands chevron."""
        button._mark_office_overflow_open = True
        self._set_toolbar_button_icon(button, "mo_hide-icons")
        button.set_tooltip_text("More Commands")
        self._toolbar_chevron_button = button

    def _apply_toolbar_overflow(self, available_width: int) -> None:
        """Take buttons off the right edge until the toolbar fits; restore them back."""
        buttons = self._toolbar_buttons
        if not buttons:
            return
        self._toolbar_applying = True
        try:
            hidden_count = 0
            maximum = len(buttons) - 1
            while (
                hidden_count < maximum
                and self._toolbar_width_with_hidden(hidden_count) > available_width
            ):
                hidden_count += 1
            hidden_buttons = buttons[-hidden_count:] if hidden_count else []
            hidden_ids = {id(button) for button in hidden_buttons}
            for button in buttons:
                button.set_visible(id(button) not in hidden_ids)
            for index, group in enumerate(self._toolbar_groups):
                self._toolbar_group_boxes[index].set_visible(
                    any(button.get_visible() for button in group)
                )
            for index, separator in enumerate(self._toolbar_separators):
                separator.set_visible(
                    any(button.get_visible() for button in self._toolbar_groups[index])
                    and any(
                        button.get_visible()
                        for button in self._toolbar_groups[index + 1]
                    )
                )
            if not hidden_buttons:
                self._clear_toolbar_chevron()
                self._toolbar_hidden = []
                return
            chevron = buttons[len(buttons) - hidden_count - 1]
            if self._toolbar_chevron_button is not chevron:
                self._clear_toolbar_chevron()
                self._mark_toolbar_chevron(chevron)
            self._toolbar_hidden = self._hidden_toolbar_commands(
                [chevron, *hidden_buttons]
            )
        finally:
            self._toolbar_applying = False

    def _toolbar_command_image(self, button: Gtk.Button) -> Gtk.Image:
        """Return the original icon image for a toolbar command button."""
        icon_name = str(getattr(button, "_mark_office_original_icon", ""))
        resource_name = f"mo_{icon_name}"
        icon_file = (
            Path(__file__).resolve().parent.parent
            / "assets"
            / "icons"
            / f"{resource_name}.svg"
        )
        if icon_file.is_file():
            image = Gtk.Image.new_from_file(str(icon_file))
        else:
            image = Gtk.Image.new_from_icon_name(resource_name)
        image.set_pixel_size(16)
        return image

    def _show_toolbar_overflow_menu(self, button: Gtk.Button) -> None:
        """Open a popover with the toolbar commands hidden by lack of width."""
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        popover = Gtk.Popover()
        popover.set_child(box)
        popover.set_has_arrow(True)
        popover.set_autohide(True)
        popover.set_parent(button)
        popover.connect("closed", self._on_toolbar_popover_closed)
        for target, label in self._toolbar_hidden:
            item = Gtk.Button()
            item.set_child(self._toolbar_command_image(target))
            item.add_css_class("flat")
            item.set_halign(Gtk.Align.CENTER)
            item.set_has_frame(False)
            item.set_tooltip_text(str(getattr(target, "_mark_office_tooltip", label)))
            item.connect(
                "clicked",
                lambda _btn, target=target, popover=popover: (
                    popover.popdown(),
                    self._activate_toolbar_button(target),
                ),
            )
            box.append(item)
        popover.popup()

    def _on_toolbar_popover_closed(self, popover: Gtk.Popover) -> None:
        """Detach an overflow popover once it has closed."""
        popover.unparent()

    def _build_toolbar(self) -> Gtk.Widget:
        """Build the redesigned toolbar using the bundled Lucide icon set."""
        bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=2)
        bar.add_css_class("docs-toolbar")
        bar.set_hexpand(True)
        bar.set_overflow(Gtk.Overflow.HIDDEN)
        bar.set_size_request(0, -1)

        self._toolbar_groups: list[list[Gtk.Button]] = []
        self._toolbar_group_boxes: list[Gtk.Box] = []
        self._toolbar_buttons: list[Gtk.Button] = []
        self._toolbar_separators: list[Gtk.Separator] = []
        self._toolbar_chevron_button: Gtk.Button | None = None
        self._toolbar_hidden: list[tuple[Gtk.Button, str]] = []
        self._toolbar_applying = False
        self._pending_toolbar_width = 0
        self._toolbar_overflow_pending = False
        self._last_toolbar_width = 0
        bar.set_layout_manager(
            _ToolbarLayoutManager(
                Gtk.Orientation.HORIZONTAL, 2, self._queue_toolbar_overflow
            )
        )

        def sep() -> Gtk.Separator:
            """Vertical toolbar separator."""
            separator = Gtk.Separator(orientation=Gtk.Orientation.VERTICAL)
            self._toolbar_separators.append(separator)
            return separator

        def group(*buttons: Gtk.Button) -> Gtk.Box:
            """Group of toolbar buttons."""
            box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=1)
            box.add_css_class("toolbar-group")
            for btn in buttons:
                box.append(btn)
            self._toolbar_groups.append(list(buttons))
            self._toolbar_group_boxes.append(box)
            self._toolbar_buttons.extend(buttons)
            return box

        bar.append(
            group(
                self._toolbar_button("new-file", "New File (Ctrl+N)", self._on_new),
                self._toolbar_button("open", "Open... (Ctrl+O)", self._on_open),
                self._toolbar_button("save", "Save (Ctrl+S)", self._on_save),
                self._toolbar_button(
                    "save-as", "Save As... (Ctrl+Shift+S)", self._on_save_as
                ),
                self._toolbar_button(
                    "convert", "Convert... (Ctrl+E)", self._on_convert
                ),
            )
        )
        bar.append(sep())

        bar.append(
            group(
                self._toolbar_button("cut", "Cut (Ctrl+X)", self._on_cut),
                self._toolbar_button("copy", "Copy (Ctrl+C)", self._on_copy),
                self._toolbar_button("paste", "Paste (Ctrl+V)", self._on_paste),
                self._toolbar_button("undo", "Undo (Ctrl+Z)", self._on_undo),
                self._toolbar_button("redo", "Redo (Ctrl+Shift+Z)", self._on_redo),
                self._toolbar_button("find", "Find... (Ctrl+F)", self._on_find),
                self._toolbar_button(
                    "replace", "Replace... (Ctrl+R)", self._on_replace
                ),
            )
        )
        bar.append(sep())

        bar.append(
            group(
                self._toolbar_button("bold", "Bold (Ctrl+B)", self._on_bold),
                self._toolbar_button("italic", "Italic (Ctrl+I)", self._on_italic),
                self._toolbar_button(
                    "inline-code", "Inline Code (Ctrl+K)", self._on_inline_code
                ),
            )
        )
        bar.append(sep())

        bar.append(
            group(
                self._toolbar_button(
                    "hyperlink", "Hyperlink... (Ctrl+L)", self._on_hyperlink
                ),
                self._toolbar_button(
                    "image", "Image... (Ctrl+Shift+I)", self._on_image
                ),
                self._toolbar_button("table", "Table... (Ctrl+T)", self._on_table),
                self._toolbar_button(
                    "horizontal-rule",
                    "Horizontal Rule (Ctrl+_)",
                    self._on_horizontal_rule,
                ),
            )
        )
        bar.append(sep())

        bar.append(
            group(
                self._toolbar_button(
                    "heading-1", "H1 (Alt+Ctrl+1)", lambda: self._on_heading(1)
                ),
                self._toolbar_button(
                    "heading-2", "H2 (Alt+Ctrl+2)", lambda: self._on_heading(2)
                ),
                self._toolbar_button(
                    "heading-3", "H3 (Alt+Ctrl+3)", lambda: self._on_heading(3)
                ),
                self._toolbar_button(
                    "ordered-list", "Ordered List (Ctrl+G)", self._on_ordered_list
                ),
                self._toolbar_button(
                    "unordered-list",
                    "Unordered List... (Ctrl+Shift+G)",
                    self._on_unordered_list,
                ),
                self._toolbar_button(
                    "todo-list", "Todo List... (Ctrl+Shift+C)", self._on_todo_list
                ),
                self._toolbar_button(
                    "blockquote", "Blockquote (Ctrl+Shift+Q)", self._on_blockquote
                ),
                self._toolbar_button(
                    "code-block",
                    "Code Block... (Ctrl+Shift+K)",
                    self._on_code_block,
                ),
            )
        )
        bar.append(sep())

        bar.append(
            group(
                self._toolbar_button(
                    "add-indent", "Add Indent (Tab)", self._on_add_indent
                ),
                self._toolbar_button(
                    "remove-indent", "Remove Indent (Shift+Tab)", self._on_remove_indent
                ),
                self._toolbar_button(
                    "line-break", "Line Break (Ctrl+\\)", self._on_line_break
                ),
            )
        )
        bar.append(sep())

        bar.append(
            group(
                self._toolbar_button(
                    "quick-view", "Quick View (Ctrl+Alt+V)", self._on_quick_view
                ),
                self._toolbar_button(
                    "spell-check", "Spell Check... (F7)", self._on_spell_check
                ),
            )
        )

        for button in self._toolbar_buttons:
            button._mark_office_toolbar_width = button.measure(
                Gtk.Orientation.HORIZONTAL, -1
            )[1]
        children: list[Gtk.Widget] = []
        child = bar.get_first_child()
        while child is not None:
            children.append(child)
            child = child.get_next_sibling()
        for child in children:
            child._mark_office_toolbar_width = child.measure(
                Gtk.Orientation.HORIZONTAL, -1
            )[1]
        for index, box in enumerate(self._toolbar_group_boxes):
            group = self._toolbar_groups[index]
            button_width = sum(
                button._mark_office_toolbar_width for button in group
            )
            box._mark_office_extra_width = max(
                0,
                box._mark_office_toolbar_width
                - button_width
                - max(0, len(group) - 1),
            )
        full_width = bar.measure(Gtk.Orientation.HORIZONTAL, -1)[1]
        gaps = TOOLBAR_SPACING * (len(children) - 1)
        self._toolbar_padding_width = max(
            0,
            full_width
            - sum(child._mark_office_toolbar_width for child in children)
            - gaps,
        )
        self._toolbar_full_width = full_width
        return bar

    def _build_menubar_model(self) -> Gio.Menu:
        """Return the full menu-bar model (File/Edit/Format/Paragraph/View/Help)."""
        menubar = Gio.Menu()

        file_menu = Gio.Menu()
        file_menu.append("New File", "app.new")
        file_menu.append("Open...", "app.open")
        file_menu.append("Reopen", "app.reopen")
        file_menu.append("Save", "app.save")
        file_menu.append("Save As...", "app.save-as")
        file_menu.append("Print...", "app.print")
        file_menu.append("Convert...", "app.convert")
        file_menu.append("Quit", "app.quit")
        menubar.append_submenu("File", file_menu)

        edit_menu = Gio.Menu()
        edit_menu.append("Undo", "app.undo")
        edit_menu.append("Redo", "app.redo")
        edit_menu.append("Cut", "app.cut")
        edit_menu.append("Copy", "app.copy")
        edit_menu.append("Paste", "app.paste")
        edit_menu.append("Find...", "app.find")
        edit_menu.append("Replace...", "app.replace")
        edit_menu.append("Select All", "app.select-all")
        edit_menu.append("Remove Selection", "app.remove-selection")
        edit_menu.append("Line Up", "app.line-up")
        edit_menu.append("Line Down", "app.line-down")
        edit_menu.append("Delete Line", "app.delete-line")
        menubar.append_submenu("Edit", edit_menu)

        fmt_menu = Gio.Menu()
        fmt_menu.append("Bold", "app.bold")
        fmt_menu.append("Italic", "app.italic")
        fmt_menu.append("Underline", "app.underline")
        fmt_menu.append("Strikethrough", "app.strikethrough")
        fmt_menu.append("Superscript", "app.superscript")
        fmt_menu.append("Subscript", "app.subscript")
        fmt_menu.append("Inline Code", "app.inline-code")
        fmt_menu.append("Mark", "app.mark")
        fmt_menu.append("Hyperlink...", "app.hyperlink")
        fmt_menu.append("Header ID...", "app.header-id")
        fmt_menu.append("Header Link...", "app.header-link")
        fmt_menu.append("TOC...", "app.toc")
        fmt_menu.append("Footnote...", "app.footnote")
        fmt_menu.append("Date and Time...", "app.date-time")
        fmt_menu.append("Language Marker...", "app.language-marker")
        fmt_menu.append("Language Wrapping...", "app.language-wrapping")

        lang_codes_menu = Gio.Menu()
        for code, desc in LANGUAGE_CODES:
            lang_codes_menu.append(f"{code} {desc}", f"app.insert-lang-{code}")
        fmt_menu.append_submenu("Language Codes", lang_codes_menu)

        fmt_menu.append("Furigana...", "app.furigana")

        emoji_menu = Gio.Menu()
        for emoji in EMOJIS:
            emoji_menu.append(f":{emoji}:", f"app.insert-emoji-{emoji}")
        fmt_menu.append_submenu("Emoji Shortcodes", emoji_menu)

        signs_menu = Gio.Menu()
        for name, sign in SPECIAL_SIGNS:
            safe_name = name.replace(" ", "-")
            signs_menu.append(f"{sign} {name}", f"app.insert-sign-{safe_name}")
        fmt_menu.append_submenu("Special Signs", signs_menu)

        fmt_menu.append("Special Mark", "app.special-mark")

        fmt_menu.append("Clear Formatting", "app.clear-formatting")

        menubar.append_submenu("Format", fmt_menu)

        para_menu = Gio.Menu()
        for level in range(1, 7):
            para_menu.append(f"Heading {level}", f"app.heading-{level}")
        para_menu.append("Paragraph", "app.paragraph")
        para_menu.append("Ordered List...", "app.ordered-list")
        para_menu.append("Unordered List", "app.unordered-list")
        para_menu.append("Todo List...", "app.todo-list")
        para_menu.append("Definition List...", "app.definition-list")
        para_menu.append("Code Block...", "app.code-block")
        para_menu.append("Blockquote", "app.blockquote")
        para_menu.append("Table...", "app.table")
        para_menu.append("Add Table Row...", "app.add-table-row")
        para_menu.append("Table Alignment...", "app.align-table")
        para_menu.append("Balance Table", "app.balance-table")
        para_menu.append("Image...", "app.image")
        para_menu.append("Horizontal Rule", "app.horizontal-rule")
        para_menu.append("Comment...", "app.comment")
        para_menu.append("YAML Front Matter...", "app.yaml-front-matter")
        para_menu.append("Line Break", "app.line-break")
        para_menu.append("Add Indent", "app.add-indent")
        para_menu.append("Remove Indent", "app.remove-indent")
        menubar.append_submenu("Paragraph", para_menu)

        view_menu = Gio.Menu()
        view_menu.append("Editor Font...", "app.editor-font")
        view_menu.append("Zoom In", "app.zoom-in")
        view_menu.append("Zoom Out", "app.zoom-out")
        view_menu.append("Zoom Reset", "app.zoom-reset")
        view_menu.append("Quick View", "app.quick-view")
        menubar.append_submenu("View", view_menu)

        tools_menu = Gio.Menu()
        tools_menu.append("Configure PDF Printer...", "app.configure-pdf-printer")
        tools_menu.append("Spell Check...", "app.spell-check")
        tools_menu.append("Statistics", "app.statistics")
        menubar.append_submenu("Tools", tools_menu)

        help_menu = Gio.Menu()
        help_menu.append("Markdown Guide", "app.help-markdown-guide")
        help_menu.append("Full Markdown Functionality Reference", "app.help-md-ref")
        help_menu.append("Keyboard Shortcuts Cheat Sheet", "app.help-cheatsheet")
        help_menu.append("About Editor", "app.help-about")
        menubar.append_submenu("Help", help_menu)

        return menubar

    def _build_menu_model(self) -> Gio.Menu:
        """Return the hamburger menu model (compact subset of the menu bar)."""
        menu = Gio.Menu()
        section = Gio.Menu()
        section.append("New File", "app.new")
        section.append("Open...", "app.open")
        section.append("Save", "app.save")
        section.append("Save As...", "app.save-as")
        section.append("Print...", "app.print")
        section.append("Convert...", "app.convert")
        menu.append_section(None, section)

        section2 = Gio.Menu()
        section2.append("Find...", "app.find")
        section2.append("Replace...", "app.replace")
        menu.append_section(None, section2)

        section3 = Gio.Menu()
        section3.append("About Editor", "app.help-about")
        menu.append_section(None, section3)
        return menu

    def _update_title(self) -> None:
        """Refresh title as ``Mark Office - document name`` (Google Docs)."""
        symbol = "*" if self.is_modified else ""
        name = self.current_file.name if self.current_file else "Untitled document"
        self.set_title(f"{APP_NAME} - {symbol}{name}")
        doc_title = getattr(self, "_doc_title", None)
        if doc_title is not None:
            doc_title.set_text(f"{APP_NAME} - {name}")

    def _update_status(self) -> None:
        """Update the status-bar label with cursor position and statistics."""
        cursor = self._editor.get_cursor_iter()
        line = cursor.get_line() + 1
        col = cursor.get_line_offset() + 1
        text = self._editor.get_text()
        words = len(text.split())
        self._status_label.set_text(f"Ln {line}, Col {col} · {words} words")

    def _on_cursor_moved(self, _buf: GtkSource.Buffer) -> None:
        """Update Ln/Col whenever insertion mark moves."""
        self._update_status()

    def _on_editor_modified(self, buf: GtkSource.Buffer) -> None:
        """Handle the buffer's modified-changed signal."""
        if not buf.get_modified():
            return
        self.is_modified = True
        self._update_title()

    def _on_editor_changed(self, _buf: GtkSource.Buffer) -> None:
        """Schedule an idle update when the buffer content changes."""
        if not self._idle_update_pending:
            self._idle_update_pending = True
            GLib.idle_add(self._do_editor_update)

    def _do_editor_update(self) -> bool:
        """Perform the idle callback: update status bar and auto-save temp file."""
        self._idle_update_pending = False
        self._update_status()
        text = self._editor.get_text()
        save_temp_md(text, self.current_file)
        return False

    def _discard_current_document(self) -> None:
        """Reset the editor to an empty untitled document without saving."""
        self._close_quick_view_windows()
        self._editor.clear()
        self.current_file = None
        self.is_modified = False
        self._file_signature = None
        self._stop_external_check()
        self._update_title()
        self._editor.focus()

    def _on_new(self) -> None:
        """Clear the editor and reset to an empty untitled document."""
        self._confirm_discard_changes(self._discard_current_document)

    def _confirm_discard_changes(self, on_continue) -> None:
        """Ask to save unsaved changes before continuing a destructive action."""
        if not self.is_modified:
            on_continue()
            return

        dialog = Gtk.AlertDialog()
        dialog.set_message("Save changes?")
        dialog.set_detail("The current document has unsaved changes.")
        dialog.set_buttons(["Cancel", "Discard", "Save"])
        dialog.set_cancel_button(0)
        dialog.set_default_button(2)

        def on_response(alert, result) -> None:
            """Continue, save-then-continue, or cancel based on the user's choice."""
            try:
                response = alert.choose_finish(result)
            except GLib.Error:
                return
            if response == 1:
                on_continue()
            elif response == 2:
                self._on_save(on_saved=on_continue)

        dialog.choose(self, None, on_response)

    def _on_open(self) -> None:
        """Open a file-chooser dialog to load a Markdown file."""
        self._confirm_discard_changes(self._show_open_dialog)

    def _show_open_dialog(self) -> None:
        """Show the Open file dialog after unsaved changes are handled."""
        dialog = Gtk.FileDialog()
        dialog.set_title("Open file")
        dialog.set_filters(_make_md_filters())
        dialog.open(self, None, self._on_open_response)

    def _on_open_response(self, dialog, result) -> None:
        """Handle the result of the Open file dialog."""
        try:
            file = dialog.open_finish(result)
        except GLib.Error:
            return
        self.load_file(Path(file.get_path()))

    def open_path(self, path: Path) -> None:
        """Open *path*, asking to save unsaved changes first when needed."""
        self._confirm_discard_changes(lambda target=path: self.load_file(target))

    def load_file(self, path: Path) -> None:
        """Load *path* into the editor, cleaning up the previous file's temps."""
        try:
            text = path.read_text(encoding="utf-8")
        except Exception as exc:
            show_message(self, "Open file", str(exc), "error")
            return
        self._close_quick_view_windows()
        old_file = self.current_file
        self._editor.set_text(text)
        self.current_file = path
        if old_file:
            cleanup_temp_md(old_file.parent)
        self.is_modified = False
        self._file_signature = _file_signature(path)
        self._start_external_check()
        self._update_title()

    def _start_external_check(self) -> None:
        """Start watching the current file for changes made outside the editor."""
        if self._external_check_id is None:
            self._external_check_id = GLib.timeout_add_seconds(
                1, self._check_external_change
            )

    def _stop_external_check(self) -> None:
        """Stop watching the current file for external changes."""
        if self._external_check_id is not None:
            GLib.source_remove(self._external_check_id)
            self._external_check_id = None

    def _check_external_change(self) -> bool:
        """Reload the current file when another program changes it on disk."""
        if self.current_file is None:
            self._external_check_id = None
            return False
        try:
            signature = _file_signature(self.current_file)
        except OSError:
            self._external_check_id = None
            return False
        if signature != self._file_signature:
            self.load_file(self.current_file)
        return True

    def _on_reopen(self) -> None:
        """Reload the current file from disk, discarding unsaved changes."""
        if not self.current_file:
            return
        try:
            text = self.current_file.read_text(encoding="utf-8")
        except Exception as exc:
            show_message(self, "Reopen file", str(exc), "error")
            return
        self._close_quick_view_windows()
        self._editor.set_text(text)
        self.is_modified = False
        self._file_signature = _file_signature(self.current_file)
        self._start_external_check()
        self._update_title()
        cleanup_temp_md(self.current_file.parent)
        show_message(self, "Reopen file", "File reopened!")

    def _on_save(self, on_saved=None, on_cancel=None) -> bool:
        """Save to the current file, or fall back to Save As if untitled."""
        if self.current_file:
            saved = self._save_to(self.current_file)
            if saved and callable(on_saved):
                on_saved()
            elif not saved and callable(on_cancel):
                on_cancel()
            return saved
        return self._on_save_as(on_saved=on_saved, on_cancel=on_cancel)

    def _save_to(self, path: Path) -> bool:
        """Write the editor content to *path* and update modification state."""
        try:
            text = self._editor.get_text()
            path.write_text(text, encoding="utf-8")
            self.current_file = path
            self.is_modified = False
            self._editor.set_modified(False)
            self._file_signature = _file_signature(path)
            self._start_external_check()
            self._update_title()
        except Exception as exc:
            show_message(self, "Save file", str(exc), "error")
            return False
        show_message(self, "Save file", "File saved!")
        return True

    def _on_save_as(self, on_saved=None, on_cancel=None) -> bool:
        """Open a file-chooser dialog to save under a new name."""
        self._save_as_on_saved = on_saved
        self._save_as_on_cancel = on_cancel
        dialog = Gtk.FileDialog()
        dialog.set_title("Save As")
        dialog.set_filters(_make_md_filters())

        initial = self.current_file.name if self.current_file else "untitled.md"
        dialog.set_initial_name(initial)
        dialog.save(self, None, self._on_save_as_response)
        return True

    def _on_save_as_response(self, dialog, result) -> None:
        """Handle the result of the Save As file dialog."""
        on_saved = getattr(self, "_save_as_on_saved", None)
        on_cancel = getattr(self, "_save_as_on_cancel", None)
        self._save_as_on_saved = None
        self._save_as_on_cancel = None
        try:
            file = dialog.save_finish(result)
        except GLib.Error:
            if callable(on_cancel):
                on_cancel()
            return
        path = Path(file.get_path())
        if not path.suffix:
            path = path.with_suffix(".md")
        saved = self._save_to(path)
        if saved and callable(on_saved):
            on_saved()
        elif not saved and callable(on_cancel):
            on_cancel()

    def _on_print(self) -> None:
        """Render the document as styled HTML5 and open a print dialog."""
        content = self._editor.get_text()
        try:
            html = md_to_html(content)
        except Exception as exc:
            show_message(self, "Print", str(exc), "error")
            return

        self._print_web_view = WebKit.WebView()
        web_view = self._print_web_view

        def on_load_changed(view, event) -> None:
            """Start printing once WebKit has rendered the document."""
            if event != WebKit.LoadEvent.FINISHED:
                return
            print_operation = WebKit.PrintOperation.new(view)
            self._print_operation = print_operation
            print_operation.run_dialog(self)

        web_view.connect("load-changed", on_load_changed)
        web_view.load_html(html, None)

    def _on_spell_check(self) -> None:
        """Check Markdown prose without checking markup, code or URLs."""
        from mark_office.spellcheck import default_checker
        from mark_office.spellcheck_dialog import SpellCheckDialog

        dialog = SpellCheckDialog(self._editor, default_checker())
        dialog.present(self)

    def _on_statistics(self) -> None:
        """Show extended document statistics (Google Docs style)."""
        from mark_office.markdown_stats import markdown_stats

        text = self._editor.get_text()
        selected = self._editor.get_selected_text()
        stats = markdown_stats(text, selected)
        heading_levels = ", ".join(
            f"H{level}: {stats.headings_by_level.get(level, 0)}"
            for level in range(1, 7)
        )
        reading_time = (
            f"~{stats.reading_time_minutes} min (200 wpm)" if stats.words else "0 min"
        )
        rows = [
            f"Words: {stats.words}",
            f"Selected words: {stats.selected_words}",
            f"Characters: {stats.characters}",
            f"Characters (no spaces): {stats.characters_no_spaces}",
            f"Lines: {stats.lines}",
            f"Paragraphs: {stats.paragraphs}",
            f"Sentences: {stats.sentences}",
            f"Headings: {stats.headings} ({heading_levels})",
            f"Links: {stats.links}",
            f"Images: {stats.images}",
            f"Tables: {stats.tables}",
            f"Table rows: {stats.table_rows}",
            f"Table cells: {stats.table_cells}",
            f"Code blocks: {stats.code_blocks}",
            f"Inline code: {stats.inline_code}",
            f"Footnote references: {stats.footnote_references}",
            f"Footnote definitions: {stats.footnote_definitions}",
            f"Reading time: {reading_time}",
        ]
        show_message(self, "Statistics", "\n".join(rows))

    def _on_convert(self) -> None:
        """Show the format chooser then a file dialog for export."""
        formats = list(CONVERT_FORMATS)
        dlg = ChoiceDialog(
            prompt="Choose the target format:", items=formats, initial=formats[0]
        )
        dlg.connect("closed", lambda _: self._convert_after_choice(dlg.result))
        dlg.present()

    def _convert_after_choice(self, choice: str | None) -> None:
        """Show the file-save dialog after the user picks an export format."""
        if not choice:
            return
        ext, page_layout = conversion_settings(choice)
        if ext == ".pdf":
            try:
                resolve_pdf_printer()
            except RuntimeError as exc:
                show_message(self, "Convert", str(exc), "error")
                return

        f = Gtk.FileFilter()
        f.set_name(
            f"{'HTML5' if ext == '.html' else 'Text' if ext == '.txt' else 'PDF'} files"
        )
        f.add_pattern(f"*{ext}")
        filters = _make_filter_store(f)

        base = self.current_file.name if self.current_file else "document"
        if base.endswith((".md", ".markdown")):
            base = base.rsplit(".", 1)[0]

        dialog = Gtk.FileDialog()
        dialog.set_title("Convert")
        dialog.set_initial_name(base + ext)
        dialog.set_filters(filters)
        dialog.save(
            self,
            None,
            lambda d, r: self._perform_convert_response(d, r, ext, page_layout),
        )

    def _perform_convert_response(
        self, dialog, result, ext: str, page_layout: str = "portrait"
    ) -> None:
        """Handle the result of the Convert file dialog and perform the export."""
        try:
            file = dialog.save_finish(result)
        except GLib.Error:
            return
        path = Path(file.get_path())
        try:
            content = self._editor.get_text()
            _write_export(ext, content, path, self.current_file, page_layout)
        except Exception as exc:
            show_message(self, "Convert", str(exc), "error")
            return
        show_message(self, "Convert", "Conversion complete!")

    def _on_configure_pdf_printer(self) -> None:
        """Open the PDF printer selector and apply auto-selection rules."""
        detected = detect_pdf_printers()
        configured = load_pdf_printer()
        first = first_installed_pdf_printer(detected)

        if first is None:
            show_message(
                self,
                "Configure PDF Printer",
                "No PDF printer is available. Install CEF PDF Printer "
                "(recommended: <https://github.com/nobus-1967/cef-pdf-printer>), "
                "Chromium, or Google Chrome, then configure it via "
                f"{CONFIGURE_HINT}.",
                "warning",
            )
            return

        if configured is None:
            save_pdf_printer(*first)
            configured = first[0]

        dialog = PDFPrinterDialog(configured, detected, self._save_selected_pdf_printer)
        if configured and not detected.get(configured):
            dialog._current = configured
            dialog.set_selected(first[0])
        self._pdf_printer_dialog = dialog
        dialog.connect("closed", lambda _: setattr(self, "_pdf_printer_dialog", None))
        dialog.present(self)

    def _save_selected_pdf_printer(self, key: str) -> bool:
        """Save a selected installed printer, or warn without changing settings."""
        command = find_pdf_printer(key)
        if not command:
            show_message(
                self,
                "Configure PDF Printer",
                f"{pdf_printer_title(key)} is not installed. "
                f"{pdf_printer_install_hint(key)}",
                "warning",
            )
            return False
        save_pdf_printer(key, command)
        return True

    def _cleanup_temp_files(self) -> None:
        """Delete generated temporary files + cached unsaved-buffer file."""
        cache_dir = ensure_cache_dir()
        if self.current_file:
            cleanup_temp_md(self.current_file.parent)
            cleanup_temp_html(self.current_file.parent)
        else:
            cleanup_temp_md(cache_dir)
            cleanup_temp_html(cache_dir)
        cleanup_temp_md(cache_dir)
        cleanup_temp_html(cache_dir)
        for temporary in (
            cache_dir / "Temp.md",
            cache_dir / "Temp.html",
            cache_dir / "~Temp.md",
            cache_dir / "~Temp.html",
        ):
            with contextlib.suppress(Exception):
                temporary.unlink(missing_ok=True)
        clear_pending_text()

    def _close_quick_view_windows(self) -> None:
        """Close all open quick-view windows (deleting their ~*.html files)."""
        for window in list(self._quick_view_windows):
            window.close()

    def _on_quick_view_window_closed(self, window: QuickViewWindow) -> None:
        """Forget a quick-view window once it is closed or destroyed."""
        with contextlib.suppress(ValueError):
            self._quick_view_windows.remove(window)

    def _save_window_size(self) -> None:
        """Persist current last window width + height when valid."""
        width = self.get_width()
        height = self.get_height()
        if width > 0 and height > 0:
            save_window_size(width, height)

    def _on_close_request(self, _widget) -> bool:
        """Persist size + settings; clean up temp files when closed."""
        self._save_window_size()
        self._stop_external_check()
        self._close_quick_view_windows()
        self._cleanup_temp_files()
        return False

    def _on_quit(self) -> None:
        """Clean up temp files and close the application window."""
        self._confirm_discard_changes(self._force_close)

    def _force_close(self) -> None:
        """Close the window after unsaved changes have been handled."""
        self._on_close_request(None)
        self.close()

    def _on_undo(self) -> None:
        """Undo the last editing action."""
        self._editor.undo()

    def _on_redo(self) -> None:
        """Redo the last undone editing action."""
        self._editor.redo()

    def _copy_selection(self) -> bool:
        """Copy the current selection to the clipboard. Returns True if copied."""
        clipboard = Gdk.Display.get_default().get_clipboard()
        text = self._editor.get_selected_text()
        if text:
            clipboard.set(text)
            return True
        return False

    def _on_cut(self) -> None:
        """Cut the selection to the clipboard."""
        if self._copy_selection():
            self._editor.delete_selection()

    def _on_copy(self) -> None:
        """Copy the selection to the clipboard."""
        self._copy_selection()

    def _on_paste(self) -> None:
        """Paste text from the clipboard asynchronously."""
        clipboard = Gdk.Display.get_default().get_clipboard()
        clipboard.read_text_async(None, self._on_paste_text)

    def _on_paste_text(self, clipboard, result) -> None:
        """Handle the asynchronous clipboard text read result."""
        try:
            text = clipboard.read_text_finish(result)
        except GLib.Error:
            return
        if text:
            self._editor.replace_selection(text)

    def _on_select_all(self) -> None:
        """Select the entire document."""
        self._editor.select_all()

    def _on_remove_selection(self) -> None:
        """Deselect the current selection without modifying the text."""
        buf = self._editor.get_buffer()
        buf.place_cursor(buf.get_iter_at_mark(buf.get_insert()))
        self._editor.focus()

    def _on_line_up(self) -> None:
        """Move the current line or selection block one line up."""
        bounds = self._editor.get_selection_bounds()
        if bounds:
            start_line, end_line = self._get_selection_line_range(bounds)
            if start_line <= 1:
                return
            self._move_lines(start_line, end_line, -1)
            self._select_lines(start_line - 1, end_line - 1)
        else:
            line = self._editor.get_current_line_number()
            if line <= 1:
                return
            self._move_lines(line, line, -1)

    def _on_line_down(self) -> None:
        """Move the current line or selection block one line down."""
        bounds = self._editor.get_selection_bounds()
        total = self._editor.get_line_count()
        if bounds:
            start_line, end_line = self._get_selection_line_range(bounds)
            if end_line >= total:
                return
            self._move_lines(start_line, end_line, 1)
            self._select_lines(start_line + 1, end_line + 1)
        else:
            line = self._editor.get_current_line_number()
            if line >= total:
                return
            self._move_lines(line, line, 1)

    def _get_selection_line_range(
        self, bounds: tuple[Gtk.TextIter, Gtk.TextIter]
    ) -> tuple[int, int]:
        """Return the (start_line, end_line) range covered by a selection (1-based).

        A selection ending at the start of a line does not include that line.
        """
        start, end = bounds
        start_line = start.get_line()
        end_line = end.get_line()
        if end.get_line_offset() == 0 and end_line > start_line:
            end_line -= 1
        return start_line + 1, end_line + 1

    def _move_lines(self, start_line: int, end_line: int, delta: int) -> None:
        """Move *start_line*..*end_line* up (delta=-1) or down (delta=+1)."""
        block = [self._editor.get_line_text(i) for i in range(start_line, end_line + 1)]
        buf = self._editor.get_buffer()
        buf.begin_user_action()
        if delta < 0:
            above = self._editor.get_line_text(start_line - 1)
            for i, text in enumerate(block):
                self._editor.replace_line(start_line - 1 + i, text)
            self._editor.replace_line(end_line, above)
        else:
            below = self._editor.get_line_text(end_line + 1)
            for i, text in enumerate(block):
                self._editor.replace_line(start_line + 1 + i, text)
            self._editor.replace_line(start_line, below)
        buf.end_user_action()

    def _select_lines(self, start_line: int, end_line: int) -> None:
        """Select the full lines *start_line*..*end_line* (1-based)."""
        buf = self._editor.get_buffer()
        _, start = buf.get_iter_at_line(start_line - 1)
        _, end = buf.get_iter_at_line(end_line)
        buf.select_range(start, end)

    def _on_delete_line(self) -> None:
        """Delete the entire line at the cursor position."""
        line = self._editor.get_current_line_number()
        buf = self._editor.get_buffer()
        total = buf.get_line_count()
        _, start = buf.get_iter_at_line(line - 1)
        if line < total:
            _, end = buf.get_iter_at_line(line)
        else:
            end = buf.get_end_iter()
        buf.begin_user_action()
        buf.delete(start, end)
        buf.end_user_action()

    def _on_find(self) -> None:
        """Open the Find dialog."""
        dlg = FindDialog(self._editor)
        dlg.present()

    def _on_replace(self) -> None:
        """Open the Find & Replace dialog."""
        dlg = ReplaceDialog(self._editor)
        dlg.present()

    def _insert_text(self, text: str) -> None:
        """Insert *text* at the cursor and return focus to the editor."""
        self._editor.insert_at_cursor(text)
        self._editor.focus()

    def _wrap_selection(self, wrapper: str) -> None:
        """Wrap the selection in *wrapper* characters (e.g. ``**`` for bold).

        With no selection, insert a marker pair at the cursor instead.
        """
        self._editor.wrap_selection(wrapper)
        self._editor.focus()

    def _on_bold(self) -> None:
        """Wrap the selection in bold formatting (``**``)."""
        self._wrap_selection("**")

    def _on_italic(self) -> None:
        """Wrap the selection in italic formatting (``*``)."""
        self._wrap_selection("*")

    def _on_underline(self) -> None:
        """Wrap the selection in underline formatting (``^^``)."""
        self._wrap_selection("^^")

    def _on_strikethrough(self) -> None:
        """Wrap the selection in strikethrough formatting (``~~``)."""
        self._wrap_selection("~~")

    def _on_superscript(self) -> None:
        """Wrap the selection in superscript formatting (``^``)."""
        self._wrap_selection("^")

    def _on_subscript(self) -> None:
        """Wrap the selection in subscript formatting (``~``)."""
        self._wrap_selection("~")

    def _on_inline_code(self) -> None:
        """Wrap the selection in inline code formatting (`` ` ``)."""
        self._wrap_selection("`")

    def _on_mark(self) -> None:
        """Wrap the selection in mark (highlight) formatting (``==``)."""
        self._wrap_selection("==")

    def _on_header_id(self) -> None:
        """Prompt for a header ID and append it to the current heading line."""
        line_num = self._editor.get_current_line_number()
        line = self._editor.get_line_text(line_num)

        def on_hid(hid):
            """Handle header ID input."""
            if not hid:
                return
            hid = hid.strip().lstrip("#")
            if line.strip():
                self._editor.replace_line(line_num, f"{line.rstrip()} {{#{hid}}}")
            else:
                self._editor.replace_line(line_num, f"# {{#{hid}}}")

        ask_string(self, "Enter the header ID (without #):", "Header ID", on_hid)

    def _on_header_link(self) -> None:
        """Open the Header Link dialog to insert a heading cross-reference."""
        dlg = HeaderLinkDialog(self._insert_text)
        dlg.present()

    def _on_toc(self) -> None:
        """Open the TOC dialog to add, regenerate, remove or number a TOC."""

        def on_operation(op: int, heading: str) -> None:
            """Apply the chosen *op* with *heading* and report the result."""
            text = self._editor.get_text()
            message = "TOC created!"
            if op == 0:
                text = add_toc(text, heading)
            elif op == 1:
                text = regenerate_toc(text, heading)
                message = "TOC regenerated!"
            elif op == 3:
                text = add_heading_ids(text)
                message = "Header IDs added!"
            else:
                text = remove_toc(text)
                message = "TOC removed!"
            self._editor.set_text(text)
            self._editor.focus()
            show_message(self, "Table of Content", message)

        dlg = TOCDialog(on_operation)
        dlg.present()

    def _on_hyperlink(self) -> None:
        """Prompt for URL and text, then insert a Markdown hyperlink."""
        selected = self._editor.get_selected_text()

        def on_url(url):
            """Handle URL input."""
            if not url:
                return

            def on_text(text):
                """Handle link text input."""
                if selected:
                    self._editor.replace_selection(f"[{text}]({url})")
                else:
                    self._editor.insert_at_cursor(f"[{text}]({url})")
                self._editor.focus()

            if selected:
                on_text(selected)
            else:
                ask_string(self, "Enter the link text:", "Hyperlink", on_text)

        ask_string(self, "Enter the URL:", "Hyperlink", on_url)

    def _on_footnote(self) -> None:
        """Open the Footnote dialog to insert a reference and optional definition."""

        def callback(ref, definition):
            """Handle footnote input."""
            self._editor.insert_at_cursor(f"[^{ref}]")
            if definition:
                buf = self._editor.get_buffer()
                end = buf.get_end_iter()
                buf.insert(end, f"\n\n[^{ref}]: {definition}")
            self._editor.focus()

        dlg = FootnoteDialog(callback)
        dlg.present()

    def _on_language_marker(self) -> None:
        """Prepend a language marker tag (e.g. ``:de``) to the current line."""

        def on_lang(lang):
            """Handle language marker input."""
            if not lang:
                return
            lang = lang.strip()
            line_num = self._editor.get_current_line_number()
            line = self._editor.get_line_text(line_num)
            self._editor.replace_line(line_num, f"{{:{lang}}} {line}")
            self._editor.focus()

        ask_string(
            self,
            "or enter a valid BCP 47 tag:",
            "Language Marker",
            on_lang,
            options=LANGUAGE_TAGS,
        )

    def _on_language_wrapping(self) -> None:
        """Wrap the selection with a language tag pair (e.g. ``{:fr}…{:}``)."""

        def on_lang(lang):
            """Handle language wrapping input."""
            if not lang:
                return
            lang = lang.strip()
            selected = self._editor.get_selected_text()
            if selected:
                self._editor.replace_selection(f"{{:{lang}}}{selected}{{:}}")
            else:
                self._editor.insert_at_cursor(f"{{:{lang}}}{{:}}")
            self._editor.focus()

        ask_string(
            self,
            "or enter a valid BCP 47 tag:",
            "Language Wrapping",
            on_lang,
            options=LANGUAGE_TAGS,
        )

    def _on_furigana(self) -> None:
        """Open the Furigana dialog to add a ruby annotation."""
        dlg = FuriganaDialog(self._editor)
        dlg.present()

    def _on_date_time(self) -> None:
        """Open the Date & Time dialog to insert a formatted timestamp."""
        dlg = DateTimeDialog(self._insert_text)
        dlg.present()

    def _on_special_mark(self) -> None:
        """Insert a backslash escape character."""
        self._editor.insert_at_cursor("\\")
        self._editor.focus()

    def _on_clear_formatting(self) -> None:
        """Strip all Markdown syntax from the document, producing plain text."""
        text = self._editor.get_text()
        cleaned = markdown_to_txt(text)
        self._editor.set_text(cleaned)

    def _get_current_line_text(self) -> str:
        """Return the text of the line at the cursor (without the trailing newline)."""
        return self._editor.get_line_text(self._editor.get_current_line_number())

    def _replace_current_line(self, new_text: str) -> None:
        """Replace the content of the line at the cursor with *new_text*."""
        self._editor.replace_line(self._editor.get_current_line_number(), new_text)

    def _add_blank_line_before_if_needed(self) -> None:
        """Insert a blank line if the previous line is non-empty."""
        line = self._editor.get_current_line_number()
        if line <= 1:
            return
        prev = self._editor.get_line_text(line - 1)
        if prev.strip():
            buf = self._editor.get_buffer()
            _, insert_pos = buf.get_iter_at_line(line - 1)
            buf.begin_user_action()
            buf.insert(insert_pos, "\n")
            buf.end_user_action()

    def _prev_line_is_list_item(self) -> bool:
        """Return True when the previous line begins a list marker."""
        line = self._editor.get_current_line_number()
        if line <= 1:
            return False
        prev = self._editor.get_line_text(line - 1)
        return bool(re.match(r"^(\d+\.|\*|-)\s", prev))

    def _on_heading(self, level: int) -> None:
        """Set the current line as a heading of the given *level* (1-6)."""
        text = self._get_current_line_text()
        text = _strip_heading_marker(text)
        self._add_blank_line_before_if_needed()
        self._replace_current_line(f"{'#' * level} {text}")

    def _on_paragraph(self) -> None:
        """Convert the current heading line to a normal paragraph."""
        text = self._get_current_line_text()
        text = _strip_heading_marker(text)
        self._add_blank_line_before_if_needed()
        self._replace_current_line(text)

    def _convert_to_list_item(self, marker: str) -> None:
        """Convert the current line into a list item prefixed by *marker*."""
        text = self._get_current_line_text()
        text = _strip_list_marker(text)
        if not self._prev_line_is_list_item():
            self._add_blank_line_before_if_needed()
        self._replace_current_line(f"{marker} {text}")

    def _on_ordered_list(self) -> None:
        """Turn the current line into an ordered-list item with a chosen number."""

        def on_number(number: int) -> None:
            """Apply the chosen item *number* to the current line."""
            self._convert_to_list_item(f"{number}.")
            self._editor.focus()

        dlg = OrderedListDialog(on_number)
        dlg.present()

    def _on_unordered_list(self) -> None:
        """Convert the current line to an unordered-list item (``- …``)."""
        self._convert_to_list_item("-")

    def _on_todo_list(self) -> None:
        """Add/update a ``[ ]`` / ``[x]`` marker on the current line.

        Applies to a list item or an already-marked todo line.
        """

        def on_checked(checked: bool) -> None:
            """Apply the done state as a todo marker to the current line."""
            state = "x" if checked else " "
            text = self._get_current_line_text()
            m = re.match(r"^((?:\d+\.|\*|-)\s+)?(\[[ xX]\])\s+", text)
            if m:
                rest = text[m.end() :]
                self._replace_current_line(f"{m.group(1) or ''}[{state}] {rest}")
            else:
                m = re.match(r"^(\d+\.|\*|-)\s+", text)
                if m:
                    rest = text[m.end() :]
                    self._replace_current_line(f"{m.group(0)}[{state}] {rest}")
            self._editor.focus()

        dlg = TodoListDialog(on_checked)
        dlg.present()

    def _on_definition_list(self) -> None:
        """Open the Definition List dialog to insert a term/definition block."""
        dlg = DefinitionListDialog(self._insert_block)
        dlg.present()

    def _on_code_block(self) -> None:
        """Prompt for a language tag and add fences around the selection or line."""

        def on_lang(lang):
            """Handle code block language input."""
            lang = (lang or "").strip()
            selected = self._editor.get_selected_text()
            if selected:
                self._editor.replace_selection(f"```{lang}\n{selected}\n```")
                return
            text = self._get_current_line_text()
            self._add_blank_line_before_if_needed()
            self._replace_current_line(f"```{lang}\n{text}\n```")

        ask_string(
            self, "Enter the programming language (optional):", "Code Block", on_lang
        )

    def _on_blockquote(self) -> None:
        """Convert the current line to a blockquote (``> …``)."""
        self._convert_to_list_item(">")

    def _on_table(self) -> None:
        """Open the Table dialog to insert a Markdown table."""
        dlg = TableDialog(self._insert_block)
        dlg.present()

    def _on_add_table_row(self) -> None:
        """Insert a new table row below the current line with a chosen cell count."""

        def on_count(count: int) -> None:
            """Apply the chosen *count* as a pipe row on the next line."""
            row = "| " + " | ".join(["Cell"] * count) + " |"
            line = self._editor.get_current_line_number()
            buf = self._editor.get_buffer()
            _, end = buf.get_iter_at_line(line - 1)
            if not end.ends_line():
                end.forward_to_line_end()
            buf.begin_user_action()
            buf.insert(end, "\n" + row)
            buf.end_user_action()
            self._editor.focus()

        dlg = TableRowDialog(on_count)
        dlg.present()

    def _on_table_align(self) -> None:
        """Open the Table Alignment dialog for setting an alignment marker."""

        def on_align(marker: str) -> None:
            """Apply the chosen *marker* to the alignment cell or cursor."""
            self._apply_table_align(marker)

        dlg = TableAlignDialog(on_align)
        dlg.present()

    def _apply_table_align(self, marker: str) -> None:
        """Set the alignment cell at the cursor to *marker* or insert it."""
        if not self._set_alignment_value(marker):
            self._editor.replace_selection(marker)
        self._editor.focus()

    def _set_alignment_value(self, marker: str) -> bool:
        """Replace the alignment cell under the cursor; False when none found."""
        editor = self._editor
        buf = editor.get_buffer()
        line_no = editor.get_current_line_number()
        line = editor.get_line_text(line_no)
        col = editor.get_cursor_iter().get_line_offset()
        cells: list[tuple[int, int]] = []
        start = 0
        for index, char in enumerate(line):
            if char == "|":
                cells.append((start, index))
                start = index + 1
        cell = next(
            (
                (a, b)
                for a, b in cells
                if a <= col < b and _TABLE_ALIGN_RE.match(line[a:b].strip())
            ),
            None,
        )
        if cell is None:
            return False
        _, iter_start = buf.get_iter_at_line(line_no - 1)
        iter_start.forward_chars(cell[0])
        iter_end = iter_start.copy()
        iter_end.forward_chars(cell[1] - cell[0])
        buf.begin_user_action()
        buf.delete(iter_start, iter_end)
        buf.insert(iter_start, f" {marker} ", -1)
        buf.end_user_action()
        return True

    def _on_balance_table(self) -> None:
        """Reformat the table at the cursor with equal-width, aligned columns."""
        editor = self._editor
        buf = editor.get_buffer()
        line = editor.get_current_line_number()

        def is_table_row(n: int) -> bool:
            """Return True when line *n* looks like a Markdown table row."""
            return bool(re.match(r"^\s*\|.*\|\s*$", editor.get_line_text(n)))

        if not is_table_row(line):
            return
        top = line
        while top > 1 and is_table_row(top - 1):
            top -= 1
        bottom = line
        while bottom < editor.get_line_count() and is_table_row(bottom + 1):
            bottom += 1

        lines = [editor.get_line_text(n) for n in range(top, bottom + 1)]
        new_lines = _format_table_block(lines)
        if new_lines == lines:
            return
        _, start = buf.get_iter_at_line(top - 1)
        _, end = buf.get_iter_at_line(bottom)
        buf.begin_user_action()
        buf.delete(start, end)
        buf.insert(start, "\n".join(new_lines) + "\n", -1)
        buf.end_user_action()

    def _on_image(self) -> None:
        """Open a file chooser for an image, then prompt for alt text and title."""
        dialog = Gtk.FileDialog()
        dialog.set_title("Choose an image")
        f = Gtk.FileFilter()
        f.set_name("Images")
        for ext in ("*.png", "*.jpg", "*.jpeg", "*.gif", "*.svg", "*.webp"):
            f.add_pattern(ext)
        f2 = Gtk.FileFilter()
        f2.set_name("All files")
        f2.add_pattern("*")
        dialog.set_filters(_make_filter_store(f, f2))
        dialog.open(self, None, self._on_image_response)

    def _on_image_response(self, dialog, result) -> None:
        """Handle the result of the image file chooser dialog."""
        try:
            file = dialog.open_finish(result)
        except GLib.Error:
            return
        path = file.get_path()

        def on_alt(alt):
            """Handle alt text input."""
            alt = (alt or "").strip()

            def on_title(title):
                """Handle image title input."""
                title = (title or "").strip()
                if title:
                    markdown = f'![{alt}]({path} "{title}")'
                else:
                    markdown = f"![{alt}]({path})"
                self._add_blank_line_before_if_needed()
                self._insert_block(markdown)

            ask_string(
                self, "Enter an Optional title (or leave empty):", "Image", on_title
            )

        ask_string(self, "Enter the Alt text:", "Image", on_alt)

    def _on_line_break(self) -> None:
        """Insert a Markdown hard line break (two trailing spaces + newline)."""
        self._editor.insert_at_cursor("  \n")
        self._editor.focus()

    def _on_horizontal_rule(self) -> None:
        """Insert a horizontal rule (``***``)."""
        self._insert_block("***")

    def _line_range(self) -> tuple[int, int]:
        """Return the selected line range, or the current line (1-based)."""
        bounds = self._editor.get_selection_bounds()
        if bounds:
            return self._get_selection_line_range(bounds)
        line = self._editor.get_current_line_number()
        return line, line

    def _on_add_indent(self) -> None:
        """Indent the current line or all selected lines by two spaces."""
        start_line, end_line = self._line_range()
        buf = self._editor.get_buffer()
        buf.begin_user_action()
        for line in range(start_line, end_line + 1):
            _, pos = buf.get_iter_at_line(line - 1)
            buf.insert(pos, "  ")
        buf.end_user_action()

    def _on_remove_indent(self) -> None:
        """Remove up to two leading spaces from current line or all selected lines."""
        start_line, end_line = self._line_range()
        buf = self._editor.get_buffer()
        buf.begin_user_action()
        for line in range(start_line, end_line + 1):
            text = self._editor.get_line_text(line)
            if text.startswith("  "):
                self._editor.replace_line(line, text[2:])
            elif text.startswith(" "):
                self._editor.replace_line(line, text[1:])
        buf.end_user_action()

    def _on_comment(self) -> None:
        """Convert the selection into ``[text]: #`` comments, else prompt for one.

        With a selection each selected line is replaced by ``[line]: #``; with
        no selection a prompted ``[text]: #`` is inserted at the cursor.
        """
        selected = self._editor.get_selected_text()

        def on_comment(comment):
            """Handle comment input."""
            if not comment:
                return
            self._insert_block(f"[{comment}]: #")
            self._editor.focus()

        if selected:
            body = selected.strip("\n")
            lines = body.split("\n")
            marked = "\n".join(f"[{ln.strip()}]: #" for ln in lines if ln.strip())
            self._editor.replace_selection(marked + "\n")
            self._editor.focus()
            return
        ask_string(self, "Enter the comment text:", "Comment", on_comment)

    def _on_yaml_front_matter(self) -> None:
        """Open the YAML Front Matter dialog and prepend the metadata block."""

        def callback(block):
            """Handle YAML front matter block."""
            text = self._editor.get_text()
            if text.startswith("---"):
                show_message(
                    self,
                    "YAML Front Matter",
                    "The document already has a YAML Front Matter block.",
                    "warning",
                )
                return
            buf = self._editor.get_buffer()
            start = buf.get_start_iter()
            buf.begin_user_action()
            buf.insert(start, block + "\n\n")
            buf.end_user_action()
            self._editor.focus()

        dlg = YAMLFrontMatterDialog(callback)
        dlg.present()

    def _insert_block(self, text: str) -> None:
        """Insert *text* as a block (with a leading blank line) at the cursor."""
        self._add_blank_line_before_if_needed()
        self._editor.insert_at_cursor(text + "\n")
        self._editor.focus()

    def _on_editor_font(self) -> None:
        """Open the font chooser to change the editor font family and size."""
        dialog = Gtk.FontDialog()
        dialog.set_title("Choose Editor Font")
        dialog.set_filter(Gtk.CustomFilter.new(_is_monospace_font))
        font_desc = Pango.FontDescription.from_string(
            f"{_first_font_family(self._editor_font_family)} {self.editor_font_size}"
        )
        dialog.choose_font(self, font_desc, None, self._on_editor_font_response)

    def _on_editor_font_response(self, dialog, result) -> None:
        """Handle the result of the font chooser dialog."""
        try:
            font_desc = dialog.choose_font_finish(result)
        except GLib.Error:
            return
        if font_desc:
            family = font_desc.get_family()
            size = font_desc.get_size()
            if size > 0:
                self._zoom_pt = max(
                    ZOOM_MIN_PT, min(ZOOM_MAX_PT, size // Pango.SCALE)
                )
            self._editor_font_family = family
            self._editor.set_font_family(family)
            self._apply_editor_font()
            save_font(family, self.editor_font_size)

    def _apply_light_theme(self) -> None:
        """Force the fixed light color scheme."""
        settings = Gtk.Settings.get_default()
        scheme_prop = settings.find_property("gtk-interface-color-scheme")
        if scheme_prop is not None:
            scheme_enum = getattr(Gtk, "InterfaceColorScheme", None)
            if scheme_enum is not None:
                settings.set_property("gtk-interface-color-scheme", scheme_enum.LIGHT)
        elif settings.find_property("gtk-application-prefer-dark-theme") is not None:
            settings.set_property("gtk-application-prefer-dark-theme", False)

    def _apply_editor_font(self) -> None:
        """Apply the current editor font size in points."""
        self._zoom_pt = max(ZOOM_MIN_PT, min(ZOOM_MAX_PT, int(self._zoom_pt)))
        self.editor_font_size = self._zoom_pt
        self._editor.set_font_size(self._zoom_pt)

    def _set_zoom_pt(self, points: int) -> None:
        """Set editor zoom/font size in points and rescale the view."""
        self._zoom_pt = max(ZOOM_MIN_PT, min(ZOOM_MAX_PT, int(points)))
        self._apply_editor_font()

    def _zoom(self, delta: int) -> None:
        """Change editor font size by *delta* points."""
        self._set_zoom_pt(self._zoom_pt + delta)

    def _on_zoom_in(self) -> None:
        """Increase editor font size by one point."""
        self._zoom(ZOOM_STEP_PT)

    def _on_zoom_out(self) -> None:
        """Decrease editor font size by one point."""
        self._zoom(-ZOOM_STEP_PT)

    def _on_zoom_reset(self) -> None:
        """Reset editor font size to the default point size."""
        self._set_zoom_pt(ZOOM_DEFAULT_PT)

    def _on_quick_view(self) -> None:
        """Render styled HTML5 in one reused + reloaded quick-view window."""
        content = self._editor.get_text()
        try:
            if self.current_file:
                save_temp_md(content, self.current_file)
            html = md_to_html(content)
            html_path = save_temp_html(html, self.current_file)
        except Exception as exc:
            show_message(self, "Quick View", str(exc), "error")
            return

        while len(self._quick_view_windows) > 1:
            extra_window = self._quick_view_windows.pop()
            extra_window.close()

        uri = html_path.as_uri()
        if self._quick_view_windows:
            window = self._quick_view_windows[0]
            window.reload_uri(uri, html_path=html_path)
            return

        window = QuickViewWindow(uri, title="Quick View", html_path=html_path)
        self._quick_view_windows.append(window)
        window.connect("close-request", self._on_quick_view_window_closed)
        window.connect("destroy", self._on_quick_view_window_closed)
        window.present()

    def _on_help_markdown_guide(self) -> None:
        """Open the external Markdown Guide website in the default browser."""
        webbrowser.open("https://www.markdownguide.org/")

    def _on_help_md_ref(self) -> None:
        """Open the bundled Full Markdown Functionality Reference (offline)."""
        self._open_local_doc("assets/docs/markdown-to-html5.md", "Reference")

    def _open_local_doc(self, file_name: str, label: str) -> None:
        """Open a bundled local document; nothing is fetched from the internet."""
        app_root = Path(__file__).resolve().parent.parent
        shared_root = Path(sys.prefix) / "share" / "mark-office"
        candidates = [app_root / file_name, shared_root / file_name]
        basename = file_name.rsplit("/", 1)[-1]
        candidates.append(app_root / "assets" / "docs" / basename)
        candidates.append(shared_root / "assets" / "docs" / basename)
        candidates.append(Path(resource_path(basename)))
        for path in candidates:
            if path.is_file():
                self.load_file(path)
                return
        show_message(
            self,
            label,
            f"Bundled document not found: {file_name}",
            "error",
        )

    def _on_help_cheatsheet(self) -> None:
        """Open the bundled keyboard-shortcuts cheat sheet in the editor."""
        self._open_local_doc("assets/docs/cheatsheet.md", "Cheat Sheet")

    def _on_help_about(self) -> None:
        """Show the About dialog with version and release information."""
        dlg = AboutDialog(APP_NAME, VERSION, RELEASE)
        dlg.present()

    def _restore_pending_text(self) -> None:
        """Restore any unsaved text from the previous session (cached temp file)."""
        cache = ensure_cache_dir() / "Temp.md"
        with contextlib.suppress(OSError, UnicodeDecodeError):
            text = cache.read_text(encoding="utf-8")
            if text.strip():
                self._editor.set_text(text)
                self.is_modified = True
                self._update_title()
