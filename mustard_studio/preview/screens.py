"""Simulated MustardOS screens, mock data and navigation state.

Item lists, glyph names and English labels come from the frontend
(module/ui/ui_muxshare.h, module/muxlaunch.c) and
internal/share/language/English.json.  Nothing here touches the host OS.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

_LANG = json.loads((Path(__file__).resolve().parents[1] / "core" / "data" / "lang_en.json").read_text("utf-8"))


def tr(section: str, text: str) -> str:
    return _LANG.get(section, {}).get(text, text)


@dataclass
class Item:
    label: str
    glyph: str = ""
    short: str = ""
    target: str | None = None          # screen id to open with A
    help: str = ""
    value: str = ""                    # right-hand value for settings lists
    catalogue: str = ""                # catalogue file name for grid art: the SD folder name (Folder/Collection)
                                       # or the app glyph (Application)
    system: str = ""                   # assigned muOS system name, tried after the folder name (grid.c alt_name)
    kind: str = "item"                 # item | folder | rom
    disabled: bool = False


@dataclass
class Screen:
    id: str
    module: str
    title: str
    items: list[Item]
    footer: list[tuple[str, str]] = field(default_factory=list)   # (nav glyph, text)
    grid_capable: bool = False         # module honours [grid] COLUMN/ROW counts
    catalogue: str = ""                # Folder | Application | Collection
    box_art: bool = False
    counter: bool = False              # shows the item counter (muxshare.c update_file_counter / update_item_counter)
    sections: list[tuple[str, list[Item]]] = field(default_factory=list)   # paged lists (common/ui/list_frame.c)
    section: int = 0

    def set_section(self, i: int) -> None:
        """Show one page of a paged list: the section header row ("Options  1 / 3") then that page's rows."""
        n = len(self.sections)
        self.section = i % n
        label, rows = self.sections[self.section]
        self.items = [Item(f"{label}  {self.section + 1} / {n}", "", label, kind="section")] + list(rows)


LAUNCH = [
    ("explore", "Explore Content", "Content", "Content on storage devices (SD1/SD2/USB) can be found and launched here",
     "muxplore"),
    ("collection", "Collections", "Collection", "Content added to collections can be found and launched here",
     "muxcollect"),
    ("history", "History", "History", "Content previously launched can be found and launched here", "muxhistory"),
    ("apps", "Applications", "Apps", "Various applications can be found and launched here", "muxapp"),
    ("info", "Information", "Info", "Various information can be found and launched here", "muxinfo"),
    ("config", "Configuration", "Config", "Various configurations can be changed here", "muxconfig"),
    ("reboot", "Reboot", "Reboot", "Reboot your device safely", "dialog:reboot"),
    ("shutdown", "Shutdown", "Shutdown", "Shut down your device safely", "dialog:shutdown"),
]

# Sample content folders: (name of the folder on the SD card, muOS system it is assigned to).
# MustardOS looks up catalogue/Folder/grid/<folder name> first, then <system name> (grid.c), so the
# sample folders use the common Libretro-style folder names and the system names from
# internal/share/info/manifest/core.json.  Both conventions are therefore previewed.
SAMPLE_FOLDERS = [
    ("Arcade", "Arcade"),
    ("Nintendo - Game Boy", "Nintendo Game Boy"),
    ("Nintendo - Game Boy Advance", "Nintendo Game Boy Advance"),
    ("Nintendo - Game Boy Color", "Nintendo Game Boy Color"),
    ("Nintendo - Nintendo Entertainment System", "Nintendo NES - Famicom"),
    ("Nintendo - Super Nintendo Entertainment System", "Nintendo SNES - SFC"),
    ("Nintendo - Nintendo 64", "Nintendo N64"),
    ("Sega - Master System - Mark III", "Sega Master System"),
    ("Sega - Mega Drive - Genesis", "Sega Mega Drive - Genesis"),
    ("Sega - Game Gear", "Sega Game Gear"),
    ("Sony - PlayStation", "Sony PlayStation"),
    ("NEC - PC Engine - TurboGrafx 16", "NEC PC Engine"),
    ("SNK - Neo Geo", "SNK Neo Geo"),
    ("Atari - 2600", "Atari 2600"),
    ("Bandai - WonderSwan Color", "Bandai WonderSwan Color"),
    ("Commodore - 64", "Commodore C64"),
    ("DOS", "PC DOS"),
    ("ScummVM", "ScummVM"),
]
SYSTEMS = [system for _folder, system in SAMPLE_FOLDERS]


