import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from common.catalog import ParamError, load_catalog, validate_params  # noqa: E402

CATALOG = load_catalog(str(Path(__file__).resolve().parents[1] / "models.yaml"))
IMG = CATALOG["flux-schnell"]["params"]


def test_catalog_has_all_modalities():
    assert {m["type"] for m in CATALOG.values()} == {"image", "video", "tts", "music"}


def test_defaults_applied():
    out = validate_params(IMG, {"prompt": "a cat"})
    assert out["width"] == 1024 and out["steps"] == 4 and out["seed"] is None


def test_required_missing():
    with pytest.raises(ParamError):
        validate_params(IMG, {})


def test_blank_prompt_rejected():
    with pytest.raises(ParamError):
        validate_params(IMG, {"prompt": "   "})


def test_unknown_param_rejected():
    with pytest.raises(ParamError):
        validate_params(IMG, {"prompt": "x", "evil": 1})


def test_bounds():
    with pytest.raises(ParamError):
        validate_params(IMG, {"prompt": "x", "width": 99999})
    with pytest.raises(ParamError):
        validate_params(IMG, {"prompt": "x", "steps": "4"})
    with pytest.raises(ParamError):
        validate_params(IMG, {"prompt": "x", "steps": True})


def test_enum():
    spec = CATALOG["kokoro"]["params"]
    assert validate_params(spec, {"text": "hi", "voice": "am_adam"})["voice"] == "am_adam"
    with pytest.raises(ParamError):
        validate_params(spec, {"text": "hi", "voice": "nope"})
