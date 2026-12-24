# User guide

## The start screen

Without a project the window shows only the menu bar and the start screen; the panels and toolbars appear, laid out as
you left them, when you create or open a theme.

- **Create New Theme**, or open a packed theme, a theme folder or a project file.
- **Recent Projects.** Click a row to open it. Pointing at a row shows two buttons: *Show in File Explorer* and *Remove
  from this list*. A file or folder that no longer exists is greyed and marked *MISSING*; right-click any row for
  *Remove Missing Items*. *Clear List* empties the list. None of these delete a theme. Themes opened from the system's
  temporary folder are not listed.
- **Keyboard.** Tab or the arrow keys move between the rows, Enter opens one, Delete removes it from the list.

## The workspace

- **Centre: preview canvas.** Rulers sit on the top and left edges. Drag from a ruler to create a guide, and
  drag a guide off the screen to remove it. **Edit** and **Preview** above the canvas switch the mode (also F5).
- **Main toolbar.** Open Theme, Save, Export Theme, Preview, Undo, Redo, Validate Theme, Manage Resolutions
  and Manage Alternatives. *New Project* is in the File menu; *Generate Preview Image* is in the Project menu
  (Ctrl+Shift+P).
- **Preview rows.** The **Resolution** selector, alternative, screen, mock data scenario, and **Write to**, which
  chooses the file that receives every edit, from the canvas and from the panels: the file that already sets each
  value, this screen's file, `default.ini`, `global.ini`, `theme.json`, or one file you pick.
- **Canvas header.** Edit / Preview mode, zoom out / zoom % / zoom in, Fit, 100 %, navigation sounds
  and the side-by-side resolution comparison. The **Resolution** list says when a resolution is new, or scaled from
  another folder; rest the mouse on it for the details.
- **Left docks.** The Project Explorer (files; double-click to open, right-click for actions) and the Asset
  Library (thumbnails; double-click an image for Image Tools).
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
- **Interface theme.** *View → Interface Theme*, or Preferences: Dark MuOS (the default, in the start screen's
  colours), Dark Blue, Light or System. It only changes the program, never your theme or its preview.
- **Status bar.** Mouse position, the selected element with its position (X, Y) and size (W, H), validation counts
  and the modified state. Long operations show a message, a compact progress bar and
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
6. **Test** in Preview Mode: arrows move, Enter/A opens, Esc/Backspace/B or a right-click goes back, and
   Space opens the help window. Try the *Empty lists*, *Long names* and *Many items* data scenarios.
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
clicking the entry in Validation), or edit them in *Image Tools* (below): *Fit to <resolution> Canvas* always
keeps the aspect ratio, and *Scale* does while the link between Width and Height is on.

**Compare** (canvas header) shows two resolutions side by side as whole device screens; both follow the same
navigation.

## Image Tools

Double-click an image to open it: in the preview (Edit mode), the Properties Inspector thumbnail, Project Explorer,
Asset Library, Glyph Browser, In-game Overlays, `assets.muxzip` or Validation. An item without a picture opens the
file chooser instead. Nothing is written until **Update Image**, which is one undo step in the main window.

- **Replace…** takes another file and converts it when needed. If an SVG replaces a PNG (or the other way round),
  the file's extension changes with it.
- **Scale** resamples the picture. **Resize Canvas / Crop** adds transparent space or cuts edges off and never
  touches the remaining pixels; the anchor is the side that stays in place, and the offsets move the picture from
  there. The link button keeps Width and Height in proportion. Enter applies the size.
- **Opacity** is a percentage of the original. BMP and JPEG have no transparency, so they fade to black.
- **Undo / Redo** (Ctrl+Z / Ctrl+Y) go one operation at a time; **Revert to Original** can itself be undone.
- **View:** wheel or Ctrl++ / Ctrl+- to zoom, Ctrl+1 for 100 %, Ctrl+0 to fit, drag to move. The four squares choose
  what is drawn behind the image. None of this changes the file.
- SVG files can be viewed and replaced, but have no pixels to edit.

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
  bundled MustardOS theme. Double-click a glyph to edit or replace it; a bundled one is
  saved as a new file in your theme.
- **Fonts**: *Tools → Font Manager* shows the exact file MustardOS will use for each screen and area. `.bin`
  fonts have a fixed size.

## Boot screens, music, overlays and LEDs

