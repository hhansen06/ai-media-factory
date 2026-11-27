from __future__ import annotations

import random
from pathlib import Path

from .base import Adapter, Artifact, ProgressCb


class FluxAdapter(Adapter):
    def load(self) -> None:
        import torch
        from diffusers import FluxPipeline

        self.pipe = FluxPipeline.from_pretrained(self.cfg["repo"], torch_dtype=torch.bfloat16).to("cuda")

    def unload(self) -> None:
        self.pipe = None

    def generate(self, params: dict, out_base: Path, progress: ProgressCb) -> Artifact:
        import torch

        steps = params["steps"]
        seed = params["seed"] if params.get("seed") is not None else random.randint(0, 2**32 - 1)
        params["seed"] = seed

        def on_step(pipe, i, t, kwargs):
            progress((i + 1) / steps, f"Step {i + 1}/{steps}")  # wirft Cancelled
            return kwargs

        image = self.pipe(
            prompt=params["prompt"],
            width=params["width"],
            height=params["height"],
            num_inference_steps=steps,
            guidance_scale=0.0,  # schnell ist guidance-distilled
            max_sequence_length=256,
            generator=torch.Generator("cuda").manual_seed(seed),
            callback_on_step_end=on_step,
        ).images[0]
        path = out_base.with_suffix(".png")
        image.save(path)
        return Artifact(path, "image/png")
