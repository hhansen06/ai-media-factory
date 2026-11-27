from __future__ import annotations

import random
from pathlib import Path

from .base import Adapter, Artifact, ProgressCb


class LTXAdapter(Adapter):
    def load(self) -> None:
        import torch
        from diffusers import LTXPipeline

        self.pipe = LTXPipeline.from_pretrained(self.cfg["repo"], torch_dtype=torch.bfloat16).to("cuda")

    def unload(self) -> None:
        self.pipe = None

    def generate(self, params: dict, out_base: Path, progress: ProgressCb) -> Artifact:
        import torch
        from diffusers.utils import export_to_video

        steps = params["steps"]
        seed = params["seed"] if params.get("seed") is not None else random.randint(0, 2**32 - 1)
        params["seed"] = seed

        def on_step(pipe, i, t, kwargs):
            progress(0.95 * (i + 1) / steps, f"Step {i + 1}/{steps}")
            return kwargs

        frames = self.pipe(
            prompt=params["prompt"],
            negative_prompt=params.get("negative_prompt"),
            width=params["width"],
            height=params["height"],
            num_frames=params["num_frames"],
            num_inference_steps=steps,
            generator=torch.Generator("cuda").manual_seed(seed),
            callback_on_step_end=on_step,
        ).frames[0]
        progress(0.97, "Encodiere MP4")
        path = out_base.with_suffix(".mp4")
        export_to_video(frames, str(path), fps=params["fps"])
        return Artifact(path, "video/mp4")
