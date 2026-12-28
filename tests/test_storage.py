"""Unit tests for SHA-256 UTR hashing and scoped demo reset."""

from __future__ import annotations

from datetime import datetime, timezone

from app.config import DEMO_UTR
from app.storage import InMemoryUTRStore, hash_utr

NOW = datetime(2026, 12, 28, 6, 0, tzinfo=timezone.utc)


def test_hash_utr_strips_spaces_and_hides_plain_value():
    h1 = hash_utr("612345678901")
    h2 = hash_utr(" 6123 4567 8901 ")
    assert h1 == h2
    assert len(h1) == 64
    assert "612345678901" not in h1


def test_in_memory_store_atomic_create_and_scoped_reset():
    store = InMemoryUTRStore()
    demo_hash = hash_utr(DEMO_UTR)
    other_hash = hash_utr("699988887777")

    created1, rec1 = store.record_used_atomic(demo_hash, 1600.0, NOW)
    assert created1 is True
    assert rec1.amount == 1600.0

    created2, rec2 = store.record_used_atomic(demo_hash, 1600.0, NOW)
    assert created2 is False
    assert rec2.first_used_at == rec1.first_used_at

    store.record_used_atomic(other_hash, 850.0, NOW)

    # Reset demo removes ONLY the demo UTR hash, never other records
    assert store.delete_demo_utr() is True
    assert store.get_used(demo_hash) is None
    assert store.get_used(other_hash) is not None
    assert store.delete_demo_utr() is False
