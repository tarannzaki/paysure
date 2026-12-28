"""Unit and forensic ratio tests for Pillow image validation and ELA heatmap."""

from __future__ import annotations

import io
from pathlib import Path

import pytest
from PIL import Image, ImageStat

from app.forensics import InvalidImageError, run_ela, validate_image_bytes

SAMPLES_DIR = Path(__file__).resolve().parent.parent / "static" / "samples"
AMOUNT_ROI = (112, 266, 428, 348)


def _mean_brightness(png_bytes: bytes, box: tuple[int, int, int, int]) -> float:
    with Image.open(io.BytesIO(png_bytes)) as img:
        cropped = img.convert("L").crop(box)
        return float(ImageStat.Stat(cropped).mean[0])


def test_validate_image_rejects_empty_oversized_and_corrupt():
    with pytest.raises(InvalidImageError):
        validate_image_bytes(b"")
    with pytest.raises(InvalidImageError):
        validate_image_bytes(b"not-a-real-image")
    with pytest.raises(InvalidImageError):
        validate_image_bytes(b"x" * 20, max_bytes=10)


def test_validate_image_accepts_generated_sample_jpeg():
    raw = (SAMPLES_DIR / "1-genuine-1600.jpg").read_bytes()
    assert validate_image_bytes(raw) == "image/jpeg"


def test_ela_gracefully_skips_corrupt_bytes():
    res = run_ela(b"corrupt-data")
    assert res.ela_available is False
    assert res.ela_png_bytes is None
    assert res.ela_data_uri is None


def test_ela_edited_amount_glows_brighter_than_genuine_sample():
    raw_genuine = (SAMPLES_DIR / "1-genuine-1600.jpg").read_bytes()
    raw_edited = (SAMPLES_DIR / "2-edited-16000.jpg").read_bytes()

    ela_genuine = run_ela(raw_genuine, quality=90, gain=15)
    ela_edited = run_ela(raw_edited, quality=90, gain=15)

    assert ela_genuine.ela_available is True
    assert ela_edited.ela_available is True
    assert ela_genuine.ela_png_bytes is not None
    assert ela_edited.ela_png_bytes is not None
    assert ela_edited.ela_data_uri and ela_edited.ela_data_uri.startswith("data:image/png;base64,")

    genuine_mean = _mean_brightness(ela_genuine.ela_png_bytes, AMOUNT_ROI)
    edited_mean = _mean_brightness(ela_edited.ela_png_bytes, AMOUNT_ROI)

    assert edited_mean > genuine_mean * 1.5, (
        f"Expected edited amount ROI ({edited_mean:.2f}) to glow >1.5x brighter than "
        f"genuine ROI ({genuine_mean:.2f})"
    )
