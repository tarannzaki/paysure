"""Unit tests covering every deterministic verdict rule (Rules 1-8) and edge cases."""

from __future__ import annotations

from datetime import datetime, timezone

import pytest

from app.schemas import ExtractionResult, ScreenshotExtraction, SmsExtraction
from app.storage import InMemoryUTRStore, StorageUnavailableError, UsedPaymentRecord, hash_utr
from app.verdict import clean_utr, evaluate_verdict, format_inr, is_valid_utr, to_paise

FIXED_TIME = datetime(2026, 12, 28, 5, 45, tzinfo=timezone.utc)  # 11:15 AM IST


class BrokenReadStore(InMemoryUTRStore):
    def get_used(self, utr_hash: str) -> UsedPaymentRecord | None:
        raise StorageUnavailableError("Firestore read unavailable")


class BrokenWriteStore(InMemoryUTRStore):
    def record_used_atomic(self, utr_hash: str, amount: float, checked_at: datetime):
        raise StorageUnavailableError("Firestore write unavailable")


class RaceLostStore(InMemoryUTRStore):
    """Simulates another request winning the atomic create between get_used and record_used."""

    def get_used(self, utr_hash: str) -> UsedPaymentRecord | None:
        return None

    def record_used_atomic(self, utr_hash: str, amount: float, checked_at: datetime):
        existing = UsedPaymentRecord(
            utr_hash=utr_hash,
            amount=amount,
            first_used_at=FIXED_TIME,
        )
        return False, existing


def _make_extraction(
    *,
    is_payment_screen: bool = True,
    status: str = "success",
    scr_amount: float | None = 1600.0,
    scr_utr: str | None = "612345678901",
    payee: str | None = "Sri Lakshmi Silver House",
    editing_confidence: str = "none",
    editing_signs: list[str] | None = None,
    sms_is_credit: bool = False,
    sms_amount: float | None = None,
    sms_utr: str | None = None,
) -> ExtractionResult:
    return ExtractionResult(
        screenshot=ScreenshotExtraction(
            is_payment_screen=is_payment_screen,
            status=status,  # type: ignore[arg-type]
            amount=scr_amount,
            utr=scr_utr,
            payee=payee,
            date_time="28 Dec 2026, 11:15 AM",
            editing_confidence=editing_confidence,  # type: ignore[arg-type]
            editing_signs=editing_signs or [],
        ),
        sms=SmsExtraction(
            is_credit=sms_is_credit,
            amount=sms_amount,
            utr=sms_utr,
            date_time="28-12-26" if sms_amount is not None else None,
        ),
    )


# --- Formatting & Normalization Helpers ---


def test_clean_and_validate_utr():
    assert clean_utr(" 6123 4567 8901 ") == "612345678901"
    assert is_valid_utr("612345678901") is True
    assert is_valid_utr("61234567") is False
    assert is_valid_utr("T26122811220") is False
    assert is_valid_utr(None) is False


def test_to_paise_and_format_inr():
    assert to_paise(1600) == 160000
    assert to_paise(1600.00) == 160000
    assert to_paise("1,600.50") == 160050
    assert to_paise(0) is None
    assert to_paise(-10) is None
    assert to_paise(float("nan")) is None

    assert format_inr(160000) == "₹1,600"
    assert format_inr(1600000) == "₹16,000"
    assert format_inr(10000000) == "₹1,00,000"
    assert format_inr(85050) == "₹850.50"


# --- Rule 1: Not a payment screen or missing both amount and UTR ---


def test_rule_1_not_payment_screen_returns_amber():
    store = InMemoryUTRStore()
    ext = _make_extraction(is_payment_screen=False)
    verdict, _ = evaluate_verdict(ext, sms_provided=False, store=store, now=FIXED_TIME)
    assert verdict.color == "amber"
    assert verdict.code == "CANT_READ"
    assert verdict.title == "Can't read this"


def test_rule_1_missing_both_amount_and_utr_returns_amber():
    store = InMemoryUTRStore()
    ext = _make_extraction(scr_amount=None, scr_utr=None)
    verdict, _ = evaluate_verdict(ext, sms_provided=False, store=store, now=FIXED_TIME)
    assert verdict.color == "amber"
    assert verdict.code == "CANT_READ"


