"""Theme validation: structure, INI syntax, values, references and packaging."""
from __future__ import annotations

import io
import os
import zipfile
from dataclasses import dataclass, field

from .assets import MUSIC_FORMATS, classify
from .constants import (ALL_RESOLUTION_NAMES, CATALOGUE_FORMATS, GLYPH_FORMATS, RESOLUTION_NAMES,
                        RESOLUTION_SUBFOLDERS, THEME_CATALOGUES, THEME_FOLDERS)
from .json_document import JsonDocument
from .ini_document import IniDocument
from .project import ThemeProject
from .scheme_schema import LEGACY_KEYS, load_schema, parse_device_value

MAX_IMAGE_BYTES = 8 * 1024 * 1024


@dataclass
class Issue:
    severity: str              # error | warning | info
    category: str
    message: str
    path: str = ""
    section: str = ""
    key: str = ""
    line: int = 0
    fix: str = ""              # id of an automatic fix, if one is available
    fix_label: str = ""


@dataclass
class ValidationReport:
    issues: list[Issue] = field(default_factory=list)

    def add(self, *args, **kwargs) -> None:
        self.issues.append(Issue(*args, **kwargs))

    @property
    def errors(self) -> list[Issue]:
        return [i for i in self.issues if i.severity == "error"]

    @property
    def warnings(self) -> list[Issue]:
        return [i for i in self.issues if i.severity == "warning"]

    def summary(self) -> str:
        e, w = len(self.errors), len(self.warnings)
        i = len(self.issues) - e - w
        return f"{e} error(s), {w} warning(s), {i} notice(s)"


SEVERITY_ORDER = {"error": 0, "warning": 1, "info": 2}


def export_report(report: ValidationReport, fmt: str = "txt", title: str = "", include_info: bool = True) -> str:
    """The report as text for a file: fmt is txt (readable), csv (spreadsheets) or md (Markdown table)."""
    issues = sorted((i for i in report.issues if include_info or i.severity != "info"),
                    key=lambda i: (SEVERITY_ORDER.get(i.severity, 9), i.path, i.line))
    if fmt == "csv":
        import csv
        import io
        buf = io.StringIO()
        w = csv.writer(buf, lineterminator="\n")
        w.writerow(["Severity", "Category", "Message", "File", "Line", "Section", "Key", "Fix"])
        for i in issues:
            w.writerow([i.severity, i.category, i.message, i.path, i.line or "", i.section, i.key, i.fix_label])
        return buf.getvalue()
    head = f"Validation report{': ' + title if title else ''}"
    if fmt == "md":
        def cell(t) -> str:
            return str(t).replace("|", "\\|").replace("\n", " ")
        out = [f"# {head}", "", report.summary(), "", "| Severity | Category | Message | File | Line |",
               "|---|---|---|---|---|"]
        out += [f"| {i.severity} | {cell(i.category)} | {cell(i.message)} | {cell(i.path)} | {i.line or ''} |"
                for i in issues]
        return "\n".join(out) + "\n"
    out = [head, report.summary(), ""]
    for i in issues:
        where = f"{i.path}:{i.line}" if i.path and i.line else i.path
        out.append(f"[{i.severity.upper()}] {i.category}: {i.message}" + (f"  ({where})" if where else ""))
    return "\n".join(out) + "\n"


def _is_scheme_path(rel: str) -> bool:
    parts = rel.lower().split("/")
    return parts[-1].endswith(".ini") and ("scheme" in parts[:-1] or parts[0] == "alternate")


