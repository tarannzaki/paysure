"""Pure deterministic verdict engine for PaySure.

Gemini extracts structured facts; this module enforces strict, testable rules
and guarantees a screenshot can NEVER turn GREEN without a matching unused
credit SMS verified against persistent storage.
"""

from __future__ import annotations

import math
import re
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

from app.schemas import ExtractionResult, ReuseData, VerdictInfo
from app.storage import StorageUnavailableError, UTRStore, hash_utr

IST = timezone(timedelta(hours=5, minutes=30))
_UTR_12_DIGITS_RE = re.compile(r"^\d{12}$")
_DEBIT_WORDS_RE = re.compile(r"\b(debited|withdrawn|spent|paid\s+to|sent\s+to|dr\.?\s+from)\b", re.IGNORECASE)
_CREDIT_WORDS_RE = re.compile(r"\b(credited|received|deposited|cr\.?\s+to)\b", re.IGNORECASE)


def _sms_grounding_allows_credit(raw_sms: str | None, sms_utr: str | None) -> tuple[bool, bool]:
    """Deterministic defense against LLM misreads or cross-modal prompt injection.

    Returns (credit_wording_ok, utr_present_in_raw_sms).
    When raw_sms is omitted (legacy callers), trusts structured extraction.
    """
    if raw_sms is None:
        return True, True
    stripped = raw_sms.strip()
    if not stripped:
        return False, False
    has_debit = bool(_DEBIT_WORDS_RE.search(stripped))
    has_credit = bool(_CREDIT_WORDS_RE.search(stripped))
    credit_wording_ok = not (has_debit and not has_credit)
    if sms_utr is None:
        return credit_wording_ok, False
    compact_sms = re.sub(r"[\s\-]+", "", stripped)
    utr_present = sms_utr in compact_sms
    return credit_wording_ok, utr_present


def clean_utr(raw: str | None) -> str | None:
    """Strip all whitespace from a UTR string; return None if empty."""
    if raw is None:
        return None
    cleaned = re.sub(r"\s+", "", str(raw)).strip()
    return cleaned or None


def is_valid_utr(cleaned_utr: str | None) -> bool:
    """True iff cleaned_utr is strictly a 12-digit numeric NPCI UPI reference."""
    return bool(cleaned_utr and _UTR_12_DIGITS_RE.fullmatch(cleaned_utr))


