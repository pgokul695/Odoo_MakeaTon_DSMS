import base64
import binascii
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Literal, Protocol
from uuid import UUID, uuid4

from dateutil.relativedelta import relativedelta
from fastapi import APIRouter, Query
from fastapi.responses import FileResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import or_, select

from app.core.config import settings
from app.core.pagination import paginate_scalars, resolve_sort

from app.core.permissions import Actor, Member, learner, roles
from app.core.security import audit, now, require
from app.db.models import (
    DocumentExtraction,
    DocumentProcessingJob,
    DocumentReview,
    Enrollment,
    Guardian,
    Learner,
    LearnerDocument,
    LicenceJourney,
    LicenceStatusHistory,
)
from app.db.session import DB
from app.integrations.doc_processor import (
    DocumentProcessingError,
    classify_document,
    extract_document_text,
    extract_structured_fields,
)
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
    Path(settings.storage_dir)
    if settings.storage_dir.strip()
    else Path(__file__).resolve().parents[2] / ".uploads"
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


@router.get("/paged")
def list_documents_paged(
    db: DB,
    m: Member,
    q: str = Query("", max_length=120),
    review_status: str = Query("all"),
    category: str = Query("all"),
    sort_by: Literal["created", "category", "review_status"] = Query("created"),
    sort_dir: Literal["asc", "desc"] = Query("desc"),
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=100),
):
    require(roles(db, m) & {"owner", "admin", "office"}, 403, "Document queue access denied")
    stmt = select(LearnerDocument).filter_by(school_id=m.school_id)
    if review_status != "all":
        stmt = stmt.filter(LearnerDocument.review_status == review_status)
    if category != "all":
        stmt = stmt.filter(LearnerDocument.category == category)
    if q.strip():
        pat = f"%{q.strip()}%"
        stmt = stmt.filter(or_(LearnerDocument.original_filename.ilike(pat), LearnerDocument.category.ilike(pat)))
    p_col, s_col = resolve_sort(
        sort_by,
        sort_dir,
        {"created": LearnerDocument.created, "category": LearnerDocument.category, "review_status": LearnerDocument.review_status},
        "created",
        LearnerDocument.id,
    )
    rows, meta = paginate_scalars(db, stmt.order_by(p_col, s_col), page=page, page_size=page_size)
    return {
        "items": [
            {
                "id": str(d.id),
                "learner_id": str(d.learner_id),
                "category": d.category,
                "original_filename": d.original_filename,
                "mime_type": d.mime_type,
                "size_bytes": d.size_bytes,
                "review_status": d.review_status,
                "created": d.created,
            }
            for d in rows
        ],
        **meta,
    }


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
        "rc",
        "insurance",
        "puc",
        "echallan",
        "application_ack",
        "rto_appointment",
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
    audit(
        db,
        "document.reviewed",
        doc,
        actor,
        m.school_id,
        status=data.status,
    )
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


@router.get("/queue")
def list_review_queue(
    db: DB,
    m: Member,
    status: str | None = Query(None),
):
    require(roles(db, m) & {"owner", "admin", "office"}, 403, "Review queue access denied")
    stmt = (
        select(LearnerDocument, DocumentProcessingJob, DocumentExtraction)
        .outerjoin(
            DocumentProcessingJob,
            (DocumentProcessingJob.school_id == LearnerDocument.school_id)
            & (DocumentProcessingJob.document_id == LearnerDocument.id),
        )
        .outerjoin(
            DocumentExtraction,
            (DocumentExtraction.school_id == LearnerDocument.school_id)
            & (DocumentExtraction.document_id == LearnerDocument.id),
        )
        .filter(LearnerDocument.school_id == m.school_id)
    )
    if status:
        stmt = stmt.filter(LearnerDocument.review_status == status)
    rows = db.execute(stmt.order_by(LearnerDocument.created.desc()).limit(100)).all()
    return {
        "items": [
            {
                "id": str(doc.id),
                "learner_id": str(doc.learner_id),
                "category": doc.category,
                "original_filename": doc.original_filename,
                "mime_type": doc.mime_type,
                "review_status": doc.review_status,
                "created": doc.created,
                "job_status": job.status if job else None,
                "job_engine": job.engine if job else None,
                "job_error": job.error_message if job else None,
                "extraction_id": str(ext.id) if ext else None,
                "document_type": ext.document_type if ext else None,
                "extraction_review_status": ext.review_status if ext else None,
                "field_count": len(ext.extracted_fields or []) if ext else 0,
            }
            for doc, job, ext in rows
        ]
    }


