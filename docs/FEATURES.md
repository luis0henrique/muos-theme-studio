# Feature status

✅ implemented and tested · 🟡 implemented with limitations · ⏳ pending

## Projects and files
- ✅ Start screen in the full window (panels and toolbars appear with a project), new-project wizard (official MustardOS-Grid template, resolution selection), open
  `.muxthm`/`.zip`/folder/`.mtsproj`, recent projects with type, time, filter, missing-file marks and clean-up
- ✅ Save, Save As (archive or folder), Save a Copy, Export (`.muxthm`/`.zip`/folder) with verification
- ✅ Unsaved-changes indicator and protection, crash-recovery snapshots, optional autosave (folder projects)
- ✅ Safe import: path traversal, symlinks, size and ratio limits; wrapping folders detected and stripped
- ✅ Unknown files, keys, comments, ordering and line endings preserved
- 🟡 Archive projects are edited in a private working copy. Save rebuilds the archive (with a one-time `.bak`).
- ⏳ Background-thread loading for very large archives (currently synchronous with a busy cursor; the reference
  themes open in about 0.2–0.3 s, including a 2,277-file theme)

## Preview
- ✅ Main Menu, Explore (folders and games), Collections, History, Applications, Information, Configuration
- ✅ Grid, carousel and list layouts; header, footer, status, wallpaper, static art, overlay; help, dialog and
  notification
- ✅ Edit and Preview modes, keyboard and mouse navigation, mock-data scenarios, resolution selector (resolutions only), forced
  theme resolution, alternative switching, user display settings
- 🟡 Fidelity limits: see PREVIEW_FIDELITY.md
- ⏳ Gamepad input (keyboard mapping only); configurable key bindings for preview navigation
- ✅ On-screen keyboard, item counter, volume and brightness bars, Content Options with paged sections
- ✅ General settings (both pages), Passcode Settings, passcode rollers and the charging screen
- ⏳ Other sub-screens of Configuration/Information; verbose boot

## Visual editing
- ✅ Select, move, resize (handles), nudge (1/10 px), Alt+arrows resize, Shift constrain, snapping (edges,
  centres, guides, grid, screen), rulers, draggable guides, boundaries, zoom/fit/100 %, pan
- ✅ INI sync with a selectable target file; locked elements explain why; undo/redo of every change
- ✅ Hide in editor, copy/paste properties between compatible elements, drag a file onto an element to
  replace its resource
- 🟡 Multi-selection alignment commands (snapping covers most alignment needs) ⏳

## Configuration
- ✅ Scheme Editor: all keys, typed editors, effective value, provenance, defaults, ranges, enums, override
  / reset / set-default / open-in-file, search, "only set" filter, write-target selection
- ✅ Raw editor: highlighting, line numbers, find/replace, section jump, live validation, error markers,
  undoable live sync
- ✅ `theme.json` (root and per resolution), its per-screen sections and `alternate/<name>.json` are
  edited in place: only the changed values are rewritten, new keys follow the official theme's layout
- ✅ An edit the device would not see (the key is also set in a later layer, such as theme.json applying
  after the INI files) is reported, with a one-click "change it where it takes effect"
- ✅ Target MustardOS version (version.txt) in Theme Metadata; validation warns about 2612-only features
- ❌ INI ↔ theme.json conversion (planned)

## Theme features (0.12)
- ✅ Theme Features panel: 29 MustardOS theme features in five collapsible groups, each marked
  ● used / ○ not used / ⚠ problem, with a short note, the files that show it (tooltip), and labels for
  "2612" (needs newer firmware) and "view only" (not editable). Statuses come from `core/features.py`.
- ✅ Scheme Editor rows show the same marks; MustardOS defaults are dimmed
- ✅ Simple workspace (default for new users; Simple / Advanced in the toolbar and View menu, remembered,
  each with its own panel layout): Screens list and the feature list on the left with collapsible
  sections and "+ Add" where an action exists; Screen panel on the right with the Layout switcher
  (List / Grid / Carousel in one click, columns/rows or items shown; Free and Style for the main menu)
  and "Changes apply to" (where it is set now / this screen / all screens / whole theme / this alternative);
  Properties Inspector below. Each switch is one undo step and the status bar names the changed file.

## Free layouts and highlight zoom (0.12, MustardOS 2612)
- ✅ `layout/<screen>.json` read in the frontend's order (alternative base and resolution folder first,
  then `theme.json` `modules.<screen>.layout`); invalid files are skipped like on the device
- ✅ Preview places each item at its own position and size, with radius / radius_pct, glyph size, opacity,
  angle, label below / beside / none, border and shadow switches; `slots` layouts in carousel mode
- ✅ Layout switcher **Free** (main menu): writes `<res>/layout/muxlaunch.json` from the current grid, so every
  item stays where it was; List / Grid / Carousel remove the file again (one undo step each)
- ✅ Drag or resize one item in the preview or type X/Y/W/H in the inspector; only that item's entry changes,
  formatting of the file is kept
