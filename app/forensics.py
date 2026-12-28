"""Image validation and Error Level Analysis (ELA) pixel check using Pillow."""

from __future__ import annotations

import base64
import io
import logging
from dataclasses import dataclass

from PIL import Image, ImageChops, ImageOps

logger = logging.getLogger(__name__)

# Guard against decompression bombs on untrusted uploads.
Image.MAX_IMAGE_PIXELS = 25_000_000

ALLOWED_FORMATS: dict[str, str] = {
    "JPEG": "image/jpeg",
    "PNG": "image/png",
    "WEBP": "image/webp",
}


class InvalidImageError(ValueError):
    """Raised when an uploaded file is empty, oversized, unsupported, or corrupt."""


@dataclass(frozen=True)
class ForensicsResult:
    ela_available: bool
    ela_png_bytes: bytes | None = None
    ela_data_uri: str | None = None


def validate_image_bytes(raw_bytes: bytes, max_bytes: int = 10 * 1024 * 1024) -> str:
    """Validate uploaded image size, format, and integrity. Returns canonical MIME type."""
    if not raw_bytes:
        raise InvalidImageError("Please upload a screenshot image.")
    if len(raw_bytes) > max_bytes:
        mb = max_bytes / (1024 * 1024)
        raise InvalidImageError(f"Screenshot is too large. Please upload an image under {mb:.0f} MB.")

    try:
        with Image.open(io.BytesIO(raw_bytes)) as probe:
            img_format = (probe.format or "").upper()
            if img_format not in ALLOWED_FORMATS:
                raise InvalidImageError("Unsupported file format. Please upload a JPG, PNG, or WebP screenshot.")
            probe.verify()
    except InvalidImageError:
        raise
    except Exception as exc:
        raise InvalidImageError("Could not read this image file. Please try another screenshot.") from exc

    return ALLOWED_FORMATS[img_format]


def _flatten_to_rgb(img: Image.Image) -> Image.Image:
    """Normalize EXIF orientation and flatten alpha channels cleanly onto white RGB."""
    oriented = ImageOps.exif_transpose(img)
    if oriented.mode == "RGB":
        return oriented
    if oriented.mode in ("RGBA", "LA") or (oriented.mode == "P" and "transparency" in oriented.info):
        rgba = oriented.convert("RGBA")
        background = Image.new("RGB", rgba.size, (255, 255, 255))
        background.paste(rgba, mask=rgba.getchannel("A"))
        return background
    return oriented.convert("RGB")


def run_ela(
    raw_bytes: bytes,
    quality: int = 90,
    gain: int = 15,
    max_width: int = 1024,
) -> ForensicsResult:
    """Compute fixed-gain Error Level Analysis (ELA) heatmap in RAM.

    Degrades gracefully (ela_available=False) on any error so the verdict is never blocked.
    """
    try:
        with Image.open(io.BytesIO(raw_bytes)) as img:
            original_rgb = _flatten_to_rgb(img)

            recompressed_buf = io.BytesIO()
            original_rgb.save(recompressed_buf, format="JPEG", quality=quality)
            recompressed_buf.seek(0)

            with Image.open(recompressed_buf) as resaved:
                resaved_rgb = resaved.convert("RGB")
                diff = ImageChops.difference(original_rgb, resaved_rgb)

            lut = [min(255, i * gain) for i in range(256)] * 3
            ela_img = diff.point(lut)

            if ela_img.width > max_width:
                ratio = max_width / float(ela_img.width)
                new_size = (max_width, max(1, int(round(ela_img.height * ratio))))
                ela_img = ela_img.resize(new_size, Image.Resampling.LANCZOS)

            out_buf = io.BytesIO()
            ela_img.save(out_buf, format="PNG", optimize=True)
            ela_png_bytes = out_buf.getvalue()
            b64 = base64.b64encode(ela_png_bytes).decode("ascii")
            return ForensicsResult(
                ela_available=True,
                ela_png_bytes=ela_png_bytes,
                ela_data_uri=f"data:image/png;base64,{b64}",
            )
    except Exception as exc:
        logger.warning("ELA heatmap failed; skipping: %s", exc)
        return ForensicsResult(ela_available=False, ela_png_bytes=None, ela_data_uri=None)
