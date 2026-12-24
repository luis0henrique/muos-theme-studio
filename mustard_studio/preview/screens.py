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
    kind: str = "item"                 # item | folder | rom | section | roller
    disabled: bool = False
    value_row: bool = False            # the row has a value field, even when it is empty (INIT_OPTION_ITEM)
    choices: list[str] = field(default_factory=list)      # values left/right steps through
    applies: str = ""                  # message shown when A applies the value
    keyboard: str = ""                 # A edits the value with the on-screen keyboard: hex | text
    footer: list[tuple[str, str]] = field(default_factory=list)   # hints while this row is highlighted

    def step(self, delta: int) -> bool:
        """Left/right on a row with choices."""
        if not self.choices:
            return False
        i = self.choices.index(self.value) if self.value in self.choices else 0
        self.value = self.choices[(i + delta) % len(self.choices)]
        return True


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
CONFIG = [("general", "General", "muxtweakgen"), ("custom", "Customisation", None),
          ("connect", "Connectivity", None), ("access", "Profiles", None), ("core", "Cores", None),
          ("power", "Power", None), ("storage", "Storage", None), ("backup", "Backup", None)]

# General settings (module/muxtweakgen.c, ui_muxshare.h TWEAKGEN_*_ELEMENTS): two pages. The D-pad swap hotkey is
# left out because MustardOS hides it on devices with sticks. The footer follows the highlighted row (check_focus).
_PERCENT = [f"{n}%" for n in range(101)]
_HOTKEYS = ["R2+L2+A", "R2+L2+X", "L1+MENU+A", "L1+MENU+X", "MENU+START", "MENU+SELECT"]    # share/hotkey/rg.ini
_CHANGE, _BACK = ("lr", "Change"), ("b", "Back")
GENERAL_OPTIONS = [
    ("brightness", "Device Brightness", "50%", _PERCENT, "Setting Device Brightness"),
    ("volume", "Device Volume", "20%", _PERCENT, "Setting Device Volume"),
    ("audiosink", "Audio Output", "Device Speakers", ["Device Speakers", "Headphones"], ""),
    ("hkshot", "Screenshot Hotkey", "R2+L2+X", _HOTKEYS, ""),
    ("startup", "Device Startup", "Main Menu", ["Main Menu", "Content Explorer", "Content Collection", "History",
                                                "Last Content", "Resume Content"], ""),
]
GENERAL_SUBMENUS = [("clock", "Date and Time", None), ("language", "Language", None), ("soundfont", "Soundfont", None),
                    ("hdmi", "HDMI Output", None), ("rgb", "Device Lights", None),
                    ("inputremap", "Input Remap", None), ("lock", "Passcode Settings", "muxpasscfg"),
                    ("displaytemp", "Colour Temperature", None)]

# Passcode settings (module/muxpasscfg.c): the codes are typed on a hexadecimal keyboard, the messages on the full one.
CODE_LENGTH = 6
NO_CODE = "Disabled"
NO_MESSAGE = "-"
PASSCODE_SETTINGS = [("boot_lock", "Boot Code", "hex"), ("boot_info", "Boot Message", "text"),
                     ("launch_lock", "Launch Code", "hex"), ("launch_info", "Launch Message", "text"),
                     ("setting_lock", "Settings Code", "hex"), ("setting_info", "Settings Message", "text"),
                     ("safety", "Safety Code", "hex")]
