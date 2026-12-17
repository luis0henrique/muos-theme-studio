"""Resolution detection and resolution-folder operations.

Kept separate from preview scaling (resolver.py) and from layout adaptation
(layout_adapt.py).  Everything here is Qt-free so it can run in a worker thread.

Terminology used throughout the editor:

* **explicit** - a ``<W>x<H>/`` folder that exists in the theme on disk
* **created**  - a folder added in this editing session (not saved yet) or
                 recorded in the project's editor metadata as editor-created
* **fallback** - a supported resolution with no folder; MustardOS scales an
                 existing folder (``scale_theme()``) to reach it
* **shared**   - the theme has no resolution folders at all and only uses
                 root files, which apply to every resolution
"""
from __future__ import annotations

import io
import zipfile
from dataclasses import dataclass, field

from .constants import ALL_RESOLUTION_NAMES, RESOLUTION_NAMES, RESOLUTIONS, res_name
from .project import ThemeProject

from .progress import CancelFn, Cancelled, ProgressFn  # noqa: F401  (re-exported)


def parse_res(name: str) -> tuple[int, int]:
    w, h = name.lower().split("x")
    return int(w), int(h)


def pretty(name: str) -> str:
    return name.replace("x", "×")


@dataclass
class ResolutionInfo:
    name: str
    status: str                    # explicit | created | fallback | shared
    file_count: int = 0
    total_bytes: int = 0
    has_scheme: bool = False
    has_preview: bool = False
    stale_preview: bool = False
    fallback_from: str = ""        # folder MustardOS would scale for fallback/shared entries
    documented: bool = True
    unsaved: bool = False          # created in this session and not saved yet

    @property
    def width(self) -> int:
        return parse_res(self.name)[0]

    @property
    def height(self) -> int:
        return parse_res(self.name)[1]

    @property
    def label(self) -> str:
        base = pretty(self.name)
        if self.status == "created":
            return f"{base}  • new (unsaved)" if self.unsaved else f"{base}  • created in editor"
        if self.status == "fallback":
            return f"{base}  (scaled from {pretty(self.fallback_from)})" if self.fallback_from else base
        if self.status == "shared":
            return f"{base}  (shared root files)"
        return base

    @property
    def describe(self) -> str:
        return {
            "explicit": "Resolution folder present in the theme.",
            "created": ("Resolution folder created in the editor; save to keep it." if self.unsaved else
                        "Resolution folder created in the editor and saved."),
            "fallback": (f"No folder: MustardOS scales the {pretty(self.fallback_from)} folder to this screen."
                         if self.fallback_from else "No folder for this resolution."),
            "shared": "The theme has no resolution folders; shared root files are used at every resolution.",
        }[self.status]


def resolution_folders(project: ThemeProject, include_overlay: bool = True) -> list[str]:
    """Folder names that exist (as directories containing files), in MustardOS order."""
    present: set[str] = set()
    files = project.list_files() if include_overlay else project._disk_files()
    for f in files:
        top = f.split("/", 1)[0]
        if "/" in f and top in ALL_RESOLUTION_NAMES:
            present.add(top)
    return [r for r in ALL_RESOLUTION_NAMES if r in present]


def fallback_source(folders: list[str], target: str) -> str:
    """Folder scale_theme() would use for target (same aspect first, then first available)."""
    tw, th = parse_res(target)
    for w, h in RESOLUTIONS:
        n = res_name(w, h)
        if n in folders and tw * h == th * w:
            return n
    for w, h in RESOLUTIONS:
        n = res_name(w, h)
        if n in folders:
            return n
    return ""


