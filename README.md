# Mark Office

![Mark Office RC3](./assets/images/mark-office-RC3.png)

Based on [`Mark Editor`](https://github.com/nobus-1967/mark_editor).

`Mark Office` version **0.9.9 (2026.12)** is a local Markdown editor built with `Python 3`, `GTK4`, `libadwaita`, `GtkSourceView 5` and `WebKitGTK 6`. It keeps documents as ordinary Markdown while providing a Google Docs-style document page, menu bar and toolbar, plus zoom, printing, statistics and local HTML5 / PDF / plain-text export.

No cloud account, telemetry, or internet connection is required for local editing and conversion. The bundled `Full Markdown Functionality Reference` ([Markdown](./assets/docs/markdown-to-html5.md) or [PDF](./assets/docs/markdown-to-html5.pdf)) and `Keyboard Shortcuts Cheat Sheet` ([Markdown](./assets/docs/cheatsheet.md) or [PDF](./assets/docs/cheatsheet.pdf)) are available locally. `Help → Markdown Guide` opens the external [`Markdown Guide`](https://www.markdownguide.org/) resource in the default browser.

## Features

Main features:

- support standard Markdown, GFM extensions, smart typography, table footers, hidden comments, language markers, ruby annotations for phonetic guides, and other add-ons;
- select all text;
- edit text (cut / copy / paste);
- delete lines or blocks of text;
- undo and redo operations;
- find and replace text;
- format text (bold, italic, underline, strikethrough, subscript, superscript, inline code, marked text);
- insert links and footnotes;
- insert header IDs and add, generate, regenerate or remove a table of contents (TOC);
- label parts of text as headings, paragraphs, ordered or unordered lists, blockquotes, comments, etc.;
- add task lists (checkboxes);
- insert fenced code blocks;
- insert tables with footers and cell alignment;
- insert images;
- insert horizontal rules;
- insert language markers (from a drop-down list of common tags or a custom BCP 47 tag);
- insert ruby annotations (furigana in Japanese texts);
- insert comments (hidden in HTML5 / PDF output);
- define YAML Front Matter fields;
- clear formatting;
- insert emoji;
- apply typographic replacements;
- create new files and open or save files through native GTK4 file chooser dialogs (including `Save As` with a new file name);
- open a file path from the command line or the file manager, and automatically reload files changed externally;
- quickly preview Markdown files in a built-in GTK4 / WebKit window with embedded CSS3 styles;
- export files to other formats (HTML5 in portrait, plain text, and PDF in portrait or landscape);
- use menu commands and keyboard shortcuts.

New features in Mark Office (not available in Mark Editor):

- Google Docs-style header (`Mark Office - document name`), menus, toolbar, and document status;
- `Spell Check...` — Markdown-aware checking of prose, headings, lists, blockquotes, table cells, link text, image alt text, and footnote text; excludes YAML Front Matter, inline / fenced code, URLs / destinations / sources / titles, HTML, hidden comments, Markdown markers, language markers and header IDs, footnote IDs, and furigana (through Enchant and installed system / provider dictionaries);
- `Statistics` — extended document statistics;
- `Zoom percentage` — `50%`, `75%`, `90%`, `100%`, `110%`, `125%`, `150%`, `175%`, `200%`, `300%` (other percentages supported programmatically);
- persist the last window width and height, plus the `Editor Font...` family and size;
- built-in `mark_office.markdown_to_html5` converter with embedded CSS3 and no external Markdown library.

## Requirements

- Python >= 3.10
- GTK 4 (>= 4.12); libadwaita 1; GtkSourceView 5; WebKitGTK 6.0
- PyGObject >= 3.50
- Chromium in headless mode for PDF export
- Fonts:
  - Noto Sans, Noto Serif, Noto Sans Mono, Noto CJK (JP / SC / TC / HK / KR), and Noto Color Emoji
  - Liberation Sans, Liberation Serif, and Liberation Mono
  - Symbola
  - other fonts supported by `fontconfig`; see [Font Stacks Documentation](https://github.com/nobus-1967/fonts-stack-cjk) for alternatives
- Optional `Spell Check` runtime:
  - libspelling 1 + GI typelib `Spelling-1`
  - Enchant + backend provider, e.g. `enchant_hunspell.so`
  - Hunspell (`libhunspell`, `hunspell`) or Aspell / Nuspell / Voikko
  - dictionaries (`.aff` + `.dic`)

### Dictionaries

Currently installed Hunspell dictionaries are in `/usr/share/hunspell`. You need `.aff` + `.dic` pairs for each language, for example:

```text
/usr/share/hunspell/en_US.aff   /usr/share/hunspell/en_US.dic
/usr/share/hunspell/en_GB.aff   /usr/share/hunspell/en_GB.dic
/usr/share/hunspell/ru_RU.aff   /usr/share/hunspell/ru_RU.dic
/usr/share/hunspell/uk_UA.aff   /usr/share/hunspell/uk_UA.dic
/usr/share/hunspell/de_DE.aff   /usr/share/hunspell/de_DE.dic
/usr/share/hunspell/fr_FR.aff   /usr/share/hunspell/fr_FR.dic
/usr/share/hunspell/ja_JP.aff   /usr/share/hunspell/ja_JP.dic
/usr/share/hunspell/ko_KR.aff   /usr/share/hunspell/ko_KR.dic
```

Obtain the original `.aff` + `.dic` sources (for example, from [upstream](https://chromium.googlesource.com/chromium/deps/hunspell_dictionaries)) or install a matching Hunspell dictionary. Chromium `.bdic` files are not read by Enchant / Hunspell.

System dictionaries in `/usr/share/hunspell` work. Additional dictionaries can be placed in `~/.config/enchant/hunspell/` or `$ENCHANT_CONFIG_DIR/hunspell/`; `/usr/share/myspell`, `/usr/share/myspell/dicts`, and provider-specific system/user directories are also checked. Language tags use the Enchant / Hunspell form `en_US`, `ru_RU`, `uk_UA`, `de_DE`, `fr_FR`, `en_GB`, not the Chromium `en-US` form. Use `Set Language` in `Spell Check`.

## Run locally

The following examples assume that the application is located in the `~/mark-office` folder.

```bash
cd ~/mark-office
python3 -m mark_office.main
```

To open a document directly:

```bash
cd ~/mark-office
python3 -m mark_office.main document.md
```

After installation, the console command is `mark-office`.

## Build packages & AppImage

```bash
cd ~/mark-office
python3 -m build --sdist --wheel --no-isolation --outdir dist
python3 build_appimage.py
```

Outputs are written to `dist/`:

- `mark_office-0.9.9.tar.gz`
- `mark_office-0.9.9-py3-none-any.whl`
- `MarkOffice-0.9.9-x86_64.AppImage`

Building the AppImage uses the bundled `appimagetool` (or `appimagetool` on `PATH`), plus GTK4 / libadwaita / GtkSourceView / WebKitGTK runtime libraries. Run the AppImage with `--appimage-extract-and-run` when FUSE is unavailable.

## Layout

```
mark_office/
  __init__.py        package marker
  main.py            entry point
  application.py     Gio actions and keyboard shortcuts
  window.py          Google Docs-style GTK4 window + document commands
  editor.py          GtkSourceView Markdown editor
  dialogs.py         dialogs
  viewer.py          WebKit quick view
  helpers.py         conversion, cache, TOC, formatting helpers
  markdown_to_txt.py separate Markdown→TXT exporter (80-column frames,
                     setext headings, lists, tables, comments, links, cleanup)
  constants.py       constants
  marks.css          Google Docs-style CSS theme
assets/              bundled help, images, test pages
```

## Keyboard shortcuts

All original `Mark Editor` shortcuts remain unchanged. The full list is in `assets/docs/cheatsheet.md`. Added commands:

| Command      | Shortcut     | Chosen because                                                              |
| ------------ | ------------ | --------------------------------------------------------------------------- |
| Print...     | `Ctrl+P`     | standard print shortcut; not previously used                                |
| Statistics   | `Ctrl+Alt+W` | `Ctrl+Shift+C` is used by Todo List; `Ctrl+Shift+W` is used by Language Wrapping |
| Zoom Reset   | `Ctrl+0`     | standard shortcut for resetting zoom; not previously used                   |

Zoom percentage can also be selected from the toolbar dropdown. Existing zoom shortcuts remain `Ctrl+=`, `Ctrl++`, `Ctrl+-`.

## Cache and configuration

- Config: `~/.config/mark_office/theme.json`
- Cache: `~/.cache/mark_office/`
- Unsaved documents: `~/.cache/mark_office/Temp.md`
- Temporary `~*.md` / `~*.html` files, or `Temp.md` / `Temp.html` in the cache for read-only locations, are removed when documents or windows are closed.

## Icons

Interface icons are taken from `Adwaita Icon Theme` ([upstream `51.0`](https://gitlab.gnome.org/GNOME/adwaita-icon-theme)); licenses are in `assets/icon-licenses/adwaita/`. Thirty-four command-named bundled SVGs use the `mo_<name>.svg` pattern and live in `assets/icons/`; no system icon-theme copy is required. Toolbar buttons load their bundled SVG directly when available, avoiding name conflicts in Breeze / Papirus / Adwaita.

## How It Works

See the `Test_Page` example in [Markdown](./assets/test_page/Test_Page.md), [HTML5](./assets/test_page/Test_Page.html), [PDF (portrait)](./assets/test_page/Test_Page.pdf), [PDF (landscape)](./assets/test_page/Test_Page_Landscape.pdf), and [TXT](./assets/test_page/Test_Page.txt).

## License

This project is licensed under the MIT License; see the [LICENSE](LICENSE) file for details. Icon licensing follows [Adwaita Icon Theme](https://gitlab.gnome.org/GNOME/adwaita-icon-theme).
