# Mark Office

![Mark Office Final Release](./assets/images/mark-office-1_1.png)

Based on [`Mark Editor`](https://github.com/nobus-1967/mark_editor).

`Mark Office` version **1.1.1 (2026.12)** is a local Markdown editor built with `Python 3`, `GTK4`, `libadwaita`, `GtkSourceView 5` and `WebKitGTK 6`. It keeps documents as ordinary Markdown while providing a Google Docs-style document page, menu bar and toolbar, zoom, printing, statistics and local HTML5 / PDF / plain-text export.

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
- `Tools → Configure PDF Printer...` — choice of the PDF export backend (`CEF PDF Printer`, `Chromium`, or `Google Chrome`); the selected program is detected on the system and saved in settings;
- persist the last window width and height, plus the `Editor Font...` family and size;
- built-in `mark_office.markdown_to_html5` converter with embedded CSS3 and no external Markdown library.

## Requirements

- Python >= 3.10
- GTK 4 (>= 4.12); libadwaita 1; GtkSourceView 5; WebKitGTK 6.0
- PyGObject >= 3.50
- One PDF printer for PDF export (recommended: [`cef-pdf-printer`](https://github.com/nobus-1967/cef-pdf-printer); alternatives: Chromium / Google Chrome)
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

- `mark_office-1.1.1.tar.gz`
- `mark_office-1.1.1-py3-none-any.whl`
- `MarkOffice-1.1.1-x86_64.AppImage`

Building the AppImage uses the bundled `appimagetool` (or `appimagetool` on `PATH`) and requires the GTK4 / libadwaita / GtkSourceView / WebKitGTK runtime libraries. Run the AppImage with `--appimage-extract-and-run` when FUSE is unavailable.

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
  pdf_printer.py     PDF printer selection, executable detection, HTML→PDF export
  markdown_to_txt.py separate Markdown→TXT exporter (80-column frames,
                     setext headings, lists, tables, comments, links, cleanup)
  constants.py       constants
  marks.css          Google Docs-style CSS theme
assets/              bundled help, images, test pages
```

## Keyboard shortcuts

All original `Mark Editor` shortcuts remain unchanged, plus four Mark Office additions:
`Print...` (`Ctrl+P`), `Statistics` (`Ctrl+Alt+W` — `Ctrl+Shift+C` is used by Todo List and `Ctrl+Shift+W` by Language Wrapping), `Zoom Reset` (`Ctrl+=`), and `Configure PDF Printer...` (`Ctrl+Alt+P`).
`Zoom` changes the editor font size from `8 pt` to `24 pt`, default `14 pt`, step `1 pt` (`Ctrl++` in, `Ctrl+-` out, `Ctrl+=` reset).

The full list is also bundled in `assets/docs/cheatsheet.md`.

### File Operations

| Command/Dialog... | Shortcut       |
| :---              | :---:          |
| *New File*        | `Ctrl+N`       |
| *Open...*         | `Ctrl+O`       |
| *Reopen*          | `Ctrl+Shift+O` |
| *Save*            | `Ctrl+S`       |
| *Save As...*      | `Ctrl+Shift+S` |
| *Print...*        | `Ctrl+P`       |
| *Convert...*      | `Ctrl+E`       |
| *Quit*            | `Ctrl+Q`       |

### Edit Operations

| Command/Dialog...  | Shortcut       |
| :---               | :---:          |
| *Undo*             | `Ctrl+Z`       |
| *Redo*             | `Ctrl+Shift+Z` |
| *Cut*              | `Ctrl+X`       |
| *Copy*             | `Ctrl+C`       |
| *Paste*            | `Ctrl+V`       |
| *Find...*          | `Ctrl+F`       |
| *Replace...*       | `Ctrl+R`       |
| *Select All*       | `Ctrl+A`       |
| *Remove Selection* | `Ctrl+Shift+A` |
| *Line Up*          | `Ctrl+Up`      |
| *Line Down*        | `Ctrl+Down`    |
| *Delete Line*      | `Ctrl+Y`       |

### Basic Formatting Operations

| Command/Dialog...  | Shortcut       |
| :---               | :---:          |
| *Bold*             | `Ctrl+B`       |
| *Italic*           | `Ctrl+I`       |
| *Underline*        | `Ctrl+U`       |
| *Strikethrough*    | `Ctrl+D`       |
| *Subscript*        | `Ctrl+Shift+B` |
| *Superscript*      | `Ctrl+Shift+P` |
| *Inline Code*      | `Ctrl+K`       |
| *Mark*             | `Ctrl+Shift+M` |
| *Hyperlink...*     | `Ctrl+L`       |
| *Clear Formatting* | `Ctrl+Shift+F` |

### Advanced Formatting Operations

| Command/Dialog...      | Shortcut       |
| :---                   | :---:          |
| *Header ID...*         | `Ctrl+H`       |
| *Header Link...*       | `Ctrl+Shift+H` |
| *TOC...*               | `Ctrl+Shift+E` |
| *Footnote...*          | `Ctrl+Shift+U` |
| *Date and Time...*     | `Ctrl+Shift+D` |
| *Language Marker...*   | `Ctrl+W`       |
| *Language Wrapping...* | `Ctrl+Shift+W` |
| *Furigana...*          | `Ctrl+Shift+J` |
| *Special Mark*         | `Ctrl+Shift+L` |

### Basic Text Block Operations

| Command/Dialog...    | Shortcut       |
| :---                 | :---:          |
| *Heading 1*          | `Ctrl+Alt+1`   |
| *Heading 2*          | `Ctrl+Alt+2`   |
| *Heading 3*          | `Ctrl+Alt+3`   |
| *Heading 4*          | `Ctrl+Alt+4`   |
| *Heading 5*          | `Ctrl+Alt+5`   |
| *Heading 6*          | `Ctrl+Alt+6`   |
| *Paragraph*          | `Ctrl+Alt+0`   |
| *Ordered List...*    | `Ctrl+G`       |
| *Unordered List*     | `Ctrl+Shift+G` |
| *Definition List...* | `Ctrl+Shift+X` |
| *Code Block...*      | `Ctrl+Shift+K` |
| *Blockquote*         | `Ctrl+Shift+Q` |
| *Table...*           | `Ctrl+T`       |
| *Add Table Row...*   | `Ctrl+Shift+R` |
| *Image...*           | `Ctrl+Shift+I` |
| *Horizontal Rule*    | `Ctrl+_`       |

### Advanced Text Block Operations

| Command/Dialog...      | Shortcut       |
| :---                   | :---:          |
| *Todo List...*         | `Ctrl+Shift+C` |
| *Table Alignment...*   | `Ctrl+Shift+T` |
| *Balance Table*        | `Ctrl+Shift+N` |
| *Comment...*           | `Ctrl+M`       |
| *YAML Front Matter...* | `Ctrl+Shift+Y` |
| *Add Indent*           | `Tab`          |
| *Remove Indent*        | `Shift+Tab`    |
| *Line Break*           | `Ctrl+\`       |

### View Settings

| Command/Dialog...  | Shortcut     |
| :---               | :---:        |
| *Editor Font...*   | `Ctrl+Alt+F` |
| *Zoom In*          | `Ctrl++`     |
| *Zoom Out*         | `Ctrl+-`     |
| *Zoom Reset*       | `Ctrl+=`     |
| *Quick View*       | `Ctrl+Alt+V` |

### Tools

| Command/Dialog...          | Shortcut     |
| :---                       | :---:        |
| *Configure PDF Printer...* | `Ctrl+Alt+P` |
| *Spell Check...*           | `F7`         |
| *Statistics*               | `Ctrl+Alt+W` |

## PDF printer configuration

Open `Tools → Configure PDF Printer...` (`Ctrl+Alt+P`) and select one of the three toggles:
`CEF PDF Printer` (recommended), `Chromium`, or `Google Chrome`.

- On every open, Mark Office detects installed executables (common distribution-specific names) and shows status for each option.
- If `~/.config/mark_office/settings.json` has no PDF printer record (`pdf_printer` / `pdf_printer_command`), Mark Office auto-selects the first installed printer in that order and saves it immediately.
- If no supported printer is installed, Mark Office shows a warning and does not write printer settings.
- Unavailable printers are shown as not installed and their radio buttons are disabled. Select an installed printer and press `Save` to store it for `Convert...`; press `Cancel` to close without changes.
- If you press `Save` for a printer that is no longer available, Mark Office shows a warning and keeps settings unchanged. If a saved printer/command becomes stale, Mark Office tries to re-detect an installed command for the same printer; if the printer is gone, export shows a `Configure PDF Printer...` hint.

For the recommended backend, install [`cef-pdf-printer`](https://github.com/nobus-1967/cef-pdf-printer) (`sudo make install` installs `/usr/local/bin/cef-pdf-printer` and `man cef-pdf-printer`). Its header/footer and A4 page layout are already configured for Mark Office; for Chromium / Google Chrome, headless `--print-to-pdf` is used without header/footer. If no printer is configured or installed, `Convert...` to PDF suggests installing one and configuring it via `Tools → Configure PDF Printer...`.

## Cache and configuration

- Config: `~/.config/mark_office/settings.json`
- Cache: `~/.cache/mark_office/`
- Unsaved documents: `~/.cache/mark_office/Temp.md`
- Temporary `~*.md` / `~*.html` files, or `Temp.md` / `Temp.html` in the cache for read-only locations, are removed when documents or windows are closed.

## Icons

Interface icons come from the open-source icon library [Lucide](https://github.com/lucide-icons/lucide). Bundled SVGs use the `mo_<name>.svg` pattern and live in `assets/icons/`; toolbar buttons load their bundled SVG directly, so no system icon-theme copy is required.

## How It Works

See the `Test_Page` example in [Markdown](./assets/test_page/Test_Page.md), [HTML5](./assets/test_page/Test_Page.html), [PDF (portrait)](./assets/test_page/Test_Page.pdf), [PDF (landscape)](./assets/test_page/Test_Page_Landscape.pdf), and [TXT](./assets/test_page/Test_Page.txt).

## License

This project is licensed under the MIT License; see the [LICENSE](LICENSE) file for details.
