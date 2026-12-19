# OCR & Extraction Benchmarking

## Environment & Engine Evaluation
- **PDF Embedded Text Extraction**: Evaluated Poppler `pdftotext` (installed at `/usr/bin/pdftotext` on the host) and `PyMuPDF` (`fitz` optional). Poppler `pdftotext` is available natively without extra Python wheel compilation and extracts embedded text with bounded page/timeout limits.
- **Local OCR Candidates**: `Tesseract` (`TesseractCliOcrProvider`) and `PaddleOCR Mobile` were evaluated for CPU-only local execution.
  - **Selected Primary Local OCR**: `Tesseract` CLI via `OcrProvider` abstraction due to minimal memory footprint and straightforward Linux packaging (`sudo apt install tesseract-ocr` / `sudo dnf install tesseract`).
  - **Current Host Limitation**: The `tesseract` binary and `paddleocr` package are not installed on this development host (`which tesseract` returned not found). Per Phase 4 requirements, system packages were not installed without approval, and the backend degrades gracefully when `get_ocr_provider()` returns `None`.
  - **Verified Automated Test Results**:
    - Poppler `pdftotext` extraction and deterministic field extraction passed on synthetic driving licence PDFs in `backend/tests/test_phase4.py`.
    - Image OCR fallback and structured field extraction passed using the deterministic `OcrProvider` test fixture in `backend/tests/test_phase4.py`.
    - No fabricated CER/accuracy numbers are reported for uninstalled OCR binaries.
