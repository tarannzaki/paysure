"""Privacy-preserving hashed UTR reuse storage (Firestore + In-Memory)."""

from __future__ import annotations

import hashlib
import re
import threading
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Protocol

from app.config import DEMO_UTRS


class StorageUnavailableError(RuntimeError):
    """Raised when the backing UTR store cannot be reached or written safely."""


@dataclass(frozen=True)
class UsedPaymentRecord:
    utr_hash: str
    amount: float
    first_used_at: datetime


def normalize_utr_for_hash(utr: str) -> str:
    """Strip whitespace from a UTR before hashing."""
    return re.sub(r"\s+", "", utr).strip()


def hash_utr(utr: str) -> str:
    """Return hex SHA-256 digest of the normalized UTR. Never stores plain UTR."""
    normalized = normalize_utr_for_hash(utr)
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


class UTRStore(Protocol):
    """Abstract storage interface for hashed used-payment records."""

    @property
    def mode_name(self) -> str: ...

    def get_used(self, utr_hash: str) -> UsedPaymentRecord | None: ...

    def record_used_atomic(
        self,
        utr_hash: str,
        amount: float,
        checked_at: datetime,
    ) -> tuple[bool, UsedPaymentRecord]:
        """Atomically record a UTR hash if unused.

        Returns (True, new_record) if created, or (False, existing_record) if it already existed.
        """
        ...

    def delete_demo_utr(self) -> bool:
        """Delete ONLY the hashed entry for the fixed demo UTR (612345678901)."""
        ...


class InMemoryUTRStore:
    """Thread-safe in-memory UTR store for local dev, unit tests, and emergency fallback."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._records: dict[str, UsedPaymentRecord] = {}

    @property
    def mode_name(self) -> str:
        return "memory"

    def get_used(self, utr_hash: str) -> UsedPaymentRecord | None:
        with self._lock:
            return self._records.get(utr_hash)

    def record_used_atomic(
        self,
        utr_hash: str,
        amount: float,
        checked_at: datetime,
    ) -> tuple[bool, UsedPaymentRecord]:
        checked_utc = checked_at.astimezone(timezone.utc)
        with self._lock:
            existing = self._records.get(utr_hash)
            if existing is not None:
                return False, existing
            record = UsedPaymentRecord(
                utr_hash=utr_hash,
                amount=amount,
                first_used_at=checked_utc,
            )
            self._records[utr_hash] = record
            return True, record

    def delete_demo_utr(self) -> bool:
        removed = False
        with self._lock:
            for demo_utr in DEMO_UTRS:
                if self._records.pop(hash_utr(demo_utr), None) is not None:
                    removed = True
        return removed


class FirestoreUTRStore:
    """Cloud Firestore UTR store backed by collection `used_payments`."""

    def __init__(
        self,
        collection_name: str = "used_payments",
        project: str | None = None,
    ) -> None:
        self._collection_name = collection_name
        self._project = project
        self._client = None
        self._init_lock = threading.Lock()

    @property
    def mode_name(self) -> str:
        return "firestore"

    def _get_client(self):
        if self._client is not None:
            return self._client
        with self._init_lock:
            if self._client is None:
                try:
                    from google.cloud import firestore  # type: ignore

                    self._client = (
                        firestore.Client(project=self._project)
                        if self._project
                        else firestore.Client()
                    )
                except Exception as exc:  # pragma: no cover - depends on GCP env
                    raise StorageUnavailableError(
                        f"Could not initialize Firestore client: {exc}"
                    ) from exc
            return self._client

    @staticmethod
    def _parse_timestamp(value: object) -> datetime:
        if isinstance(value, datetime):
            return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
        if isinstance(value, str):
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
            return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)
        return datetime.now(timezone.utc)

    def get_used(self, utr_hash: str) -> UsedPaymentRecord | None:
        try:
            client = self._get_client()
            doc = client.collection(self._collection_name).document(utr_hash).get()
            if not doc.exists:
                return None
            data = doc.to_dict() or {}
            return UsedPaymentRecord(
                utr_hash=utr_hash,
                amount=float(data.get("amount", 0.0)),
                first_used_at=self._parse_timestamp(data.get("first_used_at")),
            )
        except StorageUnavailableError:
            raise
        except Exception as exc:  # pragma: no cover
            raise StorageUnavailableError(f"Firestore read failed: {exc}") from exc

    def record_used_atomic(
        self,
        utr_hash: str,
        amount: float,
        checked_at: datetime,
    ) -> tuple[bool, UsedPaymentRecord]:
        checked_utc = checked_at.astimezone(timezone.utc)
        try:
            from google.api_core.exceptions import AlreadyExists  # type: ignore

            client = self._get_client()
            doc_ref = client.collection(self._collection_name).document(utr_hash)
            try:
                doc_ref.create(
                    {
                        "amount": float(amount),
                        "first_used_at": checked_utc.isoformat(),
                    }
                )
                return True, UsedPaymentRecord(
                    utr_hash=utr_hash,
                    amount=float(amount),
                    first_used_at=checked_utc,
                )
            except AlreadyExists:
                existing = self.get_used(utr_hash)
                if existing is None:
                    existing = UsedPaymentRecord(
                        utr_hash=utr_hash,
                        amount=float(amount),
                        first_used_at=checked_utc,
                    )
                return False, existing
        except StorageUnavailableError:
            raise
        except Exception as exc:  # pragma: no cover
            raise StorageUnavailableError(f"Firestore write failed: {exc}") from exc

    def delete_demo_utr(self) -> bool:
        try:
            client = self._get_client()
            removed = False
            for demo_utr in DEMO_UTRS:
                doc_ref = client.collection(self._collection_name).document(hash_utr(demo_utr))
                if doc_ref.get().exists:
                    doc_ref.delete()
                    removed = True
            return removed
        except StorageUnavailableError:
            raise
        except Exception as exc:  # pragma: no cover
            raise StorageUnavailableError(f"Firestore delete failed: {exc}") from exc


def build_store(
    mode: str,
    collection_name: str = "used_payments",
    project: str | None = None,
) -> UTRStore:
    if mode == "firestore":
        return FirestoreUTRStore(collection_name=collection_name, project=project)
    return InMemoryUTRStore()
