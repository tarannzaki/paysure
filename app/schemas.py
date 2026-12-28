"""Pydantic schemas for Gemini structured extraction and API responses."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class ScreenshotExtraction(BaseModel):
    """Structured fields extracted by Gemini from the uploaded UPI screenshot."""

    is_payment_screen: bool = Field(
        description="True only if the image shows a UPI or bank payment confirmation screen."
    )
    status: Literal["success", "pending", "failed", "unknown"] = Field(
        description="Payment status printed on the screen."
    )
    amount: float | None = Field(
        default=None,
        description="Numeric payment amount printed on the screen, without currency symbols or commas.",
    )
    utr: str | None = Field(
        default=None,
        description=(
            "Reference number labelled UPI transaction ID, UPI Ref No, UTR, or RRN. "
            "Exact text as printed, even if shorter or longer than 12 digits. Never an app order ID."
        ),
    )
    payee: str | None = Field(
        default=None,
        description="Recipient or shop name printed on the screen, if visible.",
    )
    date_time: str | None = Field(
        default=None,
        description="Date and time printed on the screen, exactly as shown.",
    )
    editing_signs: list[str] = Field(
        default_factory=list,
        description="Short sentences describing visible editing signs, or empty list if none.",
    )
    editing_confidence: Literal["none", "low", "high"] = Field(
        default="none",
        description="Confidence that the screenshot was edited: none, low, or high.",
    )


class SmsExtraction(BaseModel):
    """Structured fields extracted by Gemini from the optional pasted bank SMS."""

    is_credit: bool = Field(
        default=False,
        description="True ONLY if the SMS confirms incoming money credited/received. Debited is false.",
    )
    amount: float | None = Field(
        default=None,
        description="Numeric amount mentioned in the SMS, without currency symbols or commas.",
    )
    utr: str | None = Field(
        default=None,
        description="UPI reference / UTR / RRN printed in the SMS, kept as text.",
    )
    date_time: str | None = Field(
        default=None,
        description="Date or time mentioned in the SMS, if present.",
    )


class ExtractionResult(BaseModel):
    """Combined single-call structured output returned by Gemini."""

    screenshot: ScreenshotExtraction
    sms: SmsExtraction


VerdictColor = Literal["green", "amber", "red"]
VerdictCode = Literal[
    "MATCHED",
    "ALREADY_USED",
    "LIKELY_FAKE_UTR",
    "LIKELY_FAKE_AMOUNT",
    "LIKELY_FAKE_EDITED",
    "CANT_READ",
    "PAYMENT_INCOMPLETE",
    "NOT_CREDITED",
    "REUSE_CHECK_FAILED",
]


class VerdictInfo(BaseModel):
    color: VerdictColor
    code: VerdictCode
    title: str
    reason: str
    next_step: str


class ScreenshotComparison(BaseModel):
    is_payment_screen: bool
    status: Literal["success", "pending", "failed", "unknown"]
    amount: float | None = None
    amount_formatted: str | None = None
    utr: str | None = None
    payee: str | None = None
    date_time: str | None = None


class SmsComparison(BaseModel):
    provided: bool
    is_credit: bool
    amount: float | None = None
    amount_formatted: str | None = None
    utr: str | None = None
    date_time: str | None = None


class ComparisonData(BaseModel):
    screenshot: ScreenshotComparison
    sms: SmsComparison


class ForensicsData(BaseModel):
    ela_heatmap_data_uri: str | None = None
    ela_available: bool = False
    editing_confidence: Literal["none", "low", "high"] = "none"
    editing_signs: list[str] = Field(default_factory=list)


class ReuseData(BaseModel):
    checked: bool = False
    previously_used: bool = False
    first_used_at: str | None = None


class CheckMeta(BaseModel):
    model: str
    storage_mode: str
    elapsed_ms: int


class CheckResponse(BaseModel):
    verdict: VerdictInfo
    comparison: ComparisonData
    forensics: ForensicsData
    reuse: ReuseData
    meta: CheckMeta


class SampleItem(BaseModel):
    id: str
    label: str
    description: str
    image_url: str
    filename: str
    sms_text: str


class ResetDemoResponse(BaseModel):
    reset: bool
    removed_existing: bool
    demo_utr_masked: str
