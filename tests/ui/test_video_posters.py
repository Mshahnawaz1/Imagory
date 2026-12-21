from PySide6.QtCore import QObject

from imagory.ui.video_posters import VideoPoster, VideoPosters
from tests.video import make_video


def test_worker_decodes_multiple_posters_and_continues_after_a_bad_clip(qtbot, tmp_path):
    owner = QObject()
    posters = VideoPosters(owner)
    sources = (
        make_video(tmp_path / "first.avi"),
        tmp_path / "missing.avi",
        make_video(tmp_path / "last.avi"),
    )
    jobs = [VideoPoster(source, source.with_suffix(".jpg")) for source in sources]
    results = []
    posters.ready.connect(lambda path, success: results.append((path, success, posters._process)))
    try:
        for job in jobs:
            posters.request(job, owner)
        worker = posters._process
        qtbot.waitUntil(lambda: len(results) == 3, timeout=15_000)
        assert results == [
            (job.destination, success, worker)
            for job, success in zip(jobs, (True, False, True), strict=True)
        ]
        assert [job.destination.is_file() for job in jobs] == [True, False, True]
        assert posters.set_paused(True)
    finally:
        posters.stop()


def test_worker_restarts_after_crashing_with_a_queued_job(qtbot, tmp_path):
    owner = QObject()
    posters = VideoPosters(owner)
    clip = make_video(tmp_path / "clip.avi")
    first = VideoPoster(clip, tmp_path / "first.jpg")
    next_job = VideoPoster(clip, tmp_path / "next.jpg")
    results = []
    posters.ready.connect(lambda path, success: results.append((path, success)))
    try:
        posters.request(first, owner)
        posters.request(next_job, owner)
        failed_worker = posters._process
        assert failed_worker is not None
        failed_worker.kill()
        qtbot.waitUntil(lambda: len(results) == 2, timeout=15_000)
        assert results == [(first.destination, False), (next_job.destination, True)]
        assert posters._process is not failed_worker and next_job.destination.is_file()
    finally:
        posters.stop()


def test_worker_shutdown_retries_requests_after_the_old_process_exits(qtbot, tmp_path):
    class SlowToExit:
        alive = True

        def is_alive(self):
            return self.alive

        def kill(self):
            raise PermissionError("already shutting down")

        def join(self, timeout):
            pass

        def close(self):
            assert not self.alive

    owner = QObject()
    posters = VideoPosters(owner)
    old_worker = SlowToExit()
    posters._process = old_worker
    clip = make_video(tmp_path / "clip.avi")
    job = VideoPoster(clip, tmp_path / "poster.jpg")
    results = []
    posters.ready.connect(lambda path, success: results.append((path, success)))
    try:
        assert not posters.set_paused(True)
        posters.request(job, owner)
        assert not posters._poll.isActive()
        posters.set_paused(False)
        assert posters._process is old_worker and posters._active is None
        old_worker.alive = False
        qtbot.waitUntil(lambda: len(results) == 1, timeout=15_000)
        assert results == [(job.destination, True)]
    finally:
        posters.stop()
