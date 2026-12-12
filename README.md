# Mark Office

![Mark Office RC2](./assets/images/mark-office-RC2.png)

Based on [`Mark Editor`](https://github.com/nobus-1967/mark_editor).

`Mark Office` version **0.9.1 (2026.12)** is a local Markdown editor built with `Python 3`, `GTK4`, `libadwaita`, `GtkSourceView 5`, `WebKitGTK 6` and `markdown2html5-base`. It keeps documents as ordinary Markdown while providing a Google Docs-style document page, menu bar, toolbar, zoom, printing, statistics, local HTML5 / PDF / plain-text export.

No cloud account, telemetry or internet connection is required for local editing and conversion. Bundled `Full Markdown Functionality Reference` ([Markdown](./assets/docs/markdown2html5-base.md) or [PDF](./assets/docs/markdown2html5-base.pdf)), `Keyboard Shortcuts Cheat Sheet` ([Markdown](./assets/docs/cheatsheet.md) or [PDF](./assets/docs/cheatsheet.pdf)) are local. `Help → Markdown Guide` opens the external [`Markdown Guide`](https://www.markdownguide.org/) resource in the default browser.

## Features

The main functions of the editor:

- Supports standard Markdown, GFM extensions, smart typography, table footers, hidden comments, language markers, ruby annotations for phonetic guides and other add-ons.
- select all text;
- edit (cut / copy / paste);
- delete lines (blocks of text);
- undo / redo operations;
- find and replace text;
- format text (bold, italic, underline, strikethrough, subscript, superscript, inline code, marked text);
- add links and footnotes;
- insert header IDs and add, generate, regenerate or remove a table of contents (TOC);
- label parts of text as headings, paragraphs, ordered or unordered lists, blockquotes, comments, etc.;
- add task lists (checkboxes);
- add fenced code blocks;
- add tables with footers and cell alignment;
- add links to images;
- add horizontal rules;
- add language markers (from a drop-down list of common tags or a custom BCP 47 tag);
- insert ruby annotations (furigana in Japanese texts);
- insert comments (hidden in HTML5 / PDF output);
- define YAML Front Matter tags;
- clear formatting;
- add emoji;
- do some typographic replacements;
- create new files, open and save files (including `Save As` action using a new file name) through native GTK4 file chooser dialogs, pass a file path on the command line or open it from the file manager, and automatically reload files changed externally;
- quick view Markdown files in a built-in GTK4 / WebKit window with embedded CSS3 styles;
- export files to other formats (HTML5 in portrait, plain text and PDF in portrait or landscape);
- use commands from menus or shortcuts for operations.

New features in Mark Office (not implemented in Mark Editor):

- Google Docs-style header (`Mark Office - document name`), menus, toolbar and document status;
- `Spell Check...` — Markdown-aware checking of prose, headings, lists, blockquotes, table cells, link text, image alt and footnote text; excludes YAML Front Matter, inline / fenced code, URLs / destinations / sources / titles, HTML, hidden comments, Markdown markers, language and header IDs, footnote IDs and furigana (through Enchant and installed system / provider dictionaries);
- `Statistics` — extended statistics;
- `Zoom percentage` — `50%`, `75%`, `90%`, `100%`, `110%`, `125%`, `150%`, `175%`, `200%`, `300%` (other percentages supported programmatically);
- persistent last window width & height, `Editor Font...` family & size.

## Requirements

- Python >= 3.10
- GTK 4 (>= 4.12); libadwaita 1; GtkSourceView 5; WebKitGTK 6.0
- PyGObject >= 3.50
- [markdown2html5-base](https://github.com/nobus-1967/markdown2html5-base) >= 1.1.0
- Chromium in headless mode for PDF export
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

Obtain original `.aff` + `.dic` sources, for example [upstream](https://chromium.googlesource.com/chromium/deps/hunspell_dictionaries), or install a matching Hunspell dictionary. Chromium `.bdic` files are not read by Enchant / Hunspell.

System dictionaries in `/usr/share/hunspell` work. Additional dictionaries can be placed in `~/.config/enchant/hunspell/` or `$ENCHANT_CONFIG_DIR/hunspell/`; `/usr/share/myspell`, `/usr/share/myspell/dicts` and provider-specific system/user directories are also checked. Language tags use Enchant / Hunspell form `en_US`, `ru_RU`, `uk_UA`, `de_DE`, `fr_FR`, `en_GB`, not Chromium `en-US`. Use `Set Language` in `Spell Check`.

## Run locally

In the following examples, it is assumed that the downloaded application is located in the `~/mark-office` folder.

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

Outputs in `dist/`:

- `mark_office-0.9.1.tar.gz`
- `mark_office-0.9.1-py3-none-any.whl`
- `MarkOffice-0.9.1-x86_64.AppImage`

AppImage building uses the bundled `appimagetool` (or `appimagetool` on `PATH`), plus GTK4 / libadwaita / GtkSourceView / WebKitGTK runtime libraries. Run the AppImage with `--appimage-extract-and-run` when FUSE is unavailable.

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

| Command      | Shortcut     | Chosen because                                                           |
| ------------ | -----------  | ------------------------------------------------------------------------ |
| Print...     | `Ctrl+P`     | standard print shortcut; not previously used                             |
| Statistics   | `Ctrl+Alt+W` | `Ctrl+Shift+C` is already Todo List; `Ctrl+Shift+W` is Language Wrapping |
| Zoom Reset   | `Ctrl+0`     | standard reset-zoom shortcut; not previously used                        |

Zoom percentage can also be selected from the toolbar dropdown. Existing zoom shortcuts remain `Ctrl+=`, `Ctrl++`, `Ctrl+-`.

## Cache and configuration

- Config: `~/.config/mark_office/theme.json`
- Cache: `~/.cache/mark_office/`
- Unsaved documents: `~/.cache/mark_office/Temp.md`
- Temporary `~*.md` / `~*.html` files are removed when documents / windows close.

## Icons

Interface icons are taken from `Adwaita Icon Theme` ([upstream `51.0`](https://gitlab.gnome.org/GNOME/adwaita-icon-theme)), licenses are in `assets/icon-licenses/adwaita/`. Thirty-four command-named bundled SVGs use `mo_<name>.svg` pattern, live in `assets/icons/`; no system icon-theme copy is required. Toolbar buttons load their bundled SVG directly when available, avoiding name conflicts in Breeze / Papirus / Adwaita.

## How It Works

See `Test_Page` in [Markdown](./assets/test_page/Test_Page.md), [HTML5](./assets/test_page/Test_Page.html), [PDF (portrait)](./assets/test_page/Test_Page.pdf) and [PDF (landscape)](./assets/test_page/Test_Page_Landscape.pdf), [TXT](./assets/test_page/Test_Page.txt).

## License

This project is licensed under the MIT License; see the [LICENSE](LICENSE) file for details. Icon licensing follows [Adwaita Icon Theme](https://gitlab.gnome.org/GNOME/adwaita-icon-theme).