def natural_key(text: str) -> list:
    """Case-insensitive natural order: numbers compare by value ('Atari 800' before 'Atari 2600')."""
    import re
    return [int(t) if t.isdigit() else t for t in re.split(r"(\d+)", text.lower())]


def parse_sample_folders(text: str) -> list[tuple[str, str]]:
    """User-supplied sample folders, one per line: ``Folder name`` or ``Folder name = System name``."""
    out = []
    for line in (text or "").splitlines():
        folder, _, system = line.partition("=")
        folder, system = folder.strip(), system.strip()
        if folder:
            out.append((folder, system))
    return out


GAMES = ["Adventure Island", "Bomber Quest", "Castle of Shadows", "Dragon Valley", "Electric Racer",
         "Final Lap Deluxe", "Galaxy Rangers 2", "Hyper Puzzle Pop", "Island Hopper",
         "Jewel Knights: The Extraordinarily Long Subtitle Edition (Rev 2)", "Kung Fu Legend", "Lost Labyrinth",
         "Mega Blaster", "Ninja Runner", "Ocean Explorer", "Pixel Kart"]

APPS = [("Archive Manager", "archive"), ("Mustard Terminal", "terminal"), ("PortMaster", "portmaster"),
        ("PPSSPP", "ppsspp"), ("RetroArch", "retroarch"), ("RGB Controller", "rgbcontroller"),
        ("ScummVM", "scummvm"), ("Task Toolkit", "task")]

# Item order, glyph names and English labels of MustardOS 2606 (module/muxconfig.c, module/muxinfo.c and
# common/display/language.c).
CONFIG = [("general", "General"), ("custom", "Customisation"), ("connect", "Connectivity"),
          ("access", "Profiles"), ("core", "Cores"), ("power", "Power"),
          ("storage", "Storage"), ("backup", "Backup")]

INFO = [("news", "Community News"), ("activity", "Activity Tracker"), ("screenshot", "Screenshots"),
        ("space", "Storage Space"), ("tester", "Input Tester"), ("detail", "Device Details"),
        ("credit", "Supporters and Credits"), ("reload", "Reload Frontend"), ("third", "Third Party")]

# Content Options (module/muxoption.c, ui_muxshare.h OPTION_*_ELEMENTS): three pages, values on the right.
OPTION_SECTIONS = [
    ("Options", [("core", "Content Core", "mGBA"), ("governor", "System Governor", "Default"),
                 ("control", "Control Scheme", "Default"), ("retroarch", "Threaded Video", "Default"),
                 ("remconfig", "Remove Config", "Content"), ("tag", "Content Tag", "None")]),
    ("Display", [("colfilter", "Colour Filter", "None"), ("shader", "Shader", "None"),
                 ("overlay", "Overlay Options", "Default")]),
    ("Information", [("storage", "Storage", "Primary Storage"), ("folder", "Folder Path", "ROMS/Nintendo - Game Boy Advance"),
                     ("name", "Content Name", "Adventure Island"), ("time", "Time Played", "2h 14m"),
                     ("launch", "Times Launched", "12")]),
]

SCENARIOS = {
    "normal": "Typical content",
    "empty": "Empty lists",
    "long": "Long names",
    "many": "Many items (scrolling)",
}


