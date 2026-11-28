"""The pure parts of the CI scripts smoke.py and offline_check.py."""

import io
import sys
from pathlib import Path

import pytest
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import offline_check  # noqa: E402
import smoke  # noqa: E402

from imagory.faces import protocol  # noqa: E402


def test_generated_png_is_a_valid_image():
    with Image.open(io.BytesIO(smoke.png_bytes(30, 20))) as image:
        image.load()
        assert (image.format, image.size, image.mode) == ("PNG", (30, 20), "L")


def detected(photo_id=smoke.PHOTO_ID, error=None, batch_id=smoke.BATCH_ID):
    return protocol.Detected(batch_id, (protocol.DetectedItem(photo_id, (), error),))


def test_a_clean_reply_for_our_photo_passes():
    smoke.check_detected(detected())


@pytest.mark.parametrize(
    "reply",
    [
        detected(error="cannot identify image file"),
        detected(photo_id=99),
        detected(batch_id=2),
        protocol.Detected(smoke.BATCH_ID, ()),
    ],
)
def test_other_replies_fail(reply):
    with pytest.raises(AssertionError):
        smoke.check_detected(reply)


def test_network_modules_and_their_submodules_are_found():
    modules = ["numpy", "socket", "urllib.parse", "ssl", "http.client", "asyncio.tasks", "xmlrpc"]
    assert offline_check.forbidden_modules(modules) == [
        "asyncio.tasks",
        "http.client",
        "ssl",
        "xmlrpc",
    ]


def test_similar_names_are_not_mistaken_for_network_modules():
    assert (
        offline_check.forbidden_modules(["sslkeylog_not_a_thing", "httpx_like", "urllib.error"])
        == []
    )


def test_openssl_files_are_found_but_hashing_ones_are_not():
    names = ["_ssl.pyd", "libssl-3-x64.dll", "libssl.so.3", "libcrypto-3-x64.dll", "_hashlib.pyd"]
    assert offline_check.forbidden_files(names) == ["_ssl.pyd", "libssl-3-x64.dll", "libssl.so.3"]


@pytest.mark.skipif(sys.platform == "win32", reason="symbolic links need rights on Windows")
def test_packaging_replaces_links_with_copies(tmp_path):
    import package

    (tmp_path / "pillow.libs").mkdir()
    (tmp_path / "pillow.libs" / "libx.so").write_bytes(b"lib")
    (tmp_path / "libx.so").symlink_to("pillow.libs/libx.so")
    package.replace_links_with_copies(tmp_path)
    assert not (tmp_path / "libx.so").is_symlink()
    assert (tmp_path / "libx.so").read_bytes() == b"lib"