def to_paise(amount: float | int | str | None) -> int | None:
    """Normalize a numeric rupee amount to integer paise using Decimal."""
    if amount is None:
        return None
    if isinstance(amount, bool):
        return None
    if isinstance(amount, float) and (math.isnan(amount) or math.isinf(amount)):
        return None
    try:
        dec = Decimal(str(amount).replace(",", "").strip())
    except InvalidOperation:
        return None
    if dec <= 0:
        return None
    paise = int((dec * Decimal("100")).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
    return paise if paise > 0 else None


def format_inr(amount_paise: int | None) -> str | None:
    """Format integer paise in Indian rupee grouping (e.g. ₹1,600 or ₹1,00,000.50)."""
    if amount_paise is None:
        return None
    rupees, paise = divmod(abs(amount_paise), 100)
    rupee_str = str(rupees)
    if len(rupee_str) > 3:
        last_three = rupee_str[-3:]
        rest = rupee_str[:-3]
        groups: list[str] = []
        while len(rest) > 2:
            groups.append(rest[-2:])
            rest = rest[:-2]
        if rest:
            groups.append(rest)
        rupee_formatted = ",".join(reversed(groups)) + "," + last_three
    else:
        rupee_formatted = rupee_str

    sign = "-" if amount_paise < 0 else ""
    if paise:
        return f"{sign}₹{rupee_formatted}.{paise:02d}"
    return f"{sign}₹{rupee_formatted}"


def format_timestamp_ist(dt: datetime) -> str:
    """Format a UTC/aware datetime into a readable IST timestamp for Indian shopkeepers."""
    ist_dt = dt.astimezone(IST)
    day = ist_dt.day
    hour_12 = ist_dt.strftime("%I").lstrip("0") or "12"
    return f"{day} {ist_dt.strftime('%b %Y')}, {hour_12}:{ist_dt.strftime('%M %p')} IST"


def evaluate_verdict(
    extraction: ExtractionResult,
    sms_provided: bool,
    store: UTRStore,
    now: datetime | None = None,
    raw_sms_text: str | None = None,
) -> tuple[VerdictInfo, ReuseData]:
    """Apply PaySure's ordered verdict rules deterministically.

    Rule order (stops at first matching rule):
      1. Not a payment screen OR both amount and UTR missing -> AMBER ("Can't read this")
      2. Status is pending or failed -> AMBER ("Payment not completed")
      3. Screenshot has a UTR that is not exactly 12 digits -> RED ("Likely fake")
      4. SMS is a credit with same UTR but different amount -> RED ("Likely fake")
      5. Valid 12-digit UTR hash already in used_payments -> RED ("Already used")
      6. SMS is a credit and both 12-digit UTR and amount match -> GREEN ("Matched")
         (or AMBER "Couldn't check for reuse" if storage is unreachable — fail-closed!)
      7. editing_confidence is "high" -> RED ("Likely fake")
      8. Fallback -> AMBER ("Not credited yet")
    """
    now_utc = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    scr = extraction.screenshot
    sms = extraction.sms

    scr_utr = clean_utr(scr.utr)
    scr_paise = to_paise(scr.amount)

    sms_utr = clean_utr(sms.utr) if sms_provided else None
    sms_paise = to_paise(sms.amount) if sms_provided else None
    credit_wording_ok, utr_in_raw_sms = _sms_grounding_allows_credit(raw_sms_text, sms_utr)
    if sms_provided and raw_sms_text is not None and not utr_in_raw_sms:
        sms_utr = None
    sms_is_credit = bool(sms_provided and sms.is_credit and credit_wording_ok)

    reuse = ReuseData(checked=False, previously_used=False, first_used_at=None)

    # Rule 1: Not a payment screen, or both amount and UTR are missing.
    if not scr.is_payment_screen or (scr_paise is None and scr_utr is None):
        return (
            VerdictInfo(
                color="amber",
                code="CANT_READ",
                title="Can't read this",
                reason="This doesn't look like a clear UPI payment screen with an amount or reference number.",
                next_step="Ask the buyer for a clearer screenshot of the full payment screen.",
            ),
            reuse,
        )

    # Rule 2: Payment status is pending or failed.
    if scr.status in ("pending", "failed"):
        return (
            VerdictInfo(
                color="amber",
                code="PAYMENT_INCOMPLETE",
                title="Payment not completed",
                reason=f"The screenshot shows the payment status as {scr.status}, not successful.",
                next_step="Hold the goods until the payment succeeds and your own bank alert arrives.",
            ),
            reuse,
        )

    # Rule 3: Screenshot has a UTR that is not exactly 12 digits.
    if scr_utr is not None and not is_valid_utr(scr_utr):
        return (
            VerdictInfo(
                color="red",
                code="LIKELY_FAKE_UTR",
                title="Likely fake",
                reason=(
                    f"The reference number ({scr.utr}) is not valid — a real UPI reference (UTR) "
                    "always has exactly 12 digits."
                ),
                next_step="Don't hand over the goods.",
            ),
            reuse,
        )

    same_utr = bool(scr_utr and sms_utr and scr_utr == sms_utr)

    # Rule 4: Bank credit SMS has the same UTR but a different amount.
    if (
        sms_is_credit
        and same_utr
        and scr_paise is not None
        and sms_paise is not None
        and scr_paise != sms_paise
    ):
        scr_fmt = format_inr(scr_paise)
        sms_fmt = format_inr(sms_paise)
        return (
            VerdictInfo(
                color="red",
                code="LIKELY_FAKE_AMOUNT",
                title="Likely fake",
                reason=(
                    f"The screenshot shows {scr_fmt}, but your bank credit SMS for UTR "
                    f"{scr_utr} shows {sms_fmt}."
                ),
                next_step="Don't hand over the goods.",
            ),
            reuse,
        )

    # Rule 5: Check if this valid 12-digit UTR was already used before.
    utr_hash: str | None = hash_utr(scr_utr) if is_valid_utr(scr_utr) else None
    storage_failed = False

    if utr_hash is not None:
        try:
            existing = store.get_used(utr_hash)
            reuse = ReuseData(checked=True, previously_used=False, first_used_at=None)
            if existing is not None:
                first_used_str = format_timestamp_ist(existing.first_used_at)
                reuse = ReuseData(
                    checked=True,
                    previously_used=True,
                    first_used_at=first_used_str,
                )
                return (
                    VerdictInfo(
                        color="red",
                        code="ALREADY_USED",
                        title="Already used",
                        reason=(
                            f"This UPI reference ({scr_utr}) was already verified on "
                            f"{first_used_str}."
                        ),
                        next_step="Don't hand over the goods — this screenshot is being reused.",
                    ),
                    reuse,
                )
        except StorageUnavailableError:
            storage_failed = True
            reuse = ReuseData(checked=False, previously_used=False, first_used_at=None)

    # Rule 6: GREEN — Bank credit SMS matches both 12-digit UTR and exact amount.
    if (
        sms_is_credit
        and utr_hash is not None
        and same_utr
        and scr_paise is not None
        and sms_paise is not None
        and scr_paise == sms_paise
    ):
        if storage_failed:
            return (
                VerdictInfo(
                    color="amber",
                    code="REUSE_CHECK_FAILED",
                    title="Couldn't check for reuse",
                    reason=(
                        "Your SMS matches the screenshot, but PaySure couldn't reach the "
                        "reuse log to confirm this payment wasn't used earlier."
                    ),
                    next_step="Check your bank app directly before handing over the goods.",
                ),
                reuse,
            )

        try:
            created, record = store.record_used_atomic(
                utr_hash=utr_hash,
                amount=round(scr_paise / 100.0, 2),
                checked_at=now_utc,
            )
        except StorageUnavailableError:
            return (
                VerdictInfo(
                    color="amber",
                    code="REUSE_CHECK_FAILED",
                    title="Couldn't check for reuse",
                    reason=(
                        "Your SMS matches the screenshot, but PaySure couldn't save it to the "
                        "reuse log right now."
                    ),
                    next_step="Check your bank app directly before handing over the goods.",
                ),
                ReuseData(checked=False, previously_used=False, first_used_at=None),
            )

        if not created:
            first_used_str = format_timestamp_ist(record.first_used_at)
            return (
                VerdictInfo(
                    color="red",
                    code="ALREADY_USED",
                    title="Already used",
                    reason=(
                        f"This UPI reference ({scr_utr}) was already verified on "
                        f"{first_used_str}."
                    ),
                    next_step="Don't hand over the goods — this screenshot is being reused.",
                ),
                ReuseData(checked=True, previously_used=True, first_used_at=first_used_str),
            )

        scr_fmt = format_inr(scr_paise)
        return (
            VerdictInfo(
                color="green",
                code="MATCHED",
                title="Matched",
                reason=f"UTR {scr_utr} and {scr_fmt} match your bank credit SMS.",
                next_step="Hand over the goods.",
            ),
            ReuseData(checked=True, previously_used=False, first_used_at=None),
        )

    # Rule 7: High confidence of visual editing.
    if scr.editing_confidence == "high":
        signs = [s.strip() for s in scr.editing_signs if s and s.strip()]
        signs_summary = "; ".join(signs[:3]) if signs else "visual anomalies around the payment text"
        return (
            VerdictInfo(
                color="red",
                code="LIKELY_FAKE_EDITED",
                title="Likely fake",
                reason=f"Strong signs that this screenshot was edited: {signs_summary}.",
                next_step="Don't hand over the goods.",
            ),
            reuse,
        )

    # Rule 8: Safe fail-closed fallback -> AMBER ("Not credited yet").
    if sms_provided and not sms.is_credit:
        reason = (
            "The pasted SMS does not confirm money credited to your account (a debit or "
            "non-credit alert can never verify incoming payment)."
        )
    elif sms_is_credit and scr_utr and sms_utr and scr_utr != sms_utr:
        reason = (
            f"Your bank SMS has a different UTR ({sms_utr}) than the screenshot ({scr_utr})."
        )
    else:
        reason = "No matching bank credit SMS has been verified for this screenshot yet."

    return (
        VerdictInfo(
            color="amber",
            code="NOT_CREDITED",
            title="Not credited yet",
            reason=reason,
            next_step='Hold the goods and say: "Let\'s wait for my bank alert."',
        ),
        reuse,
    )
