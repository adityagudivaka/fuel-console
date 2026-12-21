"""Firm logo processing — untrusted uploads are decoded, size-limited and re-encoded as PNG.

Re-encoding strips metadata / embedded payloads (and SVG is never accepted, so no script can
ride along in the logo). The result is small enough to live in a Firestore config document.
"""
import base64
import io

from PIL import Image, UnidentifiedImageError

MAX_UPLOAD = 2 * 1024 * 1024          # bytes accepted from the browser
MAX_PIXELS = 25_000_000                # decompression-bomb guard
MAX_SIDE = 256                         # stored logo is at most 256×256
MAX_STORED = 300 * 1024                # Firestore docs are capped at 1 MiB


def process_logo(raw: bytes) -> dict:
    """Return {"b64", "mime", "w", "h"} or raise ValueError with a user-facing message."""
    if not raw:
        raise ValueError("Empty file.")
    if len(raw) > MAX_UPLOAD:
        raise ValueError("Logo file is larger than 2 MB.")
    old = Image.MAX_IMAGE_PIXELS
    Image.MAX_IMAGE_PIXELS = MAX_PIXELS
    try:
        with Image.open(io.BytesIO(raw)) as probe:
            if probe.format not in ("PNG", "JPEG", "WEBP"):
                raise ValueError("Use a PNG, JPG or WEBP image.")
            probe.verify()
        with Image.open(io.BytesIO(raw)) as im:
            im.load()
            im = im.convert("RGBA")
            im.thumbnail((MAX_SIDE, MAX_SIDE))
            out = io.BytesIO()
            im.save(out, format="PNG", optimize=True)
    except (UnidentifiedImageError, Image.DecompressionBombError, OSError, SyntaxError):
        raise ValueError("That file is not a valid image.") from None
    finally:
        Image.MAX_IMAGE_PIXELS = old
    data = out.getvalue()
    if len(data) > MAX_STORED:
        raise ValueError("Logo is too detailed — please upload a simpler image.")
    return {"b64": base64.b64encode(data).decode("ascii"), "mime": "image/png",
            "w": im.width, "h": im.height}