def validate(project: ThemeProject) -> ValidationReport:
    rep = ValidationReport()
    files = project.list_files()
    lower = {f.lower(): f for f in files}
    schema = load_schema()

    # ------------------------------------------------------------- structure
    if not files:
        rep.add("error", "structure", "The theme is empty.")
        return rep
    tops = {f.split("/")[0] for f in files}
    known_tops = set(THEME_FOLDERS) | set(ALL_RESOLUTION_NAMES) | {
        "name.txt", "version.txt", "credits.txt", "active.txt", "assets.muxzip", "theme.json", "catalogue",
        "rgb", "preview.png", "collect.html", "layout", "overlay"}
    if len(tops) == 1 and not (tops & known_tops):
        only = next(iter(tops))
        rep.add("error", "packaging", f"All files are inside a folder '{only}'. MustardOS expects theme files at "
                                      "the archive root.", only, fix="unwrap", fix_label="Move contents to the root")
    for t in sorted(tops):
        if t not in known_tops and not t.startswith("."):
            low = t.lower()
            if low in {k.lower() for k in known_tops} and t not in known_tops:
                rep.add("warning", "structure", f"'{t}' differs only in letter case from a standard name. MustardOS "
                                                "finds most files case-insensitively, but keep standard names.", t)
            else:
                rep.add("info", "structure", f"Non-standard top-level item '{t}' will be kept as-is.", t)
    if "name.txt" not in lower:
        alt = [f for f in files if f.lower().endswith("name.txt") and "/" not in f]
        rep.add("warning", "metadata", "name.txt is missing" + (f" (found '{alt[0]}', which MustardOS does not read)"
                                                                 if alt else ""),
                "name.txt", fix="create_name", fix_label="Create name.txt")
    for meta in ("version.txt", "credits.txt"):
        if meta not in lower:
            rep.add("info", "metadata", f"{meta} is missing (recommended).", meta)
    _check_version(project, rep, "version.txt" in lower)
    has_scheme = any(_is_scheme_path(f) for f in files) or any(f.lower().endswith("theme.json") for f in files)
    if not has_scheme:
        rep.add("error", "structure", "No scheme files found (scheme/*.ini or <resolution>/scheme/*.ini). The theme "
                                      "would use MustardOS defaults only.")
    for f in files:
        parts = f.split("/")
        if parts[0] in ALL_RESOLUTION_NAMES and parts[0] not in RESOLUTION_NAMES:
            rep.add("info", "resolution", f"'{parts[0]}' is not a documented theme resolution; only newer builds "
                                          "may use it.", f)
            break
    for res in ALL_RESOLUTION_NAMES:
        sub = {f.split("/")[1] for f in files if f.startswith(res + "/") and f.count("/") >= 2}
        for s in sub:
            if s not in RESOLUTION_SUBFOLDERS and s not in ("layout", "overlay"):
                rep.add("info", "resolution", f"'{res}/{s}/' is not a standard resolution subfolder.", f"{res}/{s}")
        if any(f.startswith(res + "/") for f in files) and not any(f.lower() == f"{res}/preview.png" for f in files):
            rep.add("info", "preview", f"No preview.png for {res}.", f"{res}/preview.png",
                    fix=f"preview:{res}", fix_label=f"Generate {res}/preview.png")
        if res in (getattr(project.info, "stale_previews", None) or []) and f"{res}/preview.png" in files:
            rep.add("warning", "preview", f"{res}/preview.png was copied from another resolution and needs "
                                          "regenerating.", f"{res}/preview.png",
                    fix=f"preview:{res}", fix_label=f"Regenerate {res}/preview.png")
        if any(f.startswith(res + "/") for f in files):
            from .resolutions import find_mismatched_images
            for m in find_mismatched_images(project, res):
                rep.add("info", "image", f"{m.reason} (shown centred, aspect ratio kept). Replace it for an exact "
                                         "fit.", m.path)

    # ----------------------------------------------------------- alternatives
    active = project.get_text("active.txt")
    alts = {os.path.splitext(f.split("/")[1])[0] for f in files
            if f.lower().startswith("alternate/") and f.count("/") == 1 and
            f.lower().endswith((".ini", ".muxalt", ".json"))}
    if active is not None:
        name = active.splitlines()[0].replace("\r", "") if active.splitlines() else ""
        if active.strip() != name and active.strip():
            pass
        if name and name not in alts and not project.dir_exists(f"alternate/{name}"):
            rep.add("warning", "alternative", f"active.txt names '{name}', but alternate/{name}.ini or .muxalt does "
                                              "not exist, so no alternative is applied.", "active.txt")
        if name != name.strip():
            rep.add("warning", "alternative", "active.txt has leading/trailing spaces; the name must match exactly.",
                    "active.txt")
    elif alts:
        rep.add("info", "alternative", "Alternatives exist but there is no active.txt to choose the first one.",
                "active.txt")
    for f in files:
        if f.lower().endswith(".muxalt"):
            try:
                with zipfile.ZipFile(io.BytesIO(project.read_bytes(f))) as zf:
                    names = zf.namelist()
                    bad = zf.testzip()
                if bad:
                    rep.add("error", "alternative", f"Corrupted entry '{bad}' in packaged alternative.", f)
                if any(n.startswith("/") or ".." in n.split("/") for n in names):
                    rep.add("error", "alternative", "Packaged alternative contains unsafe paths.", f)
                tops2 = {n.split("/")[0] for n in names if n}
                if len(tops2) == 1 and next(iter(tops2)) not in known_tops:
                    rep.add("warning", "alternative", "Packaged alternative has a wrapping folder; its paths must "
                                                      "start from the theme root.", f)
            except zipfile.BadZipFile:
                rep.add("error", "alternative", "Packaged alternative is not a valid ZIP archive.", f)
        if f.lower() == "assets.muxzip":
            try:
                with zipfile.ZipFile(io.BytesIO(project.read_bytes(f))) as zf:
                    names = zf.namelist()
                    if zf.testzip():
                        rep.add("error", "assets", "assets.muxzip contains a corrupted entry.", f)
                tops2 = {n.split("/")[0] for n in names if n}
                if tops2 and not tops2 <= {"catalogue", "application", "bios", "info", "MUOS"}:
                    rep.add("warning", "assets", f"assets.muxzip top-level folders {sorted(tops2)}: expected data "
                                                 "folders such as 'catalogue' with no wrapping folder.", f)
            except zipfile.BadZipFile:
                rep.add("error", "assets", "assets.muxzip is not a valid ZIP archive.", f)

    # ---------------------------------------------------------------- schemes
    for f in files:
        if not f.lower().endswith(".ini"):
            continue
        if not _is_scheme_path(f):
            continue
        try:
            raw = project.read_bytes(f)
            raw.decode("utf-8")
        except UnicodeDecodeError:
            rep.add("warning", "scheme", "File is not valid UTF-8.", f)
            raw = project.read_bytes(f)
        doc = IniDocument.from_bytes(raw)
        for iss in doc.issues():
            rep.add(iss.severity, "scheme", iss.message, f, iss.section, iss.key, iss.lineno)
        if not f.split("/")[-1][:-4] in ("global", "default") and f.lower().startswith(("scheme/",)) \
                and not f.lower().startswith("alternate/"):
            pass
        for line in doc.lines:
            if line.kind != "kv":
                continue
            fdef = schema.get(line.section, line.key or "")
            if fdef is None:
                if (line.section, line.key) in LEGACY_KEYS:
                    rep.add("info", "scheme", f"[{line.section}] {line.key}: {LEGACY_KEYS[(line.section, line.key)]}",
                            f, line.section, line.key or "", line.lineno)
                elif line.section and line.key.isascii():
                    rep.add("warning", "scheme", f"Unknown key [{line.section}] {line.key} - not read by the current "
                                                 "frontend (kept as-is).", f, line.section, line.key, line.lineno)
                continue
            val, problem = parse_device_value(fdef, line.value)
            if problem:
                sev = "error" if val is None else "warning"
                fix = "trim" if "trailing whitespace" in problem else ("hash" if "'#'" in problem else "")
                rep.add(sev, "value", f"{line.key} = {line.value.strip()}: {problem}", f, line.section, line.key,
                        line.lineno, fix=fix, fix_label="Remove the stray characters" if fix else "")

    # -------------------------------------------------------------- resources
    for f in files:
        name = f.split("/")[-1]
        ext = name.rsplit(".", 1)[-1].lower() if "." in name else ""
        parts = f.split("/")
        size = project.file_size(f)
        if "glyph" in parts[:-1] and ext not in GLYPH_FORMATS:
            rep.add("warning", "format", f"Glyph format .{ext} is not supported by MustardOS.", f)
        if "wall" in parts[:-1] and ext not in ("png", "svg", "mp4", "gif"):
            rep.add("warning", "format", f"Wallpapers must be .png or .svg (or .mp4 video); .{ext} will be ignored.", f)
        if parts[0] in ("font",) or (len(parts) > 1 and parts[1] == "font"):
            if ext not in ("ttf", "otf", "ttc", "pcf", "bdf", "bin"):
                rep.add("warning", "format", f"Font format .{ext} is not loaded by MustardOS.", f)
        if name.lower() == "bootlogo.bmp":
            data = project.read_bytes(f)
            if len(data) > 30 and data[:2] == b"BM":
                bpp = int.from_bytes(data[28:30], "little")
                if bpp != 24:
                    rep.add("warning", "format", f"Boot logo should be a 24-bit BMP (this one is {bpp}-bit).", f)
            else:
                rep.add("error", "format", "bootlogo.bmp is not a BMP file.", f)
        if "sound" in parts[:-1] and ext not in ("wav",):
            rep.add("info", "format", f"Interface sounds are .wav files; .{ext} may not play.", f)
        if len(parts) == 2 and parts[0] == "music" and not name.startswith(".") and ext not in MUSIC_FORMATS:
            rep.add("warning", "format", f"MustardOS does not play .{ext} music "
                                         f"({', '.join(MUSIC_FORMATS)}).", f)
        if classify(f).role == "splash":
            try:
                JsonDocument.from_bytes(project.read_bytes(f))
            except ValueError as exc:
                rep.add("error", "format", f"Not valid JSON ({exc}); MustardOS uses a black background instead.", f)
        if ext in ("png", "jpg", "jpeg", "bmp") and size > MAX_IMAGE_BYTES:
            rep.add("warning", "size", f"Large image ({size // 1024} KiB) - slow to load on handhelds.", f)
        if ext == "png":
            data = project.read_bytes(f)
            if not data.startswith(b"\x89PNG"):
                if data[:2] == b"\xff\xd8":
                    rep.add("error", "format", "File has a .png extension but contains JPEG data.", f,
                            fix="convert_png", fix_label="Convert to real PNG")
                else:
                    rep.add("error", "format", "File has a .png extension but is not a PNG image.", f)
            elif len(data) > 24:
                w = int.from_bytes(data[16:20], "big")
                h = int.from_bytes(data[20:24], "big")
                if w > 4096 or h > 4096:
                    rep.add("warning", "size", f"Image is {w}x{h}; very large images may fail to load.", f)
    _check_catalogue(project, rep, files)
    # case-collisions (two files differing only by case)
    seen: dict[str, str] = {}
    for f in files:
        if f.lower() in seen and seen[f.lower()] != f:
            rep.add("warning", "structure", f"'{f}' and '{seen[f.lower()]}' differ only by case; MustardOS lookups "
                                            "are case-insensitive so one of them will be ignored.", f)
        seen[f.lower()] = f
    return rep


