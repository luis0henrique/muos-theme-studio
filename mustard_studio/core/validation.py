"""Theme validation: structure, INI syntax, values, references and packaging."""
from __future__ import annotations

import io
import os
import zipfile
from dataclasses import dataclass, field

from .assets import MUSIC_FORMATS, classify
from .constants import (ALL_RESOLUTION_NAMES, GLYPH_FORMATS, RESOLUTION_NAMES, RESOLUTION_SUBFOLDERS,
                        THEME_FOLDERS)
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
    # case-collisions (two files differing only by case)
    seen: dict[str, str] = {}
    for f in files:
        if f.lower() in seen and seen[f.lower()] != f:
            rep.add("warning", "structure", f"'{f}' and '{seen[f.lower()]}' differ only by case; MustardOS lookups "
                                            "are case-insensitive so one of them will be ignored.", f)
        seen[f.lower()] = f
    return rep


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
    for feature, path in newer_features(project):
        rep.add("warning", "version", f"{feature} needs MustardOS {NEWEST}, but version.txt targets {version}: "
                                      f"older firmware ignores it.", path,
                fix=f"version:{NEWEST}", fix_label=f"Target MustardOS {NEWEST}")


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
