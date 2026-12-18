# User guide

## The workspace

- **Centre: preview canvas.** Rulers sit on the top and left edges. Drag from a ruler to create a guide, and
  drag a guide off the screen to remove it. The badge in the corner shows whether you are in **Edit Mode**
  or **Preview Mode** (F5 switches between them).
- **Main toolbar.** Open Theme, Save, Export Theme, Preview, Undo, Redo, Validate Theme, Manage Resolutions
  and Manage Alternatives. *New Project* is in the File menu; *Generate Preview Image* is in the Project menu
  (Ctrl+Shift+P).
- **Preview rows.** The **Resolution** selector, alternative, screen, mock data scenario, and the **Write to**
  policy for visual edits.
- **Canvas header.** Edit / Preview mode, zoom out / zoom % / zoom in, Fit, 100 %, a chip describing the active
  resolution (theme folder, new folder, or *scaled from …*) and the side-by-side resolution comparison.
- **Left docks.** The Project Explorer (files; double-click to open, right-click for actions) and the Asset
  Library (thumbnails; double-click for image tools).
- **Right docks.** Properties Inspector (the selected element), Colour Editor (the theme's colours, changed in
  bulk), Scheme Editor (every key) and Device Settings (user-side display options that only affect the
  preview).
- **Resizing.** Drag the boundary between the canvas and either side (or between docks) to give space where you
  need it; the cursor changes over a boundary and it lights up in the accent colour. Every side panel can be
  narrowed to about 160–210 px: rows of controls drop their labels or wrap rather than blocking the resize.
  Panel sizes, the Scheme Editor's category width and its column widths are restored next time. *View → Reset
  Workspace Layout* returns to the defaults.
- **Mouse wheel.** Scrolling over a panel always scrolls the panel. Number fields, drop-downs and sliders only
  react to the wheel after you click into them (or tab to them), so values are never changed by accident.
- **Bottom docks.** The INI Editor and Validation.
- **Status bar.** Device and theme resolution, screen and alternative, selection geometry, cursor position,
  zoom, validation counts and the modified state. Long operations show a message, a compact progress bar and
  (when it is safe) a cancel button at the bottom right.

## Typical workflow

1. **Open** a theme with *Open Theme* (toolbar or File menu), or create one with *File → New Project*, which
   copies the official MustardOS-Grid theme. Large archives are extracted in the background.
2. **Pick the resolution.** The editor selects one of the theme's own folders when it opens (a 640×480-only
   theme opens at 640×480, never forced to 720×720). Other screen sizes are listed below a separator as
   *scaled from …*: they show what MustardOS would draw on that screen. See *Resolutions* below.
3. **Click an element** in Edit Mode. A blue frame means it can be moved or resized; the inspector lists the
   scheme keys it maps to. A grey "(locked)" frame means the frontend positions it and only its style keys
   can be changed.
4. **Drag** or **nudge** it (arrow keys = 1 px, Shift = 10 px, Alt = resize). Hold Ctrl while dragging to
   disable snapping. The values change in the file chosen by *Write to*:
   - *Where defined (smart)*: the file that currently provides the value, which is usually right.
   - *This screen*: `<resolution>/scheme/<module>.ini`, so the change applies to this screen only.
   - *default.ini*: all screens at this resolution.
   - *global.ini*: the whole theme (a resolution `global.ini` takes precedence if one exists).
5. **Fine-tune** in the Scheme Editor. The **Defined in** column shows provenance, and the **⋯** menu can
   create an override in another layer, reset a value, or open the file.
6. **Test** in Preview Mode: arrows move, Enter/A opens, Esc/Backspace/B goes back, and Space opens the help
   window. Try the *Empty lists*, *Long names* and *Many items* data scenarios.
7. **Validate** (F7), apply any safe fixes, **generate `preview.png`** (Ctrl+Shift+P) and **Export**
   (Ctrl+E).

## Resolutions

**Detection.** On open, every supported folder (640×480, 720×480, 720×576, 720×720, 1024×768, 1280×720,
1920×1080) found in the theme is listed in the **Resolution** selector. The selector shows resolutions only.
Entries are marked:

| Label | Meaning |
|---|---|
| `640×480` | A folder that exists in the theme. |
| `720×720 • new (unsaved)` / `• created in editor` | A folder you created in the editor. |
| `720×720 (scaled from 640×480)` | No folder: MustardOS scales an existing folder for this screen. |
| `(shared root files)` | The theme has no resolution folders; root files apply everywhere. |