def _check_catalogue(project: ThemeProject, rep: ValidationReport, files: list[str]) -> None:
    """Catalogue picture names and SVG features MustardOS cannot draw."""
    from .catalogue import svg_unsupported, unknown_folder_art
    for f in files:
        parts = f.split("/")
        if parts[0].lower() == "catalogue" and len(parts) >= 2:
            cat = parts[1]
            if cat not in THEME_CATALOGUES:
                match = next((c for c in THEME_CATALOGUES if c.lower() == cat.lower()), None)
                if not match:
                    rep.add("warning", "catalogue", f"catalogue/{cat}/ is never read from a theme: MustardOS takes "
                                                    "only Folder, Application and Collection pictures from a theme "
                                                    "(other artwork comes from the user's own catalogue).", f)
            elif len(parts) >= 4 and parts[2].lower() not in ("box", "grid"):
                rep.add("warning", "catalogue", f"Only box/ and grid/ are read under catalogue/{cat}/.", f)
            ext = parts[-1].rsplit(".", 1)[-1].lower() if "." in parts[-1] else ""
            if ext and ext not in CATALOGUE_FORMATS:
                rep.add("warning", "format", f"Catalogue format .{ext} is not read by MustardOS "
                                             f"({', '.join(CATALOGUE_FORMATS)}).", f)
        if f.lower().endswith(".svg"):
            bad = svg_unsupported(project.read_bytes(f))
            if bad:
                rep.add("warning", "format", "MustardOS's SVG renderer skips " + ", ".join(f"<{b}>" for b in bad)
                        + " in this file; the device may draw it differently from the preview. Convert text to "
                          "paths and flatten effects, or export without a <style> block.", f)
    unknown = unknown_folder_art(files)
    if unknown:
        near = sum(1 for _f, _n, c in unknown if c)
        names = ", ".join(n for _f, n, _c in unknown[:6]) + (", ..." if len(unknown) > 6 else "")
        rep.add("info", "catalogue",
                f"{len(unknown)} picture(s) in catalogue/Folder/grid are not named after a MustardOS system "
                f"({names}). MustardOS uses a picture when its name matches the content folder's name on the SD "
                "card, or the system the folder is assigned to, so these work only for folders named exactly that "
                "way. Tools → Catalogue Names suggests system names and renames them." + (f" {near} differ from a system name only in spaces or dashes (for example "
                          f"'{next(n for _f, n, c in unknown if c)}' and "
                          f"'{next(c for _f, _n, c in unknown if c)}')." if near else ""),
                "catalogue/Folder/grid")


