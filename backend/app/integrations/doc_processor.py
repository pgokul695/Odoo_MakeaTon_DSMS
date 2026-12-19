"""Local PDF text extraction, optional local OCR fallback, and deterministic field extraction."""

from dataclasses import dataclass, field
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
from typing import Any, Protocol

MAX_PDF_PAGES = 10
SUBPROCESS_TIMEOUT = 8


class DocumentProcessingError(Exception):
    pass


@dataclass(frozen=True)
class ExtractionOutput:
    source_type: str  # PDF_TEXT_EXTRACTION | OCR_EXTRACTION | MANUAL_ENTRY
    engine: str
    raw_text: str
    page_count: int
    metadata: dict[str, Any] = field(default_factory=dict)


class OcrProvider(Protocol):
    name: str
    def extract_image_text(self, image_path: Path) -> str: ...


class TesseractCliOcrProvider:
    name = "tesseract"

    def extract_image_text(self, image_path: Path) -> str:
        proc = subprocess.run(
            ["tesseract", str(image_path), "stdout", "--psm", "6"],
            capture_output=True,
            text=True,
            timeout=SUBPROCESS_TIMEOUT,
            check=False,
        )
        if proc.returncode != 0:
            raise DocumentProcessingError(
                f"Tesseract OCR failed: {proc.stderr.strip()[:200]}"
            )
        return proc.stdout.strip()


def get_ocr_provider() -> OcrProvider | None:
    if shutil.which("tesseract"):
        return TesseractCliOcrProvider()
    return None


def _extract_pdf_with_fitz(pdf_path: Path) -> tuple[str, int]:
    import fitz  # type: ignore

    doc = fitz.open(str(pdf_path))
    if doc.needs_pass:
        raise DocumentProcessingError("Password-protected PDF cannot be processed")
    page_count = min(len(doc), MAX_PDF_PAGES)
    pages_text = [doc[i].get_text("text") for i in range(page_count)]
    return "\n".join(pages_text).strip(), len(doc)


def _extract_pdf_with_poppler(pdf_path: Path) -> tuple[str, int]:
    if not shutil.which("pdftotext"):
        raise DocumentProcessingError("No PDF text extractor available on host")
    page_count = 1
    if shutil.which("pdfinfo"):
        info = subprocess.run(
            ["pdfinfo", str(pdf_path)],
            capture_output=True,
            text=True,
            timeout=SUBPROCESS_TIMEOUT,
            check=False,
        )
        if info.returncode != 0:
            raise DocumentProcessingError("Malformed or unreadable PDF document")
        if re.search(r"^Encrypted:\s*yes", info.stdout, re.MULTILINE | re.IGNORECASE):
            raise DocumentProcessingError("Password-protected PDF cannot be processed")
        m = re.search(r"^Pages:\s*(\d+)", info.stdout, re.MULTILINE)
        if m:
            page_count = int(m.group(1))

    proc = subprocess.run(
        ["pdftotext", "-f", "1", "-l", str(min(page_count, MAX_PDF_PAGES)), str(pdf_path), "-"],
        capture_output=True,
        text=True,
        timeout=SUBPROCESS_TIMEOUT,
        check=False,
    )
    if proc.returncode != 0:
        raise DocumentProcessingError("Failed to extract text from PDF")
    return proc.stdout.strip(), page_count


def _render_pdf_pages_for_ocr(pdf_path: Path, out_dir: Path, max_pages: int = 3) -> list[Path]:
    if not shutil.which("pdftoppm"):
        return []
    prefix = out_dir / "page"
    proc = subprocess.run(
        ["pdftoppm", "-png", "-r", "150", "-f", "1", "-l", str(max_pages), str(pdf_path), str(prefix)],
        capture_output=True,
        text=True,
        timeout=SUBPROCESS_TIMEOUT,
        check=False,
    )
    if proc.returncode != 0:
        return []
    return sorted(out_dir.glob("page-*.png"))


