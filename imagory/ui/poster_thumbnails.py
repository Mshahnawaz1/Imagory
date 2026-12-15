"""Thumbnail loading shared by grids that show static video posters."""

from __future__ import annotations

from collections.abc import Callable, Hashable
from pathlib import Path

from PySide6.QtCore import QObject
from PySide6.QtGui import QImage, QPixmap

from imagory.ui.photo_grid import CACHE_ITEMS, PooledThumbnailProvider
from imagory.ui.video_posters import VideoPoster, VideoPosters


class PosterThumbnails(PooledThumbnailProvider):
    """Resolve cache misses through the same worker used for other video previews."""

    def __init__(
        self,
        load: Callable[[object], QImage | VideoPoster],
        key: Callable[[object], Hashable],
        load_poster: Callable[[Path], QImage],
        *,
        device_pixel_ratio: float,
        cache_items: int = CACHE_ITEMS,
        cache_bytes: int | None = None,
        posters: VideoPosters | None = None,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(
            load,
            key,
            device_pixel_ratio=device_pixel_ratio,
            cache_items=cache_items,
            cache_bytes=cache_bytes,
            parent=parent,
        )
        self.posters = posters if posters is not None else VideoPosters(self)
        self.posters.ready.connect(self._poster_ready)
        self._load_poster = load_poster
        self._visible_videos: dict[Hashable, int] = {}
        self._waiting_for_poster: dict[Path, set[Hashable]] = {}

    def load_video(
        self, source: Path, thumbs_root: Path, content_hash: str | None
    ) -> QImage | VideoPoster:
        poster = VideoPoster.for_file(source, thumbs_root, content_hash)
        if poster.destination.is_file():
            try:
                image = self._load_poster(poster.destination)
                if not image.isNull():
                    return image
            except OSError:
                pass  # rebuild an unreadable cached poster
        return poster

    def video_thumbnail(self, index: int, item: object) -> QPixmap | None:
        key = self._key(item)
        self._visible_videos[key] = index
        if key in self._failed:
            return None
        return super().thumbnail(index, item)

    def _on_loaded(
        self, generation: int, index: int, key: Hashable, result: QImage | VideoPoster
    ) -> None:
        if not isinstance(result, VideoPoster):
            super()._on_loaded(generation, self._visible_videos.get(key, index), key, result)
            return
        if generation != self._generation:
            return
        if key not in self._visible_videos:
            self._pending.discard(key)
            return
        self._waiting_for_poster.setdefault(result.destination, set()).add(key)
        self.posters.request(result, self)

    def _poster_ready(self, path: Path, success: bool) -> None:
        for key in self._waiting_for_poster.pop(path, ()):
            if (index := self._visible_videos.get(key)) is not None:
                if success:
                    self._queue_load(index, key, path, self._load_poster)
                else:
                    super()._on_loaded(self._generation, index, key, QImage())

    def _discard_video_requests(self) -> None:
        self._visible_videos.clear()
        self._waiting_for_poster.clear()
        self.posters.discard(self)

    def cancel_pending(self) -> None:
        super().cancel_pending()
        self._discard_video_requests()

    def reset(self) -> None:
        super().reset()
        self._discard_video_requests()
