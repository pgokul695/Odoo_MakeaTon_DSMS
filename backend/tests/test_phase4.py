import base64
import sys
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.db.models import Audit, School
from app.integrations import doc_processor
from app.integrations.morth import MockTransportProvider
from app.modules import transport as transport_mod
from tests.test_foundation import login


def _make_synthetic_pdf(text_line: str) -> bytes:
    escaped = text_line.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
    stream = f"BT /F1 12 Tf 72 720 Td ({escaped}) Tj ET".encode("latin-1")
    objs = [
        b"1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n",
        b"2 0 obj << /Type /Pages /Kids [3 0 R] /Count 1 >> endobj\n",
        b"3 0 obj << /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >> endobj\n",
        f"4 0 obj << /Length {len(stream)} >> stream\n".encode("latin-1")
        + stream
        + b"\nendstream endobj\n",
        b"5 0 obj << /Type /Font /Subtype /Type1 /BaseFont /Helvetica >> endobj\n",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for o in objs:
        offsets.append(len(out))
        out.extend(o)
    xref_pos = len(out)
    out.extend(f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode("latin-1"))
    for off in offsets:
        out.extend(f"{off:010d} 00000 n \n".encode("latin-1"))
    out.extend(
        f"trailer << /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF".encode(
            "latin-1"
        )
    )
    return bytes(out)


def _load_mock_morth():
    mock_root = str(Path(__file__).resolve().parents[2] / "services/mock-morth")
    saved_modules = {k: sys.modules.pop(k) for k in list(sys.modules) if k == "app" or k.startswith("app.")}
    sys.path.insert(0, mock_root)
    try:
        from app.main import app as mock_app  # type: ignore
        from app.storage.fixtures import store as mock_store  # type: ignore
        return mock_app, mock_store
    finally:
        sys.path.remove(mock_root)
        for k in [k for k in list(sys.modules) if k == "app" or k.startswith("app.")]:
            sys.modules.pop(k, None)
        sys.modules.update(saved_modules)


def test_transport_provider_and_reconciliation(client, db, monkeypatch):
    mock_app, mock_store = _load_mock_morth()

    mock_store.reset()
    mock_client = TestClient(mock_app)
    monkeypatch.setattr(
        transport_mod,
        "get_transport_provider",
        lambda: MockTransportProvider(client=mock_client),
    )

    c = client
    s1 = login(c, "owner", "firstgear")
    hilltop = db.scalar(select(School).filter_by(slug="hilltop"))

    # Health
    h = c.get(f"/api/v1/schools/{s1['id']}/transport/health")
    assert h.status_code == 200 and h.json()["available"] is True

    # VAHAN lookup + idempotent second lookup
    v1 = c.post(
        f"/api/v1/schools/{s1['id']}/transport/vahan/lookup",
        json={"registration_number": "ZZ00XX0001"},
    )
    assert v1.status_code == 200
    assert v1.json()["outcome"] == "CREATED"
    assert v1.json()["record"]["synthetic"] is True

    v2 = c.post(
        f"/api/v1/schools/{s1['id']}/transport/vahan/lookup",
        json={"registration_number": "ZZ00XX0001"},
    )
    assert v2.status_code == 200
    assert v2.json()["outcome"] == "UNCHANGED"

    # Cross-school isolation
    assert (
        c.get(f"/api/v1/schools/{hilltop.id}/transport/records").status_code == 403
    )

    # SARATHI LL lookup + review updating learner status
    learners = c.get(f"/api/v1/schools/{s1['id']}/learners").json()
    dev = next(l for l in learners if "Dev" in l["name"])
    ll = c.post(
        f"/api/v1/schools/{s1['id']}/transport/sarathi/ll-lookup",
        json={
            "licence_number": "SYN-LL-2026-0001",
            "date_of_birth": "2004-09-12",
            "learner_id": dev["id"],
        },
    )
    assert ll.status_code == 200
    rec_id = ll.json()["record"]["id"]
    rev = c.post(
        f"/api/v1/schools/{s1['id']}/transport/records/{rec_id}/review",
        json={"status": "ACCEPTED", "apply_to_learner": True},
    )
    assert rev.status_code == 200
    dev_prof = c.get(f"/api/v1/schools/{s1['id']}/learners/{dev['id']}").json()
    assert dev_prof["learner_licence_status"] == "active"

    # eChallan sync
    ch = c.post(
        f"/api/v1/schools/{s1['id']}/transport/echallan/sync",
        json={"registration_number": "ZZ00XX0002"},
    )
    assert ch.status_code == 200 and ch.json()["count"] == 2

    # Fault simulation degrades gracefully
    mock_store.fault_mode = "unavailable"
    err = c.post(
        f"/api/v1/schools/{s1['id']}/transport/vahan/lookup",
        json={"registration_number": "ZZ00XX0001"},
    )
    assert err.status_code == 502
    mock_store.reset()


def test_pdf_extraction_ocr_fallback_and_human_review(client, db, monkeypatch):
    c = client
    s1 = login(c, "owner", "firstgear")
    learners = c.get(f"/api/v1/schools/{s1['id']}/learners").json()
    arya = next(l for l in learners if "Arya" in l["name"])

    # Upload real synthetic PDF containing DL fields
    pdf_bytes = _make_synthetic_pdf(
        "Driving Licence SYN-DL-2022-0001 Name: Arya Synthetic Valid Upto: 2042-05-31"
    )
    up = c.post(
        f"/api/v1/schools/{s1['id']}/documents",
        json={
            "learner_id": arya["id"],
            "category": "driving_licence",
            "filename": "dl_synthetic.pdf",
            "mime_type": "application/pdf",
            "content_base64": base64.b64encode(pdf_bytes).decode(),
        },
    )
    assert up.status_code == 201
    doc_id = up.json()["id"]

    # Process PDF using real pdftotext
    proc = c.post(f"/api/v1/schools/{s1['id']}/documents/{doc_id}/process")
    assert proc.status_code == 200
    assert proc.json()["job_status"] == "REVIEW_REQUIRED"
    assert proc.json()["engine"] in ("poppler_pdftotext", "pymupdf")
    assert proc.json()["field_count"] >= 2

    ext = c.get(f"/api/v1/schools/{s1['id']}/documents/{doc_id}/extraction").json()
    field_names = {f["field_name"] for f in ext["extraction"]["extracted_fields"]}
    assert "licence_number" in field_names

    # Student cannot approve extraction
    c.post("/api/v1/auth/logout")
    login(c, "arya", "firstgear")
    assert (
        c.post(
            f"/api/v1/schools/{s1['id']}/documents/{doc_id}/extraction/review",
            json={"approved_fields": {"licence_number": "SYN-DL-2022-0001"}, "overall_status": "APPROVED"},
        ).status_code
        == 403
    )

    # Owner approves extraction and updates learner driving_licence_status
    c.post("/api/v1/auth/logout")
    login(c, "owner", "firstgear")
    rev = c.post(
        f"/api/v1/schools/{s1['id']}/documents/{doc_id}/extraction/review",
        json={
            "approved_fields": {"licence_number": "SYN-DL-2022-0001"},
            "overall_status": "APPROVED",
            "apply_to_learner": True,
        },
    )
    assert rev.status_code == 200
    arya_prof = c.get(f"/api/v1/schools/{s1['id']}/learners/{arya['id']}").json()
    assert arya_prof["driving_licence_status"] == "active"
    assert db.scalar(select(Audit).filter_by(event="document.extraction_reviewed")) is not None

    # Image upload with OCR fallback fixture
    png_bytes = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32
    up_img = c.post(
        f"/api/v1/schools/{s1['id']}/documents",
        json={
            "learner_id": arya["id"],
            "category": "insurance",
            "filename": "policy.png",
            "mime_type": "image/png",
            "content_base64": base64.b64encode(png_bytes).decode(),
        },
    )
    assert up_img.status_code == 201
    img_id = up_img.json()["id"]

    class FakeOcr:
        name = "test_ocr"
        def extract_image_text(self, image_path):
            return "Policy No: POL-2026-9911 Vehicle ZZ00XX0001 Valid Upto 2027-06-30"

    monkeypatch.setattr(doc_processor, "get_ocr_provider", lambda: FakeOcr())
    proc_img = c.post(f"/api/v1/schools/{s1['id']}/documents/{img_id}/process")
    assert proc_img.status_code == 200
    assert proc_img.json()["engine"] == "test_ocr"
    assert proc_img.json()["document_type"] == "insurance"
