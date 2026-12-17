"""Safe reading and writing of .muxthm / .zip / .muxalt / .muxzip archives."""
from __future__ import annotations

import os
import stat
import tempfile
import zipfile
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath

from .progress import CancelFn, ProgressFn, check, report

MAX_TOTAL_UNCOMPRESSED = 2 * 1024 ** 3     # 2 GiB
MAX_SINGLE_FILE = 512 * 1024 ** 2          # 512 MiB
MAX_ENTRIES = 50_000
MAX_RATIO = 200                            # compression ratio guard for zip bombs

THEME_MARKERS = {"scheme", "glyph", "font", "image", "sound", "alternate", "name.txt", "version.txt",
                 "credits.txt", "active.txt", "theme.json"}


class ArchiveError(Exception):
    pass


@dataclass
class ArchiveReport:
    entries: int = 0
    total_size: int = 0
    wrapper_folder: str | None = None       # theme nested inside a single folder
    skipped: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def _safe_member_path(name: str) -> PurePosixPath | None:
    name = name.replace("\\", "/")
    p = PurePosixPath(name)
    if p.is_absolute() or name.startswith("/"):
        return None
    if any(part in ("..",) for part in p.parts):
        return None
    if p.parts and ":" in p.parts[0]:      # Windows drive letters
        return None
    return p


def inspect_archive(path: Path) -> ArchiveReport:
    """Validate an archive without extracting it."""
    rep = ArchiveReport()
    try:
        with zipfile.ZipFile(path) as zf:
            infos = zf.infolist()
            bad = zf.testzip()
            if bad:
                raise ArchiveError(f"Corrupted entry in archive: {bad}")
    except zipfile.BadZipFile as exc:
        raise ArchiveError(f"Not a valid ZIP-based theme archive: {exc}") from exc
    if len(infos) > MAX_ENTRIES:
        raise ArchiveError(f"Archive has too many entries ({len(infos)})")
    tops: set[str] = set()
    for info in infos:
        p = _safe_member_path(info.filename)
        if p is None:
            rep.skipped.append(info.filename)
            continue
        if p.parts:
            tops.add(p.parts[0])
        if info.is_dir():
            continue
        rep.entries += 1
        rep.total_size += info.file_size
        if info.file_size > MAX_SINGLE_FILE:
            raise ArchiveError(f"Entry too large: {info.filename}")
        if info.compress_size and info.file_size / max(info.compress_size, 1) > MAX_RATIO and info.file_size > 50 * 1024 ** 2:
            raise ArchiveError(f"Suspicious compression ratio for {info.filename}")
    if rep.total_size > MAX_TOTAL_UNCOMPRESSED:
        raise ArchiveError("Archive expands to more than 2 GiB")
    if rep.skipped:
        rep.warnings.append(f"{len(rep.skipped)} unsafe path(s) will be skipped: {', '.join(rep.skipped[:5])}")
    tops.discard("__MACOSX")
    if len(tops) == 1:
        only = next(iter(tops))
        if only not in THEME_MARKERS:
            rep.wrapper_folder = only
            rep.warnings.append(
                f"Theme files are inside a folder '{only}'. MustardOS requires them at the archive root; "
                "the editor will load the folder contents and export them at the root.")
    return rep


