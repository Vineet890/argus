"""Lazy CPU thread limits and serialized local ML inference guard."""

from __future__ import annotations

import os
import threading
from contextlib import contextmanager
from typing import Iterator

from packages.core.config import get_settings

# Single active local CPU inference task by default for 16 GB laptop stability.
_INFERENCE_SEMAPHORE = threading.Semaphore(1)
_RUNTIME_LOCK = threading.Lock()
_RUNTIME_CONFIGURED = False


def configure_ml_runtime() -> None:
    """Apply conservative thread limits before loading or invoking ML libraries."""
    global _RUNTIME_CONFIGURED
    with _RUNTIME_LOCK:
        if _RUNTIME_CONFIGURED:
            return
        cfg = get_settings()
        os.environ.setdefault("OMP_NUM_THREADS", str(cfg.omp_num_threads))
        os.environ.setdefault("MKL_NUM_THREADS", str(cfg.mkl_num_threads))
        os.environ.setdefault("OPENBLAS_NUM_THREADS", str(cfg.openblas_num_threads))
        os.environ.setdefault("TOKENIZERS_PARALLELISM", "false")
        try:
            import torch

            torch.set_num_threads(cfg.torch_num_threads)
            try:
                torch.set_num_interop_threads(cfg.torch_num_interop_threads)
            except RuntimeError:
                # PyTorch forbids changing interop threads after parallel work starts.
                pass
        except ImportError:
            pass
        _RUNTIME_CONFIGURED = True


@contextmanager
def ml_inference_slot(timeout: float = 30.0) -> Iterator[None]:
    """Serialize local embedding and reranking inference."""
    acquired = _INFERENCE_SEMAPHORE.acquire(timeout=timeout)
    if not acquired:
        raise TimeoutError("Timed out waiting for local ML inference slot")
    try:
        yield
    finally:
        _INFERENCE_SEMAPHORE.release()
