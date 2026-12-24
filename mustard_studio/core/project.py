"""ThemeProject: the single source of truth for an open theme.

Files live in a *working directory* (the theme folder itself for directory
projects, a private extraction for archives).  Unsaved edits are kept in an
in-memory overlay, so dragging an element never touches the disk; ``save()``
writes the overlay atomically.  INI files are parsed once into lossless
``IniDocument`` objects which all editors share.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import sys
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from . import archive
from .ini_document import IniDocument

ARCHIVE_SUFFIXES = (".muxthm", ".zip")
PROJECT_SUFFIX = ".mtsproj"


@dataclass
class ChangeEvent:
    paths: set[str]
    kind: str = "content"          # content | structure | metadata | reload


@dataclass
class ProjectInfo:
    """Editor-only metadata stored in a .mtsproj file (never exported)."""

    target_version: str = ""
    device_profile: str = "rgcubexx-h"
    preview_resolution: str = ""
    guides_h: list[int] = field(default_factory=list)
    guides_v: list[int] = field(default_factory=list)
    hidden_elements: list[str] = field(default_factory=list)
    last_screen: str = "muxlaunch"
    notes: str = ""
    preview_alternative: str = ""
    created_resolutions: list[str] = field(default_factory=list)
    stale_previews: list[str] = field(default_factory=list)

    def to_json(self) -> dict:
        return self.__dict__.copy()

    @classmethod
    def from_json(cls, data: dict) -> "ProjectInfo":
        info = cls()
        for k, v in data.items():
            if hasattr(info, k):
                setattr(info, k, v)
        return info


def _norm(rel: str) -> str:
    rel = rel.replace("\\", "/").strip("/")
    while "//" in rel:
        rel = rel.replace("//", "/")
    if rel.startswith("./"):
        rel = rel[2:]
    if ".." in rel.split("/"):
        raise ValueError(f"Path escapes the theme: {rel}")
    return rel


def app_cache_dir() -> Path:
    base = os.environ.get("MTS_CACHE_DIR")
    if base:
        p = Path(base)
    elif os.name == "nt":
        p = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "MustardOS Theme Studio"
    else:
        p = Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache")) / "mustardos-theme-studio"
    p.mkdir(parents=True, exist_ok=True)
    return p


class ThemeProject:
    def __init__(self, root: Path, source_path: Path | None, source_kind: str,
                 project_file: Path | None = None):
        self.root = Path(root)
        self.source_path = Path(source_path) if source_path else None
        self.source_kind = source_kind      # "archive" | "directory"
        self.project_file = project_file
        self.info = ProjectInfo()
        self.overlay: dict[str, bytes | None] = {}
        self._ini: dict[str, IniDocument] = {}
        self._ini_dirty: set[str] = set()
        self._listeners: list[Callable[[ChangeEvent], None]] = []
        self._index: dict[str, str] | None = None   # lower-case -> real path
        self._dirs: set[str] = set()                # lower-case folders; rebuilt with _index
        self._find_cache: dict[str, str | None] = {}
        self.revision = 0
        self.saved_revision = 0
        self.import_warnings: list[str] = []
        self._owns_root = source_kind == "archive"

    # ---------------------------------------------------------------- creation
    @classmethod
    def open(cls, path: Path, progress=None, cancel=None) -> "ThemeProject":
        """Open a theme folder, archive or project file. Safe to call from a worker thread."""
        path = Path(path)
        if path.suffix.lower() == PROJECT_SUFFIX:
            return cls.open_project_file(path)
        if path.is_dir():
            proj = cls(path, path, "directory")
            proj._load_sidecar()
            return proj
        if path.suffix.lower() in ARCHIVE_SUFFIXES or path.is_file():
            work = Path(tempfile.mkdtemp(prefix="theme_", dir=app_cache_dir()))
            try:
                rep = archive.extract_archive(path, work, progress=progress, cancel=cancel)
            except BaseException:
                shutil.rmtree(work, ignore_errors=True)     # nothing half-extracted is left behind
                raise
            proj = cls(work, path, "archive")
            proj._load_sidecar()            # editor-only state (active resolution...), never inside the archive
            proj.import_warnings.extend(rep.warnings)
            return proj
        raise FileNotFoundError(path)

    @classmethod
    def open_project_file(cls, path: Path) -> "ThemeProject":
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        theme_dir = (Path(path).parent / data.get("theme_dir", "theme")).resolve()
        proj = cls(theme_dir, theme_dir, "directory", project_file=Path(path))
        proj.info = ProjectInfo.from_json(data.get("editor", {}))
        return proj

    @classmethod
    def create_from_template(cls, template: Path, project_dir: Path, name: str, author: str = "",
                             version: str = "", notes: str = "", resolutions: list[str] | None = None,
                             device_profile: str = "rgcubexx-h") -> "ThemeProject":
        """Create <project_dir>/<name>.mtsproj + theme/ from an authentic template archive."""
        project_dir = Path(project_dir)
        theme_dir = project_dir / "theme"
        if theme_dir.exists() and any(theme_dir.iterdir()):
            raise FileExistsError(f"{theme_dir} is not empty")
        theme_dir.mkdir(parents=True, exist_ok=True)
        if Path(template).is_dir():
            shutil.copytree(template, theme_dir, dirs_exist_ok=True)
        else:
            archive.extract_archive(Path(template), theme_dir)
        if resolutions is not None:
            from .constants import ALL_RESOLUTION_NAMES
            for res in ALL_RESOLUTION_NAMES:
                d = theme_dir / res
                if d.is_dir() and res not in resolutions:
                    shutil.rmtree(d)
        proj_file = project_dir / f"{_safe_filename(name)}.mtsproj"
        proj = cls(theme_dir, theme_dir, "directory", project_file=proj_file)
        proj.info.device_profile = device_profile
        proj.info.notes = notes
        proj.set_text("name.txt", name)
        if author:
            proj.set_text("credits.txt", author)
        if version:
            proj.set_text("version.txt", version)
        proj.save()
        return proj

    def close(self) -> None:
        if self._owns_root and self.root.exists() and app_cache_dir() in self.root.parents:
            shutil.rmtree(self.root, ignore_errors=True)

    # --------------------------------------------------------------- listeners
    def subscribe(self, fn: Callable[[ChangeEvent], None]) -> None:
        self._listeners.append(fn)

    def unsubscribe(self, fn: Callable[[ChangeEvent], None]) -> None:
        if fn in self._listeners:
            self._listeners.remove(fn)

    def _emit(self, paths: set[str], kind: str = "content") -> None:
        self.revision += 1
        if kind in ("structure", "reload"):
            self._index = None
        ev = ChangeEvent(paths, kind)
        for fn in list(self._listeners):
            fn(ev)

    # ----------------------------------------------------------------- queries
    @property
    def display_name(self) -> str:
        name = (self.get_text("name.txt") or "").strip()
        if not name and self.source_path:
            name = self.source_path.stem if self.source_kind == "archive" else self.source_path.name
        return name or "Untitled Theme"

    def is_modified(self) -> bool:
        return bool(self.overlay) or bool(self._ini_dirty) or getattr(self, "_pack_pending", False)

    def _disk_files(self) -> list[str]:
        out = []
        if not self.root.exists():
            return out
        base = os.path.join(str(self.root), "")
        for r, dirs, names in os.walk(self.root):
            dirs.sort()
            # plain string slicing: Path.relative_to() per file made this ~20x slower on Windows
            prefix = r[len(base):].replace(os.sep, "/") if r.startswith(base) else ""
            prefix = prefix + "/" if prefix else ""
            out.extend(prefix + n for n in names)
        return out

    def list_files(self) -> list[str]:
        files = set(self._disk_files())
        for rel, data in self.overlay.items():
            if data is None:
                files.discard(rel)
            else:
                files.add(rel)
        return sorted(files, key=str.lower)

    def _build_index(self) -> dict[str, str]:
        if self._index is None:
            self._index = {f.lower(): f for f in self.list_files()}
            self._dirs = {"/".join(parts[:i]) for f in self._index for parts in [f.split("/")]
                          for i in range(1, len(parts))}
            self._find_cache = {}
        return self._index

    def indexed_files(self) -> list[str]:
        """Like list_files(), without reading the disk again (unsorted)."""
        return list(self._build_index().values())

    def exists(self, rel: str) -> bool:
        rel = _norm(rel)
        if rel in self.overlay:
            return self.overlay[rel] is not None
        return (self.root / rel).is_file()

    def _on_disk(self, rel: str) -> bool:
        """Is there a file with exactly this name? Windows and macOS also answer yes for "Icon.png" when asked for
        "icon.png", which made a rename that only changes capital letters look like deleting the file."""
        p = self.root / rel
        return p.is_file() and (sys.platform not in ("win32", "darwin") or p.name in os.listdir(p.parent))

    def find_nocase(self, rel: str) -> str | None:
        """Case-insensitive lookup, like the frontend's file_exist_nocase().

        Answers are kept until the set of files changes: one preview asks for a few hundred paths, and
        each used to cost a disk check."""
        rel = _norm(rel)
        self._build_index()
        if rel not in self._find_cache:
            self._find_cache[rel] = self._find_nocase(rel)
        return self._find_cache[rel]

    def _find_nocase(self, rel: str) -> str | None:
        hit = self._build_index().get(rel.lower())
        # On Windows and macOS the disk lookup in exists() ignores case, so it would report the name we asked
        # for instead of the stored one; the index has the real spelling.
        if hit is not None and hit != rel and sys.platform in ("win32", "darwin"):
            return hit
        if self.exists(rel):
            return rel
        return hit

    def dir_exists(self, rel: str) -> bool:
        self._build_index()
        return _norm(rel).lower().rstrip("/") in self._dirs

    def read_bytes(self, rel: str) -> bytes:
        rel = _norm(rel)
        if rel in self._ini_dirty:
            return self._ini[rel].to_bytes()
        if rel in self.overlay:
            data = self.overlay[rel]
            if data is None:
                raise FileNotFoundError(rel)
            return data
        return (self.root / rel).read_bytes()

    def disk_path(self, rel: str) -> Path | None:
        """Real file path when the current content is the on-disk baseline."""
        rel = _norm(rel)
        if rel in self.overlay or rel in self._ini_dirty:
            return None
        p = self.root / rel
        return p if p.is_file() else None

    def file_size(self, rel: str) -> int:
        p = self.disk_path(rel)
        return p.stat().st_size if p else len(self.read_bytes(rel))

    def content_hash(self, rel: str) -> str:
        return hashlib.sha1(self.read_bytes(rel)).hexdigest()

    def get_text(self, rel: str) -> str | None:
        hit = self.find_nocase(rel)
        if not hit:
            return None
        return self.read_bytes(hit).decode("utf-8", errors="replace")

    # ---------------------------------------------------------------- mutation
    def write_bytes(self, rel: str, data: bytes, emit: bool = True) -> None:
        rel = _norm(rel)
        existed = self.exists(rel)
        self._ini.pop(rel, None)
        self._ini_dirty.discard(rel)
        disk = self.root / rel
        if self._on_disk(rel) and disk.read_bytes() == data:
            self.overlay.pop(rel, None)
        else:
            self.overlay[rel] = bytes(data)
        if emit:
            self._emit({rel}, "content" if existed else "structure")

    def set_text(self, rel: str, text: str) -> None:
        self.write_bytes(rel, text.encode("utf-8"))

    def delete(self, rel: str, emit: bool = True) -> None:
        rel = _norm(rel)
        self._ini.pop(rel, None)
        self._ini_dirty.discard(rel)
        if self._on_disk(rel):
            self.overlay[rel] = None
        else:
            self.overlay.pop(rel, None)
        if emit:
            self._emit({rel}, "structure")

    def rename(self, old: str, new: str) -> None:
        old, new = _norm(old), _norm(new)
        if old == new:
            return
        if self.exists(new):
            raise FileExistsError(new)
        data = self.read_bytes(old)
        self.delete(old, emit=False)
        self.write_bytes(new, data, emit=False)
        self._emit({old, new}, "structure")

    def restore_state(self, rel: str, data: bytes | None) -> None:
        """Set a file to an exact prior state (used by undo)."""
        if data is None:
            if self.exists(rel):
                self.delete(rel)
        else:
            self.write_bytes(rel, data)

    def read_only_snapshot(self) -> "ThemeProject":
        """A detached copy for background readers (validation...).

        The working folder is shared (it only changes during save, which is an
        exclusive operation) and the in-memory overlay is copied, so the editor
        can keep editing while a worker thread reads the snapshot.
        """
        snap = ThemeProject(self.root, self.source_path, self.source_kind, self.project_file)
        self._flush_inis_copy_overlay(snap)
        snap.info = self.info
        snap._owns_root = False
        snap.revision = self.revision
        return snap

    def _flush_inis_copy_overlay(self, snap: "ThemeProject") -> None:
        snap.overlay = dict(self.overlay)
        for rel in self._ini_dirty:
            snap.overlay[rel] = self._ini[rel].to_bytes()

    def snapshot(self, rel: str) -> bytes | None:
        rel = _norm(rel)
        return self.read_bytes(rel) if self.exists(rel) and (rel in self.overlay or self._on_disk(rel)) else None

    # ------------------------------------------------------------------ INI API
    def get_ini(self, rel: str) -> IniDocument | None:
        rel = _norm(rel)
        if rel in self._ini:
            return self._ini[rel]
        if not self.exists(rel):
            return None
        doc = IniDocument.from_bytes(self.read_bytes(rel))
        self._ini[rel] = doc
        return doc

    def ensure_ini(self, rel: str) -> IniDocument:
        doc = self.get_ini(rel)
        if doc is None:
            doc = IniDocument()
            self._ini[_norm(rel)] = doc
            self.overlay[_norm(rel)] = b""
            self._index = None
        return doc

    def ini_changed(self, rel: str, emit: bool = True) -> None:
        rel = _norm(rel)
        doc = self._ini[rel]
        data = doc.to_bytes()
        disk = self.root / rel
        if self._on_disk(rel) and disk.read_bytes() == data:
            self.overlay.pop(rel, None)
            self._ini_dirty.discard(rel)
        else:
            self.overlay[rel] = data
            self._ini_dirty.add(rel)
        if emit:
            self._emit({rel}, "content")

    def ini_set(self, rel: str, section: str, key: str, value: str) -> None:
        created = not self.exists(rel)
        doc = self.ensure_ini(rel)
        doc.set(section, key, value)
        self.ini_changed(rel, emit=False)
        self._emit({_norm(rel)}, "structure" if created else "content")

    def ini_remove(self, rel: str, section: str, key: str) -> None:
        doc = self.get_ini(rel)
        if doc and doc.remove(section, key):
            self.ini_changed(rel)

    # ------------------------------------------------------- scheme (INI or JSON)
    def scheme_set(self, target: str, section: str, key: str, value: str) -> None:
        """Write [section] KEY to an INI file or a theme.json-style file.

        target is a theme-relative path; for JSON it may end in ``#modules/<screen>`` to write
        into that screen's section."""
        from .json_document import is_json_target, split_target
        from .layout_json import is_layout_section, json_path
        if is_layout_section(section):        # free layout value (core.layout_json)
            rel, module = split_target(target)
            doc = self._json_doc(rel)
            if doc.set(json_path(section, key, module), _layout_value(value)):
                self.write_bytes(rel, doc.to_bytes())
            return
        if not is_json_target(target):
            self.ini_set(target, section, key, value)
            return
        from .scheme_schema import load_schema
        rel, module = split_target(target)
        f = load_schema().get(section, key)
        doc = self._json_doc(rel)
        if doc.set_scheme(section, key, value, f.type if f else "str", module):
            self.write_bytes(rel, doc.to_bytes())

    def scheme_remove(self, target: str, section: str, key: str) -> None:
        from .json_document import is_json_target, split_target
        from .layout_json import is_layout_section, json_path
        if is_layout_section(section):
            rel, module = split_target(target)
            if self.exists(rel):
                doc = self._json_doc(rel)
                if doc.remove(json_path(section, key, module), prune=False):
                    self.write_bytes(rel, doc.to_bytes())
            return
        if not is_json_target(target):
            self.ini_remove(target, section, key)
            return
        rel, module = split_target(target)
        if not self.exists(rel):
            return
        doc = self._json_doc(rel)
        if doc.remove_scheme(section, key, module):
            self.write_bytes(rel, doc.to_bytes())

    def _json_doc(self, rel: str):
        """The JSON document at rel ({} when missing). Raises ValueError for a file that is not valid JSON."""
        from .json_document import JsonDocument
        return JsonDocument.from_bytes(self.read_bytes(rel)) if self.exists(rel) else JsonDocument("{}\n")

    def set_ini_text(self, rel: str, text: str) -> None:
        rel = _norm(rel)
        created = not self.exists(rel)
        self._ini[rel] = IniDocument.parse(text)
        self.ini_changed(rel, emit=False)
        self._emit({rel}, "structure" if created else "content")

    # -------------------------------------------------------------------- save
    def _flush_inis(self) -> None:
        for rel in list(self._ini_dirty):
            self.overlay[rel] = self._ini[rel].to_bytes()
        self._ini_dirty.clear()

    def _apply_overlay_to(self, root: Path) -> None:
        for rel, data in sorted(self.overlay.items()):
            target = root / rel
            if data is None:
                if target.is_file():
                    target.unlink()
                    _prune_empty_dirs(target.parent, root)
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            fd, tmp = tempfile.mkstemp(prefix=".mts_", dir=str(target.parent))
            with os.fdopen(fd, "wb") as fh:
                fh.write(data)
            os.replace(tmp, target)

    def save(self, progress=None, cancel=None) -> None:
        """Write pending changes. Archives are rebuilt atomically next to the original."""
        if self.save_begin():
            self.save_pack(progress, cancel)
        self.save_end()

    # The three phases let the editor run the slow packaging step on a worker thread:
    # save_begin()/save_end() touch editor state and emit change events (GUI thread);
    # save_pack() only reads the working folder and writes the archive atomically.
    def save_begin(self) -> bool:
        """Apply edits to the working folder. Returns True when an archive must be rebuilt."""
        self._flush_inis()
        self._apply_overlay_to(self.root)
        self.overlay.clear()
        if self.source_kind == "archive" and self.source_path:
            self._pack_pending = True
            backup = self.source_path.with_suffix(self.source_path.suffix + ".bak")
            if self.source_path.exists() and not backup.exists():
                shutil.copy2(self.source_path, backup)
            return True
        return False

    def save_pack(self, progress=None, cancel=None) -> None:
        archive.pack_directory(self.root, self.source_path, progress=progress, cancel=cancel)
        self._pack_pending = False

    def save_end(self) -> None:
        self._save_project_file()
        if not getattr(self, "_pack_pending", False):
            self.saved_revision = self.revision
        self._index = None
        self._emit(set(), "metadata")

    def save_as(self, target: Path) -> None:
        """Save to a new archive (.muxthm/.zip) or a new directory and switch to it."""
        target = Path(target)
        self._flush_inis()
        if target.suffix.lower() in ARCHIVE_SUFFIXES:
            self._apply_overlay_to(self.root) if self.source_kind == "archive" else None
            if self.source_kind == "archive":
                self.overlay.clear()
                archive.pack_directory(self.root, target)
            else:
                tmp = Path(tempfile.mkdtemp(prefix="theme_", dir=app_cache_dir()))
                shutil.copytree(self.root, tmp, dirs_exist_ok=True)
                self._apply_overlay_to(tmp)
                self.overlay.clear()
                archive.pack_directory(tmp, target)
                self.root = tmp
                self._owns_root = True
            self.source_path, self.source_kind = target, "archive"
        else:
            target.mkdir(parents=True, exist_ok=True)
            if any(target.iterdir()):
                raise FileExistsError(f"{target} is not empty")
            shutil.copytree(self.root, target, dirs_exist_ok=True)
            self._apply_overlay_to(target)
            self.overlay.clear()
            if self._owns_root:
                shutil.rmtree(self.root, ignore_errors=True)
            self.root, self.source_path, self.source_kind = target, target, "directory"
            self._owns_root = False
        self.saved_revision = self.revision
        self._index = None
        self._emit(set(), "reload")

    # ------------------------------------------------------------ outside changes
    def disk_signature(self) -> dict[str, tuple[float, int]]:
        """(modification time, size) of every file on disk, to notice changes made outside the editor."""
        out: dict[str, tuple[float, int]] = {}
        base = os.path.join(str(self.root), "")
        if not self.root.exists():
            return out
        for r, _dirs, names in os.walk(self.root):
            prefix = r[len(base):].replace(os.sep, "/") if r.startswith(base) else ""
            prefix = prefix + "/" if prefix else ""
            for n in names:
                try:
                    st = os.stat(os.path.join(r, n))
                except OSError:
                    continue
                out[prefix + n] = (st.st_mtime, st.st_size)
        return out

    def reload_from_disk(self) -> list[str]:
        """Pick up files added, changed or removed outside the editor. Unsaved edits made in the editor are kept
        (they win over the disk copy). Returns the files whose unsaved edits hide a newer disk copy."""
        kept = sorted(rel for rel in set(self.overlay) | self._ini_dirty if (self.root / rel).is_file())
        for rel in list(self._ini):
            if rel not in self._ini_dirty and rel not in self.overlay:
                del self._ini[rel]
        self._index = None
        self._find_cache = {}
        self._emit(set(), "reload")
        return kept

    def materialize(self, dest: Path) -> None:
        """Write the current (unsaved-inclusive) theme into dest (used by export)."""
        self._flush_inis_copy_to(dest)

    def _flush_inis_copy_to(self, dest: Path) -> None:
        dest.mkdir(parents=True, exist_ok=True)
        for rel in self.list_files():
            target = dest / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            p = self.disk_path(rel)
            if p is not None:
                shutil.copy2(p, target)
            else:
                target.write_bytes(self.read_bytes(rel))

    # --------------------------------------------------------- project sidecar
    def _sidecar_path(self) -> Path:
        key = hashlib.sha1(str(self.source_path).encode()).hexdigest()[:16]
        return app_cache_dir() / "editor_state" / f"{key}.json"

    def _load_sidecar(self) -> None:
        p = self._sidecar_path()
        if p.exists():
            try:
                self.info = ProjectInfo.from_json(json.loads(p.read_text(encoding="utf-8")))
            except (ValueError, OSError):
                pass

    def save_editor_state(self) -> None:
        if self.project_file:
            self._save_project_file()
            return
        p = self._sidecar_path()
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(self.info.to_json(), indent=1), encoding="utf-8")

    def _save_project_file(self) -> None:
        if not self.project_file:
            return
        try:
            rel = os.path.relpath(self.root, self.project_file.parent)
        except ValueError:
            rel = str(self.root)
        data = {"format": "mustardos-theme-studio", "format_version": 1, "theme_dir": rel,
                "saved": time.strftime("%Y-%m-%dT%H:%M:%S"), "editor": self.info.to_json()}
        self.project_file.write_text(json.dumps(data, indent=1), encoding="utf-8")

    # ---------------------------------------------------------------- recovery
    def recovery_payload(self) -> dict:
        self._flush_inis_preview()
        return {
            "source_path": str(self.source_path) if self.source_path else "",
            "source_kind": self.source_kind,
            "root": str(self.root),
            "project_file": str(self.project_file) if self.project_file else "",
            "time": time.time(),
        }

    def _flush_inis_preview(self) -> None:
        for rel in list(self._ini_dirty):
            self.overlay[rel] = self._ini[rel].to_bytes()

    def write_recovery(self, folder: Path) -> Path:
        """Store the overlay so an interrupted session can be restored."""
        folder.mkdir(parents=True, exist_ok=True)
        meta = self.recovery_payload()
        files = {}
        blob_dir = folder / "files"
        if blob_dir.exists():
            shutil.rmtree(blob_dir)
        blob_dir.mkdir()
        for i, (rel, data) in enumerate(sorted(self.overlay.items())):
            if data is None:
                files[rel] = None
            else:
                name = f"{i:05d}.bin"
                (blob_dir / name).write_bytes(data)
                files[rel] = name
        meta["files"] = files
        (folder / "recovery.json").write_text(json.dumps(meta, indent=1), encoding="utf-8")
        return folder

    @classmethod
    def from_recovery(cls, folder: Path) -> "ThemeProject":
        meta = json.loads((folder / "recovery.json").read_text(encoding="utf-8"))
        src = Path(meta["source_path"]) if meta["source_path"] else None
        root = Path(meta["root"])
        if meta["source_kind"] == "archive" and not root.exists() and src and src.exists():
            proj = cls.open(src)
        else:
            proj = cls(root, src, meta["source_kind"],
                       Path(meta["project_file"]) if meta.get("project_file") else None)
        for rel, name in meta.get("files", {}).items():
            if name is None:
                proj.overlay[rel] = None
            else:
                proj.overlay[rel] = (folder / "files" / name).read_bytes()
        proj._index = None
        return proj


def _prune_empty_dirs(d: Path, stop: Path) -> None:
    try:
        while d != stop and d.is_dir() and not any(d.iterdir()):
            d.rmdir()
            d = d.parent
    except OSError:
        pass


def _safe_filename(name: str) -> str:
    keep = "".join(c if c.isalnum() or c in " ._-" else "_" for c in name).strip()
    return keep or "theme"


def _layout_value(text):
    """A layout value from editor text: numbers stay numbers, true/false/null and JSON stay JSON."""
    if not isinstance(text, str):
        return text
    import json
    try:
        return json.loads(text)
    except ValueError:
        return text
