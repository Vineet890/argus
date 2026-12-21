"""SEC EDGAR 10-K provider with fair-access throttling, SSRF guard, and size caps."""

from __future__ import annotations

import hashlib
import json
import os
import re
import threading
import time
from datetime import datetime, timezone

import httpx
from bs4 import BeautifulSoup
from dotenv import load_dotenv

from packages.core.contracts import utc_now
from packages.core.ingest import ingest_text
from packages.core.net_security import fetch_allowlisted_bytes
from packages.db.repository import stats

load_dotenv()

SEC_ALLOWED_HOSTS = frozenset({"data.sec.gov", "www.sec.gov"})
ITEM_START = re.compile(r"item\s*1a[\.\s]*risk\s+factors", re.IGNORECASE)
ITEM_END = re.compile(r"item\s*1b[\.\s]|item\s*2[\.\s]", re.IGNORECASE)
COMPANIES = {"AAPL": "320193", "TSLA": "1318605"}

_MAX_META_BYTES = 2 * 1024 * 1024
_MAX_FILING_BYTES = 20 * 1024 * 1024
_MIN_REQUEST_INTERVAL_S = 0.25  # <= 4 req/s, well below SEC 10 req/s fair-access limit
_RATE_LOCK = threading.Lock()
_LAST_REQUEST_TS = 0.0


def _throttle_sec_request() -> None:
    global _LAST_REQUEST_TS
    with _RATE_LOCK:
        now = time.monotonic()
        wait = _MIN_REQUEST_INTERVAL_S - (now - _LAST_REQUEST_TS)
        if wait > 0:
            time.sleep(wait)
        _LAST_REQUEST_TS = time.monotonic()


def _user_agent() -> str:
    agent = os.getenv("SEC_USER_AGENT", "").strip()
    if not agent or "@" not in agent:
        raise RuntimeError(
            "SEC_USER_AGENT with a valid contact email is missing. Add it to .env."
        )
    return agent


def _sec_get(url: str, *, headers: dict[str, str], max_bytes: int, retries: int = 2) -> bytes:
    last_exc: Exception | None = None
    for attempt in range(retries + 1):
        _throttle_sec_request()
        try:
            raw, _, _ = fetch_allowlisted_bytes(
                url,
                allowed_hosts=SEC_ALLOWED_HOSTS,
                headers=headers,
                timeout_seconds=45.0,
                max_bytes=max_bytes,
                max_redirects=3,
            )
            return raw
        except httpx.HTTPStatusError as exc:
            last_exc = exc
            if exc.response.status_code in {429, 500, 502, 503, 504} and attempt < retries:
                time.sleep(0.5 * (2**attempt))
                continue
            raise
    raise RuntimeError(f"SEC request failed after retries: {last_exc}")


class SecEdgarProvider:
    def fetch_latest_10k(self, cik: str) -> dict:
        if not cik.isdigit():
            raise ValueError("CIK must contain digits only")
        padded = cik.zfill(10)
        headers = {"User-Agent": _user_agent()}

        meta_bytes = _sec_get(
            f"https://data.sec.gov/submissions/CIK{padded}.json",
            headers=headers,
            max_bytes=_MAX_META_BYTES,
        )
        meta = json.loads(meta_bytes.decode("utf-8"))
        recent = meta["filings"]["recent"]

        for form, accession, primary, date in zip(
            recent["form"],
            recent["accessionNumber"],
            recent["primaryDocument"],
            recent["filingDate"],
        ):
            if form != "10-K":
                continue
            safe_accession = accession.replace("-", "")
            if not re.fullmatch(r"[0-9]+", safe_accession):
                raise ValueError("Unexpected SEC accession format")
            if "/" in primary or ".." in primary or "\\" in primary:
                raise ValueError("Unexpected SEC primary document filename")
            url = (
                f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/"
                f"{safe_accession}/{primary}"
            )
            html_bytes = _sec_get(url, headers=headers, max_bytes=_MAX_FILING_BYTES)
            return {
                "accession": accession,
                "filing_date": date,
                "retrieved_at": utc_now().isoformat(),
                "url": url,
                "company": meta.get("name", ""),
                "raw_html_hash": hashlib.sha256(html_bytes).hexdigest(),
                "html": html_bytes.decode("utf-8", errors="replace"),
            }

        raise LookupError(f"No 10-K found for CIK {cik}")


def fetch_latest_10k(cik: str) -> dict:
    return SecEdgarProvider().fetch_latest_10k(cik)


def extract_risk_factors(html: str) -> str:
    soup = BeautifulSoup(html, "html.parser")
    for tag in soup(["script", "style", "noscript"]):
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
    provider = SecEdgarProvider()
    for ticker, cik in COMPANIES.items():
        filing = provider.fetch_latest_10k(cik)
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
            metadata={
                "ticker": ticker,
                "form": "10-K",
                "accession": filing["accession"],
                "retrieved_at": filing["retrieved_at"],
                "raw_html_hash": filing["raw_html_hash"],
            },
            raw_content_hash=filing["raw_html_hash"],
        )
        print(ticker, result)

    print(stats())
