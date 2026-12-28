"""FastAPI application for PaySure — API routes + mobile-first PWA hosting."""

from __future__ import annotations

import logging
import time
from pathlib import Path

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from app.config import DEMO_SMS_A, DEMO_UTR, PROJECT_ROOT, Settings, load_settings
from app.forensics import ForensicsResult, InvalidImageError, run_ela, validate_image_bytes
from app.gemini_client import (
    GeminiExtractionError,
    GeminiPaymentExtractor,
    PaymentExtractor,
)
from app.schemas import (
    CheckMeta,
    CheckResponse,
    ComparisonData,
    ForensicsData,
    ResetDemoResponse,
    SampleItem,
    ScreenshotComparison,
    SmsComparison,
)
from app.storage import StorageUnavailableError, UTRStore, build_store
from app.verdict import clean_utr, evaluate_verdict, format_inr, sms_confirms_credit, to_paise

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
logger = logging.getLogger("paysure")

STATIC_DIR = PROJECT_ROOT / "static"

BUILTIN_SAMPLES: list[SampleItem] = [
    SampleItem(
        id="genuine",
        label="Genuine",
        description="₹1,600 genuine UPI screenshot with matching bank credit SMS (turns RED if checked twice).",
        image_url="/static/samples/1-genuine-1600.jpg",
        filename="1-genuine-1600.jpg",
        sms_text=DEMO_SMS_A,
    ),
    SampleItem(
        id="edited",
        label="Edited amount",
        description="Screenshot edited to ₹16,000 against your bank's ₹1,600 credit SMS.",
        image_url="/static/samples/2-edited-16000.jpg",
        filename="2-edited-16000.jpg",
        sms_text=DEMO_SMS_A,
    ),
    SampleItem(
        id="no-sms",
        label="No bank alert",
        description="₹850 genuine-looking screen with no bank SMS pasted yet.",
        image_url="/static/samples/3-no-bank-sms-850.jpg",
        filename="3-no-bank-sms-850.jpg",
        sms_text="",
    ),
    SampleItem(
        id="wrong-utr",
        label="Wrong UTR",
        description="₹1,200 screen with an 8-digit reference instead of a 12-digit UPI UTR.",
        image_url="/static/samples/4-short-utr-1200.jpg",
        filename="4-short-utr-1200.jpg",
        sms_text="",
    ),
]


