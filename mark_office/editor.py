"""GtkSourceView-based Markdown editor widget."""

from __future__ import annotations

import re

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
gi.require_version("GtkSource", "5")

from gi.repository import Gdk, GLib, Gtk, GtkSource

from mark_office.constants import (
    EDITOR_BG,
    EDITOR_CANVAS,
    EDITOR_FG,
    EDITOR_FONT_STACK,
    EDITOR_RULE,
)

COLUMN_MARGIN = 81
EDITOR_LEFT_MARGIN = 20
LINE_NUMBER_LEFT_INSET = 4
LINE_NUMBER_WIDTH_SAMPLE = " 999999"

# Light border gray from the existing UI palette, softer than the near-black digits.
_COLUMN_MARKER_COLOR = Gdk.RGBA()
_COLUMN_MARKER_COLOR.parse(EDITOR_RULE)


def _css_font_stack(family: str) -> str:
    """Turn a saved family or CSS font stack into a safe CSS font-family value."""
    names = [part.strip().strip('"').strip("'") for part in family.split(",")]
    families = [name for name in names if name]
    if not families:
        families = [
            part.strip().strip('"')
            for part in EDITOR_FONT_STACK.split(",")
            if part.strip().strip('"')
        ]
    if "monospace" not in families:
        families.extend(["ui-monospace", "monospace"])
    return ", ".join(
        f'"{name}"' if any(char.isspace() for char in name) else name
        for name in families
    )


def _set_line_renderer_width(renderer: GtkSource.GutterRendererText) -> None:
    """Reserve one space + six digits in the right-aligned gutter."""
    renderer.set_xpad(0)
    renderer.set_xalign(1.0)
    rendered_width, _height = renderer.measure_markup(LINE_NUMBER_WIDTH_SAMPLE)
    renderer.set_size_request(rendered_width, -1)


def _reapply_line_renderer_width(renderer: GtkSource.GutterRendererText) -> bool:
    """Reapply renderer width after GTK has restyled its font."""
    _set_line_renderer_width(renderer)
    return False


def _left_gutter_width(view: GtkSource.View) -> int:
    """Return currently allocated left-gutter width."""
    renderer = view.get_gutter(Gtk.TextWindowType.LEFT).get_first_child()
    if renderer is None:
        return 0
    return int(renderer.get_width())


def _x_column81_x(view: GtkSource.View) -> float:
    """Return fixed-ruler x after 80 rendered `x`s; shorter-line fallback."""
    layout = view.create_pango_layout("x" * (COLUMN_MARGIN - 1))
    character_width, _height = layout.get_pixel_size()
    visible_rect = view.get_visible_rect()
    return float(
        view.get_left_margin()
        + _left_gutter_width(view)
        + character_width
        - visible_rect.x
    )


def _column81_x(view: GtkSource.View) -> float:
    """Return x after first80 rendered chars on current line, `x`×80 fallback."""
    buffer = view.get_buffer()
    insertion = buffer.get_iter_at_mark(buffer.get_insert())
    line = insertion.get_line()
    found, line_end = buffer.get_iter_at_line_offset(line, COLUMN_MARGIN - 1)
    if (
        found
        and line_end.get_line() == line
        and line_end.get_line_offset() == COLUMN_MARGIN - 1
    ):
        strong, _weak = view.get_cursor_locations(line_end)
        rendered_x, _rendered_y = view.buffer_to_window_coords(
            Gtk.TextWindowType.WIDGET, strong.x, strong.y
        )
        return float(rendered_x)
    return _x_column81_x(view)


def _draw_column_marker(_area, ctx, _width: int, height: int, view, marker) -> None:
    """Draw vertical dark-gray marker at first 80 rendered characters."""
    source_x = _column81_x(view)
    translated = view.translate_coordinates(marker, source_x, 0)
    if translated is None:
        return
    if len(translated) == 3:
        converted, marker_x, _marker_y = translated
        if not converted:
            return
    else:
        marker_x, _marker_y = translated
    ctx.set_source_rgba(
        _COLUMN_MARKER_COLOR.red,
        _COLUMN_MARKER_COLOR.green,
        _COLUMN_MARKER_COLOR.blue,
        _COLUMN_MARKER_COLOR.alpha,
    )
    ctx.set_line_width(1)
    x = marker_x + 0.5
    ctx.move_to(x, 0)
    ctx.line_to(x, height)
    ctx.stroke()