def extract_document_text(
    file_path: Path,
    mime_type: str,
    ocr_provider: OcrProvider | None = None,
) -> ExtractionOutput:
    """Extract embedded PDF text first, falling back to local OCR only when required."""
    ocr = ocr_provider if ocr_provider is not None else get_ocr_provider()

    if mime_type == "application/pdf":
        try:
            text, page_count = _extract_pdf_with_fitz(file_path)
            engine = "pymupdf"
        except ImportError:
            text, page_count = _extract_pdf_with_poppler(file_path)
            engine = "poppler_pdftotext"

        if len(text.strip()) >= 20:
            return ExtractionOutput(
                source_type="PDF_TEXT_EXTRACTION",
                engine=engine,
                raw_text=text,
                page_count=page_count,
                metadata={"ocr_used": False},
            )

        if ocr is None:
            raise DocumentProcessingError(
                "PDF has no usable embedded text and no local OCR engine is installed"
            )

        with tempfile.TemporaryDirectory() as tmp:
            images = _render_pdf_pages_for_ocr(file_path, Path(tmp))
            if not images:
                raise DocumentProcessingError("Unable to render PDF pages for OCR")
            ocr_texts = [ocr.extract_image_text(img) for img in images]
            combined = "\n".join(t for t in ocr_texts if t).strip()
            return ExtractionOutput(
                source_type="OCR_EXTRACTION",
                engine=ocr.name,
                raw_text=combined,
                page_count=page_count,
                metadata={"ocr_used": True, "pages_ocred": len(images)},
            )

    if mime_type in ("image/jpeg", "image/png", "image/webp"):
        if ocr is None:
            raise DocumentProcessingError(
                "Local OCR engine (tesseract) is not installed on host; manual review required"
            )
        text = ocr.extract_image_text(file_path)
        return ExtractionOutput(
            source_type="OCR_EXTRACTION",
            engine=ocr.name,
            raw_text=text,
            page_count=1,
            metadata={"ocr_used": True},
        )

    raise DocumentProcessingError(f"Unsupported mime type for processing: {mime_type}")


def classify_document(text: str, category_hint: str) -> str:
    lower = text.lower()
    if category_hint in ("learner_licence",) or "learner" in lower and "licence" in lower:
        return "learner_licence"
    if category_hint in ("driving_licence",) or "driving licence" in lower or "dl no" in lower:
        return "driving_licence"
    if category_hint == "rc" or "registration certificate" in lower or "chassis" in lower:
        return "rc"
    if category_hint == "insurance" or "policy" in lower and ("insur" in lower or "valid upto" in lower):
        return "insurance"
    if category_hint == "puc" or "pollution" in lower or "puc" in lower:
        return "puc"
    if category_hint == "echallan" or "challan" in lower:
        return "echallan"
    if category_hint in ("application_ack", "rto_appointment") or "appointment" in lower:
        return "rto_appointment" if "appointment" in lower else "application_ack"
    return "unknown"


def _normalize_date(raw: str) -> str | None:
    m = re.match(r"^(\d{4})[-/](\d{2})[-/](\d{2})$", raw.strip())
    if m:
        return f"{m.group(1)}-{m.group(2)}-{m.group(3)}"
    m2 = re.match(r"^(\d{2})[-/](\d{2})[-/](\d{4})$", raw.strip())
    if m2:
        return f"{m2.group(3)}-{m2.group(2)}-{m2.group(1)}"
    return None


def _field_entry(
    name: str, raw: str | None, normalized: str | None, confidence: float, candidates: list[str] | None = None
) -> dict[str, Any]:
    cands = list(dict.fromkeys(candidates or []))
    return {
        "field_name": name,
        "raw_value": raw,
        "normalized_value": normalized,
        "confidence": confidence,
        "ambiguous": len(cands) > 1,
        "candidates": cands,
        "approved": False,
        "approved_value": None,
    }


