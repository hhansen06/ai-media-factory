from __future__ import annotations

from pathlib import Path

from .base import Adapter, Artifact, ProgressCb


class KokoroAdapter(Adapter):
    SAMPLE_RATE = 24000

    def load(self) -> None:
        from kokoro import KPipeline

        # lang_code wird aus der Stimme abgeleitet (a=US, b=UK); Pipelines werden lazy erzeugt
        self.pipes: dict[str, KPipeline] = {}
        self._KPipeline = KPipeline

    def unload(self) -> None:
        self.pipes = {}

    def generate(self, params: dict, out_base: Path, progress: ProgressCb) -> Artifact:
        import numpy as np
        import soundfile as sf

        voice = params["voice"]
        lang = voice[0]
        if lang not in self.pipes:
            self.pipes[lang] = self._KPipeline(lang_code=lang, repo_id=self.cfg["repo"])
        chunks = []
        progress(0.05, "Synthese")
        for i, (_, _, audio) in enumerate(self.pipes[lang](params["text"], voice=voice, speed=params["speed"])):
            chunks.append(audio.cpu().numpy() if hasattr(audio, "cpu") else np.asarray(audio))
            progress(min(0.9, 0.05 + 0.1 * (i + 1)), f"Segment {i + 1}")
        path = out_base.with_suffix(".wav")
        sf.write(path, np.concatenate(chunks), self.SAMPLE_RATE)
        return Artifact(path, "audio/wav")
