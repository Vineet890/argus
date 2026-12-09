from packages.core.audit import GENESIS_HASH, AuditLog


def test_empty_log_verifies():
    assert AuditLog().verify() is True


def test_first_record_uses_genesis_hash():
    record = AuditLog().append({"action": "test"})
    assert record.sequence == 0
    assert record.prev_hash == GENESIS_HASH


def test_records_are_linked():
    log = AuditLog()
    first = log.append({"n": 1})
    second = log.append({"n": 2})
    assert second.prev_hash == first.record_hash
    assert log.verify() is True


def test_tampering_breaks_verification():
    log = AuditLog()
    log.append({"loss": 200.0})
    log.append({"loss": 50.0})
    log.records[0].payload["loss"] = 999.0
    assert log.verify() is False