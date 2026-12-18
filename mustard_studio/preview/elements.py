"""Editable preview elements and their bindings to real scheme keys."""
from __future__ import annotations

from dataclasses import dataclass, field

from PySide6.QtCore import QRectF


@dataclass
class KeyBinding:
    section: str
    key: str
    factor: float = 1.0       # new = old + factor * delta (rounded)
    target: str = ""          # fixed write target (free layout values); "" = the scheme write policy
    base: float | None = None # current value when it is not a scheme value (free layout)

    @property
    def ident(self) -> tuple[str, str]:
        return self.section, self.key


@dataclass
class Element:
    id: str                         # stable id, e.g. "grid", "grid.cell.3", "header"
    name: str                       # human readable
    kind: str
    rect: QRectF                    # theme pixel coordinates
    x: list[KeyBinding] = field(default_factory=list)
    y: list[KeyBinding] = field(default_factory=list)
    w: list[KeyBinding] = field(default_factory=list)
    h: list[KeyBinding] = field(default_factory=list)
    props: list[tuple[str, str]] = field(default_factory=list)   # related keys for the inspector
    asset_ref: str | None = None    # resolved file currently shown
    asset_role: str = ""            # wall | static | grid | glyph | ...
    asset_target: str = ""          # where a replacement should be written
    note: str = ""                  # explanation shown in the inspector
    z: int = 0
    group: str = ""                 # parent element id for hit-testing priority
    selectable: bool = True
    warning: str = ""               # e.g. image size does not match the resolution
    image_rect: QRectF | None = None    # where a mismatched image is actually drawn

    @property
    def movable(self) -> bool:
        return bool(self.x or self.y)

    @property
    def resizable(self) -> bool:
        return bool(self.w or self.h)

    def all_keys(self) -> list[tuple[str, str]]:
        seen: list[tuple[str, str]] = []
        for b in self.x + self.y + self.w + self.h:
            if b.ident not in seen:
                seen.append(b.ident)
        for k in self.props:
            if k not in seen:
                seen.append(k)
        return seen
