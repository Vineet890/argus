import os
import re
from datetime import datetime, timezone

import httpx
from bs4 import BeautifulSoup
from dotenv import load_dotenv

from packages.core.ingest import ingest_text
from packages.db.repository import stats

load_dotenv()

ITEM_START = re.compile(r"item\s*1a[\.\s]*risk\s+factors", re.IGNORECASE)
ITEM_END = re.compile(r"item\s*1b[\.\s]|item\s*2[\.\s]", re.IGNORECASE)

COMPANIES = {"AAPL": "320193", "TSLA": "1318605"}


def _user_agent() -> str:
    agent = os.getenv("SEC_USER_AGENT")
    if not agent:
        raise RuntimeError("SEC_USER_AGENT is missing. Add it to .env with a contact email.")
    return agent


def fetch_latest_10k(cik: str) -> dict:
    padded = cik.zfill(10)
    headers = {"User-Agent": _user_agent()}

    with httpx.Client(headers=headers, timeout=60.0, follow_redirects=True) as client:
        meta = client.get(f"https://data.sec.gov/submissions/CIK{padded}.json").json()
        recent = meta["filings"]["recent"]

        for form, accession, primary, date in zip(
            recent["form"],
            recent["accessionNumber"],
            recent["primaryDocument"],
            recent["filingDate"],
        ):
            if form != "10-K":
                continue
            url = (
                f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/"
                f"{accession.replace('-', '')}/{primary}"
            )
            html = client.get(url).text
            return {
                "accession": accession,
                "filing_date": date,
                "url": url,
                "company": meta.get("name", ""),
                "html": html,
            }

    raise LookupError(f"No 10-K found for CIK {cik}")


def extract_risk_factors(html: str) -> str:
    soup = BeautifulSoup(html, "html.parser")
    for tag in soup(["script", "style"]):
        tag.decompose()

    text = soup.get_text(separator="\n")
    text = re.sub(r"[ \t\u00a0]+", " ", text)

    best = ""
    for match in ITEM_START.finditer(text):
        end_match = ITEM_END.search(text, match.end())
        end = end_match.start() if end_match else len(text)
        candidate = text[match.end() : end].strip()
        if len(candidate) > len(best):
            best = candidate
    return best


def to_document(body: str) -> str:
    lines = [line.strip() for line in body.splitlines() if len(line.strip()) >= 40]
    return "# Item 1A. Risk Factors\n\n" + "\n\n".join(lines)


if __name__ == "__main__":
    for ticker, cik in COMPANIES.items():
        filing = fetch_latest_10k(cik)
        body = extract_risk_factors(filing["html"])

        if not body:
            print(f"{ticker}: no Item 1A found, skipped")
            continue

        result = ingest_text(
            source_id=f"sec:{filing['accession']}",
            title=f"{filing['company']} 10-K {filing['filing_date']} - Item 1A",
            source_type="sec_10k",
            raw_text=to_document(body),
            url=filing["url"],
            published_at=datetime.fromisoformat(filing["filing_date"]).replace(
                tzinfo=timezone.utc
            ),
            metadata={"ticker": ticker, "form": "10-K", "accession": filing["accession"]},
        )
        print(ticker, result)

    print(stats())