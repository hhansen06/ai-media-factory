"""Haelt geladene Modelle im Unified Memory und verdraengt per LRU, wenn das Budget nicht reicht."""
from __future__ import annotations

import gc
import logging
import os
from collections import OrderedDict

from worker.adapters import build_adapter
from worker.adapters.base import Adapter

log = logging.getLogger("model_manager")


class ModelManager:
    def __init__(self, budget_gb: float | None = None):
        self.budget = budget_gb if budget_gb is not None else float(os.environ.get("MEMORY_BUDGET_GB", "100"))
        self.loaded: OrderedDict[str, tuple[Adapter, float]] = OrderedDict()

    def _used(self) -> float:
        return sum(gb for _, gb in self.loaded.values())

    def _evict(self, model_id: str) -> None:
        adapter, _ = self.loaded.pop(model_id)
        log.info("unload %s", model_id)
        adapter.unload()
        del adapter
        gc.collect()
        try:
            import torch

            if torch.cuda.is_available():
                torch.cuda.empty_cache()
        except ImportError:
            pass

    def get(self, cfg: dict) -> Adapter:
        mid = cfg["id"]
        if mid in self.loaded:
            self.loaded.move_to_end(mid)
            return self.loaded[mid][0]

        need = float(cfg.get("gpu_mem_gb", 10))
        while self.loaded and self._used() + need > self.budget:
            self._evict(next(iter(self.loaded)))  # aeltester zuerst

        log.info("load %s (%.0f GB, belegt %.0f/%.0f GB)", mid, need, self._used(), self.budget)
        adapter = build_adapter(cfg)
        adapter.load()
        self.loaded[mid] = (adapter, need)
        return adapter
