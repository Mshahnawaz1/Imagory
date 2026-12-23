# Capture Imagory screenshots from a synthetic library

The website captures use downloaded [Pexels stock photos](https://www.pexels.com/license/) with fictional dates and names. The photo IDs in `make_stock_library.py` link to their source pages at `https://www.pexels.com/photo/<id>/`. Original downloads remain in the scratch directory. The website serves local captures.

From the repository root, run the following with a new scratch directory.

```sh
S=$(mktemp -d)
.venv/bin/python frontend/tools/screenshots/make_stock_library.py "$S"
.venv/bin/python frontend/tools/screenshots/capture.py "$S"
```

The first step downloads the images and builds two sample sources, including exact duplicate files. The second launches the desktop UI offscreen with its library isolated in `$S/library`, scans both sources, and saves the screenshots under `frontend/src/assets/screenshots/`. For a drawn sample library instead, run `make_scenes.py "$S/data"` in place of the download step.