ROLLER_VALUES = "0123456789ABCDEF"     # ui_muxpass.c roller_opts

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
    s["muxconfig"] = Screen("muxconfig", "muxconfig", "Configuration",
                            [Item(label, glyph, label, target) for glyph, label, target in CONFIG],
                            footer=[("a", "Select"), ("b", "Back"), ("x", "Advanced")])
    s["muxtweakgen"] = Screen(
        "muxtweakgen", "muxtweakgen", "General", [], footer=[_CHANGE, _BACK],
        sections=[("Options", [Item(t, g, t, value=val, value_row=True, choices=choices, applies=msg,
                                    footer=[_CHANGE, ("a", "Set"), _BACK] if msg else [])
                               for g, t, val, choices, msg in GENERAL_OPTIONS]),
                  ("Additionals", [Item(t, g, t, target, value_row=True,
                                        footer=[_CHANGE, _BACK] if g == "soundfont" else [("a", "Select"), _BACK])
                                   for g, t, target in GENERAL_SUBMENUS])])
    s["muxtweakgen"].set_section(0)
    s["muxpasscfg"] = Screen("muxpasscfg", "muxpasscfg", "Passcode Settings",
                             [Item(t, g, t, value=NO_CODE if keys == "hex" else NO_MESSAGE, value_row=True,
                                   keyboard=keys) for g, t, keys in PASSCODE_SETTINGS],
                             footer=[("a", "Edit"), _BACK])
    s["muxinfo"] = Screen("muxinfo", "muxinfo", tr("muxinfo", "INFORMATION"),
                          [Item(label, glyph, label, None) for glyph, label in INFO],
                          footer=[("a", "Select"), ("b", "Back")])
    s["muxoption"] = Screen("muxoption", "muxoption", "CONTENT OPTIONS", [],
                            footer=[("a", "Select"), ("b", "Back")],
                            sections=[(label, [Item(t, g, t, None, value=val) for g, t, val in rows])
                                      for label, rows in OPTION_SECTIONS])
    s["muxoption"].set_section(0)
    # The lock screen itself (module/muxpass.c): six rollers, no keyboard
    s["muxpass"] = Screen("muxpass", "muxpass", "Passcode",
                          [Item(f"Digit {i + 1}", value="0", choices=list(ROLLER_VALUES), kind="roller")
                           for i in range(CODE_LENGTH)],
                          footer=[("a", "Check"), _BACK])
    # Shown instead of the menus while a switched-off device charges (module/muxcharge.c): no header, footer or list
    s["muxcharge"] = Screen("muxcharge", "muxcharge", "Charging", [])
    return s


# On-screen keyboard keys (common/ui/osk.c key_lower_map): rows of 10, then the mode / space / OK row whose keys
# are 2, 7 and 2 units wide.  OK is drawn with the language's "OK" text.
KEYBOARD_ROWS = [list("1234567890"), list("qwertyuiop"), list("asdfghjkl'"), list("zxcvbnm,./"),
                 ["abc", " ", "OK"]]
KEYBOARD_WIDTHS = {(4, 0): 2, (4, 1): 7, (4, 2): 2}


# The other key maps of osk.c. The first key of the last row steps lower > upper (one letter) > caps > symbols.
KEYBOARDS: dict[str, list[list[str]]] = {
    "text": KEYBOARD_ROWS,
    "upper": [list("1234567890"), list("QWERTYUIOP"), list('ASDFGHJKL"'), list("ZXCVBNM<>?"), ["ABC", " ", "OK"]],
    "caps": [list("1234567890"), list("QWERTYUIOP"), list('ASDFGHJKL"'), list("ZXCVBNM<>?"), ["CAP", " ", "OK"]],
    "symbols": [list("!@#$%^&*()"), list("`~_-+=[]{}"), list("|\\:;<>?/\"'"), list("€£¥•·§¶©®™"),
                ["#$&", " ", "OK"]],
    "hex": [list("ABC"), list("DEF"), list("789"), list("456"), list("123"), ["0", "OK"]],
}
NEXT_KEYBOARD = {"text": "upper", "upper": "caps", "caps": "symbols", "symbols": "text"}


