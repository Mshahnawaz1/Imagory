"""Time the justified grid layout (docs/ui-revamp.md §8) on synthetic data.

100,000 photos over about 3,000 days in 20 years, with a realistic mix of aspect ratios
(mostly 4:3 and 3:4, some 16:9, square, panoramas and unknown sizes) and some photos
without a date. Times building the exact and the estimated layout, a reflow at several
widths, and 10,000 random lookups of each kind, each the median of a few runs. Pure Python:
no Qt, no files and no database.

    uv run python scripts/bench_grid_layout.py
    uv run python scripts/bench_grid_layout.py --photos 200000 --runs 7 --row-height 120
"""

from __future__ import annotations

import argparse
import random
import statistics
import sys
import time
import tracemalloc
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from imagory.ui.grid_layout import DayKey, JustifiedLayout  # noqa: E402

SEED = 20261203
GAP, MONTH_HEADER, DAY_HEADER = 4, 48, 32
WIDTHS = (640, 1024, 1366, 1920, 2560, 3840)
VIEWPORT_HEIGHT = 900
LOOKUPS = 10_000
FIRST_PAGE = 200  # photos whose aspects the estimated layout knows
# (aspect, weight): None is a photo whose size is not known.
ASPECT_MIX = (
    (4 / 3, 45),
    (3 / 4, 25),
    (16 / 9, 9),
    (9 / 16, 6),
    (1.0, 6),
    (3 / 2, 4),
    (3.5, 2),  # panorama, clamped to 2.5
    (None, 3),
)


def synthetic_library(photos: int, days: int, rng: random.Random):
    """``(days, aspects)`` in grid order: a few busy days, many quiet ones, 1% undated."""
    undated = photos // 100
    first = date(2006, 1, 1)
    picked = sorted(rng.sample(range(20 * 365), days), reverse=True)
    weights = [rng.lognormvariate(0, 1.2) for _ in picked]
    scale = (photos - undated - days) / sum(weights)
    counts = [1 + int(w * scale) for w in weights]
    counts[0] += photos - undated - sum(counts)  # land on the exact total
    keyed: list[tuple[DayKey, int]] = []
    for offset, count in zip(picked, counts, strict=True):
        d = first + timedelta(days=offset)
        keyed.append(((d.year, d.month, d.day), count))
    keyed.append((None, undated))
    values = [a for a, _ in ASPECT_MIX]
    weights = [w for _, w in ASPECT_MIX]
    aspects = rng.choices(values, weights, k=photos)
    return keyed, aspects


def median_ms(fn, runs: int) -> float:
    times = []
    for _ in range(runs):
        t = time.perf_counter()
        fn()
        times.append((time.perf_counter() - t) * 1000)
    return statistics.median(times)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--photos", type=int, default=100_000)
    parser.add_argument("--days", type=int, default=3_000)
    parser.add_argument("--runs", type=int, default=5)
    parser.add_argument("--row-height", type=int, default=180)
    args = parser.parse_args()
    rng = random.Random(SEED)
    days, aspects = synthetic_library(args.photos, args.days, rng)
    sizes = dict(gap=GAP, month_header_height=MONTH_HEADER, day_header_height=DAY_HEADER)

    def build(width: int = 1366) -> JustifiedLayout:
        return JustifiedLayout(days, aspects, width, args.row_height, **sizes)

    first_page = aspects[:FIRST_PAGE]

    def estimated() -> JustifiedLayout:
        return JustifiedLayout.estimated(days, first_page, 1366, args.row_height, **sizes)

    tracemalloc.start()
    layout = build()
    retained, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()

    print(f"{args.photos:,} photos, {len(days):,} days, {len(layout.month_keys)} months,")
    print(f"row height {args.row_height}, gap {GAP}, median of {args.runs} runs (ms)\n")
    rows = [
        ("build exact (1366 px)", median_ms(build, args.runs)),
        ("build estimated (1366 px)", median_ms(estimated, args.runs)),
    ]
    exact = build()
    guess = estimated()
    for width in WIDTHS:
        exact.reflow(width)
        guess.reflow(width)
        error = 100 * (guess.height - exact.height) / exact.height
        label = f"reflow {width} px ({exact.rows:,} rows, estimate {error:+.1f}% tall)"
        rows.append((label, median_ms(lambda w=width: layout.reflow(w), args.runs)))

    layout.reflow(1366)
    indexes = [rng.randrange(layout.count) for _ in range(LOOKUPS)]
    ys = [rng.randrange(layout.height) for _ in range(LOOKUPS)]
    xs = [rng.randrange(layout.width) for _ in range(LOOKUPS)]
    directions = [rng.choice(("left", "right", "up", "down")) for _ in range(LOOKUPS)]
    other = build(1024)

    def lookups(name, fn):
        rows.append((f"{LOOKUPS:,} x {name}", median_ms(fn, args.runs)))

    lookups("item_rect", lambda: [layout.item_rect(i) for i in indexes])
    lookups("item_at", lambda: [layout.item_at(x, y) for x, y in zip(xs, ys, strict=True)])
    lookups("visible", lambda: [layout.visible(y, y + VIEWPORT_HEIGHT) for y in ys])
    lookups(
        "visible_cells (whole viewport)",
        lambda: [list(layout.visible_cells(y, y + VIEWPORT_HEIGHT)) for y in ys],
    )
    lookups(
        "visible_headers (whole viewport)",
        lambda: [list(layout.visible_headers(y, y + VIEWPORT_HEIGHT)) for y in ys],
    )
    lookups("month_at_y", lambda: [layout.month_at_y(y) for y in ys])
    lookups("item_top", lambda: [layout.item_top(i) for i in indexes])
    lookups("step", lambda: [layout.step(i, d) for i, d in zip(indexes, directions, strict=True)])
    lookups(
        "anchor + anchor_y (1366 -> 1024)", lambda: [other.anchor_y(layout.anchor(y)) for y in ys]
    )

    width = max(len(name) for name, _ in rows)
    print(f"{'measure'.ljust(width)}  {'ms':>9}")
    print(f"{'-' * width}  {'-' * 9}")
    for name, ms in rows:
        print(f"{name.ljust(width)}  {ms:9.2f}")
    print(f"\nlayout memory at 1366 px: {retained / 1e6:.1f} MB retained, {peak / 1e6:.1f} MB peak")


if __name__ == "__main__":
    main()