# --- Rule 2: Pending or failed payment status ---


@pytest.mark.parametrize("status", ["pending", "failed"])
def test_rule_2_pending_or_failed_returns_amber(status: str):
    store = InMemoryUTRStore()
    ext = _make_extraction(status=status)
    verdict, _ = evaluate_verdict(ext, sms_provided=False, store=store, now=FIXED_TIME)
    assert verdict.color == "amber"
    assert verdict.code == "PAYMENT_INCOMPLETE"
    assert verdict.title == "Payment not completed"


# --- Rule 3: Screenshot UTR not exactly 12 digits ---


@pytest.mark.parametrize("bad_utr", ["61234567", "61234567890123", "T26122811220"])
def test_rule_3_invalid_utr_length_or_chars_returns_red(bad_utr: str):
    store = InMemoryUTRStore()
    ext = _make_extraction(scr_amount=1200.0, scr_utr=bad_utr)
    verdict, _ = evaluate_verdict(ext, sms_provided=False, store=store, now=FIXED_TIME)
    assert verdict.color == "red"
    assert verdict.code == "LIKELY_FAKE_UTR"
    assert verdict.title == "Likely fake"
    assert "12 digits" in verdict.reason


# --- Rule 4: Same UTR in credit SMS but different amount (Demo Case 2) ---


def test_rule_4_edited_amount_mismatch_returns_red_with_both_amounts():
    store = InMemoryUTRStore()
    ext = _make_extraction(
        scr_amount=16000.0,
        scr_utr="612345678901",
        sms_is_credit=True,
        sms_amount=1600.0,
        sms_utr="612345678901",
    )
    verdict, _ = evaluate_verdict(ext, sms_provided=True, store=store, now=FIXED_TIME)
    assert verdict.color == "red"
    assert verdict.code == "LIKELY_FAKE_AMOUNT"
    assert verdict.title == "Likely fake"
    assert "₹16,000" in verdict.reason
    assert "₹1,600" in verdict.reason


# --- Rule 5 & Rule 6: Genuine Match -> GREEN, Second Use -> RED Already Used (Demo Cases 1 & 3) ---


def test_rule_6_and_rule_5_genuine_match_then_replay_turns_red():
    store = InMemoryUTRStore()
    ext = _make_extraction(
        scr_amount=1600.0,
        scr_utr="6123 4567 8901",  # spaces stripped cleanly
        sms_is_credit=True,
        sms_amount=1600.00,
        sms_utr="612345678901",
    )

    # First check -> GREEN
    v1, r1 = evaluate_verdict(ext, sms_provided=True, store=store, now=FIXED_TIME)
    assert v1.color == "green"
    assert v1.code == "MATCHED"
    assert v1.title == "Matched"
    assert r1.checked is True
    assert r1.previously_used is False

    # Verify plain UTR is NOT stored as a key, only SHA-256 hash
    expected_hash = hash_utr("612345678901")
    assert store.get_used(expected_hash) is not None
    assert store.get_used("612345678901") is None

    # Second check -> RED Already used
    v2, r2 = evaluate_verdict(ext, sms_provided=True, store=store, now=FIXED_TIME)
    assert v2.color == "red"
    assert v2.code == "ALREADY_USED"
    assert v2.title == "Already used"
    assert "11:15 AM IST" in v2.reason
    assert r2.previously_used is True


def test_rule_5_replay_caught_even_without_sms():
    store = InMemoryUTRStore()
    store.record_used_atomic(hash_utr("612345678901"), 1600.0, FIXED_TIME)

    ext = _make_extraction(scr_amount=1600.0, scr_utr="612345678901")
    verdict, reuse = evaluate_verdict(ext, sms_provided=False, store=store, now=FIXED_TIME)
    assert verdict.color == "red"
    assert verdict.code == "ALREADY_USED"
    assert reuse.previously_used is True