In **Simple**, open the section in *Theme features* and choose **Edit** (or **+ Add** when the theme has none). In
**Advanced**, double-click the feature, or use the *Tools* menu. Nothing changes until you choose Apply, and one Undo
takes it all back.

- **Boot and Power Screens**: the picture stays its own size, centred over the background colours.
  *Colours for* chooses between the whole theme and the alternative you are previewing.
- **Background Music**: MustardOS plays the tracks in random order when the user picks theme music.
- **In-game Overlays**: one picture per battery, brightness or volume step. Double-click to add, edit or replace,
  right-click to remove.
- **LED Colours**: used when the device's LED mode is set to Theme.

*Device Settings* (Advanced) can also show video wallpapers and another language's pictures. If the theme picks a
random wallpaper, *View → Next Random Wallpaper* shows the others.

### Catalogue pictures and other device elements

MustardOS reads `catalogue/Folder/grid/<name>.svg` (or png, webp and the other formats it supports) where
`<name>` is the SD folder name, or else the system the folder is assigned to (for example `Atari 2600`).
Folders with no picture show an empty cell, as on the device. If your folders have their own names (for
example Libretro names such as `Commodore - Amiga`), list them in *Device Settings → Sample folders…*, one per
line, optionally as `Folder = System`, and the preview uses them. *Validate Theme* warns about SVG features
MustardOS can't draw (text, filters, masks, patterns, `<style>`).

*View → On-screen Keyboard* shows the keyboard. In Preview, arrow keys move the focus, Enter (or a click) types
the key, Backspace deletes, and Esc or X cancels. The first key of the last row changes between lower case,
capitals and symbols. *Device Settings*
can show the item counter and the volume or brightness bar at a chosen level. *Content Options* in the screen
list shows the paged section header; left/right on the header changes the page.

**General, passcode and charging.** *Configuration → General* opens the General settings: left/right changes the
page on the top row and the value on the other rows. *Passcode Settings* (last page of General) opens the
keyboard: a small hexadecimal one for codes, the full one for messages. *Passcode* is the lock screen, where
MustardOS uses six rollers instead of the keyboard (`[roll]` keys); up/down changes a digit. *Charging* appears on
the device only when it is plugged in while switched off (`[charging]` keys and `image/wall/muxcharge`). While the
device is on, charging changes just the battery icon and its colour (`BATTERY_ACTIVE`): tick *Device Settings →
Charging* to see it.

**Catalogue Names** (*Tools → Catalogue Names…*) checks the names of your system pictures (Folder box/grid
art). MustardOS finds a picture only when its name matches the SD folder name or the name of the system the
folder is assigned to (for example `Nintendo Game Boy`). Each picture is marked as a recognised system, one of
your own folders (from *Device Settings → Sample folders…*) or unknown, with a suggested system name. *? Folder
name* means a usual folder name such as `Ports`: the picture already works if your folder is called that. Only
names that differ in spaces, dashes or capitals are ticked for you. Tick others as needed, adjust *Rename to* and
press *Rename Checked*: box, grid, resolution and focused copies are renamed together in one undo step. Nothing is
overwritten, and pictures that would get the same name are left alone. *System Lists…* adds name lists from files
(`core.json`, a `.txt` with one name per line, or a folder such as `MUOS/info/catalogue`) and your own custom
system names; they are kept in your settings, not in the theme. ROM-folder pictures and `default` are never
touched.

**Reload Files from Disk** (*File* menu, Ctrl+Alt+R) re-reads files changed by other programs while keeping the
project, the selected screen and your unsaved edits (files with unsaved edits keep your version and are listed).
The check also runs when you switch back to the window.

**Target version.** Keys that only MustardOS 2612 reads (for example `CELL_LABEL_LONG_MODE`) are ignored by
2606. For a theme whose `version.txt` targets 2606 the preview shows them at their built-in default, the Scheme
Editor shows them in italics tagged “· 2612”, and Validate Theme warns about them.

**Grid current item label on 2606.** MustardOS 2606 cannot size this label to its text: a
`CURRENT_ITEM_LABEL_WIDTH` or `CURRENT_ITEM_LABEL_HEIGHT` of 0 makes it collapse to its text padding, so neither
the text nor the background appears. Give both an explicit size (2612 accepts 0 as “fit to the text”). The
preview and Validate Theme follow the theme's target version.

**Header title.** MustardOS hides the screen name unless the user turns on *Customisation → Header Title*, so
*Device Settings → Show header title* starts unticked.