@router.post("/{document_id}/process")
def process_document(document_id: UUID, db: DB, m: Member, actor: Actor):
    doc = db.scalar(
        select(LearnerDocument).filter_by(school_id=m.school_id, id=document_id)
    )
    require(doc is not None, 404, "Document unavailable")
    _authorize_document_read(db, m, doc.learner_id)

    job = db.scalar(
        select(DocumentProcessingJob)
        .filter_by(school_id=m.school_id, document_id=doc.id)
        .with_for_update()
    )
    if not job:
        job = DocumentProcessingJob(
            school_id=m.school_id,
            document_id=doc.id,
            status="PROCESSING",
            attempts=1,
            started_at=now(),
        )
        db.add(job)
        db.flush()
    else:
        job.status = "PROCESSING"
        job.attempts += 1
        job.started_at = now()
        job.error_message = None

    try:
        file_path = storage.path_for(doc.storage_key)
        output = extract_document_text(file_path, doc.mime_type)
        doc_type = classify_document(output.raw_text, doc.category)
        fields = extract_structured_fields(output.raw_text, doc_type)

        ext = db.scalar(
            select(DocumentExtraction).filter_by(
                school_id=m.school_id, document_id=doc.id
            )
        )
        if not ext:
            ext = DocumentExtraction(
                school_id=m.school_id,
                document_id=doc.id,
                job_id=job.id,
                document_type=doc_type,
                source_type=output.source_type,
                raw_text=output.raw_text,
                page_count=output.page_count,
                extraction_metadata=output.metadata,
                extracted_fields=fields,
                review_status="PENDING_REVIEW",
            )
            db.add(ext)
        else:
            ext.job_id = job.id
            ext.document_type = doc_type
            ext.source_type = output.source_type
            ext.raw_text = output.raw_text
            ext.page_count = output.page_count
            ext.extraction_metadata = output.metadata
            ext.extracted_fields = fields
            ext.review_status = "PENDING_REVIEW"

        job.engine = output.engine
        job.status = "REVIEW_REQUIRED"
        job.completed_at = now()
        audit(
            db,
            "document.processed",
            doc,
            actor,
            m.school_id,
            engine=output.engine,
            document_type=doc_type,
            field_count=len(fields),
        )
        return {
            "job_status": job.status,
            "engine": job.engine,
            "document_type": doc_type,
            "field_count": len(fields),
        }
    except DocumentProcessingError as exc:
        job.status = "FAILED"
        job.error_message = str(exc)
        job.completed_at = now()
        audit(db, "document.processing_failed", doc, actor, m.school_id, error=str(exc))
        return {"job_status": "FAILED", "error": str(exc)}


@router.get("/{document_id}/extraction")
def get_extraction(document_id: UUID, db: DB, m: Member):
    doc = db.scalar(
        select(LearnerDocument).filter_by(school_id=m.school_id, id=document_id)
    )
    require(doc is not None, 404, "Document unavailable")
    _authorize_document_read(db, m, doc.learner_id)
    job = db.scalar(
        select(DocumentProcessingJob).filter_by(
            school_id=m.school_id, document_id=doc.id
        )
    )
    ext = db.scalar(
        select(DocumentExtraction).filter_by(
            school_id=m.school_id, document_id=doc.id
        )
    )
    return {
        "document": {
            "id": str(doc.id),
            "learner_id": str(doc.learner_id),
            "category": doc.category,
            "original_filename": doc.original_filename,
            "mime_type": doc.mime_type,
            "review_status": doc.review_status,
        },
        "job": {
            "id": str(job.id),
            "status": job.status,
            "engine": job.engine,
            "attempts": job.attempts,
            "error_message": job.error_message,
            "completed_at": job.completed_at,
        }
        if job
        else None,
        "extraction": {
            "id": str(ext.id),
            "document_type": ext.document_type,
            "source_type": ext.source_type,
            "raw_text": ext.raw_text,
            "page_count": ext.page_count,
            "metadata": ext.extraction_metadata,
            "extracted_fields": ext.extracted_fields,
            "review_status": ext.review_status,
            "reviewed_at": ext.reviewed_at,
        }
        if ext
        else None,
    }


class ExtractionReviewInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    approved_fields: dict[str, str] = Field(default_factory=dict)
    rejected_fields: list[str] = Field(default_factory=list)
    overall_status: Literal["APPROVED", "PARTIALLY_APPROVED", "REJECTED"]
    apply_to_learner: bool = True


