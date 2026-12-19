# Document Processing Pipeline

## Architecture (`backend/app/integrations/doc_processor.py`, `backend/app/modules/documents.py`)
1. **Upload & Validation**: Accepts `application/pdf`, `image/jpeg`, `image/png`, `image/webp` up to 5 MB, validating both MIME type and magic bytes. Stored privately in `backend/.uploads/`.
2. **Embedded PDF Text Extraction First**: Uses `fitz` (PyMuPDF) when installed, or Poppler `pdfinfo` + `pdftotext` (`/usr/bin/pdftotext`), bounded to 10 pages and 8s timeout. Password-protected PDFs are rejected without bypassing encryption.
3. **Local OCR Fallback**: Applied only when a PDF lacks usable embedded text or when an image is uploaded. Uses `OcrProvider` (`TesseractCliOcrProvider` via local `tesseract` binary). Never sends documents to external AI/OCR APIs. Missing OCR binaries degrade gracefully (`FAILED` job with clear message; manual review remains available).
4. **Deterministic Field Extraction**: Regex + label-value matching + date/identifier normalization for `rc`, `driving_licence`, `learner_licence`, `insurance`, `puc`, `echallan`, `application_ack`, and `rto_appointment`.
5. **Mandatory Human Review**: Staff inspect the original document alongside extracted fields in `/documents`, edit/approve/reject individual fields, and optionally apply approved licence status to the `Learner` profile.
