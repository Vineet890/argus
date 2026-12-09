from datetime import datetime

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from packages.core.events import MarketEvent
from packages.core.investigation import RiskReport, run_investigation
from packages.core.portfolio import Portfolio, Position
from packages.core.severity import judge_severity

router = APIRouter()


class InvestigationRequest(BaseModel):
    headline: str
    asset_class: str = "Equities"
    portfolio_name: str = "Demo Book"
    positions: list[dict] = Field(default_factory=list)


@router.post("/investigations", response_model=RiskReport)
def create_investigation(request: InvestigationRequest) -> RiskReport:
    try:
        event = MarketEvent(
            headline=request.headline,
            timestamp=datetime.now(),
            asset_class=request.asset_class,
            sentiment_score=0.0,
        )

        positions = [Position(**p) for p in request.positions]
        portfolio = Portfolio(name=request.portfolio_name, positions=positions)

        judgment = judge_severity(request.headline)
        return run_investigation(event, portfolio, judgment=judgment)

    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))