The selected resolution is remembered in the editor's own metadata (never inside the `.muxthm`). The
*Preferred resolution* preference is used only when the theme has that folder.

**Preview accuracy.** The theme resolution, canvas zoom, image resampling, layout adaptation and MustardOS
scaling are independent. Zoom never changes anything in the theme. Fallback resolutions use the device rule
selected in *Device Settings → Theme scaling* (default: uniform scale with black bars, no distortion).
Full-screen images whose size does not match their folder are drawn as MustardOS draws them (centred, aspect
ratio kept) and marked with an orange **!**; the inspector explains why.

**Manage Resolutions** (*Project* menu, Ctrl+Shift+R, or the last entry of the selector):
*Add*, *Duplicate From Existing*, *Rename* (only to valid MustardOS resolution names), *Remove*, *Switch
Active* and *Inspect Files*.

**Creating a resolution.** Choose the **Target**, the folder to **Copy files from**, and a mode:

- **Copy Only** duplicates the entire source folder byte for byte: schemes, images, glyphs, fonts, sounds and
  unknown files. Root metadata (`name.txt`, `credits.txt`, `version.txt`) is not copied and the source is not
  changed. Resolution files of alternatives (`alternate/<name>/<res>/`) and `.muxalt` packages get matching
  copies so alternatives keep working.
- **Copy and Adapt Layout** also proposes property-specific changes. Sizes scale uniformly by
  `min(target/source)`; centred grids keep their distance from the centre; full-width content keeps its
  margins; bottom-anchored elements move with the bottom edge; extra height can show more rows or items
  (optional). Navigation modes, alignment, colours, alphas and other enumerations never change. Values the
  editor cannot judge (font sizes, legacy keys, alternatives, `theme.json`, root files that a `.muxalt`
  replaces) are listed under **Needs review** instead of being guessed. A shared root scheme is copied into
  the new folder only when it has to be changed.

The work runs in the background with a cancel button. Before anything is written, a summary lists every file,
every layout change (each with its own checkbox), the review items, existing files that would be replaced,
images that need revising, and whether the copied `preview.png` must be regenerated. **Create** commits it as
one undo step and switches the preview to the new resolution.

**Images are never resized or cropped automatically.** Replace them (inspector, Asset Library, or by double-
clicking the entry in Validation), or use *Image Tools*: *Scale* and *Fit to <resolution> canvas* always keep
the aspect ratio; Nearest / Bilinear / Bicubic interpolation is a separate choice from the fit policy.

**Compare** (canvas header) shows two resolutions side by side as whole device screens; both follow the same
navigation.

## Background operations

Opening and extracting themes, saving archives, exporting, validation and resolution creation run on worker
threads. The window keeps repainting; conflicting commands and edits are disabled while an operation holds
the project (zoom and view toggles remain available). Cancelling is cooperative: work is prepared in a
temporary location or in memory and committed only after it succeeds, so a cancelled operation leaves
nothing half-written. Errors are reported in a dialog and the editor returns to idle.

## Assets

- **Import** (Ctrl+I): choose the category, target screen, item, resolution and variant, and the
  conventional path is filled in for you. The dialog warns when a format needs conversion or when a file
  would be replaced.
- **Replace an image in place**: drag a file from your file manager onto the element on the canvas, or use
  *Replace…* in the inspector.
- **Glyphs**: *Tools → Glyph Browser* shows which glyphs come from the theme and which fall back to the
  bundled MustardOS theme. Double-click a glyph to override it.
- **Fonts**: *Tools → Font Manager* shows the exact file MustardOS will use for each screen and area. `.bin`
  fonts have a fixed size.

## Boot screens, music, overlays and LEDs

In **Simple**, open the section in *Theme features* and choose **Edit** (or **+ Add** when the theme has none). In
**Advanced**, double-click the feature, or use the *Tools* menu. Nothing changes until you choose OK, and one Undo
takes it all back.

- **Boot and Power Screens**: the picture stays its own size, centred over the background colours.
  *Colours for* chooses between the whole theme and the alternative you are previewing.
- **Background Music**: MustardOS plays the tracks in random order when the user picks theme music.
- **In-game Overlays**: one picture per battery, brightness or volume step. Double-click to add or replace,
  right-click to remove.
- **LED Colours**: used when the device's LED mode is set to Theme.

*Device Settings* (Advanced) can also show video wallpapers and another language's pictures. If the theme picks a
random wallpaper, *View → Next Random Wallpaper* shows the others.

