"""The colour tokens (docs/ui-revamp.md section 4): same keys in both themes, readable pairs."""

from __future__ import annotations

from dataclasses import fields

import pytest

from imagory.ui.theme import DARK, LIGHT, Tokens

SURFACES = ("canvas", "surface", "surface_raised", "surface_inset", "hover", "selected")
TEXTS = ("text", "text_secondary", "text_muted")
STATUS = ("success", "warning", "error", "info")
# Pairs where the plan's own values miss the ratio (light text_muted on selected is 4.42:1).
# The values are the plan's to change; remove the entry once they do.
PLAN_VALUES_THAT_FAIL = {("light", "text_muted", "selected")}


def _luminance(hex_colour: str) -> float:
    def linear(channel: int) -> float:
        c = channel / 255
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4

    r, g, b = (linear(int(hex_colour[i : i + 2], 16)) for i in (1, 3, 5))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(a: str, b: str) -> float:
    hi, lo = sorted((_luminance(a), _luminance(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


def _pairs() -> list[tuple[str, str, float]]:
    pairs = [(text, bg, 4.5) for text in TEXTS for bg in SURFACES]
    pairs.append(("selected_text", "selected", 4.5))
    pairs += [("on_accent", bg, 4.5) for bg in ("accent", "accent_hover", "accent_pressed")]
    pairs += [("border_control", bg, 3.0) for bg in ("surface", "surface_inset")]
    pairs += [("focus", bg, 3.0) for bg in ("canvas", "surface")]
    pairs += [(colour, bg, 4.5) for colour in STATUS for bg in ("canvas", "surface")]
    pairs.append(("photo_overlay_text", "photo_overlay", 4.5))
    pairs.append(("photo_accent", "photo_canvas", 3.0))
    return pairs


def test_both_themes_have_the_same_keys_and_valid_colours():
    keys = [f.name for f in fields(Tokens)]
    assert keys == [f.name for f in fields(DARK)] == [f.name for f in fields(LIGHT)]
    for theme in (DARK, LIGHT):
        for key in keys:
            value = getattr(theme, key)
            assert len(value) == 7 and value.startswith("#"), key
            int(value[1:], 16)


@pytest.mark.parametrize("name,theme", [("dark", DARK), ("light", LIGHT)])
@pytest.mark.parametrize("fg,bg,minimum", _pairs())
def test_pair_meets_its_contrast_ratio(request, name, theme, fg, bg, minimum):
    if (name, fg, bg) in PLAN_VALUES_THAT_FAIL:
        request.applymarker(pytest.mark.xfail(strict=True, reason="plan value, reported to lead"))
    ratio = contrast(getattr(theme, fg), getattr(theme, bg))
    assert ratio >= minimum, f"{name}: {fg} on {bg} is {ratio:.2f}:1, needs {minimum}"
