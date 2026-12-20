"""Effective-configuration and asset resolution, ported from the MustardOS frontend.

References (frontend repository):
* common/display/theme.c   load_theme(), load_scheme(), scale_theme(), get_alt_*()
* common/ui/image.c        load_element_image_specifics(), load_image_specifics(),
                           get_wallpaper_path(), load_static_image()
* common/ui/common.c       load_glyph_icon()
* common/ui/glyph.c        get_glyph_file()
* common/ui/font.c         find_theme_font(), try_font_at(), get_font_size()
* module/muxshare.c        resolve_grid_item_images()
"""
from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass, field
from pathlib import Path

from .constants import CATALOGUE_FORMATS, RESOLUTIONS, GLYPH_FORMATS, res_name
from .ini_document import IniDocument
from .project import ThemeProject
from .scheme_schema import SchemeField, load_schema, parse_device_value
from . import archive

BUNDLED_DIR = Path(__file__).resolve().parents[2] / "resources" / "bundled"
BUNDLED_THEME = BUNDLED_DIR / "MustardOS"
BUNDLED_FONT = BUNDLED_DIR / "font" / "Noto Sans.ttf"


ALL_THEME_JSON = "*/theme.json"       # edit target: every theme.json (root and resolution folders)

# precedence of layer kinds, as applied by load_theme_config() (later wins)
LAYER_ORDER = {k: i for i, k in enumerate((
    "global", "default", "module", "theme.json", "theme.json (screen)", "alternative", "alternative-json",
    "alternative-json (screen)", "alt-global", "alt-default", "alt-module", "alt-theme.json",
    "alt-theme.json (screen)"))}


def _target_kind(target: str, alternative: str | None) -> str:
    """Layer kind a not-yet-existing target file would have."""
    from .json_document import split_target
    rel, screen = split_target(target)
    low = rel.lower()
    if low.startswith("alternate/"):
        if low.endswith(".json"):
            return "alternative-json (screen)" if screen else "alternative-json"
        return "alternative" if low.count("/") == 1 else "alt-module"
    if low.endswith(".json"):
        return "theme.json (screen)" if screen else "theme.json"
    name = low.rsplit("/", 1)[-1]
    return {"global.ini": "global", "default.ini": "default"}.get(name, "module")


@dataclass
class Layer:
    """One scheme layer in MustardOS precedence order (later wins)."""

    kind: str            # global | default | module | json | alternative | alt-global | ...
    path: str            # theme-relative path, or "<muxalt:Name>/..." for packaged alternatives
    editable: bool = True
    values: dict[tuple[str, str], str] = field(default_factory=dict)

    @property
    def label(self) -> str:
        return f"{self.kind}: {self.path}"


@dataclass
class Effective:
    field: SchemeField
    value: object                  # parsed value as the device sees it
    raw: str                       # INI text for the value
    layer: Layer | None            # None = built-in default
    problems: list[str] = field(default_factory=list)
    shadowed: list[tuple[Layer, str]] = field(default_factory=list)
    default_value: object = None   # the built-in default (used when the target version ignores the key)

    @property
    def is_default(self) -> bool:
        return self.layer is None


@dataclass
class ResolutionChoice:
    """Theme resolution used for a target screen, and how it maps onto that screen.

    scale_x/scale_y follow the device's Theme Scaling setting (display.c
    update_render_state): 0 = no scaling, 1 = uniform scale with letterbox
    (MustardOS default), 2 = stretch to the screen.
    """
    width: int
    height: int
    folder: str | None             # existing resolution folder used for lookups
    scale_x: float = 1.0
    scale_y: float = 1.0
    reason: str = ""
    status: str = "native"         # native | fallback | shared
    zoom_x: float = 1.0            # scale_theme() zoom_width / zoom_height
    zoom_y: float = 1.0

    @property
    def distorted(self) -> bool:
        return abs(self.scale_x - self.scale_y) > 1e-6

    @property
    def dim(self) -> str:
        return res_name(self.width, self.height)


