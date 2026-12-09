import pytest

from packages.core import severity
from packages.core.severity import judge_severity


def test_parses_clean_json(monkeypatch):
    monkeypatch.setattr(
        severity, "complete",
        lambda **kwargs: '{"drop_fraction": 0.25, "reason": "sanctions"}',
    )
    result = judge_severity("Apple sanctions")
    assert result.drop_fraction == pytest.approx(0.25)
    assert result.source.startswith("llm:")


def test_strips_markdown_fences(monkeypatch):
    fenced = '```json\n{"drop_fraction": 0.3, "reason": "x"}\n```'
    monkeypatch.setattr(severity, "complete", lambda **kwargs: fenced)
    assert judge_severity("x").drop_fraction == pytest.approx(0.3)


def test_out_of_range_falls_back(monkeypatch):
    monkeypatch.setattr(
        severity, "complete", lambda **kwargs: '{"drop_fraction": 5.0, "reason": "x"}'
    )
    assert judge_severity("x").source == "fallback:default-v1"


def test_llm_failure_falls_back(monkeypatch):
    def boom(**kwargs):
        raise severity.LLMError("429 rate limited")

    monkeypatch.setattr(severity, "complete", boom)
    assert judge_severity("x").source == "fallback:default-v1"