import json

import pytest

from imagory.faces import extension
from imagory.faces.extension import ExtensionError, parse_manifest

HASH = "ab" * 32
ENTRY = "imagory-faces/imagory-faces"
MODEL_FILE = "models/detect.onnx"


def manifest(**changes) -> dict:
    data = {
        "id": "imagory-faces",
        "version": "0.1.0",
        "protocol": {"min": 1, "max": 1},
        "platform": "linux-x86_64",
        "entry": ENTRY,
        "models": [
            {
                "id": "yunet+sface",
                "name": "YuNet + SFace",
                "embedding_size": 128,
                "speed": "fast",
                "licence": "MIT",
                "files": [MODEL_FILE],
                "thresholds": {"group": 0.4, "join": 1},
            }
        ],
        "files": {ENTRY: HASH, MODEL_FILE: HASH},
    }
    return data | changes


def test_parse_manifest_reads_every_field():
    parsed = parse_manifest(json.dumps(manifest()))
    assert (parsed.version, parsed.protocol_min, parsed.protocol_max) == ("0.1.0", 1, 1)
    assert parsed.entry == ENTRY
    assert parsed.files == {ENTRY: HASH, MODEL_FILE: HASH}
    (model,) = parsed.models
    assert model.files == (MODEL_FILE,)
    assert model.thresholds == {"group": 0.4, "join": 1.0}


def test_parse_manifest_takes_an_empty_model_list():
    assert parse_manifest(json.dumps(manifest(models=[]))).models == ()


def without(key: str) -> dict:
    data = manifest()
    del data[key]
    return data


@pytest.mark.parametrize(
    ("data", "message"),
    [
        (manifest(id="other"), "not an Imagory face recognition extension"),
        (manifest(version="1.0"), "not a version number"),
        (manifest(version="../0.1.0"), "not a version number"),
        (manifest(version="0.1.0-"), "not a version number"),
        (manifest(version=1), "wrong type"),
        (without("version"), '"version" is missing'),
        (without("files"), '"files" is missing'),
        (without("models"), '"models" is missing'),
        (manifest(protocol={"min": 1}), '"max" is missing'),
        (manifest(protocol={"min": True, "max": 1}), "wrong type"),
        (manifest(platform="macos-arm64"), "unknown system"),
        (manifest(entry="imagory-faces/other"), "not in its file list"),
        (manifest(files={MODEL_FILE: HASH}), "not in its file list"),
        (
            manifest(files={ENTRY: HASH}),
            "model file models/detect.onnx is not in its file list",
        ),
        (manifest(files={ENTRY: HASH, MODEL_FILE: "abc"}), "no valid SHA-256"),
        (manifest(files={ENTRY: HASH, MODEL_FILE: HASH, "extension.json": HASH}), "includes"),
        (manifest(files={ENTRY: HASH, MODEL_FILE: HASH, "Models/Detect.onnx": HASH}), "twice"),
        (
            manifest(platform="windows-x64", files={ENTRY: HASH, MODEL_FILE: HASH}),
            "not a Windows program",
        ),
    ],
)
def test_parse_manifest_refuses_a_bad_manifest(data, message):
    with pytest.raises(ExtensionError, match=message):
        parse_manifest(json.dumps(data))


@pytest.mark.parametrize(
    "path",
    ["../evil", "/etc/evil", "a//b", "a/./b", "C:/evil", "a\\b", "a/b.", "a/b ", "a\nb", ""],
)
def test_parse_manifest_refuses_an_unsafe_path(path):
    with pytest.raises(ExtensionError, match="unsafe path"):
        parse_manifest(json.dumps(manifest(files={ENTRY: HASH, MODEL_FILE: HASH, path: HASH})))


@pytest.mark.parametrize("path", ["nul", "CON.txt", "models/com1.onnx", "lpt9"])
def test_parse_manifest_refuses_a_windows_device_name(path):
    with pytest.raises(ExtensionError, match="unsafe path"):
        parse_manifest(json.dumps(manifest(files={ENTRY: HASH, MODEL_FILE: HASH, path: HASH})))


@pytest.mark.parametrize("path", ["console.txt", "connect/x"])
def test_parse_manifest_allows_names_that_only_start_like_a_device(path):
    parsed = parse_manifest(json.dumps(manifest(files={ENTRY: HASH, MODEL_FILE: HASH, path: HASH})))
    assert path in parsed.files


@pytest.mark.parametrize("text", ["not json", "[1, 2]", ""])
def test_parse_manifest_refuses_unreadable_text(text):
    with pytest.raises(ExtensionError, match="can't be read"):
        parse_manifest(text)


@pytest.mark.parametrize(
    ("system", "machine", "expected"),
    [
        ("win32", "AMD64", "windows-x64"),
        ("linux", "x86_64", "linux-x86_64"),
        ("linux", "aarch64", None),
        ("darwin", "x86_64", None),
    ],
)
def test_current_platform(monkeypatch, system, machine, expected):
    monkeypatch.setattr(extension.sys, "platform", system)
    monkeypatch.setattr(extension.platform, "machine", lambda: machine)
    assert extension.current_platform() == expected
