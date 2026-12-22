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


SOUND_NAMES = ("navigate", "confirm", "back", "keypress", "option", "error", "info_open", "info_close",
               "startup", "shutdown", "reboot", "muos")


MIN_SOUND_SECONDS = 0.35


def playable_wav(path: str) -> str:
    """A copy of a short .wav padded with silence, so it plays when asked.

    On Windows QSoundEffect does not push out the end of a very short sample (the theme sounds are often
    20-50 ms): it is heard only when the next sound starts, so every sound seemed to be the previous one.
    Padding the sample to a third of a second with silence avoids it.  Longer files are used as they are;
    files the wave module cannot read (compressed WAV) are left alone.
    """
    import wave
    try:
        with wave.open(path, "rb") as w:
            params = w.getparams()
            if params.nframes >= params.framerate * MIN_SOUND_SECONDS:
                return path
            frames = w.readframes(params.nframes)
        data_key = hashlib.blake2b(frames + repr(params).encode(), digest_size=8).hexdigest()
        out = app_cache_dir() / f"sound_{data_key}.wav"
        if not out.is_file():
            need = int(params.framerate * MIN_SOUND_SECONDS) - params.nframes
            pad = bytes(need * params.nchannels * params.sampwidth)
            if params.sampwidth == 1:                     # 8-bit WAV is unsigned: silence is 0x80
                pad = b"\x80" * len(pad)
            with wave.open(str(out), "wb") as o:
                o.setnchannels(params.nchannels)
                o.setsampwidth(params.sampwidth)
                o.setframerate(params.framerate)
                o.writeframes(frames + pad)
        return str(out)
    except (wave.Error, EOFError, OSError, ValueError):
        return path


class EffectPool(QObject):
    """Short .wav files through QSoundEffect, loaded ahead and played without delay.

    QSoundEffect loads a file in the background: playing one that is still loading starts it late, and
    restarting one that is playing cuts it off.  SDL_mixer on the device plays each sound on a free channel,
    so quick repeats overlap.  The pool keeps a few ready effects per file and uses one that is idle.
    """

    VOICES = 3

    def __init__(self, parent=None):
        super().__init__(parent)
        try:
            from PySide6.QtMultimedia import QSoundEffect
            self._cls = QSoundEffect
        except Exception:  # noqa: BLE001 - QtMultimedia missing: stay silent
            self._cls = None
        self._voices: dict[str, list] = {}
        self.volume = 0.8

    @property
    def available(self) -> bool:
        return self._cls is not None

    def preload(self, path: str) -> None:
        if not self._cls or not path or path in self._voices:
            return
        voices = []
        source = QUrl.fromLocalFile(playable_wav(path))
        for _i in range(self.VOICES):
            eff = self._cls(self)
            eff.setSource(source)
            voices.append(eff)
        self._voices[path] = voices

    def play(self, path: str, exclusive: bool = False) -> bool:
        """Play a file; exclusive stops every other sound first (a file opened from the explorer)."""
        if not self._cls or not path:
            return False
        if exclusive:
            self.stop()
        self.preload(path)
        voices = self._voices[path]
        free = next((e for e in voices if not e.isPlaying()), None)
        eff = free or voices[0]
        if not free:
            eff.stop()
        eff.setVolume(self.volume)
        eff.play()
        return True

    def stop(self) -> None:
        for voices in self._voices.values():
            for e in voices:
                if e.isPlaying():
                    e.stop()

    def clear(self) -> None:
        self.stop()
        for voices in self._voices.values():
            for e in voices:
                e.deleteLater()
        self._voices.clear()


class NavSounds(QObject):
    """The theme's navigation sounds (sound/<name>.wav), played in Preview mode as MustardOS plays them.

    MustardOS names (common/platform/audio.c): navigate, confirm, back, keypress, option, error, info_open,
    info_close, startup, shutdown, reboot, muos.  Missing files stay silent.  The files are loaded when the
    project is set so the first press is not late.
    """

    def __init__(self, parent=None):
        super().__init__(parent)
        self.enabled = True
        self.project = None
        self.pool = EffectPool(self)
        self._paths: dict[str, str] = {}
        self.last = ""          # name of the last sound requested (for tests and the status bar)

    @property
    def available(self) -> bool:
        return self.pool.available

    def set_project(self, project, force: bool = False) -> None:
        if project is self.project and not force:
            return
        self.project = project
        self.pool.clear()
        self._paths.clear()
        if project is None or not self.pool.available:
            return
        for name in ("navigate", "confirm", "back", "keypress", "option", "info_open", "info_close", "error"):
            path = self.path_for(name)
            if path:
                self.pool.preload(path)

    def path_for(self, name: str) -> str:
        if self.project is None:
            return ""
        if name in self._paths:
            return self._paths[name]
        rel = self.project.find_nocase(f"sound/{name}.wav")
        path = ""
        if rel:
            try:
                path = local_file(self.project, rel)
            except (OSError, KeyError):
                path = ""
        self._paths[name] = path
        return path

    def play(self, name: str) -> bool:
        """Play sound/<name>.wav when sounds are on; returns True when a file was started."""
        self.last = name
        if not self.enabled:
            return False
        return self.pool.play(self.path_for(name))
