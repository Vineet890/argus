import json

from pydantic import BaseModel, Field, ValidationError

from packages.core.llm import DEFAULT_MODEL, LLMError, complete

FALLBACK_DROP = 0.10

SYSTEM_PROMPT = (
    "You are a financial risk analyst. "
    "Estimate the expected one-day percentage decline for the affected stocks based on the provided evidence. "
    "If the evidence is empty or irrelevant, judge the headline on its own merits. "
    'Reply with JSON only, no prose, no markdown: '
    '{"drop_fraction": 0.0-1.0, "reason": "short reason"}'
)


class SeverityJudgment(BaseModel):
    drop_fraction: float = Field(ge=0.0, le=1.0)
    reason: str
    source: str


def _extract_json(text: str) -> dict:
    cleaned = text.strip()
    if cleaned.startswith("```"):
        cleaned = cleaned.strip("`")
        if cleaned.lower().startswith("json"):
            cleaned = cleaned[4:]
    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start == -1 or end == -1:
        raise ValueError("no JSON object found in model reply")
    return json.loads(cleaned[start : end + 1])


def judge_severity(headline: str, evidence: list[str] | None = None) -> SeverityJudgment:
    if evidence:
        evidence_text = "\n\n".join(evidence)
        user_prompt = f"Headline: {headline}\n\nEvidence:\n{evidence_text}"
    else:
        user_prompt = headline

    try:
        raw = complete(prompt=user_prompt, system=SYSTEM_PROMPT)
        data = _extract_json(raw)
        return SeverityJudgment(
            drop_fraction=data["drop_fraction"],
            reason=data["reason"],
            source=f"llm:{DEFAULT_MODEL}",
            evidence_relevant=bool(data.get("evidence_relevant", True)),
        )
    except (LLMError, ValueError, KeyError, ValidationError) as exc:
        # FALLBACK: return default judgment, don't reference 'data'
        return SeverityJudgment(
            drop_fraction=FALLBACK_DROP,
            reason=f"model judgment unavailable: {type(exc).__name__}",
            source="fallback:default-v1",
        )