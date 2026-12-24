# Architecture

```
mustard_studio/
  core/            Qt-free model layer (unit-tested without a display)
    ini_document.py    lossless INI model mirroring the device parser
    scheme_schema.py   416-key schema (data/scheme_fields.json) + docs, enums, device value parsing
    project.py         ThemeProject: working dir + in-memory overlay + shared IniDocuments, save, recovery
    archive.py         safe extract / atomic pack (.muxthm .zip .muxalt .muxzip)
    resolver.py        ThemeResolver: resolution choice, scheme layers + provenance, all asset/font lookups
    theme_json.py      reads theme.json scheme values (port of the frontend's key matching)
    json_document.py   lossless theme.json editing; scheme key <-> JSON path; "<file>#modules/<screen>" targets
    versions.py        version.txt targets and features that need MustardOS 2612
    features.py        feature catalogue: every theme capability, detection, status (used / not used / problem)
    layout_switch.py   list / grid / carousel / free / style per screen ([grid] counts, frontend grid.c rules) + "Changes apply to"
    layout_json.py     free layouts (layout/<screen>.json): lookup, per-item values, writes via section "layout/..."
    menu_style.py      main menu styles: geometry (port of the frontend's style code), adjustments, D-pad navigation
    extras.py          boot/power splash, LED colours, music, in-game overlay packs, theme languages
    assets.py          asset roles, naming conventions, classification, conversion, image ops
    validation.py      ValidationReport + safe automatic fixes
    export.py          export + archive verification
    constants.py       resolutions, modules, device profiles
    progress.py        progress/cancel callback types and Cancelled (Qt-free)
    display_names.py   readable property names, logical ordering, search matching (presentation only)
    colour_usage.py    colours grouped by value through the resolver; bulk-replace planning
    alternatives.py    alternative file sets, validation, new-from-active / rename plans
    resolutions.py     resolution detection, copy/rename/remove plans, image mismatch checks, design profile
    layout_adapt.py    property-specific layout adaptation plans (no blind scaling); review items
  preview/         rendering (QtGui only)
    lvgl_font.py       LVGL .bin font decoder (port of lv_font_loader.c / RLE decompressor)
    assets.py          image/font caches, SVG rasterising, LVGL-style recolour, font handles
    screens.py         mock screens, items, Navigator state machine
    elements.py        Element + KeyBinding (geometry -> scheme keys)
    renderer.py        frontend layout re-implementation; emits Elements
  ui/              widgets
    controller.py      ProjectController: single editor state, QUndoStack, signals, edit-target policy
    undo.py            snapshot-based undo commands (with merging)
    canvas.py          preview canvas: zoom/pan, rulers, guides, grid, selection, handles, snapping, modes
    inspector.py / property_panel.py / widgets.py   properties UI
    scheme_editor.py / raw_editor.py / explorer.py / asset_library.py / validation_panel.py /
    features_panel.py
    simple.py          Simple workspace: Screens + Theme features sidebar, Screen panel (layout switcher, scope)
    style_icons.py     small pictures of the menu styles, drawn from core.menu_style
    media.py           first frame of a video wallpaper, music player (QtMultimedia)
    tasks.py           TaskManager (QThreadPool) + status-bar progress widget; exclusive lock, cancel
    icons.py           central icon registry (action objectName → Tabler SVG), recoloured per UI theme
    theme_colours.py   editor UI colour tokens (accent + semantic); never used by the MustardOS preview
    style.py           palette + stylesheet generated from the tokens (hover/pressed/selected/checked/focus)
    guards.py          WheelGuard: wheel never changes unfocused spin boxes/combos/sliders; panel scrolls
    colour_editor.py   Colour Editor dock panel and bulk-replace confirmation
    dialogs/           new project, import, image tools, export, metadata, alternatives, tools, compare,
                       resolutions (Manage / New Resolution / creation summary), extras (boot screens, LEDs,
                       music, in-game overlays), menu_style (Adjust)
    main_window.py     menus, toolbars, docks, lifecycle, recovery/autosave
```

## Data flow

1. **One source of truth.** `ThemeProject` holds the files. Reads check the overlay (unsaved edits, including
   deletions) and then the disk. INI files are parsed once into `IniDocument`s that every panel shares.
2. **Change notification.** Every mutation emits a `ChangeEvent`. `ProjectController` batches these events in
   the same event-loop turn, drops the cached `ThemeResolver`, and emits `contentChanged` and
   `previewChanged`. The canvas re-renders (warm frame about 20 ms); the inspector, Scheme Editor, raw editor,
   explorer and asset library refresh what they show.
