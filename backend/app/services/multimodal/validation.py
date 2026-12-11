"""Upload validation: magic bytes → Pillow verify → re-encode to WebP (strips EXIF/metadata),
apply EXIF orientation, downscale. Rejects anything that is not a real JPEG/PNG/WebP/GIF image."""

from __future__ import annotations

import hashlib
import io
from dataclasses import dataclass

from PIL import Image, ImageOps, UnidentifiedImageError

ALLOWED = {"jpeg": "image/jpeg", "png": "image/png", "webp": "image/webp", "gif": "image/gif"}


class ImageValidationError(ValueError):
    pass


@dataclass(slots=True)
class NormalizedImage:
    data: bytes
    mime_type: str
    width: int
    height: int
    sha256: str


def sniff_format(head: bytes) -> str | None:
    if head.startswith(b"\xff\xd8\xff"):
        return "jpeg"
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "webp"
    if head[:6] in (b"GIF87a", b"GIF89a"):
        return "gif"
    return None


def validate_and_normalize(data: bytes, *, max_bytes: int, max_pixels: int, max_side: int) -> NormalizedImage:
    if not data:
        raise ImageValidationError("Empty file")
    if len(data) > max_bytes:
        raise ImageValidationError(f"Image is larger than {max_bytes // (1024 * 1024)} MB")
    fmt = sniff_format(data[:16])
    if fmt is None:
        raise ImageValidationError("Unsupported image type (allowed: JPEG, PNG, WebP, GIF)")

    Image.MAX_IMAGE_PIXELS = max_pixels
    try:
        with Image.open(io.BytesIO(data)) as probe:
            if (probe.format or "").lower() not in ALLOWED:
                raise ImageValidationError("Unsupported image type")
            if probe.width * probe.height > max_pixels:
                raise ImageValidationError("Image dimensions are too large")
            probe.verify()
        with Image.open(io.BytesIO(data)) as img:
            img.seek(0)  # first frame for animated GIF/WebP
            img = ImageOps.exif_transpose(img)
            img = img.convert("RGBA" if img.mode in ("RGBA", "LA", "P") and "transparency" in img.info or img.mode == "RGBA" else "RGB")
            img.thumbnail((max_side, max_side), Image.Resampling.LANCZOS)
            out = io.BytesIO()
            img.save(out, format="WEBP", quality=86, method=4)  # no exif= → metadata stripped
            w, h = img.size
    except (UnidentifiedImageError, Image.DecompressionBombError, OSError, SyntaxError) as e:
        raise ImageValidationError("The file is not a valid image") from e
    encoded = out.getvalue()
    return NormalizedImage(encoded, "image/webp", w, h, hashlib.sha256(encoded).hexdigest())
