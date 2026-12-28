"""Native text extraction, page-level OCR fallback, and geometric evidence."""
from dataclasses import dataclass, asdict
from io import BytesIO
import csv
import subprocess
import tempfile
from pathlib import Path
import fitz
from PIL import Image, ImageOps

class DocumentError(ValueError):
    """Permanent invalid input, never retry automatically."""

@dataclass
class Word:
    text: str
    box: tuple[float, float, float, float]  # normalised 0–1
    confidence: float | None

@dataclass
class Page:
    number: int
    source: str
    text: str
    words: list[Word]

    def json(self):
        return asdict(self)

def detect_type(blob: bytes) -> str:
    if blob.startswith(b"%PDF-"):
        return "pdf"
    if blob.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if blob.startswith(b"\xff\xd8\xff"):
        return "jpeg"
    raise DocumentError("Only valid PDF, PNG and JPEG uploads are supported.")

def ocr_image(image: Image.Image, page_no: int) -> Page:
    # PIL enforces bounded pixel count before expensive operations.
    if image.width * image.height > 24_000_000:
        raise DocumentError("Image exceeds 24 million pixels.")
    image = ImageOps.autocontrast(ImageOps.grayscale(image))
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / "scan.png"
        image.save(path)
        result = subprocess.run(
            ["tesseract", str(path), "stdout", "-l", "eng", "--psm", "6", "tsv"],
            capture_output=True, text=True, timeout=25, check=True,
        )
    groups: dict[tuple[str, ...], list[str]] = {}
    words = []
    for row in csv.DictReader(result.stdout.splitlines(), delimiter="\t"):
        word = row.get("text", "").strip()
        if not word:
            continue
        x, y, w, h = (int(row[k]) for k in ("left", "top", "width", "height"))
        conf = max(0., min(100., float(row["conf"]))) / 100
        words.append(Word(word, (x/image.width, y/image.height, (x+w)/image.width, (y+h)/image.height), conf))
        key = tuple(row[k] for k in ("block_num", "par_num", "line_num"))
        groups.setdefault(key, []).append(word)
    return Page(page_no, "ocr", "\n".join(" ".join(line) for line in groups.values()), words)

def extract_pages(blob: bytes, max_pages: int = 8) -> list[Page]:
    kind = detect_type(blob)
    if kind != "pdf":
        try:
            with Image.open(BytesIO(blob)) as image:
                return [ocr_image(image, 1)]
        except (OSError, Image.DecompressionBombError) as exc:
            raise DocumentError("Corrupt or oversized image.") from exc
    try:
        with fitz.open(stream=blob, filetype="pdf") as doc:
            if doc.needs_pass or not 1 <= doc.page_count <= max_pages:
                raise DocumentError(f"Encrypted, empty or oversized PDF (maximum {max_pages} pages).")
            result = []
            for idx, page in enumerate(doc):
                raw = page.get_text("text", sort=True)
                if len(raw.strip()) >= 35:
                    w, h = page.rect.width, page.rect.height
                    words = [Word(word[4], (word[0]/w,word[1]/h,word[2]/w,word[3]/h), None)
                             for word in page.get_text("words", sort=True)]
                    result.append(Page(idx+1, "native", raw, words))
                else:
                    # Scale each scanned page to fit a bounded pixel budget.
                    scale = min(2.5, (12_000_000/(page.rect.width*page.rect.height)) ** 0.5)
                    pix = page.get_pixmap(matrix=fitz.Matrix(scale, scale), alpha=False)
                    result.append(ocr_image(Image.frombytes("RGB", (pix.width,pix.height), pix.samples), idx+1))
            return result
    except (fitz.FileDataError, RuntimeError, ValueError) as exc:
        if isinstance(exc, DocumentError):
            raise
        raise DocumentError("PDF could not be read.") from exc