def extract_archive(path: Path, dest: Path, strip_wrapper: bool = True, progress: ProgressFn | None = None,
                    cancel: CancelFn | None = None) -> ArchiveReport:
    """Extract safely: no path traversal, no symlinks, size limits, no overwrite outside dest.

    On cancellation :class:`Cancelled` is raised; the caller removes ``dest``.
    """
    rep = inspect_archive(path)
    dest = dest.resolve()
    dest.mkdir(parents=True, exist_ok=True)
    prefix = rep.wrapper_folder if (strip_wrapper and rep.wrapper_folder) else None
    with zipfile.ZipFile(path) as zf:
        infos = zf.infolist()
        total = len(infos)
        for n, info in enumerate(infos, 1):
            check(cancel)
            report(progress, n, total, f"Extracting theme… {n}/{total} files", every=16)
            p = _safe_member_path(info.filename)
            if p is None or not p.parts or p.parts[0] == "__MACOSX":
                continue
            # refuse symlinks (unix mode stored in high bits)
            mode = info.external_attr >> 16
            if mode and stat.S_ISLNK(mode):
                rep.skipped.append(info.filename)
                continue
            parts = p.parts
            if prefix:
                if parts[0] != prefix:
                    continue
                parts = parts[1:]
                if not parts:
                    continue
            target = dest.joinpath(*parts).resolve()
            if dest not in target.parents and target != dest:
                rep.skipped.append(info.filename)
                continue
            if info.is_dir():
                target.mkdir(parents=True, exist_ok=True)
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            with zf.open(info) as src, open(target, "wb") as out:
                remaining = MAX_SINGLE_FILE
                while True:
                    chunk = src.read(1024 * 256)
                    if not chunk:
                        break
                    remaining -= len(chunk)
                    if remaining < 0:
                        raise ArchiveError(f"Entry exceeds size limit: {info.filename}")
                    out.write(chunk)
    return rep


def read_archive_listing(path: Path) -> list[str]:
    with zipfile.ZipFile(path) as zf:
        return [i.filename for i in zf.infolist() if not i.is_dir()]


def pack_directory(src: Path, out_path: Path, exclude: set[str] | None = None,
                   include: list[str] | None = None, progress: ProgressFn | None = None,
                   cancel: CancelFn | None = None) -> list[str]:
    """Zip the *contents* of src (no wrapping folder) atomically into out_path.

    ``include`` limits packaging to these relative paths (files).  Empty
    directories are never written.  Returns the list of packed paths.
    """
    exclude = exclude or set()
    files: list[str] = []
    if include is not None:
        files = sorted(set(include))
    else:
        for root, dirs, names in os.walk(src):
            dirs.sort()
            for n in sorted(names):
                rel = Path(root, n).relative_to(src).as_posix()
                files.append(rel)
    files = [f for f in files if not any(f == e or f.startswith(e.rstrip("/") + "/") for e in exclude)]
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=".mts_", suffix=".tmp", dir=str(out_path.parent))
    os.close(fd)
    try:
        with zipfile.ZipFile(tmp_name, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
            for n, rel in enumerate(files, 1):
                check(cancel)
                report(progress, n, len(files), f"Packaging… {n}/{len(files)} files", every=8)
                full = src / rel
                if not full.is_file():
                    continue
                # store already-compressed media without recompressing
                ctype = zipfile.ZIP_STORED if full.suffix.lower() in (".png", ".mp4", ".muxalt", ".muxzip", ".zip") \
                    else zipfile.ZIP_DEFLATED
                zf.write(full, rel, compress_type=ctype)
        os.replace(tmp_name, out_path)
    except Exception:
        if os.path.exists(tmp_name):
            os.unlink(tmp_name)
        raise
    return files


def pack_bytes(entries: dict[str, bytes], out_path: Path) -> None:
    """Write an archive from in-memory entries (used for .muxalt/.muxzip)."""
    fd, tmp_name = tempfile.mkstemp(prefix=".mts_", suffix=".tmp", dir=str(out_path.parent))
    os.close(fd)
    try:
        with zipfile.ZipFile(tmp_name, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            for rel in sorted(entries):
                zf.writestr(rel, entries[rel])
        os.replace(tmp_name, out_path)
    except Exception:
        if os.path.exists(tmp_name):
            os.unlink(tmp_name)
        raise


def read_zip_bytes(data: bytes) -> dict[str, bytes]:
    """Read a nested archive (e.g. .muxalt) from bytes safely into a dict."""
    import io
    out: dict[str, bytes] = {}
    total = 0
    with zipfile.ZipFile(io.BytesIO(data)) as zf:
        for info in zf.infolist():
            if info.is_dir():
                continue
            p = _safe_member_path(info.filename)
            if p is None or p.parts[0] == "__MACOSX":
                continue
            total += info.file_size
            if info.file_size > MAX_SINGLE_FILE or total > MAX_TOTAL_UNCOMPRESSED:
                raise ArchiveError("Nested archive too large")
            out[p.as_posix()] = zf.read(info)
    return out