def _check_version(project: ThemeProject, rep: ValidationReport, has_file: bool) -> None:
    from .versions import KNOWN, NEWEST, family, is_known, newer_features, theme_version
    version = theme_version(project)
    if has_file and not version:
        rep.add("warning", "version", "version.txt is empty. MustardOS loads a theme only when version.txt "
                                      "matches the firmware version.", "version.txt",
                fix=f"version:{NEWEST}", fix_label=f"Set version.txt to {NEWEST}")
    elif version and not is_known(version):
        rep.add("warning", "version", f"version.txt says '{version}', which no MustardOS release accepts "
                                      f"(known: {', '.join(KNOWN)}). The device would use its built-in theme "
                                      "instead.", "version.txt")
    if not version or family(version) == NEWEST or not is_known(version):
        return
    _check_ignored_keys(project, rep, version)
    _check_label_fit(project, rep, version)
    for feature, path in newer_features(project):
        rep.add("warning", "version", f"{feature} needs MustardOS {NEWEST}, but version.txt targets {version}: "
                                      f"older firmware ignores it.", path,
                fix=f"version:{NEWEST}", fix_label=f"Target MustardOS {NEWEST}")


def _check_ignored_keys(project: ThemeProject, rep: ValidationReport, version: str) -> None:
    """Scheme keys that only MustardOS 2612 reads, set in a theme made for an older release."""
    from .versions import NEWEST, key_ignored
    for f in project.list_files():
        low = f.lower()
        if not low.endswith(".ini") or not (_is_scheme_path(f) or low.startswith("alternate/")):
            continue
        try:
            doc = IniDocument.from_bytes(project.read_bytes(f))
        except Exception:  # noqa: BLE001 - unreadable files are reported elsewhere
            continue
        for line in doc.lines:
            if line.kind == "kv" and line.key and key_ignored(version, line.section.lower(), line.key.strip().upper()):
                rep.add("warning", "version", f"[{line.section}] {line.key} is read only by MustardOS {NEWEST}; "
                                              f"MustardOS {version} ignores it and uses its built-in behaviour.",
                        f, section=line.section, key=line.key, line=line.lineno)


