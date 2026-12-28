"""Generate 4 realistic synthetic Indian UPI demo screenshots for PaySure.

Sample 2 (`2-edited-16000.jpg`) is intentionally created by patching an already
JPEG-compressed Sample 1 (`1-genuine-1600.jpg`) and re-saving at a higher JPEG
quality so Error Level Analysis (ELA) reveals a genuine compression-history
anomaly right over the edited ₹16,000 amount.
"""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

PROJECT_ROOT = Path(__file__).resolve().parent.parent
SAMPLES_DIR = PROJECT_ROOT / "static" / "samples"

WIDTH = 540
HEIGHT = 960


def _load_font(size: int, bold: bool = False, alt: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates: list[str] = []
    if alt:
        candidates.extend(
            [
                "C:/Windows/Fonts/calibrib.ttf" if bold else "C:/Windows/Fonts/calibri.ttf",
                "C:/Windows/Fonts/trebucbd.ttf" if bold else "C:/Windows/Fonts/trebuc.ttf",
                "/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf",
            ]
        )
    if bold:
        candidates.extend(
            [
                "C:/Windows/Fonts/segoeuib.ttf",
                "C:/Windows/Fonts/arialbd.ttf",
                "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
            ]
        )
    else:
        candidates.extend(
            [
                "C:/Windows/Fonts/segoeui.ttf",
                "C:/Windows/Fonts/arial.ttf",
                "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
            ]
        )

    for path in candidates:
        if Path(path).exists():
            try:
                return ImageFont.truetype(path, size=size)
            except OSError:
                continue
    return ImageFont.load_default()


def _draw_status_bar(draw: ImageDraw.ImageDraw, time_str: str, fg: tuple[int, int, int]) -> None:
    font_sm = _load_font(18, bold=True)
    draw.text((28, 18), time_str, fill=fg, font=font_sm)
    draw.text((WIDTH - 135, 18), "5G  84%", fill=fg, font=font_sm)


def _draw_centered_text(
    draw: ImageDraw.ImageDraw,
    y: int,
    text: str,
    font: ImageFont.ImageFont,
    fill: tuple[int, int, int],
) -> tuple[int, int, int, int]:
    bbox = draw.textbbox((0, 0), text, font=font)
    text_w = bbox[2] - bbox[0]
    x = (WIDTH - text_w) // 2
    draw.text((x, y), text, fill=fill, font=font)
    return (x, y, x + text_w, y + (bbox[3] - bbox[1]))


def _draw_checkmark(
    draw: ImageDraw.ImageDraw,
    cx: int,
    cy: int,
    radius: int,
    bg: tuple[int, int, int],
    tick: tuple[int, int, int] = (255, 255, 255),
) -> None:
    draw.ellipse((cx - radius, cy - radius, cx + radius, cy + radius), fill=bg)
    draw.line(
        [
            (cx - int(radius * 0.42), cy + int(radius * 0.02)),
            (cx - int(radius * 0.10), cy + int(radius * 0.34)),
            (cx + int(radius * 0.44), cy - int(radius * 0.28)),
        ],
        fill=tick,
        width=8,
        joint="curve",
    )


def _draw_detail_row(
    draw: ImageDraw.ImageDraw,
    y: int,
    label: str,
    value: str,
    label_color: tuple[int, int, int],
    value_color: tuple[int, int, int],
    left: int = 44,
) -> None:
    font_label = _load_font(18, bold=False)
    font_val = _load_font(22, bold=True)
    draw.text((left, y), label, fill=label_color, font=font_label)
    draw.text((left, y + 26), value, fill=value_color, font=font_val)


def create_sample_1_genuine(output_path: Path) -> tuple[int, int, int, int]:
    """Google Pay-style genuine ₹1,600 screenshot (UTR 612345678901)."""
    bg = (248, 250, 252)
    card_bg = (255, 255, 255)
    text_dark = (15, 23, 42)
    text_muted = (100, 116, 139)
    border = (226, 232, 240)
    green = (22, 163, 74)

    img = Image.new("RGB", (WIDTH, HEIGHT), bg)
    draw = ImageDraw.Draw(img)

    _draw_status_bar(draw, "11:15", text_dark)
    _draw_checkmark(draw, WIDTH // 2, 148, 48, green)

    font_title = _load_font(28, bold=True)
    font_amount = _load_font(62, bold=True)
    font_sub = _load_font(22, bold=False)
    font_small = _load_font(18, bold=False)

    _draw_centered_text(draw, 218, "Payment successful", font_title, text_dark)
    amount_bbox = _draw_centered_text(draw, 272, "₹1,600", font_amount, text_dark)
    _draw_centered_text(draw, 356, "Paid to Sri Lakshmi Silver House", font_sub, text_dark)
    _draw_centered_text(draw, 390, "srilakshmi@okaxis", font_small, text_muted)
    _draw_centered_text(draw, 422, "28 Dec 2026, 11:15 AM", font_small, text_muted)

    # Details card
    draw.rounded_rectangle((28, 478, WIDTH - 28, 822), radius=18, fill=card_bg, outline=border, width=2)
    draw.text((48, 500), "DEMO BANK •••• 0000", fill=text_dark, font=_load_font(22, bold=True))
    draw.line((44, 544, WIDTH - 44, 544), fill=border, width=2)

    _draw_detail_row(draw, 566, "UPI transaction ID", "612345678901", text_muted, text_dark)
    _draw_detail_row(draw, 646, "To: Sri Lakshmi Silver House", "srilakshmi@okaxis", text_muted, text_dark)
    _draw_detail_row(draw, 726, "From: Demo Buyer (DEMO BANK)", "demobuyer@demo", text_muted, text_dark)

    _draw_centered_text(draw, 874, "POWERED BY UPI  •  SYNTHETIC DEMO", _load_font(16, bold=True), text_muted)

    img.save(output_path, format="JPEG", quality=76)
    return amount_bbox


def create_sample_2_edited(sample1_path: Path, output_path: Path) -> None:
    """Create a realistic pixel-edited ₹16,000 fake from Sample 1 with real ELA signature."""
    # Load already-compressed JPEG (quality=76) so background has Q76 DCT history.
    img = Image.open(sample1_path).convert("RGB")
    draw = ImageDraw.Draw(img)

    # Paint a slightly mismatched cover box over the ₹1,600 amount and write ₹16,000
    # in an alternate font weight/style — just like a phone photo-editor edit.
    patch_box = (112, 266, 428, 348)
    draw.rectangle(patch_box, fill=(246, 249, 253))

    edited_font = _load_font(64, bold=True, alt=True)
    _draw_centered_text(draw, 270, "₹16,000", edited_font, (12, 20, 38))

    # Save at higher JPEG quality (99) so the newly drawn ₹16,000 pixels have
    # sharp unquantized high-frequency edges -> strong ELA brightness anomaly!
    img.save(output_path, format="JPEG", quality=99)


def create_sample_3_no_sms(output_path: Path) -> None:
    """PhonePe-style ₹850 genuine-looking screenshot (valid 12-digit UTR, no SMS)."""
    purple = (95, 37, 159)
    bg = (245, 245, 248)
    card_bg = (255, 255, 255)
    text_dark = (23, 23, 33)
    text_muted = (107, 114, 128)
    border = (229, 231, 235)

    img = Image.new("RGB", (WIDTH, HEIGHT), bg)
    draw = ImageDraw.Draw(img)

    draw.rectangle((0, 0, WIDTH, 265), fill=purple)
    _draw_status_bar(draw, "11:22", (255, 255, 255))
    _draw_checkmark(draw, WIDTH // 2, 118, 40, (34, 197, 94))
    _draw_centered_text(draw, 174, "Transaction Successful", _load_font(26, bold=True), (255, 255, 255))
    _draw_centered_text(draw, 214, "28 Dec 2026 at 11:22 AM", _load_font(18, bold=False), (233, 213, 255))

    # Paid to card
    draw.rounded_rectangle((24, 290, WIDTH - 24, 466), radius=16, fill=card_bg, outline=border, width=2)
    draw.text((44, 312), "Paid to", fill=text_muted, font=_load_font(18, bold=False))
    draw.text((44, 344), "Sri Lakshmi Silver House", fill=text_dark, font=_load_font(24, bold=True))
    draw.text((44, 378), "srilakshmi@ybl", fill=text_muted, font=_load_font(18, bold=False))
    draw.text((WIDTH - 156, 338), "₹850", fill=text_dark, font=_load_font(44, bold=True))

    # Transfer details card
    draw.rounded_rectangle((24, 490, WIDTH - 24, 810), radius=16, fill=card_bg, outline=border, width=2)
    draw.text((44, 514), "Transfer Details", fill=text_dark, font=_load_font(22, bold=True))
    draw.line((44, 552, WIDTH - 44, 552), fill=border, width=2)
    _draw_detail_row(draw, 574, "Transaction ID", "T26122811220987654321", text_muted, text_dark)
    _draw_detail_row(draw, 654, "UTR", "636211445566", text_muted, text_dark)
    _draw_detail_row(draw, 734, "Debited from", "DEMO BANK •••• 1122", text_muted, text_dark)

    _draw_centered_text(draw, 874, "POWERED BY UPI  •  SYNTHETIC DEMO", _load_font(16, bold=True), text_muted)
    img.save(output_path, format="JPEG", quality=82)


def create_sample_4_short_utr(output_path: Path) -> None:
    """Paytm-style ₹1,200 fake screenshot with invalid 8-digit UTR."""
    bg = (240, 249, 255)
    card_bg = (255, 255, 255)
    blue = (2, 132, 199)
    text_dark = (15, 23, 42)
    text_muted = (100, 116, 139)
    border = (203, 213, 225)

    img = Image.new("RGB", (WIDTH, HEIGHT), bg)
    draw = ImageDraw.Draw(img)

    _draw_status_bar(draw, "11:30", text_dark)
    draw.rounded_rectangle((24, 72, WIDTH - 24, 824), radius=20, fill=card_bg, outline=border, width=2)

    _draw_centered_text(draw, 108, "Paid Successfully", _load_font(28, bold=True), text_dark)
    _draw_centered_text(draw, 162, "₹1,200", _load_font(60, bold=True), text_dark)
    _draw_checkmark(draw, WIDTH // 2, 268, 34, (22, 163, 74))
    _draw_centered_text(draw, 318, "28 Dec 2026, 11:30 AM", _load_font(18, bold=False), text_muted)

    draw.line((48, 366, WIDTH - 48, 366), fill=border, width=2)
    _draw_detail_row(draw, 392, "To", "Sri Lakshmi Silver House", text_muted, text_dark, left=48)
    _draw_detail_row(draw, 472, "UPI ID", "srilakshmi@paytm", text_muted, text_dark, left=48)
    _draw_detail_row(draw, 552, "UPI Ref No.", "61234567", text_muted, text_dark, left=48)
    _draw_detail_row(draw, 632, "From", "Demo Buyer • DEMO BANK", text_muted, text_dark, left=48)

    draw.rounded_rectangle((48, 726, WIDTH - 48, 782), radius=12, fill=blue)
    _draw_centered_text(draw, 742, "Share Receipt", _load_font(22, bold=True), (255, 255, 255))

    _draw_centered_text(draw, 874, "POWERED BY UPI  •  SYNTHETIC DEMO", _load_font(16, bold=True), text_muted)
    img.save(output_path, format="JPEG", quality=82)


def generate_all(output_dir: Path = SAMPLES_DIR) -> list[Path]:
    output_dir.mkdir(parents=True, exist_ok=True)
    p1 = output_dir / "1-genuine-1600.jpg"
    p2 = output_dir / "2-edited-16000.jpg"
    p3 = output_dir / "3-no-bank-sms-850.jpg"
    p4 = output_dir / "4-short-utr-1200.jpg"

    create_sample_1_genuine(p1)
    create_sample_2_edited(p1, p2)
    create_sample_3_no_sms(p3)
    create_sample_4_short_utr(p4)
    return [p1, p2, p3, p4]


if __name__ == "__main__":
    paths = generate_all()
    for p in paths:
        print(f"Generated {p} ({p.stat().st_size:,} bytes)")
