from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from pathlib import Path
from typing import Callable


class Cancelled(Exception):
    """Wird aus dem Progress-Callback geworfen, wenn der Nutzer abbricht."""


# progress(fraction 0..1, message) – wirft Cancelled bei Abbruch
ProgressCb = Callable[[float, str], None]


@dataclass
class Artifact:
    path: Path
    mime: str


class Adapter(ABC):
    def __init__(self, model_cfg: dict):
        self.cfg = model_cfg

    @abstractmethod
    def load(self) -> None: ...

    def unload(self) -> None:
        """Referenzen loslassen; ModelManager raeumt danach den CUDA-Cache."""

    @abstractmethod
    def generate(self, params: dict, out_base: Path, progress: ProgressCb) -> Artifact:
        """Schreibt das Ergebnis nach out_base + Endung und gibt Artifact zurueck."""