GRID_MODULES = ("muxlaunch", "muxplore", "muxapp", "muxcollect", "muxhistory", "muxinstall")


def _check_label_fit(project: ThemeProject, rep: ValidationReport, version: str) -> None:
    """MustardOS 2606 cannot size the grid's current item label to its text.

    In 2606 (LVGL 8) a CURRENT_ITEM_LABEL_WIDTH or _HEIGHT of 0 makes the label panel LV_SIZE_CONTENT while the
    text inside is 100% wide and centred 2 px up, so LVGL leaves it out of the measurement: the panel collapses to
    its text padding and the text is clipped away.  2612 fixed this ("0 = fit to the text")."""
    from .versions import targets_release
    if not targets_release(version):
        return
    from .resolutions import resolution_folders
    from .resolver import ThemeResolver
    folders = [r for r in resolution_folders(project) if "x" in r] or [None]
    seen: set = set()
    for res in folders:
        try:
            w, h = (int(n) for n in res.split("x")) if res else (720, 720)
            r = ThemeResolver(project, w, h, forced_resolution=res, bundled_theme=None)
        except Exception:  # noqa: BLE001 - layout problems are reported elsewhere
            continue
        for module in GRID_MODULES:
            try:
                eff = r.effective(module)
            except Exception:  # noqa: BLE001
                continue

            def val(key, sec="grid"):
                e = eff.get((sec, key))
                try:
                    return int(e.value) if e is not None and e.value is not None else 0
                except (TypeError, ValueError):
                    return 0
            if val("COLUMN_COUNT") <= 0 or val("ROW_COUNT") <= 0:
                continue
            if not any(val(f"CURRENT_ITEM_LABEL_{k}_ALPHA") for k in ("TEXT", "BACKGROUND", "BORDER")):
                continue
            for dim, pads in (("HEIGHT", ("TOP", "BOTTOM")), ("WIDTH", ("LEFT", "RIGHT"))):
                if val(f"CURRENT_ITEM_LABEL_{dim}") != 0:
                    continue
                e = eff.get(("grid", f"CURRENT_ITEM_LABEL_{dim}"))
                path = e.layer.path if e is not None and e.layer is not None else ""
                if (path, dim, res if not path else None) in seen:
                    continue
                seen.add((path, dim, res if not path else None))
                pad = sum(val(f"CURRENT_ITEM_LABEL_TEXT_PADDING_{s}") for s in pads)
                where = f"{res}: " if res else ""
                rep.add("warning", "version",
                        f"{where}{module} [grid] CURRENT_ITEM_LABEL_{dim} = 0 hides the current item label on "
                        f"MustardOS {version}: the label shrinks to its text padding ({pad} px) and the text is cut "
                        f"off. Only {NEWEST_FIT} sizes it to the text. Set an explicit {dim.lower()} "
                        f"(for example {'40' if dim == 'HEIGHT' else w - 32}).",
                        path or f"{res + '/' if res else ''}scheme/{module}.ini",
                        section="grid", key=f"CURRENT_ITEM_LABEL_{dim}",
                        line=(_line_of(project, path, "grid", f"CURRENT_ITEM_LABEL_{dim}") or 0) if path else 0)


