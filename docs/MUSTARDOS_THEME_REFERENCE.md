# MustardOS theme system: research findings

Sources: the documentation at https://muos.dev/themes/ (structure, images, fonts, scheme, alternative,
assets, finish, glyphs), plus the source of `MustardOS/frontend` @ `02e3ffe` (2026-11-23),
`MustardOS/internal` @ `bb67c44` and `MustardOS/theme`.

**Reference commits for 0.12 work (pinned 2026-12-17):** `MustardOS/frontend` @ `97d4e5b`,
`MustardOS/internal` @ `8c921b4`, `MustardOS/theme` @ `dea80b6a`. `core/data/frontend_facts.json` records
the frontend commit it was generated from (`tools/sync_frontend.py`). Where the documentation and the code disagree, the
**code wins**, and this file says so. Statements that could not be verified are marked *unverified*.

## 1. Package layout

A `.muxthm` is a plain ZIP with the theme files **at the archive root** (no wrapping folder). Every part is
optional, and the editor never adds empty folders.

```
name.txt version.txt credits.txt active.txt assets.muxzip theme.json(newer)
scheme/  font/  glyph/  image/  sound/  alternate/  catalogue/  rgb/
<WxH>/{scheme,font,glyph,image}/  <WxH>/preview.png
```

The valid resolution folders are 640x480, 720x480, 720x576, 720x720, 1024x768, 1280x720 and 1920x1080. The
bundled MustardOS theme also ships 320x240 and 1366x768, which the editor accepts but flags as *undocumented*.

## 2. Resolution selection (`theme.c load_theme()` / `scale_theme()`)

1. If the user forced a theme resolution and that folder exists, it is used and scaled to the screen.
2. Otherwise the `<device WxH>` folder is used when it exists.
3. Otherwise `scale_theme()` takes the **first folder (in the order above) with the same aspect ratio**,
   or failing that **the first folder that exists**, and scales it to fit.
4. If the theme has no resolution folders at all, only root files are used.

The editor follows the same rules. How the chosen folder reaches the screen depends on the user's
**Display → Theme scaling** setting (`display.c update_render_state()`, `config.settings.general.theme_scale`):

| Value | Behaviour |
|---|---|
| 0 | No scaling: the theme is drawn at its own size. |
| **1 (default)** | Uniform scale `min(sx, sy)`, centred, with black bars (letterbox). **No distortion.** |
| 2 | Stretch to the full screen (non-uniform). |

For example, a 640x480-only theme on a 720x720 screen is drawn at 640x480, scaled ×1.125 and centred with
90-pixel bars above and below. (Earlier versions of this document said it was stretched 1.125 × 1.5; that
only happens with Theme scaling = 2.)

Wallpapers have their own rule (`image.c load_wallpaper()`): the image is **centred** and zoomed according to
**Background scaling** — 0 native size, 1 fit inside, **2 cover the screen (default)** — always keeping its
aspect ratio. A 640×480 wallpaper in a 720×720 folder therefore covers the screen at ×1.5 and loses 60 px on the
left and right. The editor reproduces both settings (Device Settings dock) and never rewrites the image file.

## 3. Scheme layering (`load_theme()`)

The order is `global` → `default` → `<module>`. Each name is looked up as `<WxH>/scheme/<name>.ini`
**or, only if that is missing,** `scheme/<name>.ini` (`load_scheme()`). A resolution file therefore
**replaces** its root counterpart rather than layering on top of it. After that come `theme.json`
(`<WxH>/theme.json` or the root file), the active alternative `alternate/<alt>.ini`, then `alternate/<alt>.json`,
then an `alternate/<alt>/` folder (its own global/default/module, resolution-first), and finally the user
overrides in `MUOS/theme/override/<module>.(ini|json)`. Overrides are outside the theme, so the editor does
not apply them.

The docs list "Global → Default → Screen → Alternative → User override". That is correct but does not mention
the replace-not-merge behaviour between resolution and root files.

## 4. INI dialect (`vendor/mini/mini.c`, `common/config/ini.c`)

