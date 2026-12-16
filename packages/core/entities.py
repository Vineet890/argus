def resolve_entities(headline: str) -> list[str]:
    mapping = {
        "apple": ["AAPL"],
        "tesla": ["TSLA"],
        "fed": ["AAPL", "TSLA"],
    }
    headline_lower = headline.lower()
    affected = set()
    for keyword, tickers in mapping.items():
        if keyword in headline_lower:
            affected.update(tickers)
    return sorted(list(affected))