- ✅ Highlight zoom (`focus_zoom`) in the Screen panel; shown in Preview mode; sets `CELL_ANIMATION_TIME` to 200
  when it is 0 so the zoom animates on the device
- ✅ 3-D tilt, reflection, slant and text modes are drawn; `motion` and the mascot bounce are kept in the file
  but not animated (listed in the item's tooltip)
- 🟡 Card art (`"art": "cover" / "native"`, `image/menu/<screen>/`) and mascots are drawn (mascot: first frame,
  without bounce or walking); their pictures can be imported and replaced, their layout keys are edited as text

## Menu styles (0.12, MustardOS 2612)
- ✅ Layout switcher **Style** (main menu): all 23 built-in styles, each with a small picture. One undo step; only
  `MENU_STYLE_NAME` is written and the theme's own layout stays in the files. Any other mode removes the name again
- ✅ Preview computes every style with the frontend's formulas, including item names, page dots, tilt and reflection
- ✅ **Adjust…**: only what the style uses (size, spacing, tilt, item name, outer items, movement, mascot), with a live
  preview. Saved in `theme.json` `modules.muxlaunch.styles.<style>`; values at their default are not written and
  per-item values already in the file are kept. Also sets whether users may pick their own style (`MENU_STYLE`)
- ✅ Preview mode and Compare Resolutions move through each style like the D-pad does
- 🟡 Movement between items is only on the device
- ❌ Moving single items of a style by hand (use **Free** for that)

## Boot screens, music, overlays and LEDs (0.12)
Opened with **Edit** / **+ Add** in Theme features, a double-click in the Theme Features panel, or the Tools menu.
Each dialog is one undo step.
- ✅ Boot and Power Screens: picture, background, gradient and tint for boot / reboot / shutdown, for the whole
  theme or the previewed alternative, with the composed result. Existing `<role>.json` files keep their formatting
- ✅ Background Music: listen, add and remove `music/` tracks (ogg, mp3, flac, opus, wav)
- ✅ In-game Overlays: battery, brightness and volume pictures per step, plus the fallback picture
- ✅ LED Colours: left and right, for the theme or the previewed alternative. Brightness and mode are the user's
  own settings on the device, so they are not in the form
- ✅ Video wallpapers: first frame in the preview when *Video wallpapers* is on in Device Settings; a placeholder
  when the video cannot be decoded. 🟡 no motion, by design
- ✅ `RANDOM_BACKGROUND`: numbered wallpapers are found like on the device; *View → Next Random Wallpaper* cycles
- ✅ Language selector in Device Settings, listing the languages the theme has files for
- ✅ `.lab/` (the device's Theme Lab) is labelled as device state and kept unchanged
- 🟡 Extra files such as `extra_credits.txt` and `preview.N.png` are recognised and kept, not generated
- 🟡 Catalogue artwork is edited file by file (Asset Library, `assets.muxzip` editor); all MustardOS formats incl. SVG; Validate Theme reports unsupported SVG elements and pictures not named after a system; sample folder names are configurable

## Assets
- ✅ Asset library with thumbnails, categories, resolution filter, metadata (real format detection)
- ✅ Import with naming conventions, conversion (to PNG / 24-bit BMP), resize that always keeps the aspect ratio (scale / fit on canvas / fill), Nearest/Bilinear/Bicubic interpolation, SVG
  rasterising
- ✅ Image Tools, opened by double-clicking an image anywhere: replace, flip, rotate, scale (ratio lock), resize
  canvas / crop with an anchor, opacity in percent, undo/redo/revert, zoom from 100 %, checkerboard and plain
  backgrounds; nothing is written until Update Image, then one undo step
- ✅ Rename (with role-change warning and `active.txt` update), duplicate, move, delete (usage warning),
  batch rename (live count, case-sensitive option, renames that would overwrite a file are skipped)
- ✅ Font Manager (effective font per screen/area with samples), Glyph Browser (custom vs bundled),
  Colour Editor (docked panel: colours by value, bulk replace; see 0.11), Resource Inspector, `assets.muxzip`
  editor, `.wav` playback (QtMultimedia)
- 🟡 Asset "dependencies": MustardOS links files by name, so dependencies are derived from naming
  conventions, not references
- ⏳ Reusable colour presets saved across projects (recent colours only)

## Validation and packaging
- ✅ Structure, metadata, INI syntax (device semantics), values and ranges, unknown/legacy keys, look-alike
  characters, formats per role, fake PNG/JPEG, boot-logo bit depth, large images, case collisions,
  alternatives, `.muxalt` / `assets.muxzip` integrity, missing previews
- ✅ Safe fixes with a confirmation and undo (trim values, strip `#`, create `name.txt`, convert fake PNGs,
  unwrap folders, generate previews)
- ✅ `preview.png` generation (full size or 45 %) per resolution, without editor overlays
- ✅ Screenshot comparison tool (overlay, difference, side-by-side, score)

## Resolutions (0.10)
- ✅ Detection on open: theme folders listed first and auto-selected (saved choice → preferred resolution if
  present → first folder); other supported resolutions listed as *scaled from …*; shared-root themes marked
- ✅ Resolution selector shows resolutions only (device names removed); selection persisted in editor metadata
- ✅ Preview follows MustardOS Theme scaling (none / uniform letterbox (default) / stretch) and Background
  scaling (native / fit / cover (default)); never distorts by default
- ✅ Manage Resolutions: Add, Duplicate From Existing, Rename (valid names only), Remove, Switch Active,
  Inspect Files
- ✅ New Resolution: target, source, Copy Only / Copy and Adapt Layout, alternatives and `.muxalt` packages
  extended, conflicts confirmed, reviewable summary with per-change checkboxes, one undo step, auto-switch
- ✅ Layout adaptation rules calibrated on author-made 640×480 → 720×720 themes; uncertain values listed for
  review; shared root files materialised only when they must change
- ✅ Images: mismatches flagged (canvas badge, inspector, validation, summary), replaceable in one click; no
  automatic resizing, cropping or stretching; Fit/Fill policy separate from interpolation
- ✅ Copied `preview.png` marked for regeneration (validation warning, cleared on regeneration)
- ✅ Side-by-side comparison of two resolutions with shared navigation
- 🟡 Content-aware image adaptation is out of scope by design (edit artwork in an image editor)

## Responsiveness (0.10)
- ✅ Background task manager (QThreadPool): open/extract, scan, save (archive packing), export, validation,
  resolution creation; progress bar with percentage or indeterminate mode, delayed display to avoid flashing,
  coalesced updates, cancel where safe, errors reported, exclusive lock disabling only conflicting controls

## Toolbar (0.10)
- ✅ Tabler icons recoloured for dark/light themes; Open Theme, Save, Export Theme, Preview, Undo, Redo,
  Validate Theme, Generate Preview Image; New Project in the File menu only; zoom/fit/100 % moved to the canvas
  header next to Edit/Preview

## Interface refinements (0.11)
- ✅ Scheme Editor: readable property names (INI keys unchanged and shown in tooltips), logical ordering with
  state sub-headers, search by name/key/description, content-sized columns with user widths remembered
- ✅ Colour Editor docked next to the Inspector and Scheme Editor: colours grouped by value (colour-typed keys
  only), scope (screen / all screens), highlight and jump to properties, bulk replace with confirmation, subset
  selection, alternative-only overrides, one undo step
- ✅ New alternative starts from the active one (active.txt) and copies only its own files; compact Manage
  Alternatives dialog with name validation
- ✅ Properties Inspector: compact X/Y and W/H grid (one row when wide), compact buttons
- ✅ Mouse wheel never changes unfocused number fields, drop-downs or sliders; the panel scrolls instead
- ✅ Scheme Editor splitter correct on first show; side panels resize freely and are restored
- ✅ Interface themes Dark MuOS (default, the start screen's mustard on near-black), Dark Blue, Light and System,
  with consistent hover, pressed, selected, checked and focus states
- ✅ Icons for toolbar actions, main menu and context-menu commands and file types, from one registry
- ✅ Toolbar: Manage Resolutions and Manage Alternatives replace Generate Preview Image (now in the Project menu)
- ✅ Fixed: a pending INI-editor live sync could re-apply old text right after Undo

## Device feedback (0.13)

- Calmer interface: icons only on the main menu commands, checkmarks on every toggle, commands that cannot work now
  greyed out, no mode badge on the canvas, lighter section headers in Simple, state badges in Manage Alternatives.
- Right-click goes back in Preview mode.
- Switching workspaces no longer makes the window taller than the screen.
- Catalogue Names tool: recognised/own/unknown system pictures, suggested names, safe batch rename, system name
  lists loaded from `core.json`, text files or folders, plus custom systems kept in user settings.
- Version-aware preview: keys read only by 2612 are previewed at their default for 2606 themes, tagged in the
  Scheme Editor and reported by validation.
- Reload Files from Disk (Ctrl+Alt+R, also on window activation).
- Canvas selection marks every related property (▸), separate from the colour marker (◆).
- Colour Editor deselection (click again, empty area, Esc, Clear).
- Scheme Editor and Properties Inspector rows show plain values; the editor and ⋯ button appear on the row under the mouse and the row being
  edited (Enter saves, Esc restores), so long categories and searches open much faster.
- Compact property names (display only); default rows left blank; one Write to list, in the toolbar, for every editor.
- Catalogue samples and catalogue assets sorted in natural alphabetical order.
- 2606 grid label check (size 0 hides the label), header title off by default as on the device.
- Validation export (txt, csv, md); freely resizable, remembered columns in every panel and dialog.
- Device Settings font choice (theme, MustardOS Noto Sans, any font file); navigation sounds in Preview
  mode with mute; cyan centre guide; right-aligned counter and header title drag in the mouse direction.
- Status bar with the selected element's X, Y, W and H in fixed columns; dialog buttons named after what they do.
