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
    catalogue: str = ""                # catalogue name for grid art (Folder/Application)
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

SYSTEMS = ["Arcade", "Nintendo Game Boy", "Nintendo Game Boy Advance", "Nintendo Game Boy Color",
           "Nintendo NES - Famicom", "Nintendo SNES - SFC", "Nintendo N64", "Sega Master System",
           "Sega Mega Drive - Genesis", "Sega Game Gear", "Sony PlayStation", "NEC PC Engine", "SNK Neo Geo",
           "Atari 2600", "Bandai WonderSwan Color", "Commodore C64", "PC DOS", "ScummVM"]

GAMES = ["Adventure Island", "Bomber Quest", "Castle of Shadows", "Dragon Valley", "Electric Racer",
         "Final Lap Deluxe", "Galaxy Rangers 2", "Hyper Puzzle Pop", "Island Hopper",
         "Jewel Knights: The Extraordinarily Long Subtitle Edition (Rev 2)", "Kung Fu Legend", "Lost Labyrinth",
         "Mega Blaster", "Ninja Runner", "Ocean Explorer", "Pixel Kart"]

APPS = [("Archive Manager", "archive"), ("Mustard Terminal", "terminal"), ("PortMaster", "portmaster"),
        ("PPSSPP", "ppsspp"), ("RetroArch", "retroarch"), ("RGB Controller", "rgbcontroller"),
        ("ScummVM", "scummvm"), ("Task Toolkit", "task")]

CONFIG = [("general", "General Settings"), ("custom", "Customisation"), ("connect", "Connectivity"),
          ("access", "Accessibility"), ("core", "Content Options"), ("power", "Power Settings"),
          ("storage", "Storage"), ("backup", "Device Backup")]

INFO = [("activity", "Activity Tracker"), ("screenshot", "Screenshots"), ("space", "Storage Space"),
        ("tester", "Input Tester"), ("detail", "System Details"), ("credit", "Supporters and Credits"),
        ("reload", "Time Sync Details"), ("third", "Community News")]

SCENARIOS = {
    "normal": "Typical content",
    "empty": "Empty lists",
    "long": "Long names",
    "many": "Many items (scrolling)",
}


def build_screens(scenario: str = "normal") -> dict[str, Screen]:
    s: dict[str, Screen] = {}
    s["muxlaunch"] = Screen(
        "muxlaunch", "muxlaunch", tr("muxlaunch", "MAIN MENU"),
        [Item(full, glyph, short, target, help) for glyph, full, short, help, target in LAUNCH],
        footer=[("a", "Select")], grid_capable=True)
    systems = SYSTEMS if scenario != "many" else SYSTEMS * 4
    if scenario == "long":
        systems = [n + " (Special Edition Collection With Extra Long Name)" for n in SYSTEMS[:6]]
    folders = [] if scenario == "empty" else [Item(n, "folder", n, "muxplore:roms", catalogue=n, kind="folder")
                                              for n in systems]
    s["muxplore"] = Screen("muxplore", "muxplore", tr("muxplore", "EXPLORE"), folders,
                           footer=[("a", "Open"), ("b", "Back"), ("x", "Filter")], grid_capable=True,
                           catalogue="Folder", box_art=True)
    games = [] if scenario == "empty" else (GAMES * (3 if scenario == "many" else 1))
    s["muxplore:roms"] = Screen("muxplore:roms", "muxplore", "NINTENDO GAME BOY ADVANCE",
                                [Item(g, "rom", g, None, kind="rom") for g in games],
                                footer=[("a", "Launch"), ("b", "Back"), ("y", "Collect")], grid_capable=False,
                                box_art=True)
    s["muxcollect"] = Screen("muxcollect", "muxcollect", "COLLECTIONS",
                             [] if scenario == "empty" else
                             [Item("Favourites", "collection", "Favourites", None, catalogue="default", kind="folder"),
                              Item("RPG Classics", "collection", "RPG Classics", None, catalogue="default",
                                   kind="folder")] + [Item(g, "rom", g, kind="rom") for g in GAMES[:5]],
                             footer=[("a", "Open"), ("b", "Back"), ("x", "Remove")], grid_capable=True,
                             catalogue="Collection", box_art=True)
    s["muxhistory"] = Screen("muxhistory", "muxhistory", "HISTORY",
                             [] if scenario == "empty" else [Item(g, "history", g, kind="rom") for g in GAMES[:9]],
                             footer=[("a", "Launch"), ("b", "Back"), ("x", "Remove")], grid_capable=True,
                             box_art=True)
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
    return s


@dataclass
class Overlay:
    kind: str            # help | dialog | message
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


class Navigator:
    """Navigation state machine: a stack of (screen id, focus index)."""

    def __init__(self, scenario: str = "normal"):
        self.scenario = scenario
        self.screens = build_screens(scenario)
        self.stack: list[list] = [["muxlaunch", 0]]
        self.overlay: Overlay | None = None
        self.status = MockStatus()

    def set_scenario(self, scenario: str) -> None:
        self.scenario = scenario
        self.screens = build_screens(scenario)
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

    def focused_item(self) -> Item | None:
        items = self.screen.items
        return items[self.index] if items else None