def test_rule_6_fail_closed_when_storage_read_fails():
    store = BrokenReadStore()
    ext = _make_extraction(
        scr_amount=1600.0,
        scr_utr="612345678901",
        sms_is_credit=True,
        sms_amount=1600.0,
        sms_utr="612345678901",
    )
    verdict, _ = evaluate_verdict(ext, sms_provided=True, store=store, now=FIXED_TIME)
    assert verdict.color == "amber"
    assert verdict.code == "REUSE_CHECK_FAILED"
    assert verdict.title == "Couldn't check for reuse"


def test_rule_6_fail_closed_when_storage_write_fails():
    store = BrokenWriteStore()
    ext = _make_extraction(
        scr_amount=1600.0,
        scr_utr="612345678901",
        sms_is_credit=True,
        sms_amount=1600.0,
        sms_utr="612345678901",
    )
    verdict, _ = evaluate_verdict(ext, sms_provided=True, store=store, now=FIXED_TIME)
    assert verdict.color == "amber"
    assert verdict.code == "REUSE_CHECK_FAILED"


def test_rule_6_atomic_race_lost_returns_already_used():
    store = RaceLostStore()
    ext = _make_extraction(
        scr_amount=1600.0,
        scr_utr="612345678901",
        sms_is_credit=True,
        sms_amount=1600.0,
        sms_utr="612345678901",
    )
    verdict, reuse = evaluate_verdict(ext, sms_provided=True, store=store, now=FIXED_TIME)
    assert verdict.color == "red"
    assert verdict.code == "ALREADY_USED"
    assert reuse.previously_used is True


# --- Rule 7: High editing confidence ---


def test_rule_7_high_editing_confidence_without_sms_returns_red():
    store = InMemoryUTRStore()
    ext = _make_extraction(
        scr_amount=16000.0,
        scr_utr="636211445566",
        editing_confidence="high",
        editing_signs=["Mismatched font weight on ₹16,000", "Brighter ELA glow around amount"],
    )
    verdict, _ = evaluate_verdict(ext, sms_provided=False, store=store, now=FIXED_TIME)
    assert verdict.color == "red"
    assert verdict.code == "LIKELY_FAKE_EDITED"
    assert "Mismatched font weight" in verdict.reason


def test_rule_6_bank_match_overrides_visual_false_positive():
    store = InMemoryUTRStore()
    ext = _make_extraction(
        scr_amount=1600.0,
        scr_utr="612345678901",
        editing_confidence="high",
        editing_signs=["WhatsApp compression artifact"],
        sms_is_credit=True,
        sms_amount=1600.0,
        sms_utr="612345678901",
    )
    verdict, _ = evaluate_verdict(ext, sms_provided=True, store=store, now=FIXED_TIME)
    assert verdict.color == "green"
    assert verdict.code == "MATCHED"


# --- Rule 8: Safe AMBER fallback (Demo Case 4 + Debit SMS + Different UTR) ---


def test_rule_8_no_bank_sms_returns_amber_never_green():
    store = InMemoryUTRStore()
    ext = _make_extraction(scr_amount=850.0, scr_utr="636211445566")
    verdict, _ = evaluate_verdict(ext, sms_provided=False, store=store, now=FIXED_TIME)
    assert verdict.color == "amber"
    assert verdict.code == "NOT_CREDITED"
    assert verdict.title == "Not credited yet"
    assert "Let's wait for my bank alert." in verdict.next_step


def test_rule_8_debit_sms_never_turns_green():
    store = InMemoryUTRStore()
    ext = _make_extraction(
        scr_amount=1600.0,
        scr_utr="612345678901",
        sms_is_credit=False,
        sms_amount=1600.0,
        sms_utr="612345678901",
    )
    verdict, _ = evaluate_verdict(ext, sms_provided=True, store=store, now=FIXED_TIME)
    assert verdict.color == "amber"
    assert verdict.code == "NOT_CREDITED"
    assert "debit" in verdict.reason.lower()


def test_rule_8_different_utr_in_sms_returns_amber():
    store = InMemoryUTRStore()
    ext = _make_extraction(
        scr_amount=1600.0,
        scr_utr="612345678901",
        sms_is_credit=True,
        sms_amount=1600.0,
        sms_utr="699999999999",
    )
    verdict, _ = evaluate_verdict(ext, sms_provided=True, store=store, now=FIXED_TIME)
    assert verdict.color == "amber"
    assert verdict.code == "NOT_CREDITED"
    assert "different UTR" in verdict.reason