class Editor(Gtk.Box):
    """A SourceView editor with built-in line numbers and search highlighting."""

    def __init__(self) -> None:
        """Initialize the editor widget."""
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        self.set_vexpand(True)
        self.set_hexpand(True)

        self._buffer = GtkSource.Buffer()
        self._buffer.set_highlight_matching_brackets(False)
        self._buffer.set_enable_undo(True)

        self._view = GtkSource.View.new_with_buffer(self._buffer)
        self._view.set_show_line_numbers(True)
        self._view.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
        # The fixed white page supplies the 20px frame; the view fills its
        # interior, so text keeps that gap at every scroll position.
        self._view.set_left_margin(EDITOR_LEFT_MARGIN)
        self._view.set_right_margin(0)
        self._view.set_top_margin(0)
        self._view.set_bottom_margin(0)
        self._view.set_show_right_margin(False)
        line_renderer = self._view.get_gutter(Gtk.TextWindowType.LEFT).get_first_child()
        self._line_renderer = line_renderer
        if line_renderer is not None:
            _set_line_renderer_width(line_renderer)
            line_renderer.add_css_class("line-numbers")
            GLib.idle_add(_reapply_line_renderer_width, line_renderer)
        self._view.set_monospace(False)
        self._view.set_tab_width(4)
        self._view.set_insert_spaces_instead_of_tabs(True)
        self._view.set_highlight_current_line(False)
        self._view.set_halign(Gtk.Align.FILL)
        self._view.set_hexpand(True)
        self._view.set_size_request(0, -1)
        self._view.add_css_class("mark-office")

        self._search_settings = GtkSource.SearchSettings()
        self._search_context = GtkSource.SearchContext.new(
            self._buffer, self._search_settings
        )
        self._search_context.set_highlight(True)

        self._scroll = Gtk.ScrolledWindow()
        self._scroll.set_child(self._view)
        self._scroll.set_vexpand(True)
        self._scroll.set_hexpand(True)
        self._scroll.set_policy(Gtk.PolicyType.EXTERNAL, Gtk.PolicyType.EXTERNAL)
        self._scroll.set_kinetic_scrolling(True)

        # Fixed white page: its padding is the permanent text frame, while the
        # scrolled window (and therefore the text) is inset inside it.
        self._page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        self._page.add_css_class("mark-office-page")
        self._page.set_hexpand(True)
        self._page.set_vexpand(True)

        # The marker overlays only the scroll area, i.e. the white page
        # interior: it never crosses the margin frame or the gray page offset.
        self._scroll_overlay = Gtk.Overlay()
        self._scroll_overlay.set_child(self._scroll)
        self._scroll_overlay.set_hexpand(True)
        self._scroll_overlay.set_vexpand(True)
        self._page.append(self._scroll_overlay)

        self._canvas = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        self._canvas.add_css_class("document-canvas")
        self._canvas.set_hexpand(True)
        self._canvas.set_vexpand(True)
        self._canvas.append(self._page)

        self._column_marker = Gtk.DrawingArea()
        self._column_marker.set_can_target(False)
        self._column_marker.set_hexpand(True)
        self._column_marker.set_vexpand(True)
        self._column_marker.set_draw_func(
            _draw_column_marker, self._view, self._column_marker
        )
        self._scroll_overlay.add_overlay(self._column_marker)
        self._scroll.get_vadjustment().connect(
            "value-changed", lambda *_args: self._column_marker.queue_draw()
        )
        self._scroll.get_hadjustment().connect(
            "value-changed", lambda *_args: self._column_marker.queue_draw()
        )
        self._scroll.connect(
            "notify::width", lambda *_args: self._column_marker.queue_draw()
        )

        self._v_scrollbar = Gtk.Scrollbar(
            orientation=Gtk.Orientation.VERTICAL,
            adjustment=self._scroll.get_vadjustment(),
        )
        self._v_scrollbar.add_css_class("document-v-scrollbar")
        self._h_scrollbar = Gtk.Scrollbar(
            orientation=Gtk.Orientation.HORIZONTAL,
            adjustment=self._scroll.get_hadjustment(),
        )
        self._h_scrollbar.add_css_class("document-h-scrollbar")
        self._h_scrollbar.set_hexpand(True)

        self._scroll_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        self._scroll_row.set_margin_start(LINE_NUMBER_LEFT_INSET)
        self._scroll_row.set_vexpand(True)
        self._scroll_row.set_hexpand(True)
        self._scroll_row.append(self._canvas)
        self._scroll_row.append(self._v_scrollbar)

        self._scroll_container = Gtk.Box(
            orientation=Gtk.Orientation.VERTICAL, spacing=10
        )
        self._scroll_container.set_vexpand(True)
        self._scroll_container.set_hexpand(True)
        self._scroll_container.append(self._scroll_row)
        self._scroll_container.append(self._h_scrollbar)
        self.append(self._scroll_container)

        self._buffer.connect("mark-set", self._on_mark_set)
        self._buffer.connect("changed", lambda *_args: self._column_marker.queue_draw())
        self._apply_colors()

    def _on_mark_set(self, _buf, _iter, mark) -> None:
        """Scroll insertion cursor into view, including at document bottom."""
        if mark == self._buffer.get_insert():
            self.scroll_to_cursor()
            self._column_marker.queue_draw()

    def get_buffer(self) -> GtkSource.Buffer:
        """Return the underlying GtkSource.Buffer."""
        return self._buffer

    def get_text(self) -> str:
        """Return the full buffer content as a string."""
        start = self._buffer.get_start_iter()
        end = self._buffer.get_end_iter()
        return self._buffer.get_text(start, end, include_hidden_chars=False)

    def set_text(self, text: str) -> None:
        """Replace the entire buffer content with *text*.

        Undo is temporarily disabled so the wholesale replacement is not
        recorded in (nor complained about by) the undo stack.
        """
        undo = self._buffer.get_enable_undo()
        self._buffer.set_enable_undo(False)
        self._buffer.set_text(text)
        self._buffer.set_enable_undo(undo)
        self._buffer.set_modified(False)

    def insert_at_cursor(self, text: str) -> None:
        """Insert *text* at the current cursor position."""
        self._buffer.begin_user_action()
        self._buffer.insert_at_cursor(text, -1)
        self._buffer.end_user_action()

    def delete_selection(self) -> None:
        """Delete the currently selected text."""
        if self._buffer.get_has_selection():
            start, end = self._buffer.get_selection_bounds()
            self._buffer.begin_user_action()
            self._buffer.delete(start, end)
            self._buffer.end_user_action()

    def select_all(self) -> None:
        """Select the entire document."""
        self._view.grab_focus()
        buf = self._buffer
        buf.select_range(buf.get_start_iter(), buf.get_end_iter())

    def get_selection_bounds(self) -> tuple[Gtk.TextIter, Gtk.TextIter] | None:
        """Return (start, end) iterators of the selection, or None."""
        if self._buffer.get_has_selection():
            return self._buffer.get_selection_bounds()
        return None

    def get_selected_text(self) -> str:
        """Return the currently selected text, or an empty string."""
        bounds = self.get_selection_bounds()
        if bounds is None:
            return ""
        start, end = bounds
        return self._buffer.get_text(start, end, include_hidden_chars=False)

    def replace_selection(self, text: str) -> None:
        """Replace the current selection with *text*, or insert at cursor."""
        self._buffer.begin_user_action()
        if self._buffer.get_has_selection():
            start, end = self._buffer.get_selection_bounds()
            self._buffer.delete(start, end)
            self._buffer.insert(start, text, -1)
        else:
            self._buffer.insert_at_cursor(text, -1)
        self._buffer.end_user_action()

    def wrap_selection(self, wrapper: str) -> None:
        """Surround the selection with *wrapper*, or place a pair at the cursor."""
        bounds = self.get_selection_bounds()
        self._buffer.begin_user_action()
        if bounds is not None:
            start, end = bounds
            selected = self._buffer.get_text(start, end, include_hidden_chars=False)
            self._buffer.delete(start, end)
            replacement = f"{wrapper}{selected}{wrapper}"
            self._buffer.insert(start, replacement, -1)
            new_end = start.copy()
            new_end.forward_chars(len(replacement))
            self._buffer.select_range(start, new_end)
        else:
            self._buffer.insert_at_cursor(f"{wrapper}{wrapper}", -1)
            cursor = self._buffer.get_iter_at_mark(self._buffer.get_insert())
            cursor.backward_chars(len(wrapper))
            self._buffer.place_cursor(cursor)
        self._buffer.end_user_action()

    def undo(self) -> bool:
        """Undo the last editing action."""
        return self._buffer.undo()

    def redo(self) -> bool:
        """Redo the last undone editing action."""
        return self._buffer.redo()

    def get_current_line_number(self) -> int:
        """Return the 1-based line number of the cursor."""
        mark = self._buffer.get_insert()
        iter_ = self._buffer.get_iter_at_mark(mark)
        return iter_.get_line() + 1

    def get_line_count(self) -> int:
        """Return the total number of lines in the buffer."""
        return self._buffer.get_line_count()

    def get_line_text(self, line_number: int) -> str:
        """Return the text of the 1-based *line_number* (without trailing newline)."""
        _, iter_ = self._buffer.get_iter_at_line(line_number - 1)
        end = iter_.copy()
        if not end.ends_line():
            end.forward_to_line_end()
        return self._buffer.get_text(iter_, end, include_hidden_chars=False)

    def replace_line(self, line_number: int, new_text: str) -> None:
        """Replace the content of the 1-based *line_number* with *new_text*."""
        _, start = self._buffer.get_iter_at_line(line_number - 1)
        end = start.copy()
        if not end.ends_line():
            end.forward_to_line_end()
        self._buffer.begin_user_action()
        self._buffer.delete(start, end)
        self._buffer.insert(start, new_text, -1)
        self._buffer.end_user_action()

    def get_cursor_iter(self) -> Gtk.TextIter:
        """Return a TextIter at the current cursor position."""
        return self._buffer.get_iter_at_mark(self._buffer.get_insert())

    def scroll_to_cursor(self) -> None:
        """Scroll cursor into view; at document bottom stop inside editor viewport."""
        mark = self._buffer.get_insert()
        iter_ = self._buffer.get_iter_at_mark(mark)
        iter_rect = self._view.get_iter_location(iter_)
        adjustment = self._scroll.get_vadjustment()
        page_size = adjustment.get_page_size()
        viewport_top = adjustment.get_value()
        iter_top = iter_rect.y
        iter_bottom = iter_rect.y + max(iter_rect.height, 1)

        if page_size <= 0:
            self._view.scroll_mark_onscreen(mark)
            return
        if iter_top < viewport_top:
            self._view.scroll_to_iter(iter_, 0.0, True, 0.5, 0.0)
        elif iter_bottom > viewport_top + page_size:
            self._view.scroll_to_iter(iter_, 0.0, True, 0.5, 1.0)
        else:
            self._view.scroll_mark_onscreen(mark)

    def clear(self) -> None:
        """Clear the entire buffer content and reset the modification state."""
        self.set_text("")

    def set_modified(self, modified: bool) -> None:
        """Mark the buffer as modified or unmodified."""
        self._buffer.set_modified(modified)

    _size_provider: Gtk.CssProvider | None = None
    _family_provider: Gtk.CssProvider | None = None

    def _refresh_font_metrics(self) -> None:
        """Recalculate gutter width, marker location, and rendered line numbers."""
        if self._line_renderer is not None:
            _set_line_renderer_width(self._line_renderer)
            GLib.idle_add(_reapply_line_renderer_width, self._line_renderer)
        self._column_marker.queue_draw()

    def set_font_size(self, size: int) -> None:
        """Set the editor font size in points via CSS."""
        css = f".mark-office {{ font-size: {size}pt; }}"
        if self._size_provider is None:
            self._size_provider = Gtk.CssProvider()
            Gtk.StyleContext.add_provider_for_display(
                Gdk.Display.get_default(),
                self._size_provider,
                Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION,
            )
        self._size_provider.load_from_string(css)
        self._refresh_font_metrics()

    def set_font_family(self, family: str) -> None:
        """Set the editor font family (or monospace stack) via CSS."""
        css = f".mark-office {{ font-family: {_css_font_stack(family)}; }}"
        if self._family_provider is None:
            self._family_provider = Gtk.CssProvider()
            Gtk.StyleContext.add_provider_for_display(
                Gdk.Display.get_default(),
                self._family_provider,
                Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION,
            )
        self._family_provider.load_from_string(css)
        self._refresh_font_metrics()

    def focus(self) -> None:
        """Transfer keyboard focus to the editor view."""
        self._view.grab_focus()

    def replace_all(
        self, find_text: str, replace_text: str, use_regex: bool = False
    ) -> int:
        """Replace every occurrence of *find_text* with *replace_text*.

        When *use_regex* is True the search string is treated as a regular
        expression.  Returns the number of replacements made.
        """
        content = self.get_text()
        if use_regex:
            pattern = re.compile(find_text)
            new_content, count = re.subn(pattern, replace_text, content)
        else:
            new_content = content.replace(find_text, replace_text)
            count = content.count(find_text)
        if count > 0:
            self.set_text(new_content)
        return count

    def set_search_pattern(self, pattern: str, case_sensitive: bool = False) -> None:
        """Highlight all occurrences of *pattern* in the buffer."""
        if not pattern:
            self._search_settings.set_search_text(None)
        else:
            self._search_settings.set_search_text(pattern)
            self._search_settings.set_case_sensitive(case_sensitive)

    def clear_search(self) -> None:
        """Remove all search highlights from the buffer."""
        self._search_settings.set_search_text(None)

    _color_provider: Gtk.CssProvider | None = None

    def _apply_colors(self) -> None:
        """Apply the fixed light editor colors."""
        css = f"""
        .document-canvas {{ background: {EDITOR_CANVAS}; }}
        .mark-office-page {{
            background: {EDITOR_BG};
            color: {EDITOR_FG};
        }}
        .mark-office {{ color: {EDITOR_FG}; }}
        .mark-office gutterrenderer.line-numbers,
        .mark-office .line-numbers {{ color: {EDITOR_FG}; }}
        """
        if self._color_provider is None:
            self._color_provider = Gtk.CssProvider()
            Gtk.StyleContext.add_provider_for_display(
                Gdk.Display.get_default(),
                self._color_provider,
                Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION,
            )
        self._color_provider.load_from_string(css)