def detect_resolutions(project: ThemeProject) -> list[ResolutionInfo]:
    """Explicit and created folders first, then fallback entries for every other supported resolution."""
    on_disk = set(resolution_folders(project, include_overlay=False))
    all_folders = resolution_folders(project, include_overlay=True)
    created_meta = set(getattr(project.info, "created_resolutions", []) or [])
    stale = set(getattr(project.info, "stale_previews", []) or [])
    stats: dict[str, ResolutionInfo] = {}
    for name in all_folders:
        status = "created" if (name not in on_disk or name in created_meta) else "explicit"
        stats[name] = ResolutionInfo(name, status, documented=name in RESOLUTION_NAMES, unsaved=name not in on_disk)
    for f in project.list_files():
        top = f.split("/", 1)[0]
        info = stats.get(top)
        if info is None or "/" not in f:
            continue
        info.file_count += 1
        try:
            info.total_bytes += project.file_size(f)
        except OSError:
            pass
        low = f.lower()
        if low.startswith(f"{top}/scheme/"):
            info.has_scheme = True
        if low == f"{top}/preview.png":
            info.has_preview = True
            info.stale_preview = top in stale
    out = [stats[n] for n in all_folders]
    if not out:
        return [ResolutionInfo(n, "shared") for n in RESOLUTION_NAMES]
    for n in RESOLUTION_NAMES:
        if n not in stats:
            out.append(ResolutionInfo(n, "fallback", fallback_from=fallback_source(all_folders, n)))
    return out


def default_resolution(project: ThemeProject, saved: str | None = None, preferred: str | None = None) -> str:
    """Pick the resolution to preview when a theme opens.

    Order: the resolution saved in the editor metadata (if it still exists), the
    user's preferred resolution if the theme has that folder, then the first
    folder in MustardOS order.  Themes without folders use 640x480.
    """
    folders = resolution_folders(project)
    if saved and (saved in folders or (not folders and saved in RESOLUTION_NAMES)):
        return saved
    if preferred and preferred in folders:
        return preferred
    if folders:
        return folders[0]
    return saved if saved in RESOLUTION_NAMES else "640x480"


# --------------------------------------------------------------------- copying
@dataclass
class CopyPlan:
    source: str
    target: str
    files: dict[str, bytes] = field(default_factory=dict)     # target rel -> content
    conflicts: list[str] = field(default_factory=list)        # target files that already exist
    stale_previews: list[str] = field(default_factory=list)
    alt_folder_files: list[str] = field(default_factory=list)  # alternate/<name>/<res>/... copies
    muxalt_updates: dict[str, bytes] = field(default_factory=dict)   # rebuilt .muxalt archives
    muxalt_notes: list[str] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)

    @property
    def total_bytes(self) -> int:
        return sum(len(v) for v in self.files.values()) + sum(len(v) for v in self.muxalt_updates.values())


def _check(cancel: CancelFn | None) -> None:
    if cancel and cancel():
        raise Cancelled()