def keyboard_move(index: int, dx: int, dy: int, layout: str = "text") -> int:
    """D-pad on the keyboard: left/right around the row, up/down to the same column of the next row."""
    rows = KEYBOARDS[layout]
    starts = [sum(len(r) for r in rows[:i]) for i in range(len(rows))]
    total = starts[-1] + len(rows[-1])
    index = max(0, min(total - 1, index))
    row = max(i for i, st in enumerate(starts) if st <= index)
    col = index - starts[row]
    if dx:
        return starts[row] + (col + dx) % len(rows[row])
    last = len(rows) - 1
    new_row = (row + dy) % len(rows)
    if layout == "hex":
        if new_row == last:
            col = 1 if col == 2 else 0
        elif row == last:
            col = 2 if col else 0
    elif new_row == last and row != last:
        col = 0 if col < 2 else 2 if col > 7 else 1
    elif row == last and new_row != last:
        col = {0: 0, 1: 4, 2: 9}[col]
    row = new_row
    return starts[row] + min(col, len(rows[row]) - 1)


@dataclass
class Overlay:
    kind: str            # help | dialog | message | keyboard
    title: str = ""
    text: str = ""
    options: list[str] = field(default_factory=list)
    selected: int = 0
    layout: str = "text"               # keyboard: the KEYBOARDS entry shown (title holds the typed text)
    max_length: int = 0                # keyboard: 0 = no limit
    item: Item | None = None           # keyboard: the row that receives the text
    key_rects: list = field(default_factory=list)          # keyboard: where the renderer drew each key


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

    @property
    def footer(self) -> list[tuple[str, str]]:
        """Button hints: some rows replace the hints of their screen while they are highlighted."""
        item = self.focused_item()
        return item.footer if item is not None and item.footer else self.screen.footer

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
        if self.overlay and self.overlay.kind == "keyboard":
            self.press_key()
            return None
        if self.overlay:
            self.overlay = None
            return None
        items = self.screen.items
        if not items:
            return None
        item = items[self.index]
        if item.kind == "section":
            return None
        if item.kind == "roller":          # Check: any code opens the lock in the preview
            self.back()
            return None
        if item.keyboard:
            self.edit_value(item)
            return None
        if item.applies:
            self.overlay = Overlay("message", text=item.applies)
            return None
        if item.step(1):
            return None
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
        if self.screen.module == "muxcharge":
            return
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

    def edit_value(self, item: Item) -> None:
        """muxpasscfg.c open_entry(): edit a row's value on the keyboard it asks for."""
        text = "" if item.value in (NO_CODE, NO_MESSAGE) else item.value
        code = item.keyboard == "hex"
        self.overlay = Overlay("keyboard", text, options=["Type", "Backspace", "Cancel"] + ([] if code else ["Space"]),
                               layout=item.keyboard, max_length=CODE_LENGTH if code else 0, item=item)

    def press_key(self) -> None:
        """A on the keyboard: type the highlighted key, change the key map or finish with OK."""
        ov = self.overlay
        keys = [key for row in KEYBOARDS[ov.layout] for key in row]
        key = keys[max(0, min(len(keys) - 1, ov.selected))]
        if key == "OK":
            self._finish_keyboard()
        elif len(key) > 1:
            ov.layout = NEXT_KEYBOARD[ov.layout]
        else:
            self.type_text(key)

    def type_text(self, text: str) -> None:
        ov = self.overlay
        if ov.max_length and len(ov.title) >= ov.max_length:
            return
        ov.title += text
        if ov.layout == "upper":           # osk.c shift_once: one capital, then back to lower case
            ov.layout = "text"

    def backspace(self) -> None:
        self.overlay.title = self.overlay.title[:-1]

    def _finish_keyboard(self) -> None:
        ov = self.overlay
        self.overlay = None
        if ov.item is None:
            return
        if ov.item.keyboard == "hex":
            code = ov.title.rjust(CODE_LENGTH, "0")
            ov.item.value = NO_CODE if code == "0" * CODE_LENGTH else code
        else:
            ov.item.value = ov.title or NO_MESSAGE
        self.overlay = Overlay("message", text="Passcode saved")

    def focused_item(self) -> Item | None:
        items = self.screen.items
        return items[self.index] if items else None
