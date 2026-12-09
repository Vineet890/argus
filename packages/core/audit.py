import hashlib
import json
from typing import Any

from pydantic import BaseModel

GENESIS_HASH = "0" * 64


def canonical_json(data: Any) -> str:
    return json.dumps(data, sort_keys=True, separators=(",", ":"), default=str)


def fingerprint(data: Any) -> str:
    return hashlib.sha256(canonical_json(data).encode("utf-8")).hexdigest()


class AuditRecord(BaseModel):
    sequence: int
    payload: dict
    prev_hash: str
    record_hash: str


class AuditLog:
    def __init__(self) -> None:
        self._records: list[AuditRecord] = []

    @property
    def records(self) -> list[AuditRecord]:
        return list(self._records)

    def append(self, payload: dict) -> AuditRecord:
        prev_hash = self._records[-1].record_hash if self._records else GENESIS_HASH
        body = {
            "sequence": len(self._records),
            "payload": payload,
            "prev_hash": prev_hash,
        }
        record = AuditRecord(**body, record_hash=fingerprint(body))
        self._records.append(record)
        return record

    def verify(self) -> bool:
        prev_hash = GENESIS_HASH
        for index, record in enumerate(self._records):
            body = {
                "sequence": record.sequence,
                "payload": record.payload,
                "prev_hash": record.prev_hash,
            }
            if record.sequence != index:
                return False
            if record.prev_hash != prev_hash:
                return False
            if fingerprint(body) != record.record_hash:
                return False
            prev_hash = record.record_hash
        return True