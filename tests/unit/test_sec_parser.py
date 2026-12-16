from packages.data.sec_edgar import extract_risk_factors

HTML = """
<html><body>
<p>Item 1A. Risk Factors ......... 12</p>
<p>Item 1B. Unresolved Staff Comments ......... 30</p>
<h1>Item 1A. Risk Factors</h1>
<p>The Company faces significant supply chain concentration risk in Asia.</p>
<p>Sanctions or embargoes could materially adversely affect manufacturing.</p>
<h1>Item 1B. Unresolved Staff Comments</h1>
<p>None.</p>
</body></html>
"""


def test_extracts_body_not_table_of_contents():
    text = extract_risk_factors(HTML)
    assert "supply chain concentration" in text
    assert "None." not in text


def test_returns_empty_when_section_absent():
    assert extract_risk_factors("<html><body><p>Hello</p></body></html>") == ""