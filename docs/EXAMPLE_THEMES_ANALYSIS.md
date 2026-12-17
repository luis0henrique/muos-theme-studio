# Analysis of the reference themes

Nine themes were supplied: Art Book Next v1, Aurora, Coffee.Time, Dot Matrix Dark, Epic White, GbOS,
MustardOS-Grid, MustardOS-Grid-Carousel and MuxRemix-Grid. All nine open, render and **re-export
byte-identically** (see `tests/test_export_validation_assets.py::test_example_theme_roundtrip`). The supplied
MustardOS-Grid archive is identical to the copy in the official `MustardOS/theme` repository.

## Structural approaches

| Theme | Resolutions | Schemes | Fonts | Glyphs | Notable |
|---|---|---|---|---|---|
| Art Book Next v1 | 640x480 only | resolution-only `default` + `muxlaunch` | none (bundled) | none (bundled) | per-item main-menu wallpapers `image/wall/muxlaunch/<item>.png`, 32-bit boot logo |
| Dot Matrix Dark, GbOS | 640x480 only | resolution-only | `font/default.bin` (+ `muxcharge.bin`) | none | GbOS draws its menu entirely with wallpapers |
| Aurora | 640x480, 720x480, 720x720 | root `global` + resolution `default` + root per-screen | `default.bin` | many folders | 6 `.muxalt` packages each carrying `scheme/global.ini` and per-resolution wallpapers; `theme_name.txt` instead of `name.txt` |
| Coffee.Time | 640x480, 720x480 | 19 files, mostly per screen | `default.bin` | many | static artwork, `background.mp4`, mixed-case `overlay.PNG` |
| Epic White | 640x480, 720x480 | root global + per-resolution | none | many | `active.txt` = `muOS` but no alternative exists |
| MustardOS-Grid / Carousel | 6 resolutions | root `global` + per-resolution `default` + per-screen | `.bin` per area (`header/`, `footer/`, `panel/`) and per resolution | none (bundled) | 7 INI alternatives, `<alt>_bootlogo.json`, `rgb/` config, a `catalogue/` folder of 500+ PNGs in the theme |
| MuxRemix-Grid | 6 resolutions | root + per-resolution | `default.bin` per resolution | full set per resolution | 10 INI alternatives, 2,200+ PNGs |

## Findings the validator now reports

- **Coffee.Time**: `[misc] ОNAVIGATION_TYPE` starts with a *Cyrillic* "О" (U+041E) in both resolution
  `muxlaunch.ini` files, so the key is never applied. It also uses `PANEL_WIDTH`, `META_CUT` and
  `COUNTER_ENABLED`, which the current frontend ignores.
- **Aurora**: `scheme/muxtester.ini` contains `DATETIME_TEXT = {{void}}`, a template placeholder that leaves
  the colour unchanged. Its `theme_name.txt` is not read (MustardOS reads `name.txt`).
- **Epic White**: `active.txt` names a `muOS` alternative that does not exist.
- **Art Book Next v1, GbOS**: their boot logos are 32-bit BMPs; the documentation requires 24-bit.
- **Several themes** have no `name.txt`, so the folder or archive name is shown instead.

## Version-dependent behaviour seen in the screenshots

- Coffee.Time sets a 2×4 grid with fully transparent cells. In the supplied screenshot no icons appear, but
  the current frontend falls back to `glyph/muxlaunch/*` for grid images, so its icons now show. The preview
  follows the current source.
- The Carousel and Grid screenshots show raster grid images and status icons at their native size. The
  current source zooms raster glyphs to the automatic size unless the user picks *Native*. Set the
  Device Settings panel to *Native* to match those screenshots.

## Consequences for the editor design

- A theme can define any subset of layers, including resolution-only themes. The editor never assumes a root
  `scheme/` folder exists, and it writes new values into the file that is already in effect.
- Resolution files replace root files, so "where defined" is the safest default edit target.
- `.muxalt` content can replace any file, so alternatives are previewed as a virtual overlay.
- Unknown keys, legacy files (`theme_name.txt`, `collect.html`, JSON boot-logo descriptors) and
  non-standard folders are preserved untouched.
