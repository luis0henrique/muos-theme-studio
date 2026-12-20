"""QtMultimedia helpers: first frame of a video wallpaper, and a small music player.

QtMultimedia is part of PySide6. Where it is missing (some Linux packages), videos keep their placeholder
and the player reports that it is unavailable.
"""
from __future__ import annotations

import hashlib

from PySide6.QtCore import QObject, QTimer, QUrl, Signal
from PySide6.QtGui import QImage

from ..core.project import app_cache_dir

try:
    from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer, QVideoSink
except ImportError:
    QMediaPlayer = None


def local_file(project, rel: str) -> str:
    """A real file holding the current content (edited files live in memory, so they are copied out)."""
    path = project.disk_path(rel)
    if path is not None:
        return str(path)
    data = project.read_bytes(rel)
    tmp = app_cache_dir() / f"media_{hashlib.blake2b(data, digest_size=8).hexdigest()}.{rel.rsplit('.', 1)[-1]}"
    if not tmp.is_file():
        tmp.write_bytes(data)
    return str(tmp)


class VideoFrames(QObject):
    """First frame of each video, decoded in the background; ready is emitted when one arrives."""

    ready = Signal()
    TIMEOUT_MS = 8000

    def __init__(self, parent=None):
        super().__init__(parent)
        self._frames: dict[tuple, QImage | None] = {}     # None: loading, or it could not be decoded
        self._active: dict[tuple, tuple] = {}

    def frame(self, project, ref: str) -> QImage | None:
        if QMediaPlayer is None or ref.startswith("<"):
            return None
        path = project.disk_path(ref)
        key = (str(path), path.stat().st_mtime_ns) if path else (ref, project.content_hash(ref))
        if key not in self._frames:
            self._frames[key] = None
            self._load(key, local_file(project, ref))
        return self._frames[key]

    def _load(self, key: tuple, path: str) -> None:
        player, sink = QMediaPlayer(self), QVideoSink(self)
        player.setVideoSink(sink)
        self._active[key] = (player, sink)
        sink.videoFrameChanged.connect(lambda f, k=key: self._arrived(k, f))
        player.errorOccurred.connect(lambda *_a, k=key: self._finish(k))
        player.setSource(QUrl.fromLocalFile(path))
        player.play()                                     # no audio output: silent
        QTimer.singleShot(self.TIMEOUT_MS, self, lambda k=key: self._finish(k))

    def _arrived(self, key: tuple, frame) -> None:
        if key not in self._active or not frame.isValid():
            return
        img = frame.toImage()
        if not img.isNull():
            self._frames[key] = img.convertToFormat(QImage.Format_ARGB32_Premultiplied)
            self._finish(key)
            self.ready.emit()

    def _finish(self, key: tuple) -> None:
        pair = self._active.pop(key, None)
        if pair:
            player, sink = pair
            # not from inside the player's own signal
            QTimer.singleShot(0, self, lambda: (player.stop(), player.deleteLater(), sink.deleteLater()))


class MusicPlayer(QObject):
    """Plays one track at a time."""

    changed = Signal()                 # started or stopped
    failed = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.track = ""
        self._player = None
        if QMediaPlayer is not None:
            self._player = QMediaPlayer(self)
            self._out = QAudioOutput(self)
            self._player.setAudioOutput(self._out)
            self._player.mediaStatusChanged.connect(self._status)
            self._player.errorOccurred.connect(lambda _e, text: (self.stop(), self.failed.emit(text)))

    @property
    def available(self) -> bool:
        return self._player is not None

    def play(self, track: str, path: str) -> None:
        if self._player is None:
            return
        self.track = track
        self._player.setSource(QUrl.fromLocalFile(path))
        self._player.play()
        self.changed.emit()

    def stop(self) -> None:
        if self._player is not None:
            self._player.stop()
            self._player.setSource(QUrl())         # releases the file
        if self.track:
            self.track = ""
            self.changed.emit()

    def _status(self, status) -> None:
        if status == QMediaPlayer.MediaStatus.EndOfMedia:
            QTimer.singleShot(0, self, self.stop)


class NavSounds(QObject):
    """The theme's navigation sounds (sound/<name>.wav), played in Preview mode as MustardOS plays them.

    MustardOS names (common/platform/audio.c): navigate, confirm, back, keypress, option, error, info_open,
    info_close, startup, shutdown, reboot, muos.  Missing files stay silent, as on the device (which then
    plays nothing for that event when theme sounds are chosen).
    """

    def __init__(self, parent=None):
        super().__init__(parent)
        self.enabled = True
        self.volume = 0.8
        self.project = None
        self._effects: dict[tuple[str, str], object] = {}
        try:
            from PySide6.QtMultimedia import QSoundEffect
            self._cls = QSoundEffect
        except Exception:  # noqa: BLE001 - QtMultimedia missing: previews stay silent
            self._cls = None
        self.last = ""          # name of the last sound requested (for tests and the status bar)

    @property
    def available(self) -> bool:
        return self._cls is not None

    def set_project(self, project) -> None:
        if project is not self.project:
            self.project = project
            self._effects.clear()

    def path_for(self, name: str) -> str:
        if self.project is None:
            return ""
        rel = self.project.find_nocase(f"sound/{name}.wav")
        if not rel:
            return ""
        try:
            return local_file(self.project, rel)
        except (OSError, KeyError):
            return ""

    def play(self, name: str) -> bool:
        """Play sound/<name>.wav when sounds are on; returns True when a file was started."""
        self.last = name
        if not self.enabled or self._cls is None:
            return False
        path = self.path_for(name)
        if not path:
            return False
        key = (name, path)
        eff = self._effects.get(key)
        if eff is None:
            eff = self._cls(self)
            eff.setSource(QUrl.fromLocalFile(path))
            self._effects[key] = eff
        eff.setVolume(self.volume)
        eff.stop()
        eff.play()
        return True
