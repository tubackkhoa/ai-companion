import io

import pytest
from PIL import Image

from app.services.multimodal.validation import ImageValidationError, validate_and_normalize

LIMITS = dict(max_bytes=5 * 1024 * 1024, max_pixels=40_000_000, max_side=512)


def _png(w=800, h=600, exif=False) -> bytes:
    img = Image.new("RGB", (w, h), (200, 100, 50))
    buf = io.BytesIO()
    if exif:
        ex = Image.Exif()
        ex[0x010F] = "SecretCameraMaker"  # Make
        ex[0x0112] = 6  # orientation: rotate 90
        img.save(buf, format="JPEG", exif=ex)
    else:
        img.save(buf, format="PNG")
    return buf.getvalue()


def test_valid_png_normalized_to_webp_and_downscaled():
    out = validate_and_normalize(_png(), **LIMITS)
    assert out.mime_type == "image/webp" and max(out.width, out.height) == 512
    assert len(out.sha256) == 64


def test_exif_stripped_and_orientation_applied():
    out = validate_and_normalize(_png(800, 600, exif=True), **LIMITS)
    assert b"SecretCameraMaker" not in out.data
    assert out.height > out.width  # rotated per EXIF orientation


def test_rejects_non_image_bytes():
    with pytest.raises(ImageValidationError):
        validate_and_normalize(b"%PDF-1.7 not an image", **LIMITS)


def test_rejects_spoofed_magic_bytes():
    with pytest.raises(ImageValidationError):
        validate_and_normalize(b"\x89PNG\r\n\x1a\n" + b"garbage" * 100, **LIMITS)


def test_rejects_oversize():
    with pytest.raises(ImageValidationError):
        validate_and_normalize(_png(), max_bytes=100, max_pixels=40_000_000, max_side=512)


def test_rejects_decompression_bomb():
    with pytest.raises(ImageValidationError):
        validate_and_normalize(_png(3000, 3000), max_bytes=50_000_000, max_pixels=1_000_000, max_side=512)
