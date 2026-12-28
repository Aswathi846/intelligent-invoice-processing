"""Bounded, static PNG previews; never embed an uploaded PDF or active document."""
from io import BytesIO
import fitz
from PIL import Image
from app.ocr import detect_type, DocumentError

def render_preview(blob: bytes, number: int, max_pages: int) -> tuple[bytes, int, bool]:
    kind = detect_type(blob)
    try:
        if kind == "pdf":
            with fitz.open(stream=blob, filetype="pdf") as document:
                count = document.page_count
                if document.needs_pass or not 1 <= count <= max_pages:
                    raise DocumentError("Preview is unavailable for encrypted or oversized PDFs.")
                if not 1 <= number <= count:
                    raise DocumentError("Page does not exist.")
                page = document[number - 1]
                scale = min(2.0, 1600 / max(page.rect.width, page.rect.height))
                pixmap = page.get_pixmap(matrix=fitz.Matrix(scale, scale), colorspace=fitz.csRGB, alpha=False)
                # Native PDF evidence has unrotated coordinates; avoid misleading overlays.
                return pixmap.tobytes("png"), count, page.rotation == 0
        if number != 1:
            raise DocumentError("Page does not exist.")
        with Image.open(BytesIO(blob)) as source:
            if source.width * source.height > 24_000_000:
                raise DocumentError("Image exceeds 24 million pixels.")
            source.thumbnail((1600, 1600))
            result = BytesIO()
            source.convert("RGB").save(result, format="PNG")
            return result.getvalue(), 1, True
    except DocumentError:
        raise
    except (OSError, RuntimeError, ValueError, Image.DecompressionBombError) as exc:
        raise DocumentError("Document could not be previewed.") from exc