class ThemeView:
    """Read-only virtual filesystem: theme files + an applied packaged alternative."""

    def __init__(self, project: ThemeProject, muxalt_files: dict[str, bytes] | None = None,
                 muxalt_name: str = ""):
        self.project = project
        self.muxalt = {k: v for k, v in (muxalt_files or {}).items()}
        self.muxalt_lower = {k.lower(): k for k in self.muxalt}
        self.muxalt_name = muxalt_name

    def find(self, rel: str) -> str | None:
        rel = rel.replace("\\", "/").strip("/")
        if rel in self.muxalt:
            return f"<muxalt:{self.muxalt_name}>/{rel}"
        hit = self.muxalt_lower.get(rel.lower())
        if hit:
            return f"<muxalt:{self.muxalt_name}>/{hit}"
        return self.project.find_nocase(rel)

    def read(self, ref: str) -> bytes:
        if ref.startswith("<muxalt:"):
            return self.muxalt[ref.split(">/", 1)[1]]
        return self.project.read_bytes(ref)

    def dir_exists(self, rel: str) -> bool:
        low = rel.lower().strip("/") + "/"
        return self.project.dir_exists(rel) or any(k.startswith(low) for k in self.muxalt_lower)


class ThemeResolver:
    def __init__(self, project: ThemeProject, device_w: int = 720, device_h: int = 720,
                 forced_resolution: str | None = None, alternative: str | None = None,
                 language: str = "English", bundled_theme: Path | None = BUNDLED_THEME, theme_scaling: int = 1):
        self.project = project
        self.device_w, self.device_h = device_w, device_h
        self.forced_resolution = forced_resolution
        self.theme_scaling = theme_scaling
        self.language = language
        self.random_pick = 0            # which picture a random wallpaper shows (the device picks one per session)
        self.bundled_theme = bundled_theme if bundled_theme and Path(bundled_theme).is_dir() else None
        self.schema = load_schema()
        self.alternative = alternative if alternative is not None else self.active_alternative()
        muxalt = self._load_muxalt(self.alternative)
        self.view = ThemeView(project, muxalt, self.alternative or "")
        self.choice = self.choose_resolution()
        self._layer_cache: dict[str, list[Layer]] = {}
        self._eff_cache: dict[str, dict[tuple[str, str], Effective]] = {}

    # ----------------------------------------------------------- alternatives
    def active_alternative(self) -> str:
        text = self.project.get_text("active.txt")
        if not text:
            return ""
        return text.splitlines()[0].replace("\r", "") if text.splitlines() else ""

    def list_alternatives(self) -> list[tuple[str, str]]:
        """[(name, kind)] where kind is ini | muxalt | folder | json."""
        out: dict[str, str] = {}
        for rel in self.project.list_files():
            parts = rel.split("/")
            if len(parts) == 2 and parts[0].lower() == "alternate":
                stem, ext = os.path.splitext(parts[1])
                if ext.lower() == ".ini":
                    out.setdefault(stem, "ini")
                elif ext.lower() == ".muxalt":
                    out[stem] = "muxalt"
                elif ext.lower() == ".json" and not any(stem.endswith(s) for s in
                                                        ("_bootlogo", "_reboot", "_shutdown")):
                    out.setdefault(stem, "json")
            elif len(parts) > 2 and parts[0].lower() == "alternate" and parts[1].lower() != "rgb":
                out.setdefault(parts[1], "folder")
        return sorted(out.items(), key=lambda kv: kv[0].lower())

    def _load_muxalt(self, name: str | None) -> dict[str, bytes]:
        if not name:
            return {}
        hit = self.project.find_nocase(f"alternate/{name}.muxalt")
        if not hit:
            return {}
        try:
            return archive.read_zip_bytes(self.project.read_bytes(hit))
        except Exception:
            return {}

    # ------------------------------------------------------------- resolution
    def theme_resolution_folders(self) -> list[str]:
        out = []
        for w, h in RESOLUTIONS + [(320, 240), (1366, 768)]:
            if self.view.dir_exists(res_name(w, h)):
                out.append(res_name(w, h))
        return out

    def _scaled(self, dw: int, dh: int, name: str | None, reason: str, status: str) -> ResolutionChoice:
        w, h = self.device_w, self.device_h
        zx, zy = w / dw, h / dh
        if w * dh == h * dw:
            zoom = zx                                   # same aspect ratio: uniform
        else:
            zoom = min(zx, zy)
        if self.theme_scaling == 0:
            sx = sy = 1.0
        elif self.theme_scaling == 2:
            sx, sy = zx, zy
        else:
            sx = sy = zoom
        return ResolutionChoice(dw, dh, name, sx, sy, reason, status, zx, zy)

    def choose_resolution(self) -> ResolutionChoice:
        """load_theme() + scale_theme(): which folder renders the target screen."""
        w, h = self.device_w, self.device_h
        if self.forced_resolution:
            fw, fh = (int(x) for x in self.forced_resolution.split("x"))
            if self.view.dir_exists(self.forced_resolution):
                return self._scaled(fw, fh, self.forced_resolution,
                                    "Theme resolution forced in the preview settings", "native"
                                    if (fw, fh) == (w, h) else "fallback")
        native = res_name(w, h)
        if self.view.dir_exists(native):
            return ResolutionChoice(w, h, native, 1.0, 1.0, "Theme provides this resolution", "native")
        for dw, dh in RESOLUTIONS:
            name = res_name(dw, dh)
            if self.view.dir_exists(name) and w * dh == h * dw:
                return self._scaled(dw, dh, name, f"No {native} folder: MustardOS scales {name} (same aspect "
                                                  "ratio)", "fallback")
        for dw, dh in RESOLUTIONS:
            name = res_name(dw, dh)
            if self.view.dir_exists(name):
                return self._scaled(dw, dh, name, f"No {native} folder: MustardOS scales {name} (first "
                                                  "available folder)", "fallback")
        return ResolutionChoice(w, h, None, 1.0, 1.0, "Theme has no resolution folders; shared root files are "
                                                      "laid out at this resolution", "shared")

    @property
    def width(self) -> int:
        return self.choice.width

    @property
    def height(self) -> int:
        return self.choice.height

    @property
    def dim_prefix(self) -> str:
        return f"{self.choice.dim}/"

    # ----------------------------------------------------------------- layers
    def _ini_layer(self, kind: str, ref: str) -> Layer:
        if ref.startswith("<muxalt:"):
            doc = IniDocument.from_bytes(self.view.read(ref))
            layer = Layer(kind, ref, editable=False)
        else:
            doc = self.project.get_ini(ref)
            layer = Layer(kind, ref, editable=True)
        if doc is not None:
            layer.values = doc.as_dict()
        return layer

    def _scheme_ref(self, base: str, name: str) -> str | None:
        prefix = f"{base}/" if base else ""
        return self.view.find(f"{prefix}{self.dim_prefix}scheme/{name}.ini") or \
            self.view.find(f"{prefix}scheme/{name}.ini")

    def layers(self, module: str) -> list[Layer]:
        if module in self._layer_cache:
            return self._layer_cache[module]
        out: list[Layer] = []
        for kind, name in (("global", "global"), ("default", "default"), ("module", module)):
            ref = self._scheme_ref("", name)
            if ref:
                out.append(self._ini_layer(kind, ref))
        json_ref = self.json_file()
        if json_ref:
            out += self._json_layers(json_ref, module, "theme.json")
        if out and self.alternative:
            alt_ini = self.view.find(f"alternate/{self.alternative}.ini")
            if alt_ini:
                out.append(self._ini_layer("alternative", alt_ini))
            alt_json = self.view.find(f"alternate/{self.alternative}.json")
            if alt_json:
                out += self._json_layers(alt_json, module, "alternative-json")
            base = f"alternate/{self.alternative}"
            if self.view.dir_exists(base):
                for kind, name in (("alt-global", "global"), ("alt-default", "default"), ("alt-module", module)):
                    ref = self._scheme_ref(base, name)
                    if ref:
                        out.append(self._ini_layer(kind, ref))
                alt_base_json = self.json_file(base)
                if alt_base_json:
                    out += self._json_layers(alt_base_json, module, "alt-theme.json")
        self._layer_cache[module] = out
        return out

    def json_file(self, base: str = "") -> str | None:
        """The theme.json the device reads: ``<res>/theme.json`` replaces the root one (never both)."""
        prefix = f"{base}/" if base else ""
        return self.view.find(f"{prefix}{self.dim_prefix}theme.json") or self.view.find(f"{prefix}theme.json")

    def _json_layers(self, ref: str, module: str, kind: str) -> list[Layer]:
        """The file's "scheme" values, then its "modules.<screen>.scheme" values as a separate layer."""
        try:
            root = json.loads(self.view.read(ref).decode("utf-8-sig"))
        except (ValueError, UnicodeDecodeError):
            return []                       # MustardOS ignores a file that is not valid JSON
        from .json_document import screen_target
        from .theme_json import json_scheme_parts
        editable = not ref.startswith("<")
        scheme, screen = json_scheme_parts(root, module, self.schema)
        out = [Layer(kind, ref, editable=editable, values=scheme)]
        if screen:
            out.append(Layer(f"{kind} (screen)", screen_target(ref, module), editable=editable, values=screen))
        return out

    def all_theme_json(self) -> list[str]:
        """Every theme.json of the theme (root and resolution folders), for "all resolutions" edits."""
        out = [r for r in self.project.list_files()
               if r.lower() == "theme.json" or (r.count("/") == 1 and r.lower().endswith("/theme.json")
                                                and "x" in r.split("/")[0])]
        return sorted(out) or ["theme.json"]

    def uses_json(self) -> bool:
        """True when the theme keeps its scheme in a theme.json (like the official MustardOS theme). A theme.json that
        only holds menu style adjustments next to INI schemes does not count."""
        ref = self.json_file()
        if ref is None:
            return False
        if not any(self._scheme_ref("", n) for n in ("global", "default", "muxlaunch")):
            return True
        try:
            root = json.loads(self.view.read(ref).decode("utf-8-sig"))
        except (ValueError, UnicodeDecodeError):
            return True
        mods = root.get("modules") if isinstance(root, dict) else None
        return not (isinstance(mods, dict) and set(root) == {"modules"}
                    and all(isinstance(m, dict) and set(m) == {"styles"} for m in mods.values()))

    # -------------------------------------------------------------- effective
    def effective(self, module: str) -> dict[tuple[str, str], Effective]:
        if module in self._eff_cache:
            return self._eff_cache[module]
        layers = self.layers(module)
        result: dict[tuple[str, str], Effective] = {}
        header_h = footer_h = 42
        for f in self.schema.fields:
            default = f.default_for(self.width, self.height, header_h, footer_h)
            dval, _ = parse_device_value(f, default) if default is not None else (None, None)
            eff = Effective(f, dval, default or "", None, default_value=dval)
            for layer in layers:
                raw = layer.values.get(f.ident)
                if raw is None:
                    continue
                val, problem = parse_device_value(f, raw)
                if val is None:
                    eff.problems.append(f"{layer.path}: {problem}")
                    continue
                if eff.layer is not None:
                    eff.shadowed.append((eff.layer, eff.raw))
                eff.value, eff.raw, eff.layer = val, raw.strip() if f.type != "str" else raw, layer
                if problem:
                    eff.problems.append(f"{layer.path}: {problem}")
            result[f.ident] = eff
        self._eff_cache[module] = result
        return result

    def target_version(self) -> str:
        """The MustardOS version the theme is made for (first line of version.txt, '' when unknown)."""
        cached = getattr(self, "_target_version", None)
        if cached is not None:
            return cached
        from .versions import theme_version
        try:
            self._target_version = theme_version(self.project)
        except Exception:  # noqa: BLE001 - an unreadable version.txt counts as unknown
            self._target_version = ""
        return self._target_version

    def ignored_by_target(self, section: str, key: str) -> bool:
        """True when the theme's MustardOS version does not read [section] KEY (a 2612-only key)."""
        from .versions import key_ignored
        return key_ignored(self.target_version(), section, key)

    def value(self, module: str, section: str, key: str, fallback=None):
        eff = self.effective(module).get((section, key))
        return fallback if eff is None or eff.value is None else eff.value

    def device_value(self, module: str, section: str, key: str, fallback=None):
        """value() as the theme's MustardOS version reads it: a key that version ignores keeps its default."""
        eff = self.effective(module).get((section, key))
        if eff is not None and eff.layer is not None and self.ignored_by_target(section, key):
            return fallback if eff.default_value is None else eff.default_value
        return fallback if eff is None or eff.value is None else eff.value

    def unknown_keys(self, module: str) -> list[tuple[Layer, str, str]]:
        out = []
        for layer in self.layers(module):
            for (sec, key) in layer.values:
                if not self.schema.is_known(sec, key):
                    out.append((layer, sec, key))
        return out

    # -------------------------------------------------------------- write target
    def edit_target(self, module: str, section: str, key: str, policy: str = "source") -> str:
        """Choose which file an edit of (section, key) should go into.

        policy:
          source      - the editable file that currently provides the value; if the value comes
                        from a read-only layer or the default: the theme.json in use for a theme
                        that keeps its scheme there, else the screen file in use (or global.ini)
          module      - this screen's file at the active resolution folder
          default     - default.ini at the active resolution folder
          global      - scheme/global.ini at the root
          json        - the theme.json the device reads for this resolution
          json-screen - this screen's section in that theme.json (``#modules/<screen>``)
          json-all    - the root theme.json; see expand_target() for writing every theme.json
          alt-json    - alternate/<alternative>.json
          alternative - the active alternative's own file (.json or .ini)
        """
        eff = self.effective(module).get((section, key))
        dim = self.choice.folder
        if policy == "source" and eff and eff.layer and eff.layer.editable:
            return eff.layer.path
        json_only = policy == "source" and self.uses_json() and \
            not any(layer.kind in ("global", "default", "module") for layer in self.layers(module))
        if policy in ("json", "json-screen") or json_only:
            from .json_document import screen_target
            ref = self.json_file()
            rel = ref if ref and not ref.startswith("<") else "theme.json"
            return screen_target(rel, module) if policy == "json-screen" else rel
        if policy == "json-all":
            return ALL_THEME_JSON
        if policy == "alternative" and self.alternative:
            for ext in ("json", "ini"):
                ref = self.view.find(f"alternate/{self.alternative}.{ext}")
                if ref and not ref.startswith("<"):
                    return ref
            return f"alternate/{self.alternative}.{'json' if self.uses_json() else 'ini'}"
        if policy == "alt-json" and self.alternative:
            ref = self.view.find(f"alternate/{self.alternative}.json")
            return ref if ref and not ref.startswith("<") else f"alternate/{self.alternative}.json"
        if policy == "global":
            return self._scheme_ref("", "global") or "scheme/global.ini"
        name = "default" if policy == "default" else module
        existing = self._scheme_ref("", name)
        if existing and not existing.startswith("<"):
            return existing
        if policy == "source":
            # prefer an existing default/global file that the theme already uses
            for layer in reversed(self.layers(module)):
                if layer.editable and layer.kind in ("module", "default", "global"):
                    return layer.path
        return f"{dim}/scheme/{name}.ini" if dim else f"scheme/{name}.ini"

    def expand_target(self, target: str) -> list[str]:
        """Real files for a target: ALL_THEME_JSON stands for every theme.json of the theme."""
        return self.all_theme_json() if target == ALL_THEME_JSON else [target]

    def shadowing_layers(self, module: str, section: str, key: str, target: str) -> list[Layer]:
        """Later layers that also set (section, key): a write to target is invisible on the device
        while one of them defines the key."""
        layers = self.layers(module)
        rank = next((i for i, layer in enumerate(layers) if layer.path == target), None)
        if rank is None:
            kind = _target_kind(target, self.alternative)
            rank = max((i for i, layer in enumerate(layers) if LAYER_ORDER.get(layer.kind, 0) <= LAYER_ORDER[kind]),
                       default=-1)
        return [layer for layer in layers[rank + 1:] if (section, key) in layer.values]

    # ------------------------------------------------------------------ assets
    def _dims(self) -> list[str]:
        return [self.dim_prefix, ""]

    def image_specifics(self, program: str, image_type: str, ext: str, dims: list[str] | None = None) -> str | None:
        """load_image_specifics(): checked for the resolution folder, then the root."""
        lang = self.language
        for dim in (dims if dims is not None else self._dims()):
            for pat in (f"{dim}image/{image_type}.{ext}",
                        f"{dim}image/{lang}/{image_type}/{program}.{ext}",
                        f"{dim}image/{image_type}/{program}.{ext}",
                        f"{dim}image/{lang}/{image_type}/default.{ext}",
                        f"{dim}image/{image_type}/default.{ext}"):
                hit = self.view.find(pat)
                if hit:
                    return hit
        return None

    def element_image(self, program: str, image_type: str, element: str, fallback: str, ext: str) -> str | None:
        """load_element_image_specifics()."""
        lang = self.language
        for dim in self._dims():
            for pat in ("{dim}image/{lang}/{t}/{p}/{e}.{x}", "{dim}image/{t}/{p}/{e}.{x}"):
                for el in (element, fallback):
                    hit = self.view.find(pat.format(dim=dim, lang=lang, t=image_type, p=program, e=el, x=ext))
                    if hit:
                        return hit
        return None

    def wallpaper(self, program: str, element: str = "default") -> str | None:
        """Static wallpaper path (video wallpapers are reported separately)."""
        art_element = element if program == "muxlaunch" else "default"
        hit = self.element_image(program, "wall", art_element, "default", "png")
        if hit:
            return hit
        if self.value(program, "misc", "RANDOM_BACKGROUND", 0) == 1:
            for ext in ("png", "svg"):
                choices = self.random_wallpapers(program, ext)
                if choices:
                    return choices[self.random_pick % len(choices)]
                if self.image_specifics(program, "wall", ext):
                    break
        return self.image_specifics(program, "wall", "png") or self.image_specifics(program, "wall", "svg")

    def random_wallpapers(self, program: str, ext: str = "png") -> list[str]:
        """Numbered wallpapers MustardOS picks from: image/wall/<screen>.<number>.<ext>, else default.<number>."""
        files = self.project.indexed_files() + [f"<muxalt:{self.view.muxalt_name}>/{f}" for f in self.view.muxalt]
        for dim in self._dims():
            for name in (program, "default"):
                pat = re.compile(re.escape(f"{dim}image/wall/{name}.") + r"\d+" + re.escape(f".{ext}"))
                hits = [f for f in files if pat.fullmatch(f.split(">/", 1)[-1])]
                if hits:
                    return sorted(hits)
        return []

    def video_wallpaper(self, program: str) -> str | None:
        for dim in self._dims():
            for pat in (f"{dim}image/wall/{program}.mp4", f"{dim}image/background.mp4"):
                hit = self.view.find(pat)
                if hit:
                    return hit
        return None

    def static_image(self, program: str, element: str) -> str | None:
        art_element = element if program == "muxlaunch" else "default"
        return self.element_image(program, "static", art_element, "default", "png")

    def overlay_image(self, program: str) -> str | None:
        """find_theme_overlay(): per dimension, every overlay extension."""
        for dim in self._dims():
            for ext in ("png", "svg"):
                hit = self.image_specifics(program, "overlay", ext, dims=[dim])
                if hit:
                    return hit
        return None

    def glyph_icon(self, folder: str, name: str) -> str | None:
        """load_glyph_icon(): svg/png in theme (res, root) then the bundled theme."""
        for ext in ("svg", "png"):
            for dim in self._dims():
                hit = self.view.find(f"{dim}glyph/{folder}/{name}.{ext}")
                if hit:
                    return hit
        return self.bundled_glyph(folder, name, ("svg", "png"))

    def glyph_file(self, module: str, name: str) -> str | None:
        """get_glyph_file(): every supported format, theme first then bundled."""
        legacy = {"muxadjust": "muxcustom", "muxmenuadjust": "muxcustom"}.get(module)
        for folder in [module] + ([legacy] if legacy else []):
            for ext in GLYPH_FORMATS:
                for dim in self._dims():
                    hit = self.view.find(f"{dim}glyph/{folder}/{name}.{ext}")
                    if hit:
                        return hit
        return self.bundled_glyph(module, name, GLYPH_FORMATS)

    def bundled_glyph(self, folder: str, name: str, exts) -> str | None:
        if not self.bundled_theme:
            return None
        for ext in exts:
            for dim in self._dims():
                p = self.bundled_theme / f"{dim}glyph" / folder / f"{name}.{ext}"
                if p.is_file():
                    return f"<bundled>/{p.relative_to(self.bundled_theme).as_posix()}"
        return None

    def grid_images(self, module: str, glyph_name: str) -> tuple[str | None, str | None]:
        """resolve_grid_item_images(): image/grid/{module}/{name}.(svg|png) then glyph fallback."""
        img = self.element_image(module, "grid", glyph_name, "default", "svg") or \
            self.element_image(module, "grid", glyph_name, "default", "png")
        if not img:
            img = self.glyph_icon(module, glyph_name)
        foc = self.element_image(module, "grid", f"{glyph_name}_focused", "default_focused", "svg") or \
            self.element_image(module, "grid", f"{glyph_name}_focused", "default_focused", "png")
        return img, foc or img

    def _assets_muxzip(self) -> dict[str, bytes]:
        if not hasattr(self, "_muxzip_cache"):
            self._muxzip_cache = {}
            hit = self.project.find_nocase("assets.muxzip")
            if hit:
                try:
                    self._muxzip_cache = archive.read_zip_bytes(self.project.read_bytes(hit))
                except Exception:
                    self._muxzip_cache = {}
            self._muxzip_lower = {k.lower(): k for k in self._muxzip_cache}
        return self._muxzip_cache

    def catalogue_image(self, catalogue: str, name: str | tuple[str, ...] | list[str], kind: str = "grid",
                        fallback: str = "default") -> str | None:
        """Catalogue artwork bundled with the theme (catalogue/ folder or inside assets.muxzip).

        Port of load_image_catalogue_exts() (frontend common/content/catalogue.c): the extension loop is the
        outer loop (SVG first), then each name in order (the SD folder name, then the assigned system name),
        resolution folder before the kind folder; ``fallback`` (``default``) only after every name failed.
        ``name`` may be one name or several.  Matching ignores letter case, like the device."""
        self._assets_muxzip()
        names = [n for n in ([name] if isinstance(name, str) else list(name)) if n]

        def find(path: str) -> str | None:
            hit = self.view.find(path)
            if hit:
                return hit
            real = self._muxzip_lower.get(path.lower())
            return f"<muxzip>/{real}" if real else None

        folders = (f"catalogue/{catalogue}/{kind}/{self.choice.dim}", f"catalogue/{catalogue}/{kind}")
        for group in (names, [fallback] if fallback else []):
            for ext in CATALOGUE_FORMATS:
                for folder in folders:
                    for el in group:
                        hit = find(f"{folder}/{el}.{ext}")
                        if hit:
                            return hit
        return None

    def font(self, module: str, section: str | None, grid: bool = False) -> str | None:
        """find_theme_font() + try_font_at(): returns the first matching file."""
        exts = ["ttf", "otf", "ttc", "pcf", "bdf", "bin"]
        sections = [section, None] if section else [None]
        grid_modes = [True, False] if grid else [False]
        for use_grid in grid_modes:
            for sec in sections:
                for dim in self._dims():
                    for lang, name in ((self.language, module), (self.language, "default"),
                                       (None, module), (None, "default")):
                        base = f"{dim}font"
                        if lang:
                            base += f"/{lang}"
                        if sec:
                            base += f"/{sec}"
                        if use_grid:
                            base += "/grid"
                        for ext in exts:
                            hit = self.view.find(f"{base}/{name}.{ext}")
                            if hit:
                                return hit
        return None

    def default_font_size(self) -> int:
        """get_font_size(): device default when the scheme size is 0."""
        return {1024: 32, 1280: 30, 1920: 36}.get(self.width, 20)

    def font_size(self, module: str, section: str, grid_enabled: bool) -> int:
        key = {"header": "FONT_HEADER_SIZE", "footer": "FONT_FOOTER_SIZE", "panel": "FONT_PANEL_SIZE"}.get(
            section, "FONT_LIST_SIZE")
        if section == "panel" and not grid_enabled:
            key = "FONT_LIST_SIZE"
        size = self.value(module, "font", key, 0) or 0
        return size if size > 0 else self.default_font_size()

    def read_ref(self, ref: str) -> bytes:
        if ref.startswith("<muxzip>/"):
            return self._assets_muxzip()[ref.split("/", 1)[1]]
        if ref.startswith("<bundled>/"):
            return (self.bundled_theme / ref.split("/", 1)[1]).read_bytes()
        return self.view.read(ref)

    def ref_is_theme_file(self, ref: str | None) -> bool:
        return bool(ref) and not ref.startswith("<")
