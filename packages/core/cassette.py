"""Deterministic record/replay cassette cache for LLM responses."""

from __future__ import annotations

import hashlib
import json
import os
import tempfile
from pathlib import Path

from packages.core.config import CASSETTE_PATH as DEFAULT_CASSETTE_PATH
from packages.core.llm import DEFAULT_MODEL
from packages.core.llm import complete as real_complete

CASSETTE_PATH: Path = DEFAULT_CASSETTE_PATH


class CassetteMissError(KeyError):
    """Raised in replay_only mode when no recorded response matches the request."""


def _key(
    system: str,
    prompt: str,
    model: str,
    temperature: float = 0.0,
    provider: str = "groq",
    prompt_version: str = "severity-v1.0",
) -> str:
    raw = f"{provider}|{model}|{temperature}|{prompt_version}|{system}|{prompt}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _load() -> dict[str, str]:
    if CASSETTE_PATH.exists():
        return json.loads(CASSETTE_PATH.read_text(encoding="utf-8"))
    return {}


def _save(store: dict[str, str]) -> None:
    CASSETTE_PATH.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(
        dir=str(CASSETTE_PATH.parent), prefix=".cassettes-", suffix=".tmp"
    )
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(json.dumps(store, indent=2, sort_keys=True))
        os.replace(tmp_name, CASSETTE_PATH)
    except Exception:
        if os.path.exists(tmp_name):
            os.unlink(tmp_name)
        raise


def cassette_key_for(
    prompt: str,
    system: str = "",
    model: str = DEFAULT_MODEL,
    temperature: float = 0.0,
    provider: str = "groq",
    prompt_version: str = "severity-v1.0",
) -> str:
    return _key(
        system=system,
        prompt=prompt,
        model=model,
        temperature=temperature,
        provider=provider,
        prompt_version=prompt_version,
    )


def record_cassette_entry(key: str, response: str) -> None:
    store = _load()
    store[key] = response
    _save(store)


def cassette_complete(
    prompt: str,
    system: str = "",
    model: str = DEFAULT_MODEL,
    temperature: float = 0.0,
    *,
    provider: str = "groq",
    prompt_version: str = "severity-v1.0",
    replay_only: bool = False,
) -> str:
    store = _load()
    key = _key(
        system=system,
        prompt=prompt,
        model=model,
        temperature=temperature,
        provider=provider,
        prompt_version=prompt_version,
    )

    if key in store:
        return store[key]

    if replay_only:
        raise CassetteMissError(f"No cassette entry found for key {key[:12]}...")

    response = real_complete(
        prompt=prompt, system=system, model=model, temperature=temperature
    )
    store[key] = response
    _save(store)
    return response
