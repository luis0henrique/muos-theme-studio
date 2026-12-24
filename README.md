# MuOS Theme Studio

An **unofficial** desktop editor for **MustardOS** themes. Made with Claude, but with manual review of the code and using my (not so great) understanding of Python and PyQt6.

Disclaimer: **This project is not affiliated with, endorsed by, or associated with MustardOS or its developers.**

Open a theme with MuOS Theme Studio: choose a `.muxthm`, `.zip` file, or theme folder to see the themed interface as it appears on the handheld, move and resize elements with the mouse, edit every scheme key in a graphical or raw editor, manage assets, validate, and export a ready-to-install `.muxthm`.

![Editor](docs/images/simple_view.png)

## Highlights

- **Interactive preview**
- **Visual and real-time editing.**
- **Edit and Preview modes.**
- **Scheme and properties editor.**
- **Raw .ini editor.**
- **Manage assets (images, sounds, fonts).**
- **Support for multiple resolutions.**
- **Theme alternatives.**
- **Validation and export.**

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

The suite covers INI losslessness and device value parsing, archive safety, configuration precedence, asset lookup, the LVGL font decoder, rendering of every screen, validation, export verification, and acceptance scenarios A–F from the specification, driven through the real GUI objects.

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
