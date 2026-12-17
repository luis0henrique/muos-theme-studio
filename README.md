# MustardOS Theme Studio

A desktop WYSIWYG editor for **MustardOS (formerly muOS)** themes. Open a `.muxthm`/`.zip`/folder, see the
themed interface as it appears on the handheld, move and resize elements with the mouse, edit every scheme
key in a graphical or raw editor, manage assets, validate, and export a ready-to-install `.muxthm`.

![Editor](docs/images/editor_grid_selected.png)

## Highlights

- **Interactive preview** driven by the theme's real configuration, re-implementing the MustardOS frontend's layout
  rules: header/footer flex layout, status icons, grid and carousel menus, content lists, static artwork,
  wallpapers, help/dialog/notification overlays. It renders LVGL `.bin` fonts with a port of LVGL's own
  decoder and `.ttf/.otf` through Qt.
- **Faithful configuration model.** The editor uses the frontend's 416-key scheme table, extracted from
  `theme.c` with types, defaults and limits. Layering follows MustardOS exactly: `global` → `default` →
  `<screen>`, with a resolution file replacing (not merging with) the root file, then the alternative
  (`.ini`, folder or `.muxalt`). Values are parsed the way the device parses them, so a trailing space after a
  number, a `#` before a colour or a look-alike Unicode key is shown as an error.
- **Visual editing with INI sync.** Drag, resize, nudge with the arrow keys, snap to edges, centres, guides and a
  grid. Each edit changes real keys (for example the grid panel → `[grid] LOCATION_X/Y`, `COLUMN_WIDTH`,
  `ROW_HEIGHT`) in the file you choose. Elements with no keys are shown as locked; no keys are ever invented.
- **Edit and Preview modes.** Preview mode navigates like the device (arrows, Enter/A, Esc/B, Space = help)
  across Main Menu, Explore, Collections, History, Applications, Information and Configuration, with
  switchable mock data (normal, empty, long names, many items).
- **Scheme Editor.** Every key in typed widgets (colour pickers, alpha sliders, enum drop-downs), with the
  effective value, the file it comes from, the built-in default, and actions to override, reset or open it.
- **Raw INI Editor.** Syntax highlighting, line numbers, search and replace, live device-accurate validation,
  and undoable live sync. Comments, ordering, unknown keys, CRLF line endings and spacing are preserved
  byte-for-byte.
- **Assets.** Thumbnail library, convention-aware import (it generates `image/wall/muxlaunch.png`,
  `glyph/muxconfig/general.png`, `image/grid/muxlaunch/apps_focused.png` and so on), conversion and resizing,
  image tools, a glyph browser that marks bundled fallbacks, a font manager that shows which file the font lookup
  picks for each area, a colour editor, and an `assets.muxzip` editor.
- **Resolutions.** Opening a theme selects one of its own resolution folders (a 640×480-only theme opens at
  640×480). The Resolution selector lists the theme's folders, then every other supported resolution as
  MustardOS would scale it (uniform, letterboxed by default, never distorted). *Manage Resolutions* adds,
  duplicates, renames, removes and inspects folders. *New Resolution* copies a whole folder (Copy Only) or also
  adapts the layout with property-specific rules (Copy and Adapt Layout), keeps alternatives and `.muxalt`
  packages working, flags images that need revising, and shows a reviewable summary before one undoable commit.
  A side-by-side view compares two resolutions.
- **Alternatives.** Preview any alternative (including `.muxalt` packages, read-only); create, rename, delete and
  set the default alternative.
- **Polished workspace.** Readable property names in a logically ordered Scheme Editor, a docked Colour Editor
  that changes every use of a colour in one undoable step, resizable panels that remember their size, and no
  accidental value changes from the mouse wheel.
- **Responsive.** Opening, saving, exporting, validating and creating resolutions run in the background with a
  progress bar and safe cancellation at the bottom right of the status bar.
- **Validation and export.** Structure, metadata, INI syntax, values, formats, boot-logo bit depth, fake PNGs,
  nested archives, `active.txt`, and file names that differ only by case. Safe automatic fixes run as undoable
  operations. Export packs files at the archive root, never includes editor data, then re-opens the archive
  and verifies it byte-for-byte.
- **Safety.** The original archive is never touched on open. Edits are held in memory until you save, and
  saving is atomic. Undo/Redo covers everything. A crash-recovery snapshot is kept, optional autosave is
  available, and archive extraction is protected against path traversal, symlinks and zip bombs.

## Run from source

Requires Python 3.10+.

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate      Linux/macOS: . .venv/bin/activate
pip install -r requirements.txt
python run.py                       # or: python run.py path/to/theme.muxthm
```

## Build a distributable

```bash
pip install -r requirements-dev.txt
pyinstaller --noconfirm MustardOSThemeStudio.spec   # -> dist/MustardOSThemeStudio/
```

Or run `build_windows.bat` or `build_linux.sh`, which create a venv, run the tests and build. The one-folder
build starts quickly and needs no installer.

## Tests

```bash
pip install -r requirements-dev.txt
python -m pytest -q                                   # set QT_QPA_PLATFORM=offscreen on headless Linux
MTS_EXAMPLE_THEMES=/path/to/themes python -m pytest  # adds round-trip regression tests over your themes
MTS_EXAMPLE_THEMES=github python -m pytest           # downloads the reference themes (pinned) for the feature checks
```

The suite covers INI losslessness and device value parsing, archive safety, configuration precedence, asset
lookup, the LVGL font decoder, rendering of every screen, validation, export verification, and acceptance
scenarios A–F from the specification, driven through the real GUI objects.

## Documentation

| Document | Contents |
|---|---|
| [docs/USER_GUIDE.md](docs/USER_GUIDE.md) | Workflows, panels, shortcuts |
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | Modules, data flow, extension points |
| [docs/MUSTARDOS_THEME_REFERENCE.md](docs/MUSTARDOS_THEME_REFERENCE.md) | Research findings: structure, precedence, parsing, lookups, with source references |
| [docs/PREVIEW_FIDELITY.md](docs/PREVIEW_FIDELITY.md) | What the preview reproduces, measured differences, known gaps |
| [docs/EXAMPLE_THEMES_ANALYSIS.md](docs/EXAMPLE_THEMES_ANALYSIS.md) | Analysis of the nine reference themes |
| [docs/FEATURES.md](docs/FEATURES.md) | Implemented vs pending features |

## Licence

GPL-3.0-or-later. The bundled fallback glyphs and the *Noto Sans* interface font come from
[MustardOS/internal](https://github.com/MustardOS/internal) (GPL-3.0; Noto Sans is under the OFL). The
MustardOS-Grid template comes from [MustardOS/theme](https://github.com/MustardOS/theme). Several layout
algorithms are ports of the GPL-3.0 [MustardOS frontend](https://github.com/MustardOS/frontend). See
`resources/bundled/SOURCE.txt` for the exact commits.

## Third-party assets

Toolbar icons are from [Tabler Icons](https://tabler.io/icons) (MIT licence, see
`resources/icons/LICENSE-tabler-icons.txt`). Fallback glyphs and the default font come from the MustardOS
internal repository (GPL-3.0).
