"""Image text reading (OCR) for screenshots, posters and forwarded images.

One way in for every channel: read_text(), which checks the image, shrinks a large
one, and calls the provider named in OCR_PROVIDER. Verity never judges an image: the
text read from it is matched like a forwarded message, so the reply is an INEC
statement, a published fact-check, or "we can't confirm this yet".

Images and the text read from them are never written to disk or logged here.
OCR_PROVIDER=rapidocr runs RapidOCR on this server (no image leaves it). Its models
are loaded on the first image only, so the server's memory grows only when used.
"""

from __future__ import annotations

import io
import logging
import threading
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeout
from typing import Callable

MAX_BYTES = 8 * 1024 * 1024
MAX_PIXELS = 40_000_000  # refuse decompression bombs before decoding
MAX_SIDE = 2000  # larger images are shrunk first: faster, and text stays readable
MIN_SCORE = 0.5  # text boxes the reader is less sure of are dropped
ACCEPTED = ("image/jpeg", "image/png", "image/webp")


class OcrError(Exception):
    CODES = ("image_failed", "unsupported_image")

    def __init__(self, code: str, message: str = ""):
        if code not in self.CODES:
            raise ValueError(f"unknown OCR error code {code!r}")
        super().__init__(message or code)
        self.code = code
        self.message = message or code


# fn(rgb_png_bytes, settings) -> list of (text, score)
ProviderFn = Callable[[bytes, object], "list[tuple[str, float]]"]
_PROVIDERS: dict[str, ProviderFn] = {}
_POOL = ThreadPoolExecutor(max_workers=1, thread_name_prefix="ocr")


def register_provider(name: str, fn: ProviderFn) -> None:
    _PROVIDERS[name] = fn


def providers() -> list[str]:
    return sorted(_PROVIDERS)


def enabled(settings) -> bool:
    return (getattr(settings, "ocr_provider", "") or "") in _PROVIDERS


def prepare(image: bytes, mime_type: str | None = None) -> bytes:
    """Check the image and return it as PNG, shrunk to at most MAX_SIDE pixels a side."""
    if not image:
        raise OcrError("unsupported_image", "empty image")
    if len(image) > MAX_BYTES:
        raise OcrError("unsupported_image", "image too large")
    mime = (mime_type or "").split(";")[0].strip().lower()
    if mime and mime not in ACCEPTED:
        raise OcrError("unsupported_image", f"unsupported image type {mime}")
    from PIL import Image, UnidentifiedImageError

    try:
        with Image.open(io.BytesIO(image)) as img:
            if img.width * img.height > MAX_PIXELS:
                raise OcrError("unsupported_image", "image has too many pixels")
            img = img.convert("RGB")
            if max(img.size) > MAX_SIDE:
                img.thumbnail((MAX_SIDE, MAX_SIDE))
            out = io.BytesIO()
            img.save(out, format="PNG")
            return out.getvalue()
    except OcrError:
        raise
    except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError) as exc:
        raise OcrError("unsupported_image", "not a readable image") from exc


def read_text(image: bytes, mime_type: str | None, settings) -> str:
    """The text in the image, in reading order, as one line. "" when none is found."""
    return " ".join(read_lines(image, mime_type, settings))


def segments(lines: list[str], max_run: int = 3, limit: int = 60) -> list[str]:
    """Each line, and each run of 2 to max_run consecutive lines: a screenshot's headline is
    usually a few lines among others (a page name, "share this", the time)."""
    out: list[str] = []
    for size in range(1, max_run + 1):
        for start in range(0, len(lines) - size + 1):
            out.append(" ".join(lines[start:start + size]))
            if len(out) >= limit:
                return out
    return out


def read_lines(image: bytes, mime_type: str | None, settings) -> list[str]:
    """The lines of text in the image, in reading order."""
    name = getattr(settings, "ocr_provider", "") or ""
    fn = _PROVIDERS.get(name)
    if fn is None:
        raise OcrError("image_failed", f"OCR_PROVIDER {name or 'unset'} is not available")
    png = prepare(image, mime_type)
    timeout = float(getattr(settings, "ocr_timeout", 20.0) or 20.0)
    future = _POOL.submit(fn, png, settings)
    try:
        boxes = future.result(timeout=timeout)
    except FutureTimeout as exc:
        raise OcrError("image_failed", "reading the image took too long") from exc
    except OcrError:
        raise
    except Exception as exc:  # noqa: BLE001
        raise OcrError("image_failed", f"OCR failed: {type(exc).__name__}") from exc
    return [text.strip() for text, score in boxes if text and text.strip() and score >= MIN_SCORE]


# -- RapidOCR (runs on this server) -----------------------------------------------------

_rapid = None
_rapid_lock = threading.Lock()

# Settings that keep RapidOCR inside a 512 MB server. Its defaults scale the text
# detector so an image's SHORT side is at least 736 px and use a thread per CPU of the
# host; one 1080 px poster then got the Render server killed for memory. Capping the
# LONG side at 736 px, one thread, one line at a time and no rotation model kept the
# whole app under about 410 MB in tests, and still read a phone screenshot
# (1080 x 2340) and a poster word for word.
RAPIDOCR_PARAMS = {
    "Global.use_cls": False,
    "Det.limit_type": "max",
    "Det.limit_side_len": 736,
    "Rec.rec_batch_num": 1,
    "EngineConfig.onnxruntime.intra_op_num_threads": 1,
    "EngineConfig.onnxruntime.inter_op_num_threads": 1,
}


def _rapidocr(png: bytes, settings) -> list[tuple[str, float]]:
    global _rapid
    with _rapid_lock:
        if _rapid is None:
            from rapidocr import RapidOCR

            # RapidOCR logs model paths at INFO; it never sees anything personal, but keep it quiet.
            logging.getLogger("RapidOCR").setLevel(logging.WARNING)
            _rapid = RapidOCR(params=RAPIDOCR_PARAMS)
        result = _rapid(png)
    texts = getattr(result, "txts", None) or ()
    scores = getattr(result, "scores", None) or ()
    return [(t, float(s)) for t, s in zip(texts, scores)]


register_provider("rapidocr", _rapidocr)