def build_screens(scenario: str = "normal", sample_folders: list[tuple[str, str]] | None = None) -> dict[str, Screen]:
    s: dict[str, Screen] = {}
    s["muxlaunch"] = Screen(
        "muxlaunch", "muxlaunch", tr("muxlaunch", "MAIN MENU"),
        [Item(full, glyph, short, target, help) for glyph, full, short, help, target in LAUNCH],
        footer=[("a", "Select")], grid_capable=True)
    samples = list(sample_folders or SAMPLE_FOLDERS)
    if scenario == "many":
        samples = samples * 4
    if scenario == "long":
        suffix = " (Special Edition Collection With Extra Long Name)"
        samples = [(f + suffix, sy + suffix) for f, sy in samples[:6]]
    # the label shows the folder name when the user supplied it, else the readable system name
    label = (lambda f, sy: f) if sample_folders else (lambda f, sy: sy or f)
    # MustardOS lists folders by name: case-insensitive natural order (content_item_compare in
    # common/content/collection/common.c)
    samples.sort(key=lambda fs: natural_key(label(*fs)))
    folders = [] if scenario == "empty" else [
        Item(label(f, sy), "folder", label(f, sy), "muxplore:roms", catalogue=f, system=sy, kind="folder")
        for f, sy in samples]
    s["muxplore"] = Screen("muxplore", "muxplore", tr("muxplore", "EXPLORE"), folders,
                           footer=[("a", "Open"), ("b", "Back"), ("x", "Filter")], grid_capable=True,
                           catalogue="Folder", box_art=True, counter=True)
    games = [] if scenario == "empty" else (GAMES * (3 if scenario == "many" else 1))
    s["muxplore:roms"] = Screen("muxplore:roms", "muxplore", "NINTENDO GAME BOY ADVANCE",
                                [Item(g, "rom", g, None, kind="rom") for g in games],
                                footer=[("a", "Launch"), ("b", "Back"), ("y", "Collect")], grid_capable=False,
                                box_art=True, counter=True)
    s["muxcollect"] = Screen("muxcollect", "muxcollect", "COLLECTIONS",
                             [] if scenario == "empty" else
                             [Item("Favourites", "collection", "Favourites", None, catalogue="Favourites", kind="folder"),
                              Item("RPG Classics", "collection", "RPG Classics", None, catalogue="RPG Classics",
                                   kind="folder")] + [Item(g, "rom", g, kind="rom") for g in GAMES[:5]],
                             footer=[("a", "Open"), ("b", "Back"), ("x", "Remove")], grid_capable=True,
                             catalogue="Collection", box_art=True, counter=True)
    s["muxhistory"] = Screen("muxhistory", "muxhistory", "HISTORY",
                             [] if scenario == "empty" else [Item(g, "history", g, kind="rom") for g in GAMES[:9]],
                             footer=[("a", "Launch"), ("b", "Back"), ("x", "Remove")], grid_capable=True,
                             box_art=True, counter=True)
    s["muxapp"] = Screen("muxapp", "muxapp", tr("muxapp", "APPLICATIONS"),
                         [Item(n, icon, n, None, catalogue=icon) for n, icon in APPS],
                         footer=[("a", "Launch"), ("b", "Back")], grid_capable=True, catalogue="Application",
                         box_art=True)
    s["muxconfig"] = Screen("muxconfig", "muxconfig", tr("muxconfig", "CONFIGURATION"),
                            [Item(label, glyph, label, None) for glyph, label in CONFIG],
                            footer=[("a", "Select"), ("b", "Back")])
    s["muxinfo"] = Screen("muxinfo", "muxinfo", tr("muxinfo", "INFORMATION"),
                          [Item(label, glyph, label, None) for glyph, label in INFO],
                          footer=[("a", "Select"), ("b", "Back")])
    s["muxoption"] = Screen("muxoption", "muxoption", "CONTENT OPTIONS", [],
                            footer=[("a", "Select"), ("b", "Back")],
                            sections=[(label, [Item(t, g, t, None, value=val) for g, t, val in rows])
                                      for label, rows in OPTION_SECTIONS])
    s["muxoption"].set_section(0)
    return s


# On-screen keyboard keys (common/ui/osk.c key_lower_map): rows of 10, then the mode / space / OK row whose keys
# are 2, 7 and 2 units wide.  OK is drawn with the language's "OK" text.
KEYBOARD_ROWS = [list("1234567890"), list("qwertyuiop"), list("asdfghjkl'"), list("zxcvbnm,./"),
                 ["abc", " ", "OK"]]
KEYBOARD_WIDTHS = {(4, 0): 2, (4, 1): 7, (4, 2): 2}


def keyboard_move(index: int, dx: int, dy: int) -> int:
    """D-pad on the keyboard: left/right along the row, up/down to the same column of the next row."""
    starts = [sum(len(r) for r in KEYBOARD_ROWS[:i]) for i in range(len(KEYBOARD_ROWS))]
    total = starts[-1] + len(KEYBOARD_ROWS[-1])
    index = max(0, min(total - 1, index))
    row = max(i for i, st in enumerate(starts) if st <= index)
    col = index - starts[row]
    if dx:
        return (index + dx) % total
    last = len(KEYBOARD_ROWS) - 1
    new_row = (row + dy) % len(KEYBOARD_ROWS)
    if new_row == last and row != last:
        col = 0 if col < 2 else 2 if col > 7 else 1
    elif row == last and new_row != last:
        col = {0: 0, 1: 4, 2: 9}[col]
    row = new_row
    return starts[row] + min(col, len(KEYBOARD_ROWS[row]) - 1)


