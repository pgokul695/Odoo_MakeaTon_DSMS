import base64
import binascii
from pathlib import Path
from typing import Literal, Protocol
from uuid import UUID, uuid4

from fastapi import APIRouter, Query
from fastapi.responses import FileResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select

from app.core.permissions import Actor, Member, learner, roles
from app.core.security import audit, now, require
from app.db.models import DocumentReview, Enrollment, Guardian, LearnerDocument
from app.db.session import DB
from app.modules.notifications import notify

router = APIRouter(prefix="/schools/{school_id}/documents")

MAX_UPLOAD_BYTES = 5 * 1024 * 1024
ALLOWED_MIME_TYPES = {
    "application/pdf",
    "image/jpeg",
    "image/png",
    "image/webp",
}


class DocumentStorage(Protocol):
    def save(self, key: str, content: bytes) -> None: ...
    def path_for(self, key: str) -> Path: ...


class LocalDocumentStorage:
    def __init__(self, root: Path):
        self.root = root

    def save(self, key: str, content: bytes) -> None:
        self.root.mkdir(parents=True, exist_ok=True)
        dest = (self.root / key).resolve()
        require(dest.parent == self.root.resolve(), 400, "Invalid storage key")
        dest.write_bytes(content)

    def path_for(self, key: str) -> Path:
        dest = (self.root / key).resolve()
        require(dest.parent == self.root.resolve() and dest.exists(), 404, "File unavailable")
        return dest


storage: DocumentStorage = LocalDocumentStorage(
    Path(__file__).resolve().parents[2] / ".uploads"
)


def _valid_magic_bytes(mime_type: str, data: bytes) -> bool:
    if mime_type == "application/pdf":
        return data.startswith(b"%PDF-")
    if mime_type == "image/jpeg":
        return data.startswith(b"\xff\xd8\xff")
    if mime_type == "image/png":
        return data.startswith(b"\x89PNG\r\n\x1a\n")
    if mime_type == "image/webp":
        return data.startswith(b"RIFF") and data[8:12] == b"WEBP"
    return False


def _authorize_document_read(db: DB, m: Member, learner_id: UUID) -> None:
    learner(db, m, learner_id)
    r = roles(db, m)
    if r & {"owner", "admin", "office"} or learner_id == m.id:
        return
    if "parent" in r:
        g = db.scalar(
            select(Guardian).filter_by(
                school_id=m.school_id,
                parent_id=m.id,
                learner_id=learner_id,
                active=True,
                can_view_documents=True,
            )
        )
        require(g is not None, 403, "Document access not authorized for this guardian link")
        return
    require(False, 403, "Document access denied")


@router.get("")
def list_documents(
    db: DB,
    m: Member,
    learner_id: UUID = Query(...),
    enrollment_id: UUID | None = Query(None),
):
    _authorize_document_read(db, m, learner_id)
    stmt = select(LearnerDocument).filter_by(
        school_id=m.school_id, learner_id=learner_id
    )
    if enrollment_id is not None:
        stmt = stmt.filter_by(enrollment_id=enrollment_id)
    rows = db.scalars(stmt.order_by(LearnerDocument.created.desc())).all()
    return {
        "items": [
            {
                "id": str(d.id),
                "learner_id": str(d.learner_id),
                "enrollment_id": str(d.enrollment_id) if d.enrollment_id else None,
                "category": d.category,
                "original_filename": d.original_filename,
                "mime_type": d.mime_type,
                "size_bytes": d.size_bytes,
                "review_status": d.review_status,
                "review_remarks": d.review_remarks,
                "reviewed_at": d.reviewed_at,
                "created": d.created,
            }
            for d in rows
        ]
    }


class DocumentUploadInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    learner_id: UUID
    category: Literal[
        "identity_proof",
        "address_proof",
        "photograph",
        "learner_licence",
        "driving_licence",
        "other",
    ]
    enrollment_id: UUID | None = None
    filename: str = Field(min_length=1, max_length=140)
    mime_type: str = Field(min_length=3, max_length=80)
    content_base64: str = Field(min_length=4, max_length=8_000_000)


