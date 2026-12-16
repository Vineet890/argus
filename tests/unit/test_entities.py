from packages.core.entities import resolve_entities


def test_resolves_company():
    assert resolve_entities("Apple faces sanctions") == ["AAPL"]


def test_macro_event_hits_all_tickers():
    assert resolve_entities("Fed raises rates sharply") == ["AAPL", "TSLA"]