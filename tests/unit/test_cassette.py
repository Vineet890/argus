from packages.core import cassette
from packages.core.llm import DEFAULT_MODEL


def test_cassette_replays_without_network(monkeypatch, tmp_path):
    calls = {"n": 0}

    def fake_complete(prompt, system="", model=DEFAULT_MODEL, temperature=0.0):
        calls["n"] += 1
        return '{"drop_fraction": 0.1, "reason": "x"}'

    monkeypatch.setattr(cassette, "real_complete", fake_complete)
    monkeypatch.setattr(cassette, "CASSETTE_PATH", tmp_path / "c.json")

    first = cassette.cassette_complete("hello")
    second = cassette.cassette_complete("hello")

    assert first == second
    assert calls["n"] == 1