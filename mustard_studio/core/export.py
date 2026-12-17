"""Export a project as .muxthm / .zip / folder, then verify the result."""
from __future__ import annotations

import shutil
import tempfile
import zipfile
from dataclasses import dataclass, field
from pathlib import Path

from . import archive
from .project import ThemeProject, app_cache_dir
from .validation import ValidationReport, validate

EDITOR_ONLY = {".mtsproj", ".mts", "Thumbs.db", ".DS_Store", "desktop.ini"}


@dataclass
class ExportOptions:
    fmt: str = "muxthm"                   # muxthm | zip | folder
    exclude_resolutions: list[str] = field(default_factory=list)
    exclude_patterns: list[str] = field(default_factory=lambda: ["__MACOSX/", ".git/"])
    include_bak: bool = False


@dataclass
class ExportResult:
    path: Path
    files: list[str]
    report: ValidationReport
    verified: bool
    verify_messages: list[str]


def export_files(project: ThemeProject, opts: ExportOptions) -> list[str]:
    files = []
    for f in project.list_files():
        name = f.split("/")[-1]
        if name in EDITOR_ONLY or any(name.endswith(s) for s in (".mtsproj", ".tmp")):
            continue
        if not opts.include_bak and name.endswith((".bak", "~")):
            continue
        if any(f.startswith(p) for p in opts.exclude_patterns):
            continue
        if f.split("/")[0] in opts.exclude_resolutions:
            continue
        files.append(f)
    return files


def export_theme(project: ThemeProject, target: Path, opts: ExportOptions | None = None,
                 progress=None, cancel=None) -> ExportResult:
    """Stage, package and verify. The target is only replaced once packaging succeeded."""
    from .progress import check
    opts = opts or ExportOptions()
    if progress:
        progress(0, 0, "Validating…")
    report = validate(project)
    files = export_files(project, opts)
    stage = Path(tempfile.mkdtemp(prefix="export_", dir=app_cache_dir()))
    try:
        for n, rel in enumerate(files, 1):
            check(cancel)
            if progress and (n % 8 == 0 or n == len(files)):
                progress(n, len(files) * 2, f"Exporting… staging {n}/{len(files)} files")
            dst = stage / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            p = project.disk_path(rel)
            if p is not None:
                shutil.copy2(p, dst)
            else:
                dst.write_bytes(project.read_bytes(rel))
        target = Path(target)
        if opts.fmt == "folder":
            if target.exists() and any(target.iterdir()):
                raise FileExistsError(f"{target} is not empty")
            shutil.copytree(stage, target, dirs_exist_ok=True)
        else:
            suffix = ".muxthm" if opts.fmt == "muxthm" else ".zip"
            if target.suffix.lower() != suffix:
                target = target.with_suffix(suffix)
            n0 = len(files)
            archive.pack_directory(stage, target, include=files, cancel=cancel,
                                   progress=(lambda d, t, m: progress(n0 + d, n0 + t, f"Exporting… packaging {d}/{t}"
                                                                                      " files")) if progress else None)
        if progress:
            progress(0, 0, "Verifying export…")
        ok, msgs = verify_export(project, target, files)
        return ExportResult(target, files, report, ok, msgs)
    finally:
        shutil.rmtree(stage, ignore_errors=True)


def verify_export(project: ThemeProject, target: Path, files: list[str]) -> tuple[bool, list[str]]:
    msgs: list[str] = []
    if target.is_dir():
        names = sorted(p.relative_to(target).as_posix() for p in target.rglob("*") if p.is_file())
        reader = lambda n: (target / n).read_bytes()  # noqa: E731
    else:
        try:
            zf = zipfile.ZipFile(target)
        except zipfile.BadZipFile as exc:
            return False, [f"Archive cannot be opened: {exc}"]
        bad = zf.testzip()
        if bad:
            return False, [f"Corrupted entry: {bad}"]
        names = sorted(n for n in zf.namelist() if not n.endswith("/"))
        reader = zf.read
    missing = sorted(set(files) - set(names))
    extra = sorted(set(names) - set(files))
    if missing:
        msgs.append(f"Missing from export: {', '.join(missing[:5])}")
    if extra:
        msgs.append(f"Unexpected entries: {', '.join(extra[:5])}")
    tops = {n.split("/")[0] for n in names}
    if len(tops) == 1 and next(iter(tops)) not in archive.THEME_MARKERS and not any(
            t[0].isdigit() for t in tops):
        msgs.append("Archive has a single wrapping folder; MustardOS needs the theme at the archive root.")
    mismatched = [n for n in files if n in names and reader(n) != project.read_bytes(n)]
    if mismatched:
        msgs.append(f"Content differs for: {', '.join(mismatched[:5])}")
    if not target.is_dir():
        zf.close()
    if not msgs:
        msgs.append(f"Verified {len(names)} files; archive opens and matches the project.")
        return True, msgs
    return False, msgs