def create_app(
    settings: Settings | None = None,
    extractor: PaymentExtractor | None = None,
    store: UTRStore | None = None,
) -> FastAPI:
    """Create and configure the PaySure FastAPI app (injectable for tests)."""
    cfg = settings or load_settings()
    active_extractor = extractor or GeminiPaymentExtractor(
        api_key=cfg.gemini_api_key,
        model_name=cfg.gemini_model,
    )
    active_store = store or build_store(
        mode=cfg.storage_mode,
        collection_name=cfg.firestore_collection,
        project=cfg.gcp_project,
    )

    app = FastAPI(
        title="PaySure",
        description="Check UPI payment screenshots against your own bank SMS before handing over the goods.",
        version="1.0.0",
    )
    app.state.settings = cfg
    app.state.extractor = active_extractor
    app.state.store = active_store

    logger.info(
        "PaySure initialized | model=%s | storage=%s",
        active_extractor.model_name,
        active_store.mode_name,
    )

    @app.middleware("http")
    async def add_security_headers(request: Request, call_next):
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        if request.url.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        return response

    if STATIC_DIR.exists():
        app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

    @app.get("/", include_in_schema=False)
    async def index():
        index_path = STATIC_DIR / "index.html"
        if not index_path.exists():
            return JSONResponse({"service": "PaySure", "status": "ok"})
        return FileResponse(index_path, headers={"Cache-Control": "no-cache"})

    @app.get("/health")
    async def health():
        return {
            "status": "ok",
            "model": app.state.extractor.model_name,
            "storage": app.state.store.mode_name,
        }

    @app.get("/api/samples", response_model=list[SampleItem])
    async def list_samples():
        return BUILTIN_SAMPLES

    @app.post("/api/reset-demo", response_model=ResetDemoResponse)
    def reset_demo():
        """Remove ONLY the hashed record for the built-in sample UTR (612345678901)."""
        try:
            removed = app.state.store.delete_demo_utr()
        except StorageUnavailableError as exc:
            raise HTTPException(
                status_code=503,
                detail="Could not reach the reuse database to reset the demo sample.",
            ) from exc
        return ResetDemoResponse(
            reset=True,
            removed_existing=removed,
            demo_utr_masked="*" * 8 + DEMO_UTR[-4:],
        )

    @app.post("/api/check", response_model=CheckResponse)
    def check_payment(
        screenshot: UploadFile = File(...),
        sms_text: str = Form(default=""),
    ):
        # Plain `def` on purpose: Gemini, Pillow and Firestore calls all block, so
        # FastAPI must run this in a worker thread to keep serving other requests.
        started = time.perf_counter()
        runtime_cfg: Settings = app.state.settings

        raw_bytes = screenshot.file.read()
        try:
            mime_type = validate_image_bytes(raw_bytes, max_bytes=runtime_cfg.max_upload_bytes)
        except InvalidImageError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        trimmed_sms = (sms_text or "").strip()
        if len(trimmed_sms) > runtime_cfg.max_sms_chars:
            raise HTTPException(
                status_code=400,
                detail=f"Bank SMS text is too long (maximum {runtime_cfg.max_sms_chars} characters).",
            )
        sms_provided = bool(trimmed_sms)

        # Step 1: Optional server-side Pillow ELA heatmap (enabled in Step 4).
        if runtime_cfg.enable_ela:
            forensics_res = run_ela(
                raw_bytes=raw_bytes,
                quality=runtime_cfg.ela_jpeg_quality,
                gain=runtime_cfg.ela_gain,
            )
        else:
            forensics_res = ForensicsResult(ela_available=False)

        # Step 2: Single multimodal Gemini API call (screenshot + optional ELA heatmap + SMS).
        try:
            extraction = app.state.extractor.extract(
                image_bytes=raw_bytes,
                mime_type=mime_type,
                sms_text=trimmed_sms if sms_provided else None,
                ela_png_bytes=forensics_res.ela_png_bytes,
            )
        except GeminiExtractionError as exc:
            raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc

        # Step 3: Deterministic server-side verdict + hashed UTR reuse check.
        verdict, reuse = evaluate_verdict(
            extraction=extraction,
            sms_provided=sms_provided,
            store=app.state.store,
            raw_sms_text=trimmed_sms if sms_provided else "",
        )

        scr = extraction.screenshot
        sms = extraction.sms
        scr_paise = to_paise(scr.amount)
        sms_paise = to_paise(sms.amount) if sms_provided else None

        elapsed_ms = int(round((time.perf_counter() - started) * 1000))
        return CheckResponse(
            verdict=verdict,
            comparison=ComparisonData(
                screenshot=ScreenshotComparison(
                    is_payment_screen=scr.is_payment_screen,
                    status=scr.status,
                    amount=scr.amount,
                    amount_formatted=format_inr(scr_paise),
                    utr=clean_utr(scr.utr) if scr.utr else None,
                    payee=scr.payee,
                    date_time=scr.date_time,
                ),
                sms=SmsComparison(
                    provided=sms_provided,
                    is_credit=sms_provided and sms_confirms_credit(sms.is_credit, trimmed_sms),
                    amount=sms.amount if sms_provided else None,
                    amount_formatted=format_inr(sms_paise),
                    utr=clean_utr(sms.utr) if (sms_provided and sms.utr) else None,
                    date_time=sms.date_time if sms_provided else None,
                ),
            ),
            forensics=ForensicsData(
                ela_heatmap_data_uri=forensics_res.ela_data_uri,
                ela_available=forensics_res.ela_available,
                editing_confidence=scr.editing_confidence,
                editing_signs=scr.editing_signs,
            ),
            reuse=reuse,
            meta=CheckMeta(
                model=app.state.extractor.model_name,
                storage_mode=app.state.store.mode_name,
                elapsed_ms=elapsed_ms,
            ),
        )

    return app


app = create_app()

if __name__ == "__main__":
    import uvicorn

    cfg = load_settings()
    uvicorn.run("app.main:app", host="0.0.0.0", port=cfg.port, reload=False)