def extract_structured_fields(text: str, doc_type: str) -> list[dict[str, Any]]:
    """Deterministic regex & label-value field extraction without fabricating missing data."""
    fields: list[dict[str, Any]] = []

    reg_matches = re.findall(r"\b[A-Z]{2}\s?\d{2}\s?[A-Z]{1,2}\s?\d{4}\b", text.upper())
    reg_norm = [re.sub(r"\s+", "", r) for r in reg_matches]

    dl_matches = re.findall(
        r"\b(?:SYN-DL-\d{4}-\d{4}|[A-Z]{2}\d{2}\s?\d{4}\d{7})\b", text.upper()
    )
    ll_matches = re.findall(r"\bSYN-LL-\d{4}-\d{4}\b", text.upper())
    date_matches = re.findall(r"\b(?:\d{4}[-/]\d{2}[-/]\d{2}|\d{2}[-/]\d{2}[-/]\d{4})\b", text)
    norm_dates = [d for d in (_normalize_date(x) for x in date_matches) if d]

    if doc_type in ("rc", "insurance", "puc", "echallan") and reg_norm:
        fields.append(
            _field_entry("registration_number", reg_matches[0], reg_norm[0], 0.9, reg_norm)
        )

    if doc_type == "driving_licence":
        if dl_matches:
            fields.append(
                _field_entry("licence_number", dl_matches[0], re.sub(r"\s+", "", dl_matches[0]), 0.9, dl_matches)
            )
        m_name = re.search(r"(?:Name|Holder)\s*[:\-]\s*([A-Za-z][A-Za-z\s]{1,60})", text, re.IGNORECASE)
        if m_name:
            val = m_name.group(1).strip().splitlines()[0].strip()
            fields.append(_field_entry("holder_name", val, val, 0.85))
        m_valid = re.search(
            r"(?:Valid\s*(?:Upto|Till)|Expiry)\s*[:\-]\s*(\d{4}[-/]\d{2}[-/]\d{2}|\d{2}[-/]\d{2}[-/]\d{4})",
            text,
            re.IGNORECASE,
        )
        if m_valid:
            fields.append(
                _field_entry("valid_upto", m_valid.group(1), _normalize_date(m_valid.group(1)), 0.88)
            )
        elif norm_dates:
            fields.append(_field_entry("dates_found", date_matches[0], norm_dates[-1], 0.6, norm_dates))

    elif doc_type == "learner_licence":
        if ll_matches:
            fields.append(
                _field_entry("learner_licence_number", ll_matches[0], ll_matches[0], 0.92, ll_matches)
            )
        m_name = re.search(r"(?:Name|Holder)\s*[:\-]\s*([A-Za-z][A-Za-z\s]{1,60})", text, re.IGNORECASE)
        if m_name:
            val = m_name.group(1).strip().splitlines()[0].strip()
            fields.append(_field_entry("holder_name", val, val, 0.85))
        m_exp = re.search(
            r"(?:Expiry|Valid\s*Upto)\s*[:\-]\s*(\d{4}[-/]\d{2}[-/]\d{2}|\d{2}[-/]\d{2}[-/]\d{4})",
            text,
            re.IGNORECASE,
        )
        if m_exp:
            fields.append(
                _field_entry("expiry_date", m_exp.group(1), _normalize_date(m_exp.group(1)), 0.88)
            )

    elif doc_type == "insurance":
        m_pol = re.search(r"Policy\s*(?:No|Number|#)?\s*[:\-]\s*([A-Z0-9\-/]{5,30})", text, re.IGNORECASE)
        if m_pol:
            fields.append(_field_entry("policy_number", m_pol.group(1), m_pol.group(1).upper(), 0.88))
        if norm_dates:
            fields.append(_field_entry("valid_upto", date_matches[-1], norm_dates[-1], 0.72, norm_dates))

    elif doc_type == "echallan":
        m_ch = re.search(r"(?:Challan\s*(?:No|Number)?)\s*[:\-]\s*([A-Z0-9\-]{5,30})", text, re.IGNORECASE)
        if m_ch:
            fields.append(_field_entry("challan_number", m_ch.group(1), m_ch.group(1).upper(), 0.9))
        m_amt = re.search(r"(?:Amount|Fine)\s*[:\-]?\s*(?:INR|Rs\.?|₹)?\s*(\d+)", text, re.IGNORECASE)
        if m_amt:
            fields.append(_field_entry("amount_inr", m_amt.group(1), m_amt.group(1), 0.85))

    elif doc_type == "rc":
        m_fuel = re.search(r"Fuel\s*[:\-]\s*(PETROL|DIESEL|ELECTRIC|CNG)", text, re.IGNORECASE)
        if m_fuel:
            fields.append(_field_entry("fuel_type", m_fuel.group(1), m_fuel.group(1).upper(), 0.9))
        m_cls = re.search(r"(?:Class|Category)\s*[:\-]\s*([A-Z0-9\-]{2,15})", text, re.IGNORECASE)
        if m_cls:
            fields.append(_field_entry("vehicle_class", m_cls.group(1), m_cls.group(1).upper(), 0.85))

    return fields
