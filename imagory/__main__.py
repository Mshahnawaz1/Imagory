"""Entry point: ``python -m imagory``."""

import multiprocessing
import sys


def main() -> int:
    if len(sys.argv) == 4 and sys.argv[1] == "--video-poster":
        from pathlib import Path

        from imagory.thumbs import write_video_thumbnail

        try:
            return 0 if write_video_thumbnail(Path(sys.argv[2]), Path(sys.argv[3])) else 1
        except (OSError, ValueError):
            return 1

    from imagory.app import run

    return run()


if __name__ == "__main__":
    # Must run before anything else, or worker processes fail in a PyInstaller build.
    multiprocessing.freeze_support()
    raise SystemExit(main())
