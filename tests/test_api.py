"""FastAPI HTTP route tests covering validation, security headers, and demo flow."""

from __future__ import annotations

import asyncio
import io
from dataclasses import replace

import httpx
from PIL import Image

from app.config import DEMO_SMS_A, load_settings
from app.main import create_app
from app.schemas import ExtractionResult, ScreenshotExtraction, SmsExtraction
from app.storage import InMemoryUTRStore


def _make_jpeg_bytes(color: tuple[int, int, int] = (240, 240, 240)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (200, 300), color).save(buf, format="JPEG", quality=85)
    return buf.getvalue()


class StubExtractor:
    """Deterministic extractor used strictly in offline HTTP unit tests."""

    def __init__(self, result: ExtractionResult) -> None:
        self._result = result
        self.calls: int = 0

    @property
    def model_name(self) -> str:
        return "stub-test-model"

    def extract(self, image_bytes, mime_type, sms_text, ela_png_bytes=None) -> ExtractionResult:
        self.calls += 1
        return self._result


def test_health_and_samples_routes():
    async def _run():
        cfg = replace(load_settings(), storage_mode="memory", enable_ela=False)
        app = create_app(
            settings=cfg,
            extractor=StubExtractor(
                ExtractionResult(
                    screenshot=ScreenshotExtraction(is_payment_screen=True, status="success"),
                    sms=SmsExtraction(),
                )
            ),
            store=InMemoryUTRStore(),
        )
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            r_health = await client.get("/health")
            assert r_health.status_code == 200
            assert r_health.json()["status"] == "ok"

            r_samples = await client.get("/api/samples")
            assert r_samples.status_code == 200
            assert len(r_samples.json()) == 4
            assert r_samples.headers["cache-control"] == "no-store"

    asyncio.run(_run())


def test_check_rejects_non_image_upload():
    async def _run():
        cfg = replace(load_settings(), storage_mode="memory", enable_ela=False)
        app = create_app(
            settings=cfg,
            extractor=StubExtractor(
                ExtractionResult(
                    screenshot=ScreenshotExtraction(is_payment_screen=True, status="success"),
                    sms=SmsExtraction(),
                )
            ),
            store=InMemoryUTRStore(),
        )
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            resp = await client.post(
                "/api/check",
                files={"screenshot": ("fake.txt", b"not an image", "text/plain")},
                data={"sms_text": ""},
            )
            assert resp.status_code == 400
            assert "image" in resp.json()["detail"].lower()

    asyncio.run(_run())


def test_api_check_green_then_red_replay_then_reset_demo():
    async def _run():
        cfg = replace(load_settings(), storage_mode="memory", enable_ela=False)
        extractor = StubExtractor(
            ExtractionResult(
                screenshot=ScreenshotExtraction(
                    is_payment_screen=True,
                    status="success",
                    amount=1600.0,
                    utr="612345678901",
                    payee="Sri Lakshmi Silver House",
                    date_time="28 Dec 2026, 11:15 AM",
                ),
                sms=SmsExtraction(
                    is_credit=True,
                    amount=1600.0,
                    utr="612345678901",
                    date_time="28-12-26",
                ),
            )
        )
        app = create_app(settings=cfg, extractor=extractor, store=InMemoryUTRStore())
        img_bytes = _make_jpeg_bytes()
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            # 1st check -> GREEN
            r1 = await client.post(
                "/api/check",
                files={"screenshot": ("1.jpg", img_bytes, "image/jpeg")},
                data={"sms_text": DEMO_SMS_A},
            )
            assert r1.status_code == 200
            assert r1.json()["verdict"]["color"] == "green"
            assert r1.json()["verdict"]["title"] == "Matched"
            assert extractor.calls == 1

            # 2nd check -> RED Already used
            r2 = await client.post(
                "/api/check",
                files={"screenshot": ("1.jpg", img_bytes, "image/jpeg")},
                data={"sms_text": DEMO_SMS_A},
            )
            assert r2.status_code == 200
            assert r2.json()["verdict"]["color"] == "red"
            assert r2.json()["verdict"]["title"] == "Already used"

            # Reset demo -> clears only sample UTR
            r_reset = await client.post("/api/reset-demo")
            assert r_reset.status_code == 200
            assert r_reset.json()["removed_existing"] is True

            # 3rd check -> GREEN again
            r3 = await client.post(
                "/api/check",
                files={"screenshot": ("1.jpg", img_bytes, "image/jpeg")},
                data={"sms_text": DEMO_SMS_A},
            )
            assert r3.status_code == 200
            assert r3.json()["verdict"]["color"] == "green"

    asyncio.run(_run())