| Behaviour | Consequence for authors |
|---|---|
| Only `[` at column 0 opens a section; only `]` directly before the newline is stripped | `[grid] ` (trailing space) is a different section |
| Key = text before the first `=`, with spaces trimmed; value = everything after `=` | `KEY = 5` and `KEY=5` are equivalent |
| No comment syntax | `; note` lines without `=` are ignored, and with `=` they become junk keys |
| Duplicate keys in one section: **the first wins** | Later duplicates are dead |
| Section/key names are case-sensitive | `[Grid]` is not `[grid]` |
| Numbers use `strtol(...)` and must consume the whole string | **`255 ` (trailing space) is invalid → the previous layer's value is kept** |
| Colours use `strtoul(..., 16)` | `#FFFFFF` is invalid; `0xFFFFFF` works |
| Strings are taken verbatim | `COUNTER_TEXT_SEPARATOR = / ` keeps the spaces |

An invalid value does not reset a key to the built-in default. `load_theme_from_scheme()` passes the current
value as the fallback, so the previous layer stays in effect. The editor reproduces this and reports it.

## 5. Asset lookups

| Asset | Lookup (each step: resolution folder first, then root) | Source |
|---|---|---|
| Wallpaper | `image/wall/<module>/<element>.png` (element = focused item on `muxlaunch`, `default` elsewhere) → `image/wall.png` → `image/<lang>/wall/<module>.png` → `image/wall/<module>.png` → `image/<lang>/wall/default.png` → `image/wall/default.png`, then the same for `.svg` | image.c |
| Video wallpaper | `image/wall/<module>.mp4` → `image/background.mp4` (only with the user's *Video Wallpaper* setting) | image.c |
| Static artwork | `image/static/<module>/<element>.png` → `.../default.png` | image.c |
| Grid cell image | `image/grid/<module>/<item>.(svg/png)` → `default`; focused variant `<item>_focused` → `default_focused`; **then falls back to the item's glyph** (`load_glyph_icon`) | muxshare.c |
| Header/footer glyph | `glyph/<folder>/<name>.svg` → `.png` (theme, then bundled theme) | common.c |
| List glyph | any of svg, png, jpg, jpeg, webp, qoi, tga, gif, bmp, pcx in `glyph/<module>/` (theme, legacy folder, then bundled theme) | glyph.c |
| Overlay | `image/overlay.(png/svg)` etc. via `load_image_specifics(... "overlay")`, used when `[misc] IMAGE_OVERLAY=1` and the user enables overlays | image.c |
| Catalogue art | `catalogue/<Type>/<box or grid>/[<WxH>/]<name>[_focused].<ext>` for Type = Folder, Application or Collection (2606.0). Formats in order svg, png, apng, jpg, jpeg, webp, qoi, tga, gif, bmp, pcx; the format loop is outermost, then the resolution folder before the root. Name: the SD folder name, then the system the folder is assigned to (`core.json` `catalogue`, e.g. `Atari 2600`), then `default`. Then the user's `MUOS/info/catalogue`. **No match gives a blank cell** (no glyph fallback). SVGs are drawn by PlutoSVG: no `<text>`, `<filter>`, `<mask>`, `<pattern>` or `<style>` | catalogue.c, grid.c |

All file checks use `file_exist_nocase()`, so lookups are **case-insensitive**.

## 6. Fonts (`common/ui/font.c`)

The documentation mentions only `.ttf`, but the code tries `.ttf, .otf, .ttc, .pcf, .bdf`, then the LVGL
**`.bin`** format. Every example theme uses `.bin`. The lookup goes resolution folder then root, and for each
it tries `font/<lang>/<area>/[grid/]<module>`, then `.../default`, then the same without the language. The
areas are `header`, `footer` and `panel`; the main font has no area. Grid screens try the `/grid` variant
first. Sizes come from `[font] FONT_*_SIZE`; `0` means the device default: 20 px, or 32/30/36 px for
1024/1280/1920-wide screens. `.bin` fonts have a fixed size.

## 7. Layout facts used by the preview

- **Header**: a flex row with `SPACE_BETWEEN` holding four full-width children (title, tag row, status row,
  clock). The negative spacing makes them **overlap across the full width**, which is why the clock sits
  left, the title centre and the icons right. Status icons use `[status] ALIGN` as flex alignment, with 6 px
  padding per icon. Icon "alpha" keys are the **recolour opacity**, not the visibility (alpha 0 shows the
  un-recoloured glyph).
- **Footer**: a flex row of glyph and label pairs, with 12 px edge padding for left/right alignment and
  `[navigation] SPACING` between them. Header and footer clip their children (`FOOTER_HEIGHT = 0` hides the
  footer).
- **Grid**: the panel is `COLUMN_COUNT × COLUMN_WIDTH` by `ROW_COUNT × ROW_HEIGHT` at `LOCATION_X/Y` (or
  aligned by `ALIGNMENT`). Cells are placed in their tracks by `CELL_COLUMN_ALIGN/ROW_ALIGN`. The image is at
  `TOP_MID + CELL_IMAGE_PADDING_TOP`, or centred when both text alphas are 0. Raster glyphs are zoomed to
  fit 3/4 of the cell (glyph size *auto*). Grid mode is enabled only when **both** counts are > 0. A grid with
  a single row or column and an **odd count > 2** is a **carousel**.
- **List**: `CONTENT_HEIGHT` defaults to `H − 42 − 42 − 4`, computed with the *default* header and footer
  heights. Item height is `CONTENT_HEIGHT / CONTENT_ITEM_COUNT − CONTENT_ITEM_SPACING`, unless
  `CONTENT_ITEM_HEIGHT` is set. The list starts at `HEADER_HEIGHT + 2 + CONTENT_PADDING_TOP`. When the glyph
  size is auto, the text x = `GLYPH_PAD_LEFT + ¾·item height + GLYPH_PAD_RIGHT`.
- **Static artwork**: `STATIC_ALIGNMENT` 0, 1, 2 and 4 bring the box art to the front (bottom/middle/top-right,
  or fullscreen); 3 sends it behind everything (just above the wallpaper). The default value (255) keeps
  creation order, between the content and the header.

## 8. Alternatives

- `alternate/<Name>.ini` is the scheme layer described above. `alternate/<Name>.muxalt` is a ZIP that
  `muxcustom.c` **extracts over the theme folder** when it is selected. The editor previews it as a read-only
  overlay of files.
- `active.txt` holds the name of the default alternative. Only the first line is read and `\r` is removed.
- `alternate/rgb/<Name>/` holds the LED colours for that alternative. Once a theme has `active.txt`, the root
  `rgb/` folder is never read (`murgb.c get_theme_rgb_path`). Only `colour_l` and `colour_r` are used; brightness
  comes from the user's setting, and the shipped `bright`, `mode` and `rgbconf.sh` are not read.
- `alternate/<Name>_<role>.json` replaces the root `<role>.json` (bootlogo, reboot, shutdown); they are not merged.

### 8.1 Boot and power screens (`internal/script/var/theme.sh`, checked 2026-12-18)

- Boot logo: `image/bootlogo.png`, then `.bmp`, in the resolution folder, then in the root. A BMP is copied as it
  is. Reboot and shutdown accept only PNG and also look in `image/<Language>/`.
- A PNG is drawn at its own size, centred over `background_colour` → `background_gradient_colour` (vertical).
  `png_recolour` is blended in by `png_recolour_alpha × 100 / 255` whole percent.

### 8.2 Music and random wallpapers

- `music/`: files directly inside the folder (ogg, mp3, flac, opus, wav), random order (`audio.c`).
- `RANDOM_BACKGROUND = 1` picks only numbered files, `<screen>.<number>.png` then `default.<number>.png`, in the
  resolution folder first (`image.c`). A wallpaper for the highlighted item still wins.

## 9. Formats

- Boot logo: 24-bit `.bmp`. Two reference themes ship 32-bit BMPs, which the validator flags.
- Wallpaper and overlay: `.png` or `.svg`.
- Glyphs: in the preference order above.
- `preview.png`: placed in the resolution folder. The docs suggest about 45 % of the screen size.

## 10. Version differences observed

- The current frontend also reads `theme.json`, menu-style and per-module layout JSON. The editor reads and
  edits `theme.json`, alternative `.json`, free-layout files and menu styles.
- Menu styles (2612, main menu only): `[misc] MENU_STYLE_NAME` names a built-in arrangement, which replaces the
  theme's grid, carousel, list or free layout. `theme` or an empty value names none. `[misc] MENU_STYLE` says whether
  users may choose their own: `-1` automatic, `0` no, above 0 yes; the style the theme names shows either way.
  Adjustments live in `theme.json` `modules.muxlaunch.styles.<style>`.
- Grid images now fall back to glyphs. The Coffee.Time screenshot (older release) shows no grid icons, but on
  the current frontend its `glyph/muxlaunch/*.png` icons will appear inside the transparent grid cells.
- The keys `META_CUT`, `COUNTER_ENABLED`, `PANEL_WIDTH` and `OVERLAY_IMAGE` from older themes are ignored by
  the current frontend. The validator reports them as notices.
- *Unverified*: the exact release in which each behaviour changed. Only the current source was inspected.
