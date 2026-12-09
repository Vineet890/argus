import hashlib
import json
from pathlib import Path

from packages.core.llm import DEFAULT_MODEL
from packages.core.llm import complete as real_complete

CASSETTE_PATH = Path("data/cassettes.json")


def _key(system: str, prompt: str, model: str) -> str:
    raw = f"{model}|{system}|{prompt}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _load() -> dict:
    if CASSETTE_PATH.exists():
        return json.loads(CASSETTE_PATH.read_text(encoding="utf-8"))
    return {}


def _save(store: dict) -> None:
    CASSETTE_PATH.parent.mkdir(parents=True, exist_ok=True)
    CASSETTE_PATH.write_text(json.dumps(store, indent=2, sort_keys=True), encoding="utf-8")


def cassette_complete(
    prompt: str,
    system: str = "",
    model: str = DEFAULT_MODEL,
    temperature: float = 0.0,
) -> str:
    store = _load()
    key = _key(system, prompt, model)

    if key in store:
        return store[key]

    response = real_complete(
        prompt=prompt, system=system, model=model, temperature=temperature
    )
    store[key] = response
    _save(store)
    return response