# --- Scammer Defense-in-Depth Guards ---


def test_scammer_cross_modal_prompt_injection_blocked_when_utr_absent_from_raw_sms():
    """Even if a malicious screenshot tricks the LLM into hallucinating a matching SMS UTR,
    deterministic grounding against raw_sms_text blocks GREEN."""
    store = InMemoryUTRStore()
    ext = _make_extraction(
        scr_amount=1600.0,
        scr_utr="612345678901",
        sms_is_credit=True,
        sms_amount=1600.0,
        sms_utr="612345678901",
    )
    verdict, _ = evaluate_verdict(
        ext,
        sms_provided=True,
        store=store,
        now=FIXED_TIME,
        raw_sms_text="Your OTP is 445566. Do not share.",
    )
    assert verdict.color == "amber"
    assert verdict.code == "NOT_CREDITED"


def test_scammer_debit_sms_blocked_even_if_llm_misclassifies_as_credit():
    """Deterministic debit wording guard overrides an LLM mistake on a debit SMS."""
    store = InMemoryUTRStore()
    ext = _make_extraction(
        scr_amount=1600.0,
        scr_utr="612345678901",
        sms_is_credit=True,  # simulated LLM misread
        sms_amount=1600.0,
        sms_utr="612345678901",
    )
    verdict, _ = evaluate_verdict(
        ext,
        sms_provided=True,
        store=store,
        now=FIXED_TIME,
        raw_sms_text="Rs.1600.00 debited from a/c XX0000 by UPI Ref No 612345678901.",
    )
    assert verdict.color == "amber"
    assert verdict.code == "NOT_CREDITED"


@pytest.mark.parametrize(
    "debit_sms",
    [
        "Acct XX123 debited for Rs 1600.00 on 28-Dec-26; SOME SHOP credited. UPI:612345678901.",
        "Rs.1600.00 credited to SOME SHOP and debited from a/c XX123. UPI Ref 612345678901.",
        "Sent Rs.1600.00 from A/C x1234 to SOME SHOP on 28/12/26. Ref 612345678901.",
        "Paid Rs 1600 from a/c XX123 to SOME SHOP. UPI Ref 612345678901.",
        "Sent Rs1600 from A/C x1234 to SOME SHOP. UPI Ref 612345678901.",
    ],
)
def test_debit_wording_blocks_green_even_when_sms_also_says_credited(debit_sms: str):
    """A debit alert naming the credited shop must not pass if Gemini misreads it."""
    ext = _make_extraction(sms_is_credit=True, sms_amount=1600.0, sms_utr="612345678901")
    verdict, _ = evaluate_verdict(
        ext, sms_provided=True, store=InMemoryUTRStore(), now=FIXED_TIME, raw_sms_text=debit_sms
    )
    assert verdict.color == "amber"
    assert verdict.code == "NOT_CREDITED"
    assert "debit" in verdict.reason.lower()


@pytest.mark.parametrize(
    "credit_sms",
    [
        "Rs.1600.00 credited to a/c XX0000 on 28-12-26 by UPI from demobuyer@demo. UPI Ref No 612345678901.",
        "A/C XXXXXX1234 credited by INR 1600.00 on 28Dec26 trf from buyer@okaxis Ref 612345678901.",
        "Alert: Rs 1,600.00 credited to HDFC Bank A/C ...1234 on 28-12-26- UPI/buyer@ybl/612345678901.",
        "Received Rs.1600.00 in your bank a/c X1234 from buyer@upi. UPI Ref 612345678901.",
    ],
)
def test_ordinary_credit_alerts_still_turn_green(credit_sms: str):
    ext = _make_extraction(sms_is_credit=True, sms_amount=1600.0, sms_utr="612345678901")
    verdict, _ = evaluate_verdict(
        ext, sms_provided=True, store=InMemoryUTRStore(), now=FIXED_TIME, raw_sms_text=credit_sms
    )
    assert verdict.code == "MATCHED"
