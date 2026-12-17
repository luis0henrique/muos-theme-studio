"""Conservative, property-aware layout adaptation between resolutions.

Used after a resolution folder has been copied (resolutions.plan_copy).  It
never touches images and never multiplies every number blindly.  Each scheme
key is classified by meaning:

* **unchanged** - colours, alphas, enums, counts, gradient stops, navigation
  modes, percentages, strings, SDL render settings
* **size** (x s) - widths/heights/radii/paddings/spacings/offsets that describe
  the size of an element; ``s = min(target_w/source_w, target_h/source_h)`` so
  elements grow uniformly and never get distorted or larger than the screen
* **centred position** - grid LOCATION_X/Y keep their offset from the screen
  centre, using the panel's new size (extra space goes around the panel)
* **edge-anchored position** - values near the bottom/right keep their distance
  from that edge (e.g. COUNTER_PADDING_TOP, BAR_Y_POS)
* **fill** - CONTENT_HEIGHT / CONTENT_WIDTH that span the screen keep their
  margins; CONTENT_ITEM_COUNT and content-screen ROW_COUNT may grow so the
  extra vertical space is used instead of stretching items (optional)

Anything numeric that is not covered is reported for manual review.  Values
defined in alternative INI files apply to every resolution and are only
reported.  Values defined in shared root files are adapted by creating a
resolution-specific copy of that file (MustardOS loads ``<res>/scheme/<name>.ini``
*instead of* ``scheme/<name>.ini``, so the copy must be complete).

Rules were calibrated against MuxRemix-Grid and MustardOS-Grid, whose authors
ship both 640x480 and 720x720 layouts.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass, field

from .ini_document import IniDocument
from .project import ThemeProject
from .resolutions import parse_res
from .scheme_schema import LEGACY_KEYS, SchemeField, load_schema, parse_device_value

CONTENT_SCREENS = {"muxplore", "muxapp", "muxcollect", "muxhistory", "muxfavourite", "muxsearch", "muxtheme",
                   "muxpicker", "muxthemedown", "muxinstall", "muxshot", "muxarchive", "muxtask"}

UNCHANGED_SECTIONS = {"sdl", "animation"}
UNCHANGED_PATTERNS = re.compile(
    r"(ALPHA|_OPA$|ALIGN|DIRECTION|_START$|_STOP$|LONG_MODE|NAVIGATION_TYPE|_COUNT$|DITHER|BLUR|_FADE|"
    r"BORDER_SIDE|ENABLED|IMAGE_OVERLAY|RANDOM_|ANIMATED_|ANTIALIAS|SIZE_TO_CONTENT|"
    r"_SCALE$|_TIME$|DELAY|SEPARATOR|STYLE|STATUS_POSITION|TRANSPARENCY|_MODE$)")
SIZE_PATTERNS = re.compile(
    r"(WIDTH|HEIGHT|RADIUS|PAD|PADDING|SPACING|OFFSET|SHADOW_X|SHADOW_Y|_GAP$|INSET|MARGIN|LINE_SPACE)")
EDGE_ANCHORED = {("counter", "COUNTER_PADDING_TOP"), ("bar", "BAR_Y_POS"), ("verbose", "VERBOSE_BOOT_Y_POS")}
CENTRE_OFFSETS = {("charging", "CHARGER_Y_POS")}
GLYPH_SIZES = {("glyph", k) for k in ("LIST", "HEADER", "FOOTER", "GRID")}
FONT_SIZES = re.compile(r"^FONT_.*_SIZE$")


def round_half(v: float) -> int:
    return int(math.floor(abs(v) + 0.5)) * (1 if v >= 0 else -1)


@dataclass
class AdaptChange:
    file: str
    section: str
    key: str
    old: str
    new: str
    rule: str
    enabled: bool = True
    optional: bool = False


@dataclass
class ReviewItem:
    file: str
    section: str
    key: str
    value: str
    reason: str


@dataclass
class AdaptOptions:
    fill_extra_space: bool = True        # grow CONTENT_ITEM_COUNT / content ROW_COUNT into extra height
    adapt_font_sizes: bool = False       # TTF sizes only; .bin fonts are fixed-size


@dataclass
class AdaptPlan:
    source: str
    target: str
    scale: float
    scale_x: float
    scale_y: float
    changes: list[AdaptChange] = field(default_factory=list)
    reviews: list[ReviewItem] = field(default_factory=list)
    materialized: dict[str, str] = field(default_factory=dict)   # new target file -> shared source file
    notes: list[str] = field(default_factory=list)

    def enabled_changes(self) -> list[AdaptChange]:
        return [c for c in self.changes if c.enabled]


def _num(f: SchemeField | None, raw: str):
    if f is None:
        return None
    v, _ = parse_device_value(f, raw)
    return v if isinstance(v, (int, float)) and not isinstance(v, bool) else None


class _Ctx:
    """Values visible to one scheme file (its own keys first, then lower layers)."""

    def __init__(self, own: dict[tuple[str, str], str], lower: dict[tuple[str, str], str]):
        self.own = own
        self.lower = lower

    def get(self, sec: str, key: str, default=0):
        schema = load_schema()
        f = schema.get(sec, key)
        for src in (self.own, self.lower):
            raw = src.get((sec, key))
            if raw is not None:
                v = _num(f, raw)
                if v is not None:
                    return v
        return default


def plan_adaptation(project: ThemeProject, source: str, target: str, copied: dict[str, bytes],
                    options: AdaptOptions | None = None) -> AdaptPlan:
    """Compute layout changes for the target resolution. Nothing is written here."""
    opts = options or AdaptOptions()
    schema = load_schema()
    sw, sh = parse_res(source)
    tw, th = parse_res(target)
    sx, sy = tw / sw, th / sh
    s = min(sx, sy)
    plan = AdaptPlan(source, target, s, sx, sy)
    plan.notes.append(f"Uniform element scale {s:.3f} (horizontal ×{sx:.3f}, vertical ×{sy:.3f}). "
                      "Extra space is distributed around centred content instead of stretching it.")

    def target_text(rel: str) -> str | None:
        if rel in copied:
            return copied[rel].decode("utf-8", errors="surrogateescape")
        if project.exists(rel):
            return project.read_bytes(rel).decode("utf-8", errors="surrogateescape")
        return None

    # scheme names relevant to the target resolution
    names: set[str] = set()
    for rel in list(copied) + project.list_files():
        low = rel.lower()
        if low.endswith(".ini") and (low.startswith(f"{target}/scheme/") or low.startswith("scheme/")):
            names.add(rel.rsplit("/", 1)[1][:-4])

    def effective_file(name: str) -> tuple[str | None, bool]:
        tr = f"{target}/scheme/{name}.ini"
        if target_text(tr) is not None:
            return tr, False
        root = project.find_nocase(f"scheme/{name}.ini")
        return (root, True) if root else (None, False)

    # root files that a packaged alternative replaces when selected on the device
    muxalt_owned: set[str] = set()
    for rel in project.list_files():
        if rel.lower().startswith("alternate/") and rel.lower().endswith(".muxalt") and rel.count("/") == 1:
            try:
                import io
                import zipfile
                with zipfile.ZipFile(io.BytesIO(project.read_bytes(rel))) as zf:
                    muxalt_owned |= {n.lower() for n in zf.namelist() if n.lower().startswith("scheme/")}
            except zipfile.BadZipFile:
                pass

    files: dict[str, tuple[str, bool, IniDocument]] = {}
    for name in sorted(names):
        rel, shared = effective_file(name)
        if rel is None:
            continue
        text = target_text(rel) if not shared else project.read_bytes(rel).decode("utf-8", "surrogateescape")
        files[name] = (rel, shared, IniDocument.parse(text))

    def lower_layers(name: str) -> dict[tuple[str, str], str]:
        out: dict[tuple[str, str], str] = {}
        order = ["global", "default"] if name not in ("global", "default") else (["global"] if name == "default"
                                                                                  else [])
        for n in order:
            if n in files:
                for k, v in files[n][2].as_dict().items():
                    out[k] = v
        return out

    # header/footer heights after adaptation for row-fit calculations
    for name, (rel, shared, doc) in files.items():
        own = doc.as_dict()
        ctx = _Ctx(own, lower_layers(name))
        module = name if name not in ("global", "default") else ""
        for (sec, key), raw in own.items():
            if not sec:
                continue
            f = schema.get(sec, key)
            new = _adapt_value(f, sec, key, raw, ctx, module, sw, sh, tw, th, s, opts, plan, rel)
            if new is None:
                continue
            rule, value, optional = new
            if value == raw.strip():
                continue
            target_rel = rel if not shared else f"{target}/scheme/{name}.ini"
            if shared and rel.lower() in muxalt_owned:
                plan.reviews.append(ReviewItem(rel, sec, key, raw.strip(),
                                               f"Suggested {value} ({rule}), not applied: packaged alternatives "
                                               f"replace {rel}, and a {target} copy would hide their values"))
                continue
            if shared and target_rel not in plan.materialized:
                plan.materialized[target_rel] = rel
            plan.changes.append(AdaptChange(target_rel, sec, key, raw.strip(), value, rule,
                                            enabled=not optional or opts.fill_extra_space, optional=optional))
    if plan.materialized:
        for new, old in plan.materialized.items():
            plan.notes.append(f"{old} is shared by every resolution; a complete copy is created as {new} so the "
                              "adapted values apply to this resolution only.")
    # alternatives: layout keys there apply to every resolution
    for rel in project.list_files():
        if rel.lower().startswith("alternate/") and rel.lower().endswith(".ini") and rel.count("/") == 1:
            doc = IniDocument.from_bytes(project.read_bytes(rel))
            for (sec, key), raw in doc.as_dict().items():
                f = schema.get(sec, key)
                if f and f.type in ("int", "uint") and not f.enum and SIZE_PATTERNS.search(key) and \
                        not UNCHANGED_PATTERNS.search(key) or (sec, key) in (("grid", "LOCATION_X"),
                                                                              ("grid", "LOCATION_Y")):
                    plan.reviews.append(ReviewItem(rel, sec, key, raw.strip(),
                                                   "Alternative files apply to every resolution; this layout value "
                                                   "is not adapted. Check it at the new resolution."))
    if project.find_nocase("theme.json") or project.find_nocase(f"{target}/theme.json"):
        plan.reviews.append(ReviewItem("theme.json", "", "", "", "theme.json values are not adapted yet: check "
                                                                  "the layout values in theme.json at the new "
                                                                  "resolution."))
    return plan


def _adapt_value(f, sec, key, raw, ctx: _Ctx, module, sw, sh, tw, th, s, opts: AdaptOptions, plan: AdaptPlan,
                 rel: str):
    """Return (rule, new_value, optional) or None to keep the value."""
    ident = (sec, key)
    if f is None:
        if ident in LEGACY_KEYS:
            plan.reviews.append(ReviewItem(rel, sec, key, raw.strip(), "Legacy key (ignored by the current "
                                                                       "frontend): kept as-is"))
        elif raw.strip().lstrip("-").isdigit():
            plan.reviews.append(ReviewItem(rel, sec, key, raw.strip(), "Unknown key: not adapted"))
        return None
    if f.type not in ("int", "uint"):
        return None
    v = _num(f, raw)
    if v is None:
        plan.reviews.append(ReviewItem(rel, sec, key, raw.strip(), "Value is invalid on the device; not adapted"))
        return None
    if sec in UNCHANGED_SECTIONS or f.enum or f.is_alpha or ident == ("misc", "LABEL_WIDTH"):
        return None
    if FONT_SIZES.match(key) or (sec == "terminal" and key == "FONT_SIZE"):
        if v <= 0:
            return None
        if opts.adapt_font_sizes:
            return "font size × scale", str(round_half(v * s)), False
        plan.reviews.append(ReviewItem(rel, sec, key, str(v), "Font size kept: .bin fonts have a fixed size; "
                                                              "use a larger font file or enable font scaling"))
        return None
    if ident in GLYPH_SIZES:
        return ("glyph size × scale", str(round_half(v * s)), False) if v > 0 else None

    # ---- special positions
    if sec == "grid" and key in ("LOCATION_X", "LOCATION_Y"):
        if ctx.get("grid", "ALIGNMENT", 0) != 0:
            return None
        cols, rows = ctx.get("grid", "COLUMN_COUNT", 0), ctx.get("grid", "ROW_COUNT", 0)
        if key == "LOCATION_X":
            old_w = cols * ctx.get("grid", "COLUMN_WIDTH", 0)
            new_w = cols * round_half(ctx.get("grid", "COLUMN_WIDTH", 0) * s)
            offset = v - (sw - old_w) / 2
            return "keep offset from centre", str(round_half((tw - new_w) / 2 + offset * s)), False
        rh = ctx.get("grid", "ROW_HEIGHT", 0)
        new_rows = _fill_rows(ctx, module, th, s, opts) or rows
        old_h, new_h = rows * rh, new_rows * round_half(rh * s)
        offset = v - (sh - old_h) / 2
        return "keep offset from centre", str(round_half((th - new_h) / 2 + offset * s)), False
    if sec == "grid" and key == "ROW_COUNT":
        new_rows = _fill_rows(ctx, module, th, s, opts)
        if new_rows and new_rows != v:
            return "use extra vertical space (optional)", str(new_rows), True
        return None
    if sec == "misc" and key == "CONTENT_HEIGHT":
        return "keep top/bottom margins", str(max(1, th - round_half((sh - v) * s))), False
    if sec == "misc" and key == "CONTENT_WIDTH":
        if v >= 0.9 * sw:
            return "keep side margins", str(max(1, tw - round_half((sw - v) * s))), False
        return "size × scale", str(round_half(v * s)), False
    if sec == "misc" and key == "CONTENT_ITEM_COUNT":
        if ctx.get("misc", "CONTENT_ITEM_HEIGHT", 0) > 0 or v <= 0:
            return None
        old_h = ctx.get("misc", "CONTENT_HEIGHT", 0) or (sh - 88)
        explicit_h = ("misc", "CONTENT_HEIGHT") in ctx.own or ("misc", "CONTENT_HEIGHT") in ctx.lower
        new_h = (th - round_half((sh - old_h) * s)) if explicit_h else (th - 88)
        item = old_h / v
        new_count = max(1, round_half(new_h / (item * s)))
        if new_count != v:
            return "keep item height proportional (optional)", str(new_count), True
        return None
    if ident in EDGE_ANCHORED:
        if v > sh / 2:
            return "keep distance from bottom edge", str(th - round_half((sh - v) * s)), False
        return "size × scale", str(round_half(v * s)), False
    if ident in CENTRE_OFFSETS:
        return "offset from centre × scale", str(round_half(v * s)), False
    if UNCHANGED_PATTERNS.search(key):
        return None
    if SIZE_PATTERNS.search(key):
        if v == 0:
            return None
        return "size × scale", str(round_half(v * s)), False
    plan.reviews.append(ReviewItem(rel, sec, key, str(v), "Numeric value with no adaptation rule; kept"))
    return None


def _fill_rows(ctx: _Ctx, module: str, th: int, s: float, opts: AdaptOptions) -> int | None:
    if not opts.fill_extra_space or module not in CONTENT_SCREENS:
        return None
    cols, rows = ctx.get("grid", "COLUMN_COUNT", 0), ctx.get("grid", "ROW_COUNT", 0)
    rh = ctx.get("grid", "ROW_HEIGHT", 0)
    if rows <= 0 or cols <= 0 or rh <= 0:
        return None
    if (rows == 1 or cols == 1) and max(rows, cols) > 2 and max(rows, cols) % 2:
        return None                      # carousel
    hh = round_half(ctx.get("header", "HEADER_HEIGHT", 42) * s)
    fh = round_half(ctx.get("footer", "FOOTER_HEIGHT", 42) * s)
    new_rh = round_half(rh * s)
    fit = (th - hh - fh) // new_rh if new_rh else rows
    return max(rows, int(fit)) if fit > rows else None


def apply_plan(files: dict[str, bytes], project: ThemeProject, plan: AdaptPlan) -> dict[str, bytes]:
    """Apply enabled changes to the copied file set (lossless INI edits)."""
    out = dict(files)
    docs: dict[str, IniDocument] = {}
    for rel, src in plan.materialized.items():
        if rel not in out:
            out[rel] = project.read_bytes(src)
    for ch in plan.enabled_changes():
        if ch.file not in docs:
            data = out.get(ch.file)
            if data is None:
                data = project.read_bytes(ch.file) if project.exists(ch.file) else b""
            docs[ch.file] = IniDocument.from_bytes(data)
        docs[ch.file].set(ch.section, ch.key, ch.new)
    for rel, doc in docs.items():
        out[rel] = doc.to_bytes()
    return out
