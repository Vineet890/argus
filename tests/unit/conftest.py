"""Unit-suite fixtures: keep tests deterministic regardless of local services.

The notifications store caches through Redis when available; unit tests
assert on fake connections and must never observe a cache hit.
"""

from __future__ import annotations

import pytest

from packages.db import notifications as notif


@pytest.fixture(autouse=True)
def _disable_notification_cache(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(notif.cache, "enabled", False)
