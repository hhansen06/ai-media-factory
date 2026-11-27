"""Platzhalter-Adapter fuer Dev/Tests ohne GPU. Erzeugt kleine, echte Dateien."""
from __future__ import annotations

import math
import random
import struct
import time
import wave
from pathlib import Path

from PIL import Image, ImageDraw

from .base import Adapter, Artifact, ProgressCb

STEPS = 8
STEP_DELAY = 0.25


def _tick(progress: ProgressCb, label: str) -> None:
    for i in range(STEPS):
        time.sleep(STEP_DELAY)
        progress((i + 1) / STEPS, f"{label} {i + 1}/{STEPS}")


def _frame(w: int, h: int, text: str, shift: int = 0) -> Image.Image:
    img = Image.new("RGB", (w, h))
    px = img.load()
    for y in range(h):
        for x in range(w):
            px[x, y] = ((x + shift) * 255 // w % 256, y * 255 // h, (x + y) * 255 // (w + h))
    ImageDraw.Draw(img).text((10, 10), text[:80], fill="white")
    return img


class FakeAdapter(Adapter):
    def load(self) -> None:
        time.sleep(0.5)

    def generate(self, params: dict, out_base: Path, progress: ProgressCb) -> Artifact:
        t = self.cfg["type"]
        _tick(progress, f"fake-{t}")
        if t == "image":
            path = out_base.with_suffix(".png")
            _frame(min(params["width"], 512), min(params["height"], 512), params["prompt"]).save(path)
            return Artifact(path, "image/png")
        if t == "video":
            # Dev-Platzhalter: animiertes GIF statt MP4 (kein ffmpeg im Slim-Image)
            path = out_base.with_suffix(".gif")
            frames = [_frame(256, 160, params["prompt"], s * 20) for s in range(12)]
            frames[0].save(path, save_all=True, append_images=frames[1:], duration=80, loop=0)
            return Artifact(path, "image/gif")
        # tts / music: Sinuston
        path = out_base.with_suffix(".wav")
        secs = params.get("duration", 2) if t == "music" else 2
        freq = 220 + random.randint(0, 440)
        with wave.open(str(path), "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(16000)
            w.writeframes(
                b"".join(struct.pack("<h", int(8000 * math.sin(2 * math.pi * freq * i / 16000))) for i in range(16000 * secs))
            )
        return Artifact(path, "audio/wav")