def plan_copy(project: ThemeProject, source: str, target: str, include_alternatives: bool = True,
              extend_muxalt: bool = True, progress: ProgressFn | None = None,
              cancel: CancelFn | None = None) -> CopyPlan:
    """Read every file of ``source/`` and prepare copies under ``target/``.

    Nothing is written: the caller commits the plan as one undoable step.  Root
    metadata (name.txt, credits.txt...) is never part of a resolution folder and
    is therefore never copied.  Alternative folders (``alternate/<alt>/<source>/``)
    and packaged alternatives (``.muxalt``) that contain ``<source>/`` entries
    receive matching ``<target>/`` copies so alternatives keep working.
    """
    if source == target:
        raise ValueError("Source and target resolution are the same")
    parse_res(target)
    plan = CopyPlan(source, target)
    all_files = project.list_files()
    src_prefix = source + "/"
    todo = [f for f in all_files if f.startswith(src_prefix)]
    if include_alternatives:
        for f in all_files:
            parts = f.split("/")
            if len(parts) > 3 and parts[0] == "alternate" and parts[2] == source:
                todo.append(f)
    total = len(todo)
    existing = {f.lower() for f in all_files}
    for i, rel in enumerate(todo, 1):
        _check(cancel)
        if rel.startswith(src_prefix):
            new = target + "/" + rel[len(src_prefix):]
        else:
            parts = rel.split("/")
            parts[2] = target
            new = "/".join(parts)
            plan.alt_folder_files.append(new)
        plan.files[new] = project.read_bytes(rel)
        if new.lower() in existing:
            plan.conflicts.append(new)
        if new.lower().endswith("/preview.png"):
            plan.stale_previews.append(new)
        if progress and (i % 8 == 0 or i == total):
            progress(i, total, f"Copying assets… {i}/{total} files")
    if include_alternatives:
        for f in all_files:
            if not (f.lower().startswith("alternate/") and f.lower().endswith(".muxalt") and f.count("/") == 1):
                continue
            _check(cancel)
            try:
                with zipfile.ZipFile(io.BytesIO(project.read_bytes(f))) as zf:
                    names = [n for n in zf.namelist() if not n.endswith("/")]
                    src_entries = [n for n in names if n.startswith(src_prefix)]
                    if not src_entries:
                        continue
                    have_target = any(n.startswith(target + "/") for n in names)
                    if have_target:
                        plan.muxalt_notes.append(f"{f}: already contains {target}/ entries (left unchanged)")
                        continue
                    if not extend_muxalt:
                        plan.muxalt_notes.append(f"{f}: contains {len(src_entries)} {source}/ file(s); no "
                                                 f"{target}/ copies were added (option disabled)")
                        continue
                    buf = io.BytesIO()
                    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as out:
                        for n in names:
                            src_info = zf.getinfo(n)
                            info = zipfile.ZipInfo(n, date_time=src_info.date_time)
                            info.compress_type = src_info.compress_type
                            info.external_attr = src_info.external_attr
                            out.writestr(info, zf.read(n))
                        for n in src_entries:
                            out.writestr(target + "/" + n[len(src_prefix):], zf.read(n))
                    plan.muxalt_updates[f] = buf.getvalue()
                    plan.muxalt_notes.append(f"{f}: {len(src_entries)} {source}/ file(s) copied to {target}/ "
                                             "inside the package")
            except (zipfile.BadZipFile, OSError, ValueError) as exc:
                plan.skipped.append(f)
                plan.muxalt_notes.append(f"{f}: left unchanged because the package cannot be read completely "
                                         f"({exc}); add {target}/ files to it manually if needed")
    return plan


def commit_files(plan: CopyPlan, overwrite: bool = True) -> dict[str, bytes | None]:
    """Turn a plan into the {path: bytes} change set used by the undo system."""
    files = dict(plan.files)
    if not overwrite:
        conflicts = {c.lower() for c in plan.conflicts}
        files = {k: v for k, v in files.items() if k.lower() not in conflicts}
    files.update(plan.muxalt_updates)
    return files


def plan_remove(project: ThemeProject, name: str) -> list[str]:
    prefix = name + "/"
    out = [f for f in project.list_files() if f.startswith(prefix)]
    out += [f for f in project.list_files() if f.startswith("alternate/") and f.count("/") > 2
            and f.split("/")[2] == name]
    return out


def plan_rename(project: ThemeProject, old: str, new: str) -> dict[str, bytes | None]:
    """Move every file of old/ to new/ (new must be a valid, unused resolution)."""
    parse_res(new)
    if new not in ALL_RESOLUTION_NAMES:
        raise ValueError(f"{new} is not a MustardOS resolution")
    if new in resolution_folders(project):
        raise FileExistsError(f"{new}/ already exists")
    changes: dict[str, bytes | None] = {}
    for f in plan_remove(project, old):
        data = project.read_bytes(f)
        changes[f] = None
        if f.startswith(old + "/"):
            changes[new + "/" + f[len(old) + 1:]] = data
        else:
            parts = f.split("/")
            parts[2] = new
            changes["/".join(parts)] = data
    return changes


# ------------------------------------------------------------- image checks
FULLSCREEN_ROLES = {"wall", "screen", "bootlogo", "overlay"}


@dataclass
class ImageMismatch:
    path: str
    size: tuple[int, int]
    expected: tuple[int, int]
    role: str
    reason: str


def image_size(data: bytes) -> tuple[int, int] | None:
    if data[:8] == b"\x89PNG\r\n\x1a\n" and len(data) >= 24:
        return int.from_bytes(data[16:20], "big"), int.from_bytes(data[20:24], "big")
    if data[:2] == b"BM" and len(data) >= 26:
        return int.from_bytes(data[18:22], "little", signed=True), abs(int.from_bytes(data[22:26], "little",
                                                                                         signed=True))
    try:
        from PIL import Image
        with Image.open(io.BytesIO(data)) as im:
            return im.size
    except Exception:
        return None


