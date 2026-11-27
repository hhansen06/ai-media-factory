"""Adapter-Registry. Neue Modelle: Klasse schreiben, hier eintragen, in models.yaml referenzieren."""
from __future__ import annotations

import importlib
import os

from .base import Adapter

REGISTRY = {
    "image_flux": "worker.adapters.image_flux:FluxAdapter",
    "video_ltx": "worker.adapters.video_ltx:LTXAdapter",
    "tts_kokoro": "worker.adapters.tts_kokoro:KokoroAdapter",
    "music_musicgen": "worker.adapters.music_musicgen:MusicGenAdapter",
}


def build_adapter(model_cfg: dict) -> Adapter:
    if os.environ.get("ADAPTER_MODE", "real") == "fake":
        from .fake import FakeAdapter

        return FakeAdapter(model_cfg)
    mod, cls = REGISTRY[model_cfg["adapter"]].split(":")
    return getattr(importlib.import_module(mod), cls)(model_cfg)