@router.post("/{document_id}/extraction/review")
def review_extraction(
    document_id: UUID,
    data: ExtractionReviewInput,
    db: DB,
    m: Member,
    actor: Actor,
):
    require(roles(db, m) & {"owner", "admin", "office"}, 403, "Extraction review denied")
    doc = db.scalar(
        select(LearnerDocument).filter_by(school_id=m.school_id, id=document_id)
    )
    require(doc is not None, 404, "Document unavailable")
    ext = db.scalar(
        select(DocumentExtraction)
        .filter_by(school_id=m.school_id, document_id=doc.id)
        .with_for_update()
    )
    require(ext is not None, 404, "No extraction record available for review")

    updated_fields = []
    for item in ext.extracted_fields or []:
        fname = item["field_name"]
        copy_item = dict(item)
        if fname in data.approved_fields:
            copy_item["approved"] = True
            copy_item["approved_value"] = data.approved_fields[fname].strip()
        elif fname in data.rejected_fields:
            copy_item["approved"] = False
            copy_item["approved_value"] = None
        updated_fields.append(copy_item)

    ext.extracted_fields = updated_fields
    ext.review_status = data.overall_status
    ext.reviewed_by_member_id = m.id
    ext.reviewed_at = now()

    job = db.scalar(
        select(DocumentProcessingJob).filter_by(
            school_id=m.school_id, document_id=doc.id
        )
    )
    if job and data.overall_status in ("APPROVED", "PARTIALLY_APPROVED"):
        job.status = "COMPLETED"

    if data.apply_to_learner and data.overall_status in ("APPROVED", "PARTIALLY_APPROVED"):
        l_row = db.scalar(
            select(Learner).filter_by(school_id=m.school_id, member_id=doc.learner_id)
        )
        if l_row:
            if "holder_name" in data.approved_fields and not l_row.display_name:
                l_row.display_name = data.approved_fields["holder_name"].strip()
            if ext.document_type == "learner_licence" and data.approved_fields:
                l_row.learner_licence_status = "active"
                lj = db.scalar(
                    select(LicenceJourney)
                    .filter_by(school_id=m.school_id, learner_id=doc.learner_id)
                    .order_by(LicenceJourney.updated.desc())
                )
                if lj:
                    num = data.approved_fields.get("licence_number") or data.approved_fields.get("ll_number")
                    if num:
                        lj.ll_number = num.strip()
                    issue_raw = data.approved_fields.get("issue_date")
                    if issue_raw:
                        for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y"):
                            try:
                                parsed_issue = datetime.strptime(issue_raw.strip(), fmt).date()
                                lj.ll_issue_date = parsed_issue
                                lj.dl_earliest_eligible_date = parsed_issue + timedelta(days=lj.ll_waiting_days_rule)
                                if not lj.ll_expiry_date:
                                    lj.ll_expiry_date = parsed_issue + relativedelta(months=lj.ll_validity_months_rule)
                                break
                            except ValueError:
                                continue
                    exp_raw = data.approved_fields.get("expiry_date")
                    if exp_raw:
                        for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y"):
                            try:
                                lj.ll_expiry_date = datetime.strptime(exp_raw.strip(), fmt).date()
                                break
                            except ValueError:
                                continue
                    if lj.stage in ("NOT_STARTED", "LL_APPLIED"):
                        old_stage = lj.stage
                        lj.stage = "LL_ISSUED"
                        db.add(
                            LicenceStatusHistory(
                                school_id=m.school_id,
                                journey_id=lj.id,
                                from_stage=old_stage,
                                to_stage="LL_ISSUED",
                                changed_by_member_id=m.id,
                                note="Updated from reviewed learner licence document",
                            )
                        )
            elif ext.document_type == "driving_licence" and data.approved_fields:
                l_row.driving_licence_status = "active"
                lj = db.scalar(
                    select(LicenceJourney)
                    .filter_by(school_id=m.school_id, learner_id=doc.learner_id)
                    .order_by(LicenceJourney.updated.desc())
                )
                if lj and lj.stage != "DL_ISSUED":
                    old_stage = lj.stage
                    lj.stage = "DL_ISSUED"
                    db.add(
                        LicenceStatusHistory(
                            school_id=m.school_id,
                            journey_id=lj.id,
                            from_stage=old_stage,
                            to_stage="DL_ISSUED",
                            changed_by_member_id=m.id,
                            note="Updated from reviewed driving licence document",
                        )
                    )

    audit(
        db,
        "document.extraction_reviewed",
        doc,
        actor,
        m.school_id,
        overall_status=data.overall_status,
        approved_count=len(data.approved_fields),
    )
    notify(
        db,
        doc.uploaded_by_user_id,
        "document.extraction_reviewed",
        "Document extraction reviewed",
        f"{doc.original_filename} extraction was marked {data.overall_status.replace('_', ' ').lower()}.",
        school_id=m.school_id,
        route=f"/learners?selected={doc.learner_id}",
        entity_type="learner_documents",
        entity_id=doc.id,
    )
    return {"ok": True, "review_status": ext.review_status}
