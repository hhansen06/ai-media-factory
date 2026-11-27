"""Modellkatalog (models.yaml) laden und Job-Parameter gegen das Schema validieren."""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

from .config import MODELS_YAML

JOB_TYPES = {"image", "video", "tts", "music"}


@lru_cache(maxsize=1)
def load_catalog(path: str | None = None) -> dict[str, dict]:
    p = Path(path) if path else MODELS_YAML
    data = yaml.safe_load(p.read_text())
    catalog: dict[str, dict] = {}
    for m in data["models"]:
        if m["type"] not in JOB_TYPES:
            raise ValueError(f"model {m['id']}: unknown type {m['type']}")
        catalog[m["id"]] = m
    return catalog


def public_view(model: dict) -> dict:
    return {k: model[k] for k in ("id", "type", "title", "params") if k in model}


class ParamError(ValueError):
    pass


def validate_params(spec: dict[str, dict], params: dict[str, Any]) -> dict[str, Any]:
    """Prueft Typen/Grenzen, setzt Defaults, lehnt unbekannte Keys ab."""
    unknown = set(params) - set(spec)
    if unknown:
        raise ParamError(f"unbekannte Parameter: {', '.join(sorted(unknown))}")

    out: dict[str, Any] = {}
    for name, s in spec.items():
        value = params.get(name)
        if value is None or value == "":
            if s.get("required"):
                raise ParamError(f"{name}: Pflichtfeld")
            out[name] = s.get("default")
            continue

        t = s["type"]
        if t == "string":
            if not isinstance(value, str):
                raise ParamError(f"{name}: String erwartet")
            if len(value) > s.get("max_length", 10_000):
                raise ParamError(f"{name}: zu lang (max {s['max_length']})")
            if s.get("required") and not value.strip():
                raise ParamError(f"{name}: Pflichtfeld")
        elif t == "integer":
            if isinstance(value, bool) or not isinstance(value, int):
                raise ParamError(f"{name}: Ganzzahl erwartet")
        elif t == "number":
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise ParamError(f"{name}: Zahl erwartet")
        elif t == "boolean":
            if not isinstance(value, bool):
                raise ParamError(f"{name}: Boolean erwartet")
        elif t == "enum":
            if value not in s["options"]:
                raise ParamError(f"{name}: erlaubt sind {s['options']}")
        else:
            raise ParamError(f"{name}: unbekannter Typ {t}")

        if t in ("integer", "number"):
            if "min" in s and value < s["min"]:
                raise ParamError(f"{name}: min {s['min']}")
            if "max" in s and value > s["max"]:
                raise ParamError(f"{name}: max {s['max']}")
        out[name] = value
    return out
