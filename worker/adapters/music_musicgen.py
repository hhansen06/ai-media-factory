from __future__ import annotations

import random
from pathlib import Path

from .base import Adapter, Artifact, ProgressCb


class MusicGenAdapter(Adapter):
    FRAME_RATE = 50  # Tokens pro Sekunde Audio

    def load(self) -> None:
        import torch
        from transformers import AutoProcessor, MusicgenForConditionalGeneration

        self.processor = AutoProcessor.from_pretrained(self.cfg["repo"])
        self.model = MusicgenForConditionalGeneration.from_pretrained(self.cfg["repo"], torch_dtype=torch.float16).to("cuda")

    def unload(self) -> None:
        self.model = None
        self.processor = None

    def generate(self, params: dict, out_base: Path, progress: ProgressCb) -> Artifact:
        import numpy as np
        import torch
        from scipy.io import wavfile
        from transformers import LogitsProcessor, LogitsProcessorList

        seed = params["seed"] if params.get("seed") is not None else random.randint(0, 2**32 - 1)
        params["seed"] = seed
        torch.manual_seed(seed)
        total = params["duration"] * self.FRAME_RATE

        class Progress(LogitsProcessor):
            n = 0

            def __call__(self, input_ids, scores):
                Progress.n += 1
                if Progress.n % 25 == 0:
                    progress(min(0.95, Progress.n / total), f"Token {Progress.n}/{total}")  # wirft Cancelled
                return scores

        inputs = self.processor(text=[params["prompt"]], padding=True, return_tensors="pt").to("cuda")
        with torch.no_grad():
            audio = self.model.generate(
                **inputs, do_sample=True, guidance_scale=3.0, max_new_tokens=total,
                logits_processor=LogitsProcessorList([Progress()]),
            )
        rate = self.model.config.audio_encoder.sampling_rate
        path = out_base.with_suffix(".wav")
        wavfile.write(path, rate, audio[0, 0].float().cpu().numpy().astype(np.float32))
        return Artifact(path, "audio/wav")
