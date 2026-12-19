# Data Provenance Policy

Every extracted or imported transport/document record preserves explicit provenance metadata:

- `MANUAL_ENTRY`: Entered directly by authorized school staff or learners.
- `PDF_TEXT_EXTRACTION`: Extracted deterministically from embedded PDF text.
- `OCR_EXTRACTION`: Extracted via local OCR fallback.
- `USER_DOCUMENT`: Uploaded private file awaiting or having completed internal school review.
- `MOCK_MORTH`: Retrieved from the local synthetic Mock MoRTH service (`synthetic=True`).
- `AUTHORIZED_OFFICIAL_API`: Reserved for future credentialed NAPIX integration.

## Non-Conflation Guarantees
- High extraction confidence does not imply document authenticity or government verification.
- Matching `MOCK_MORTH` responses are explicitly badged `Synthetic` and never represent live government verification.
- Approved local profile data is never silently overwritten by unreviewed extractions or incomplete external responses.