@router.post("", status_code=201)
def upload_document(
    data: DocumentUploadInput,
    db: DB,
    m: Member,
    actor: Actor,
):
    learner(db, m, data.learner_id)
    r = roles(db, m)
    privileged = bool(r & {"owner", "admin", "office"})
    if not privileged and data.learner_id != m.id:
        is_parent = "parent" in r and db.scalar(
            select(Guardian).filter_by(
                school_id=m.school_id,
                parent_id=m.id,
                learner_id=data.learner_id,
                active=True,
                can_manage_enrollment=True,
            )
        )
        require(bool(is_parent), 403, "Cannot upload documents for this learner")

    if data.enrollment_id is not None:
        enr = db.scalar(
            select(Enrollment).filter_by(
                school_id=m.school_id,
                id=data.enrollment_id,
                learner_id=data.learner_id,
            )
        )
        require(enr is not None, 404, "Enrollment unavailable")

    mime = data.mime_type.lower().strip()
    require(
        mime in ALLOWED_MIME_TYPES,
        415,
        "Unsupported file type. Upload PDF, JPEG, PNG, or WebP.",
    )
    try:
        content = base64.b64decode(data.content_base64, validate=True)
    except (binascii.Error, ValueError):
        require(False, 400, "Invalid base64 file content")
    require(0 < len(content) <= MAX_UPLOAD_BYTES, 413, "File must be under 5 MB")
    require(
        _valid_magic_bytes(mime, content),
        400,
        "File contents do not match declared type",
    )

    ext = {
        "application/pdf": ".pdf",
        "image/jpeg": ".jpg",
        "image/png": ".png",
        "image/webp": ".webp",
    }[mime]
    key = f"{m.school_id}_{uuid4().hex}{ext}"
    storage.save(key, content)

    doc = LearnerDocument(
        school_id=m.school_id,
        learner_id=data.learner_id,
        enrollment_id=data.enrollment_id,
        category=data.category,
        original_filename=data.filename[:140],
        storage_key=key,
        mime_type=mime,
        size_bytes=len(content),
        uploaded_by_user_id=actor.id,
        review_status="PENDING",
    )
    db.add(doc)
    audit(
        db,
        "document.uploaded",
        doc,
        actor,
        m.school_id,
        category=data.category,
        size_bytes=len(content),
    )
    return {"id": str(doc.id), "review_status": doc.review_status}


@router.get("/{document_id}/download")
def download_document(document_id: UUID, db: DB, m: Member):
    doc = db.scalar(
        select(LearnerDocument).filter_by(school_id=m.school_id, id=document_id)
    )
    require(doc is not None, 404, "Document unavailable")
    _authorize_document_read(db, m, doc.learner_id)
    path = storage.path_for(doc.storage_key)
    return FileResponse(
        path,
        media_type=doc.mime_type,
        filename=doc.original_filename,
        headers={"X-Content-Type-Options": "nosniff"},
    )


class DocumentReviewInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: Literal["ACCEPTED", "REJECTED", "REPLACEMENT_REQUESTED"]
    remarks: str | None = Field(None, max_length=400)


@router.post("/{document_id}/review")
def review_document(
    document_id: UUID,
    data: DocumentReviewInput,
    db: DB,
    m: Member,
    actor: Actor,
):
    require(roles(db, m) & {"owner", "admin", "office"}, 403, "Document review denied")
    doc = db.scalar(
        select(LearnerDocument).filter_by(school_id=m.school_id, id=document_id)
    )
    require(doc is not None, 404, "Document unavailable")
    doc.review_status = data.status
    doc.reviewed_by_member_id = m.id
    doc.reviewed_at = now()
    doc.review_remarks = data.remarks
    db.add(
        DocumentReview(
            school_id=m.school_id,
            document_id=doc.id,
            reviewer_member_id=m.id,
            status=data.status,
            remarks=data.remarks,
        )
    )
    audit(db, "document.reviewed", doc, actor, m.school_id, status=data.status)
    notify(
        db,
        doc.uploaded_by_user_id,
        "document.reviewed",
        f"Document {data.status.replace('_', ' ').title()}",
        f"{doc.category.replace('_', ' ').title()} was marked {data.status.replace('_', ' ').lower()}.",
        school_id=m.school_id,
        route=f"/learners?selected={doc.learner_id}",
        entity_type="learner_documents",
        entity_id=doc.id,
    )
    return {"ok": True, "review_status": doc.review_status}