**Fonts.** The preview draws the theme's own fonts (.ttf, .otf and .bin) the way the device does. *Device
Settings → Font* also previews the MustardOS font (Noto Sans) or any .ttf, .otf or .bin file on your computer,
so you can try a font before adding it to the theme.

**Navigation sounds.** In Preview mode the theme's `sound/*.wav` files play as on the device: navigate when the
highlight moves, confirm, back, info_open / info_close for the help, option when a paged list changes page,
keypress on the on-screen keyboard. The speaker button above the canvas (also *View → Navigation Sounds*)
shows the state: “Sounds on”, or a crossed-out speaker labelled “Muted”. Click it to switch.

**Centre guide.** While you drag an object, alignment guides are yellow; when the object is exactly centred on
the screen, the centre line turns cyan, thicker, and is labelled “centre”.

**Validation results** can be saved with *Export…* in the Validation panel (text, CSV for spreadsheets, or
Markdown).

**Column widths.** In every panel and dialog with columns, each column can be dragged wider or narrower
(double-click a divider to fit it). Widths are remembered, and right-clicking a header offers *Fit Columns to
Contents* and *Reset Column Widths*.

## Scheme Editor

The Properties Inspector, in the Simple and Advanced workspaces, uses the same rows: everything below about
editing, columns, descriptions and the **⋯** button applies there too.

- **Readable names.** Properties are shown as “Help Background Alpha” instead of
  `help.HELP_BACKGROUND_ALPHA`. The INI section and key never change: they are what is read, written and
  exported, and the tooltip always shows them together with the description, current value, range or options,
  built-in default and the file the value comes from (with any values it overrides).
- **Logical order.** Inside a category, properties are grouped by interface state (general, default, focused,
  disabled…) and then ordered: general settings, position and alignment, size, colours (each opacity directly
  after its colour), borders/radius/spacing, shadow. This changes only the display; the files keep their order.
- **Search** matches readable names, INI keys (`HELP_RADIUS`, `help.help_radius`) and descriptions.
- **Editing.** Rows show plain values. Point at a row and its field, slider, list or colour control appears with
  the **⋯** button, ready to use. Clicking anywhere on the row (or Enter / F2 on the selected row) starts editing:
  numbers are selected so you can type over them, and lists open at once. Enter or moving to another row saves,
  Esc puts back the value the row had, and the up and down keys move between rows. One edit is one undo step.
- **Columns.** Drag any divider to resize a column (double-click it to fit the contents); your widths are kept, and
  right-clicking the header offers *Fit Columns to Contents* and *Reset Column Widths*. Until you change them, the
  columns follow the panel's width. The field of a row stays inside the Value column, so the file in *Defined in*
  can always be read; widen Value for longer sliders and lists.
- **Description.** Rest the mouse on a property name for a second to see its full key, description, range and source.
- **⋯** offers overrides, reset, “open in the INI editor” and copy key name.
- **Compact names** (*View → Compact Property Names*, on by default) drop the word shared by a whole category
  (“Help”) and shorten common words (Background → BG, Progress → Prog, Padding → Pad, Alignment → Align…). Only
  the display changes; the tooltip and the files keep the full key.
- **Rows.** Values the theme sets are bold; rows left at the MustardOS default are dimmed with an empty *Defined
  in*. ⚠ marks a problem.
- **Markers.** ◆ marks properties of the colour selected in the Colour Editor; ▸ marks properties of the object
  selected on the canvas (including its fonts and glyphs). Categories show ◆N / ▸N counts. Both can be shown at
  once; the tint follows the colour first.
- Edits go to the file chosen in **Write to**, in the toolbar.

## Colour Editor

The Colour Editor tab lists every distinct colour in use, with a swatch, its hex value, how many properties
use it and in which categories. Only properties whose type is a colour are grouped, so numbers that happen to be
equal (0, 255, 18…) are never mixed in.

- **Scope.** *This screen* or *All screens*, always for the current resolution and alternative. *Defaults* also
  lists MustardOS built-in colours the theme does not set.
- **Selecting a colour** lists its properties below (with the file each one is defined in) and marks them in the
  Scheme Editor with a ◆ and a tint; categories containing them show a ◆count. Click a property to jump to it.
  Click the selected colour again, click an empty part of the list, press Esc or use **Clear** to deselect it.
  Selecting a colour never changes the canvas object selection, and the other way round.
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
| Back (Preview mode) | Esc / Backspace / B / right-click |
| Preferences / Exit | Ctrl+, / Ctrl+Q |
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