3. **Undo.** Each edit goes through `run_and_record()` or `begin_live`/`end_live` (used for drags: while
   `ctl.live` is set only the canvas and the inspector's geometry follow; other panels are told once at the end). These take
   before/after **file snapshots**, so a single `FileStateCommand` can undo any mix of INI, binary, rename and
   delete operations. Raw-editor typing and spin-box edits merge into one step. A drag becomes one step.
4. **Visual edit → INI.** The renderer gives each element `x/y/w/h` lists of `KeyBinding(section, key,
   factor)`. `PreviewCanvas.apply_geometry()` turns a rectangle delta into new values. For example, the grid
   width W maps to `COLUMN_WIDTH × 1/COLUMN_COUNT`, and the status icons map x to `PADDING_RIGHT × −1` when
   right-aligned. The target file comes from `ThemeResolver.edit_target()` using the chosen policy:
   *where defined*, *this screen*, `default.ini` or `global.ini`.
5. **Save.** Pending INI documents are flushed, the overlay is written atomically (temp file plus
   `os.replace`), and archives are rebuilt next to the original. A one-time `.bak` copy is made first.
   Editor-only state (guides, hidden elements, device) is kept in `*.mtsproj`, or in a per-theme sidecar in
   the cache folder. It never goes into the theme.

## Extending

- **Firmware changes** (new scheme keys, screens, sounds, menu styles, layout JSON keys): run
  `python tools/sync_frontend.py`. It downloads the MustardOS/frontend sources from GitHub into a temporary
  folder (`--ref` picks a branch, tag or commit; a local checkout path can be given instead), regenerates
  `core/data/scheme_fields.json` and `core/data/frontend_facts.json` and prints what changed; `--check`
  changes nothing and exits 1 when the data is stale (run it before every release).
  `MTS_FRONTEND_SRC=github pytest` re-checks the bundled data against its pinned commit. Then add descriptions or enums in `scheme_schema.py`, and a
  readable title in `constants.SCREEN_TITLES` for any new screen the frontend gives no title.
  Screens the frontend drops move to `constants.LEGACY_MODULES` (with a replacement in `MODULE_ALIASES`
  when there is one) so files for them stay recognised.
- **New screen**: add a `Screen` in `preview/screens.py`. Use `grid_capable=True` if the module honours
  `[grid]`, and the module name drives every lookup automatically.
- **New element binding**: add an `Element(..., x=[KeyBinding(...)])` in the renderer. The canvas, inspector
  and undo need no changes.
- **New device**: append a `DeviceProfile` in `core/constants.py`.
- **New validation rule**: add it to `core/validation.py`. To make it fixable, set `fix` and handle it in
  `apply_fix()`.

## Resolutions: detection, copying and adaptation are separate

- `core/resolutions.py` only **detects** folders and **plans** copies (`CopyPlan`); it never writes.
- `core/layout_adapt.py` only **plans** layout changes (`AdaptPlan`) on top of a copy plan.
- `core/resolver.py` only decides how a folder is **displayed** on a target screen (`theme_scaling`), and
  `preview/renderer.py` draws wallpapers per `background_scale`. Neither modifies files.
- `ui/main_window.create_resolution()` runs the planners in a worker, shows the summary, then commits the
  result through `ProjectController.apply_files()`: one snapshot-based undo step.

## Background tasks

`TaskManager.run(name, fn, on_done=…, cancellable=…, exclusive=…)` runs `fn(ctx)` on a `QThreadPool`
thread. Workers report through `TaskContext.progress()` (a locked field, not a signal), and the status-bar
widget samples it every 80 ms, so thousands of updates cost nothing on the GUI thread. Completion, failure and
cancellation return to the GUI thread through queued signals, and only there are results applied to the
project or widgets. An *exclusive* task sets `ProjectController.busy`; every edit path goes through
`ProjectController._record()`, which refuses changes while busy, and `MainWindow._update_enabled()` disables
only conflicting actions. Validation works on `ThemeProject.read_only_snapshot()` and is not exclusive.
Cancellation is cooperative (`ctx.check()` / `cancel()` callbacks in `archive`, `export`, `resolutions`);
archive extraction removes its temporary folder, packaging writes to a temporary file that is only renamed on
success, and resolution plans live in memory until committed. Saving an archive is split into
`save_begin()` (GUI thread), `save_pack()` (worker) and `save_end()` (GUI thread).

## Interface conventions

- **Colours** come from `theme_colours` tokens. Widgets use `set_tone(widget, "warning")` (a dynamic property
  styled by the generated stylesheet), so a switch of the interface theme restyles them without per-widget code.
- **Icons** come from `icons.ACTION_ICONS` (by action object name) and a few named constants for context
  menus; `missing_action_icons()` is checked by the test suite.
- **Sizing.** Numeric fields are content-sized (`widgets.compact()`; the QSpinBox size hint follows its real
  range) and never stretched across a panel. Rows of controls that must fit narrow docks either wrap onto two
  rows or use `AdaptiveBar` (drops button text, keeps icons). Every dock has `DOCK_MIN_WIDTH`, and no page in the
  central stack may impose a large minimum width, so the dock separators always have room to move.
- **Wheel input** is filtered once, application-wide (`guards.install_wheel_guard`), so dynamically created
  editors are covered automatically.
- **Display names** are computed by `core/display_names.py`; the Scheme Editor stores `(section, key)` per row
  and never derives identifiers from the visible text.
