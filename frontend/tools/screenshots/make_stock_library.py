"""Build a sample library from Pexels photos. Pass a new scratch directory."""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

from make_scenes import exif_bytes, ts
from PIL import Image, ImageOps

# Photo pages: https://www.pexels.com/photo/<id>/
# Reuse terms: https://www.pexels.com/license/
TRAVEL = (
    417074,
    414612,
    355465,
    247600,
    266211,
    210186,
    340874,
    326055,
    460621,
    167964,
    459225,
    462162,
    219998,
    248797,
    457882,
)
PORTRAITS = {774909: "Ana", 220453: "Sam", 733872: "Jo", 614810: "Alex"}


def main(work: Path) -> None:
    photos = work / "data" / "Photos"
    export = work / "data" / "Takeout"
    year = export / "Google Photos" / "Photos from 2025"
    photos.mkdir(parents=True, exist_ok=True)
    year.mkdir(parents=True, exist_ok=True)
    album = year.parent / "Mountain trip"
    album.mkdir(exist_ok=True)
    (album / "metadata.json").write_text(json.dumps({"title": album.name}))
    (export / "archive_browser.html").write_text("<title>Takeout</title>")
    cache = work / "stock"
    cache.mkdir(exist_ok=True)
    for index, photo_id in enumerate([*TRAVEL, *PORTRAITS]):
        original = cache / f"{photo_id}.jpg"
        url = f"https://images.pexels.com/photos/{photo_id}/pexels-photo-{photo_id}.jpeg?w=1280"
        if not original.exists():
            partial = original.with_suffix(".part")
            subprocess.run(
                ["curl", "-fsSL", "--retry", "2", "--max-time", "45", url, "-o", str(partial)],
                check=True,
            )
            partial.replace(original)
        taken = datetime(2025, 11, 2, 9, tzinfo=UTC) - timedelta(
            days=index // 14, minutes=17 * (index % 14)
        )
        is_takeout = index % 2 == 0 or photo_id in PORTRAITS
        dest = (year if is_takeout else photos) / f"IMG_{photo_id}.jpg"
        with Image.open(original) as image:
            ImageOps.exif_transpose(image).convert("RGB").save(
                dest, quality=89, exif=exif_bytes(taken)
            )
        if is_takeout:
            sidecar = {"title": dest.name, "photoTakenTime": ts(taken)}
            if photo_id in PORTRAITS:
                sidecar["people"] = [{"name": PORTRAITS[photo_id]}]
            if photo_id == 220453:
                # A sample location for the Photo details capture.
                sidecar["geoData"] = {"latitude": 12.9716, "longitude": 77.5946}
            sidecar_path = dest.with_suffix(".jpg.supplemental-metadata.json")
            sidecar_path.write_text(json.dumps(sidecar))
            if index < 8:
                shutil.copyfile(dest, album / dest.name)
                shutil.copyfile(sidecar_path, album / sidecar_path.name)
        if index % 5 == 0:
            backup = photos / "Trip backup"
            backup.mkdir(exist_ok=True)
            shutil.copyfile(dest, backup / dest.name)


if __name__ == "__main__":
    main(Path(sys.argv[1]))