## Scheme Editor

- **Readable names.** Properties are shown as “Help Background Alpha” instead of
  `help.HELP_BACKGROUND_ALPHA`. The INI section and key never change: they are what is read, written and
  exported, and the tooltip always shows them together with the description, current value, range or options,
  built-in default and the file the value comes from (with any values it overrides).
- **Logical order.** Inside a category, properties are grouped by interface state (general, default, focused,
  disabled…) and then ordered: general settings, position and alignment, size, colours (each opacity directly
  after its colour), borders/radius/spacing, shadow. This changes only the display; the files keep their order.
- **Search** matches readable names, INI keys (`HELP_RADIUS`, `help.help_radius`) and descriptions.
- **Columns.** Property names take the spare width (long names are shortened with “…” and shown in full in the
  tooltip); Value and Defined in are sized for their content. Drag the column edges to resize them; your widths
  are kept. The **⋯** button still offers overrides, reset, “open in the INI editor” and copy key name.

## Colour Editor

The Colour Editor tab lists every distinct colour in use, with a swatch, its hex value, how many properties
use it and in which categories. Only properties whose type is a colour are grouped, so numbers that happen to be
equal (0, 255, 18…) are never mixed in.

- **Scope.** *This screen* or *All screens*, always for the current resolution and alternative. *Defaults* also
  lists MustardOS built-in colours the theme does not set.
- **Selecting a colour** lists its properties below (with the file each one is defined in) and marks them in the
  Scheme Editor with a ◆ and a tint; categories containing them show a ◆count. Click a property to jump to it.
- **Edit… / double-click** opens a colour picker for the checked properties, then a confirmation listing the
  original and new colour, every property and every file that will change. *Where each value is defined*
  edits those files; when an INI alternative is previewed, *As overrides in alternative “…” only* writes to the
  alternative's file instead, leaving shared files and other alternatives untouched (properties whose value
  differs on other screens are flagged). The replacement is one undo step.
- Sort by use count, colour or hex value; search by hex or property name.

## Alternatives and resolutions

- *Manage Alternatives* (toolbar) creates, duplicates, renames (updating `active.txt`), deletes, sets the
  default and previews alternatives.
- **New…** starts from the alternative named in `active.txt` (you can pick another one, or the theme's own
  settings). It copies only that alternative's own files: its INI overrides, companion files
  (`Name_bootlogo…`), folder and LED settings (`alternate/rgb/Name/`), so the new alternative looks exactly like
  its source while shared theme files are not duplicated. The source and `active.txt` are not changed (unless
  you tick *Set as default*), and the new alternative is previewed so you can start recolouring it — for
  example with the Colour Editor's *alternative only* option. A packaged `.muxalt` is copied as a package
  (packages are read-only in the editor).
- *Manage Resolutions* (toolbar) is described under *Resolutions* above.

## Keyboard shortcuts

These can be changed in *Help → Keyboard Shortcuts*.

| Action | Default |
|---|---|
| New / Open project / Open archive | Ctrl+N / Ctrl+O / Ctrl+Shift+O |
| Save / Save As / Export | Ctrl+S / Ctrl+Shift+S / Ctrl+E |
| Undo / Redo | Ctrl+Z / Ctrl+Y (Ctrl+Shift+Z) |
| Import assets | Ctrl+I |
| Edit metadata | Ctrl+M |
| Preview/Edit mode | F5 |
| Validate | F7 |
| Generate preview image | Ctrl+Shift+P |
| Manage resolutions | Ctrl+Shift+R |
| Colour Editor | Ctrl+Shift+C |
| Zoom in / out / fit / 100 % | Ctrl++ / Ctrl+- / Ctrl+0 / Ctrl+1 |
| Grid / guides / rulers / boundaries / snapping | Ctrl+' / Ctrl+; / Ctrl+R / Ctrl+B / Ctrl+Alt+S |
| Copy / paste element properties | Ctrl+C / Ctrl+V (canvas selection) |
| Rename / duplicate / delete file | F2 / Ctrl+D / Del |

## Where files go

- `MyTheme.mtsproj` and `theme/` (the editable theme folder) are created by *New Project*. Only `theme/` is
  exported.
- Recovery snapshots and per-theme editor state are kept in `%LOCALAPPDATA%\MustardOS Theme Studio`
  (Windows) or `~/.cache/mustardos-theme-studio` (Linux).
