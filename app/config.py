"""Application configuration loaded from environment variables."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parent.parent
load_dotenv(PROJECT_ROOT / ".env")

DEMO_UTR = "612345678901"
DEMO_UTRS = (DEMO_UTR, "636211445566")
DEMO_SMS_A = (
    "Rs.1600.00 credited to a/c XX0000 on 28-12-26 by UPI from "
    "demobuyer@demo. UPI Ref No 612345678901. - DEMO BANK"
)
DEMO_SMS_DEBIT = (
    "Rs.1600.00 debited from a/c XX0000 on 28-12-26 by UPI to "
    "demomerchant@demo. UPI Ref No 612345678901. - DEMO BANK"
)


@dataclass(frozen=True)
class Settings:
    gemini_api_key: str
    gemini_model: str
    storage_mode: str
    firestore_collection: str
    gcp_project: str | None
    max_upload_bytes: int
    max_sms_chars: int
    ela_jpeg_quality: int
    ela_gain: int
    enable_ela: bool
    port: int


def load_settings() -> Settings:
    """Read runtime settings fresh from environment variables."""
    api_key = os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY") or ""
    model = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite").strip() or "gemini-3.5-flash-lite"

    default_storage = (
        "firestore"
        if (os.getenv("K_SERVICE") or os.getenv("GOOGLE_CLOUD_PROJECT"))
        else "memory"
    )
    storage_mode = os.getenv("STORAGE_MODE", default_storage).strip().lower()
    if storage_mode not in {"firestore", "memory"}:
        storage_mode = default_storage

    return Settings(
        gemini_api_key=api_key.strip(),
        gemini_model=model,
        storage_mode=storage_mode,
        firestore_collection=os.getenv("FIRESTORE_COLLECTION", "used_payments").strip() or "used_payments",
        gcp_project=os.getenv("GOOGLE_CLOUD_PROJECT") or None,
        max_upload_bytes=int(os.getenv("MAX_UPLOAD_BYTES", str(10 * 1024 * 1024))),
        max_sms_chars=int(os.getenv("MAX_SMS_CHARS", "2000")),
        ela_jpeg_quality=int(os.getenv("ELA_JPEG_QUALITY", "90")),
        ela_gain=int(os.getenv("ELA_GAIN", "15")),
        enable_ela=os.getenv("ENABLE_ELA", "true").strip().lower() in {"1", "true", "yes"},
        port=int(os.getenv("PORT", "8080")),
    )