def find_mismatched_images(project: ThemeProject, resolution: str,
                           files: dict[str, bytes] | None = None) -> list[ImageMismatch]:
    """Full-screen images in a resolution folder whose pixel size differs from that resolution.

    These typically need manual editing (e.g. in Photoshop) after a resolution is
    duplicated: MustardOS centres them and, for wallpapers, zooms them to cover
    the screen without changing their aspect ratio.
    """
    from .assets import classify
    tw, th = parse_res(resolution)
    out: list[ImageMismatch] = []
    items = files.items() if files is not None else (
        (f, None) for f in project.list_files() if f.startswith(resolution + "/"))
    for rel, data in items:
        if not rel.lower().endswith((".png", ".bmp", ".jpg", ".jpeg")):
            continue
        info = classify(rel)
        static_full = info.role == "static"
        if info.role not in FULLSCREEN_ROLES and not static_full and info.role != "preview":
            continue
        data = data if data is not None else project.read_bytes(rel)
        size = image_size(data)
        if not size:
            continue
        w, h = size
        if info.role == "preview":
            continue
        if static_full and (w < tw * 0.75 and h < th * 0.75):
            continue           # box-art sized static images are fine at any resolution
        if (w, h) == (tw, th):
            continue
        if w * th == h * tw:
            reason = f"{w}×{h} has the right aspect ratio but a different size; it will be scaled"
        else:
            reason = (f"{w}×{h} has a {'wider' if w * th > h * tw else 'taller'} aspect ratio than "
                      f"{tw}×{th}; it needs manual adaptation")
        out.append(ImageMismatch(rel, (w, h), (tw, th), info.role, reason))
    return out


# ----------------------------------------------------------- design approach
@dataclass
class DesignProfile:
    composited: bool = False           # full-screen artwork carries the menu
    independent: bool = False          # separate glyphs / grid images / layout keys
    shared_root: bool = False          # root scheme/images used alongside resolution folders
    alternatives: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    def summary(self) -> str:
        kinds = []
        if self.independent:
            kinds.append("independent interface elements")
        if self.composited:
            kinds.append("full-screen composited artwork")
        if self.shared_root:
            kinds.append("shared root resources")
        if self.alternatives:
            kinds.append(f"{len(self.alternatives)} alternative(s)")
        return ", ".join(kinds) or "scheme settings only"


def design_profile(project: ThemeProject, resolution: str) -> DesignProfile:
    """Heuristic description of how a theme draws its interface at a resolution."""
    from .assets import classify
    prof = DesignProfile()
    files = project.list_files()
    pre = resolution + "/"
    per_item_walls = [f for f in files if "/image/wall/muxlaunch/" in "/" + f and
                      (f.startswith(pre) or f.startswith("image/"))]
    statics = [f for f in files if classify(f).role == "static"]
    if len(per_item_walls) >= 3:
        prof.composited = True
        prof.notes.append(f"{len(per_item_walls)} per-item main-menu wallpapers (menu drawn into the artwork)")
    big_static = [f for f in statics if f.startswith(pre) and (image_size(project.read_bytes(f)) or (0, 0))[0]
                  >= parse_res(resolution)[0] * 0.75]
    if big_static:
        prof.composited = True
        prof.notes.append(f"{len(big_static)} full-screen static image(s)")
    glyphs = [f for f in files if classify(f).role in ("glyph", "grid")]
    if glyphs:
        prof.independent = True
        prof.notes.append(f"{len(glyphs)} glyph/grid image(s)")
    if any(f.startswith(("scheme/", "image/", "glyph/", "font/")) for f in files) and \
            any(f.startswith(pre) for f in files):
        prof.shared_root = True
        prof.notes.append("root folders are shared by every resolution")
    prof.alternatives = sorted({f.split("/")[1].rsplit(".", 1)[0] for f in files
                                if f.startswith("alternate/") and f.count("/") == 1
                                and f.lower().endswith((".ini", ".muxalt"))})
    return prof
