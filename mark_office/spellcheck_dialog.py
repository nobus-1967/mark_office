"""GTK dialog for Markdown-aware spell checking."""

from __future__ import annotations

import contextlib

import gi

gi.require_version("Adw", "1")
gi.require_version("Gtk", "4.0")

from gi.repository import Adw, Gtk

from mark_office.spellcheck import (
    SpellIssue,
    find_spelling_issues,
    installed_dictionary_languages,
    replace_issue,
    replace_issues,
)


class SpellCheckDialog(Adw.Dialog):
    """Scan Markdown prose and correct misspellings one at a time or globally."""

    def __init__(self, editor, checker=None) -> None:
        """Initialize spell checking for *editor* using *checker*."""
        super().__init__()
        self.set_title("Spell Check")
        self.set_content_width(540)

        self._editor = editor
        self._checker = checker
        self._issues: list[SpellIssue] = []
        self._index = 0
        self._syncing_suggestions = False

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        box.set_margin_top(24)
        box.set_margin_bottom(24)
        box.set_margin_start(24)
        box.set_margin_end(24)

        self._summary = Gtk.Label(label="Checking document...")
        self._summary.set_xalign(0.0)
        box.append(self._summary)

        self._word = Gtk.Label(label="")
        self._word.add_css_class("title-3")
        self._word.set_xalign(0.0)
        self._word.set_wrap(True)
        box.append(self._word)

        self._context = Gtk.Label(label="")
        self._context.set_xalign(0.0)
        self._context.set_wrap(True)
        self._context.add_css_class("dim-label")
        box.append(self._context)

        replacement_label = Gtk.Label(label="Replace with:")
        replacement_label.set_xalign(0.0)
        box.append(replacement_label)

        self._replacement = Gtk.Entry()
        self._replacement.set_hexpand(True)
        self._replacement.connect("activate", lambda _entry: self._on_replace())
        box.append(self._replacement)

        suggestions_label = Gtk.Label(label="Suggestions:")
        suggestions_label.set_xalign(0.0)
        box.append(suggestions_label)

        self._suggestions = Gtk.DropDown.new_from_strings([])
        self._suggestions.set_hexpand(True)
        self._suggestions.connect("notify::selected", self._on_suggestion_selected)
        box.append(self._suggestions)

        current_language = ""
        if checker is not None:
            with contextlib.suppress(AttributeError, TypeError):
                current_language = checker.get_language() or ""
        language_choices = list(set(installed_dictionary_languages()))
        if current_language and current_language not in language_choices:
            language_choices.append(current_language)
        language_choices.sort(key=str.casefold)
        language_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self._language = Gtk.DropDown.new_from_strings(language_choices)
        self._language.set_hexpand(True)
        self._language.set_enable_search(True)
        language_box.append(self._language)
        language_button = Gtk.Button(label="Set Language")
        language_button.connect("clicked", lambda _button: self._on_language())
        language_box.append(language_button)
        box.append(language_box)

        if current_language:
            for index, language in enumerate(language_choices):
                if language == current_language:
                    self._language.set_selected(index)
                    break

        button_row1 = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        button_row1.set_halign(Gtk.Align.CENTER)
        button_row1.set_margin_top(8)
        self._replace_button = Gtk.Button(label="Replace")
        self._replace_button.add_css_class("suggested-action")
        self._replace_button.connect("clicked", lambda _button: self._on_replace())
        button_row1.append(self._replace_button)
        self._replace_all_button = Gtk.Button(label="Replace All")
        self._replace_all_button.connect(
            "clicked", lambda _button: self._on_replace_all()
        )
        button_row1.append(self._replace_all_button)
        self._skip_button = Gtk.Button(label="Skip")
        self._skip_button.connect("clicked", lambda _button: self._on_skip())
        button_row1.append(self._skip_button)
        box.append(button_row1)

        button_row2 = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        button_row2.set_halign(Gtk.Align.CENTER)
        self._add_dictionary_button = Gtk.Button(label="Add to Dictionary")
        self._add_dictionary_button.connect(
            "clicked", lambda _button: self._on_add_dictionary()
        )
        button_row2.append(self._add_dictionary_button)
        self._ignore_button = Gtk.Button(label="Ignore")
        self._ignore_button.connect("clicked", lambda _button: self._on_ignore())
        button_row2.append(self._ignore_button)
        close_button = Gtk.Button(label="Close")
        close_button.connect("clicked", lambda _button: self.close())
        button_row2.append(close_button)
        box.append(button_row2)

        self.set_child(box)
        self._refresh()

    def _current_issue(self) -> SpellIssue | None:
        """Return current issue or ``None`` when scanning is complete."""
        if not self._issues or self._index >= len(self._issues):
            return None
        return self._issues[self._index]

    def _refresh(self) -> None:
        """Re-scan current Markdown source and show first misspelling."""
        if self._checker is None:
            self._issues = []
            self._index = 0
            self._summary.set_text("Spell checking unavailable")
            self._word.set_text("libspelling or a dictionary backend is missing.")
            self._context.set_text("")
            self._set_suggestions([])
            self._set_action_sensitivity(False)
            return
        self._issues = find_spelling_issues(self._editor.get_text(), self._checker)
        self._index = 0
        self._show_current()

    def _show_current(self) -> None:
        """Render current misspelling + suggestions."""
        issue = self._current_issue()
        if issue is None:
            completed = bool(self._checker is not None)
            if self._checker is None:
                self._summary.set_text("Spell checking unavailable")
                self._word.set_text("No spell-checking backend.")
            elif self._index >= len(self._issues) and self._issues:
                self._summary.set_text("Spell check complete")
                self._word.set_text("No further misspellings in this scan.")
            elif completed:
                self._summary.set_text("Spell check complete")
                self._word.set_text("No misspellings found.")
            else:
                self._summary.set_text("Spell checking unavailable")
                self._word.set_text("No spell-checking backend.")
            self._context.set_text("")
            self._set_suggestions([])
            self._replacement.set_text("")
            self._set_action_sensitivity(False)
            return

        self._summary.set_text(f"Misspelling {self._index + 1} of {len(self._issues)}")
        self._word.set_text(issue.word)
        self._context.set_text(issue.context)
        self._set_suggestions(issue.suggestions)
        if issue.suggestions:
            self._replacement.set_text(issue.suggestions[0])
        else:
            self._replacement.set_text(issue.word)
        self._set_action_sensitivity(True)

    def _set_action_sensitivity(self, enabled: bool) -> None:
        """Enable correction buttons only when an issue is selected."""
        for button in (
            self._replace_button,
            self._replace_all_button,
            self._skip_button,
            self._add_dictionary_button,
            self._ignore_button,
        ):
            button.set_sensitive(enabled)

    def _set_suggestions(self, suggestions: list[str]) -> None:
        """Populate suggestion dropdown."""
        self._syncing_suggestions = True
        try:
            model = Gtk.StringList.new(suggestions)
            self._suggestions.set_model(model)
            if suggestions:
                self._suggestions.set_selected(0)
        finally:
            self._syncing_suggestions = False

    def _on_suggestion_selected(self, dropdown, _pspec) -> None:
        """Copy chosen suggestion into replacement entry."""
        if self._syncing_suggestions:
            return
        item = dropdown.get_selected_item()
        if item is not None:
            self._replacement.set_text(item.get_string())

    def _replacement_text(self) -> str:
        """Return replacement entry text."""
        return self._replacement.get_text()

    def _on_replace(self, *_args) -> None:
        """Replace current misspelling."""
        issue = self._current_issue()
        if issue is None:
            return
        replace_issue(self._editor, issue, self._replacement_text())
        self._editor.focus()
        self._refresh()

    def _on_replace_all(self, *_args) -> None:
        """Replace every same misspelling in checkable source regions."""
        issue = self._current_issue()
        if issue is None:
            return
        word = issue.word.casefold()
        matching = [
            candidate for candidate in self._issues if candidate.word.casefold() == word
        ]
        replace_issues(self._editor, matching, self._replacement_text())
        self._editor.focus()
        self._refresh()

    def _on_skip(self, *_args) -> None:
        """Skip current misspelling in this scan."""
        if self._current_issue() is None:
            return
        self._index += 1
        self._show_current()

    def _on_add_dictionary(self, *_args) -> None:
        """Add current word to checker dictionary."""
        issue = self._current_issue()
        if issue is None:
            return
        add_word = getattr(self._checker, "add_word", None)
        if add_word is not None:
            add_word(issue.word)
        self._refresh()

    def _on_ignore(self, *_args) -> None:
        """Ignore current word for this checker/session."""
        issue = self._current_issue()
        if issue is None:
            return
        ignore_word = getattr(self._checker, "ignore_word", None)
        if ignore_word is not None:
            ignore_word(issue.word)
        self._refresh()

    def _on_language(self, *_args) -> None:
        """Set dictionary language, e.g. ``en_US`` or ``ru_RU``."""
        if self._checker is None:
            return
        selected_item = self._language.get_selected_item()
        if selected_item is None:
            return
        language = selected_item.get_string().strip()
        if not language:
            return
        set_property = getattr(self._checker, "set_property", None)
        if not callable(set_property):
            return
        try:
            set_property("language", language)
        except (AttributeError, TypeError):
            return
        self._refresh()