NEWEST_FIT = "MustardOS 2612"


def _line_of(project: ThemeProject, path: str, section: str, key: str) -> int | None:
    try:
        doc = IniDocument.from_bytes(project.read_bytes(path))
    except Exception:  # noqa: BLE001
        return None
    for line in doc.lines:
        if line.kind == "kv" and line.key and line.key.strip().upper() == key and line.section.lower() == section:
            return line.lineno
    return None


def apply_fix(project: ThemeProject, issue: Issue) -> dict[str, bytes | None]:
    """Compute the file changes for an automatic fix (applied by the caller via undo)."""
    out: dict[str, bytes | None] = {}
    if issue.fix in ("trim", "hash") and issue.path:
        doc = IniDocument.from_bytes(project.read_bytes(issue.path))
        for line in doc.lines:
            if line.kind == "kv" and line.lineno == issue.line:
                value = (line.value or "").strip()
                if issue.fix == "hash":
                    value = value.lstrip("#")
                doc.set(line.section, line.key, value)
                break
        out[issue.path] = doc.to_bytes()
    elif issue.fix.startswith("version:"):
        cur = project.get_text("version.txt") or ""
        out["version.txt"] = (issue.fix.split(":", 1)[1] + ("\n" if cur.endswith("\n") else "")).encode("utf-8")
    elif issue.fix == "create_name":
        out["name.txt"] = (project.display_name or "My Theme").encode("utf-8")
    elif issue.fix == "convert_png":
        from PIL import Image
        img = Image.open(io.BytesIO(project.read_bytes(issue.path)))
        buf = io.BytesIO()
        img.save(buf, "PNG")
        out[issue.path] = buf.getvalue()
    elif issue.fix == "unwrap":
        prefix = issue.path.rstrip("/") + "/"
        for f in project.list_files():
            if f.startswith(prefix):
                out[f[len(prefix):]] = project.read_bytes(f)
                out[f] = None
    return out
