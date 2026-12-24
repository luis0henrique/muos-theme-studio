# Preview fidelity

The preview is a **desktop re-implementation** of the MustardOS frontend's layout logic. It does not
emulate LVGL. It is close, but it is **not pixel-perfect**, and this document lists where it differs.

## Measured against device screenshots

Each theme's main menu was rendered at 640×480 and compared with the supplied screenshots. The figure is the
mean absolute colour difference over a 160-px-wide sample; you can repeat the measurement in the app with
**Tools → Compare with Screenshot**.

| Theme | Difference |
|---|---|
| Dot Matrix Dark | 0.8 % |
| Epic White | 1.2 % |
| Art Book Next v1 | 1.2 % |
| GbOS | 1.5 % |
| Aurora (GIF screenshot, dithered) | 2.0 % |
| MuxRemix Grid | 2.6 % |
| MustardOS-Grid-Carousel | 3.5 % |
| Coffee.Time | 4.2 % |
| MustardOS-Grid | 4.5 % |

![Grid](images/grid_640x480_preview_vs_device.png)

*Left: preview. Right: device screenshot.* Most of the remaining difference comes from mock content (the clock
time and battery level), the size of glyphs that depend on user settings, and anti-aliasing.

## Reproduced from the frontend source

- Resolution choice and scaling, scheme layering, invalid-value fallback, alternatives (including `.muxalt`
  overlays), and `theme.json` scheme values.
- Background colour, alpha and vertical/horizontal gradients (start/stop), wallpaper per screen and per
  item, static art with every `STATIC_ALIGNMENT`, and the overlay image.
- Header: full-width overlap of title, clock and status; text alignment; paddings; pad-top/bottom ×2; icon
  recolour and opacity semantics; glyph sizing (auto = ¾ of the list item height).
- Footer: glyph and label pairs with alignment modes 0–5, `SPACING`, the 12-px edge padding, per-button
  colours and alphas, and clipping to the footer height.
- Grid: panel geometry, alignment, track alignment, padding, radius, border, shadow (approximated), gradient
  backgrounds, image alpha and recolour, focused image, labels, the carousel rule and fade, scroll window,
  and the current-item label (all nine alignments, offsets, padding, size-to-content).
- List: item count and height maths, spacing, alignment, width, padding top/left, radius clamp, border
  sides (bitmask), indicator colours, gradient-from-screen-background behaviour, glyph pad/auto size, text
  padding, and disabled colour.
- Overlays: help window (90 % size), dialogue (dim, radius, selection), and notification.
- Fonts: the real LVGL `.bin` glyph bitmaps and metrics, plus TrueType through Qt. The font file is chosen by
  the frontend's lookup order.

## Target version

Keys that MustardOS 2606 does not read (17 keys, listed in `core/data/scheme_keys_release.json`, taken from
2606 `common/display/theme.c`) are previewed at their built-in default when `version.txt` targets 2606. In 2606
the grid cell label always wraps (`LV_LABEL_LONG_WRAP`), its width is the cell width minus twice
`CELL_TEXT_PADDING_SIDE`, and it sits at the bottom of the cell, raised by `CELL_TEXT_PADDING_BOTTOM`.

The grid's current item label in 2606 (`common/ui/common.c` create_grid_panel, LVGL 8.4): with a width or height
of 0 the panel is `LV_SIZE_CONTENT`, but its text is 100% wide and centred 2 px up, which LVGL leaves out of the
content size, so the panel shrinks to its padding and clips the text. 2612 added real fit-to-text.
The header title follows the user's *Header Title* option, off by default (`config.c` `headertitle` = 0).

## Approximations and known differences

| Area | Difference |
|---|---|
| Anti-aliasing and subpixel | Qt's rasteriser instead of LVGL's; edges and text can differ by about 1 px |
| Shadows | Drawn as layered rounded rectangles; LVGL's blur shape differs slightly |
| Gradient dither and blur | `*_DITHER` / `*_BLUR` are not simulated |
| `.ttf` metrics | Line height comes from Qt (ascent + descent); LVGL's tiny_ttf can differ by 1–2 px |
| Kerning in `.bin` fonts | Ignored (the reference fonts carry no kerning table) |
| Label scrolling / animations | Static frame; long text is elided or wrapped according to the long mode |
| Video wallpapers | The static wallpaper is shown, or the video's first frame with *Video wallpapers* on in Device Settings; no motion |
| Random wallpapers | One candidate at a time; *View → Next Random Wallpaper* shows the next |
| Card art and mascot | Drawn in free layouts and menu styles; the mascot shows its first frame without bounce, walking or movement |
| Boot screens | The editor composes the picture at its own size; a user's splash scaling setting is not simulated |
| Box art and catalogue | Placeholder box art. Catalogue art follows the device lookup (every format, SVG first, folder name then system name, blank on a miss) in the theme's `catalogue/` folder or `assets.muxzip`. Sample folders use Libretro-style names with their system names; *Device Settings → Sample folders…* uses your own |
| Menu styles and tilt | Positions, sizes and perspective follow the frontend source; not compared with device screenshots yet. Movement is not animated |
| User overrides and colour settings | `MUOS/theme/override` and the user's custom colours are outside the theme and not applied |
| Settings screens | Configuration and Information show the 2606 items; General and Content Options show the paged section header (`glyph/section/left` and `right`) and right-hand values; Passcode Settings shows its codes and messages. Other sub-screens are not simulated. General leaves out *DPAD Swap Hotkey*, which MustardOS hides on devices with sticks |
| Keyboard, counter, volume and brightness bars | Previewed (*View → On-screen Keyboard*, *Device Settings → Item counter / Volume/brightness bar*). The counter is always visible (no fade); the bar glyph follows the level |
| Passcode | Six rollers at the fixed size and MustardOS font the device uses; they do not animate, and *Check* accepts any code |
| Charging | Follows `muxcharge.c`: background, wallpaper (tinted by `IMAGE_LIST_RECOLOUR` unless its alpha is 0) and the three labels. The voltage is an example. The screen does not dim or show the booting message |
| Verbose boot | Its keys are editable but the screen is not previewed |

## User settings that change rendering

The **Device Settings** panel mirrors the on-device Customisation options: glyph sizes, and clock / network
/ battery / bluetooth / title / menu label visibility. Screenshots from devices with different settings
(for example native glyph size) will differ until these are matched.