@dataclass
class Overlay:
    kind: str            # help | dialog | message | keyboard
    title: str = ""
    text: str = ""
    options: list[str] = field(default_factory=list)
    selected: int = 0


@dataclass
class MockStatus:
    time_text: str = "07:53 PM"
    battery: int = 80
    charging: bool = False
    network: bool = True
    bluetooth: bool = False
    show_bluetooth: bool = False
    progress: str = ""                 # "" | volume | brightness: the bar MustardOS shows while it changes
    progress_level: int = 60           # percent shown on that bar


class Navigator:
    """Navigation state machine: a stack of (screen id, focus index)."""

    def __init__(self, scenario: str = "normal", sample_folders: list[tuple[str, str]] | None = None):
        self.scenario = scenario
        self.sample_folders = sample_folders
        self.screens = build_screens(scenario, sample_folders)
        self.stack: list[list] = [["muxlaunch", 0]]
        self.overlay: Overlay | None = None
        self.status = MockStatus()

    def set_scenario(self, scenario: str) -> None:
        self.scenario = scenario
        self._rebuild()

    def set_sample_folders(self, sample_folders: list[tuple[str, str]] | None) -> None:
        """Use the user's own SD folder names in Explore Content (None = the built-in samples)."""
        self.sample_folders = sample_folders or None
        self._rebuild()

    def _rebuild(self) -> None:
        self.screens = build_screens(self.scenario, self.sample_folders)
        for entry in self.stack:
            if entry[0] not in self.screens:
                entry[0] = "muxlaunch"
            entry[1] = min(entry[1], max(0, len(self.screens[entry[0]].items) - 1))

    @property
    def screen(self) -> Screen:
        return self.screens[self.stack[-1][0]]

    @property
    def index(self) -> int:
        return self.stack[-1][1]

    @index.setter
    def index(self, v: int) -> None:
        self.stack[-1][1] = v

    def open(self, screen_id: str) -> None:
        if screen_id in self.screens:
            self.stack.append([screen_id, 0])
            self.overlay = None

    def jump(self, screen_id: str) -> None:
        """Open a screen directly from the toolbar (resets the stack to main menu + screen)."""
        self.overlay = None
        self.stack = [["muxlaunch", 0]]
        if screen_id != "muxlaunch":
            self.open(screen_id)

    def back(self) -> bool:
        if self.overlay:
            self.overlay = None
            return True
        if len(self.stack) > 1:
            self.stack.pop()
            return True
        return False

    def page(self, delta: int) -> bool:
        """L1/R1, or left/right on the section header: the next page of a paged list."""
        scr = self.screen
        if not scr.sections or self.overlay:
            return False
        scr.set_section(scr.section + delta)
        self.index = 0
        return True

    def move(self, delta: int, wrap: bool = True) -> None:
        if self.overlay and self.overlay.kind == "dialog":
            n = len(self.overlay.options)
            self.overlay.selected = (self.overlay.selected + delta) % max(n, 1)
            return
        n = len(self.screen.items)
        if n == 0:
            return
        i = self.index + delta
        if wrap:
            i %= n
        else:
            i = max(0, min(n - 1, i))
        self.index = i

    def activate(self) -> str | None:
        if self.overlay:
            self.overlay = None
            return None
        items = self.screen.items
        if not items:
            return None
        item = items[self.index]
        if item.target and item.target.startswith("dialog:"):
            what = item.target.split(":", 1)[1]
            self.overlay = Overlay("dialog", item.label.upper(),
                                   f"{'Reboot' if what == 'reboot' else 'Shut down'} the device?",
                                   ["Yes", "No"], 1)
            return None
        if item.target:
            self.open(item.target)
            return item.target
        self.overlay = Overlay("message", text=f"Launching {item.label}…")
        return None

    def toggle_help(self) -> None:
        if self.overlay and self.overlay.kind == "help":
            self.overlay = None
            return
        items = self.screen.items
        item = items[self.index] if items else None
        self.overlay = Overlay("help", item.label if item else self.screen.title,
                               (item.help if item and item.help else
                                "Help text for the selected item is shown here."))

    def show_keyboard(self, title: str = "") -> None:
        """The on-screen keyboard (common/ui/osk.c), as when naming a collection or a profile."""
        if self.overlay and self.overlay.kind == "keyboard":
            self.overlay = None
            return
        self.overlay = Overlay("keyboard", title or "New collection", options=["Type", "Backspace", "Cancel", "Space"])

    def focused_item(self) -> Item | None:
        items = self.screen.items
        return items[self.index] if items else None
