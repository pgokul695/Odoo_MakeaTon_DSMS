from datetime import date, datetime
from uuid import UUID, uuid4

from sqlalchemy import (
    JSON,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import DeclarativeBase, Mapped
from sqlalchemy.orm import mapped_column as col


class Base(DeclarativeBase):
    type_annotation_map = {datetime: DateTime(timezone=True)}
    id: Mapped[UUID] = col(primary_key=True, default=uuid4)
    created: Mapped[datetime] = col(server_default=func.now())


class User(Base):
    __tablename__ = "users"
    email: Mapped[str] = col(unique=True)
    name: Mapped[str]
    phone: Mapped[str | None]
    password_hash: Mapped[str]
    verified: Mapped[bool] = col(default=False)
    active: Mapped[bool] = col(default=True)
    version: Mapped[int] = col(default=1)
    updated: Mapped[datetime] = col(server_default=func.now(), onupdate=func.now())
    last_login: Mapped[datetime | None]
    __table_args__ = (CheckConstraint("email=lower(email)"),)


class School(Base):
    __tablename__ = "schools"
    slug: Mapped[str] = col(unique=True)
    name: Mapped[str]
    timezone: Mapped[str]
    registration: Mapped[bool] = col(default=False)


class Tenant:
    school_id: Mapped[UUID] = col(ForeignKey("schools.id"), index=True)


class Membership(Tenant, Base):
    __tablename__ = "memberships"
    user_id: Mapped[UUID] = col(ForeignKey("users.id"))
    active: Mapped[bool] = col(default=True)
    __table_args__ = (
        UniqueConstraint("school_id", "user_id"),
        UniqueConstraint("school_id", "id"),
    )


def member_fk(field):
    return ForeignKeyConstraint(
        ["school_id", field], ["memberships.school_id", "memberships.id"]
    )


class Profile(Tenant):
    member_id: Mapped[UUID]
    display_name: Mapped[str | None]


class Instructor(Profile, Base):
    __tablename__ = "instructors"
    phone: Mapped[str | None]
    engagement_status: Mapped[str] = col(default="active", server_default="active")
    vehicle_categories: Mapped[list] = col(JSON, default=list)
    licence_number: Mapped[str | None]
    licence_expiry: Mapped[date | None] = col(Date, default=None)
    working_days: Mapped[list] = col(JSON, default=list)
    preferred_shifts: Mapped[list] = col(JSON, default=list)
    service_areas: Mapped[list] = col(JSON, default=list)
    notes: Mapped[str | None]
    __table_args__ = (
        member_fk("member_id"),
        UniqueConstraint("school_id", "member_id"),
    )


class Learner(Profile, Base):
    __tablename__ = "learners"
    instructor_id: Mapped[UUID | None]
    learner_code: Mapped[str | None]
    dob: Mapped[date | None] = col(Date, default=None)
    phone: Mapped[str | None]
    email: Mapped[str | None]
    address: Mapped[str | None]
    preferred_contact: Mapped[str] = col(default="phone", server_default="phone")
    driving_experience: Mapped[str | None]
    vehicle_interest: Mapped[str | None]
    learner_licence_status: Mapped[str] = col(default="none", server_default="none")
    driving_licence_status: Mapped[str] = col(default="none", server_default="none")
    pickup_required: Mapped[bool] = col(default=False, server_default="false")
    pickup_address: Mapped[str | None]
    notes: Mapped[str | None]
    __table_args__ = (
        member_fk("member_id"),
        UniqueConstraint("school_id", "member_id"),
        ForeignKeyConstraint(
            ["school_id", "instructor_id"],
            ["instructors.school_id", "instructors.member_id"],
        ),
    )


class Guardian(Tenant, Base):
    __tablename__ = "guardian_links"
    parent_id: Mapped[UUID]
    learner_id: Mapped[UUID]
    active: Mapped[bool] = col(default=True)
    relationship_type: Mapped[str] = col(default="parent", server_default="parent")
    can_view_progress: Mapped[bool] = col(default=True, server_default="true")
    can_view_documents: Mapped[bool] = col(default=False, server_default="false")
    can_manage_enrollment: Mapped[bool] = col(default=True, server_default="true")
    can_pay_fees: Mapped[bool] = col(default=True, server_default="true")
    consent_recorded_at: Mapped[datetime | None]
    __table_args__ = (
        member_fk("parent_id"),
        ForeignKeyConstraint(
            ["school_id", "learner_id"], ["learners.school_id", "learners.member_id"]
        ),
        UniqueConstraint("school_id", "parent_id", "learner_id"),
        CheckConstraint("parent_id<>learner_id"),
        CheckConstraint(
            "relationship_type in ('parent','guardian','sponsor','representative')"
        ),
    )


class Role(Tenant, Base):
    __tablename__ = "roles"
    member_id: Mapped[UUID]
    role: Mapped[str]
    __table_args__ = (
        member_fk("member_id"),
        UniqueConstraint("school_id", "member_id", "role"),
        CheckConstraint(
            "role in ('owner','admin','office','instructor','student','parent')"
        ),
    )


class Token(Base):
    __tablename__ = "tokens"
    kind: Mapped[str]
    digest: Mapped[str] = col(unique=True)
    expires: Mapped[datetime]
    consumed: Mapped[datetime | None]
    revoked: Mapped[bool] = col(default=False)
    email: Mapped[str] = col(index=True)
    user_id: Mapped[UUID | None] = col(ForeignKey("users.id"))
    school_id: Mapped[UUID | None] = col(ForeignKey("schools.id"))
    inviter: Mapped[UUID | None]
    role: Mapped[str | None]
    __table_args__ = (
        member_fk("inviter"),
        CheckConstraint(
            """(kind='invite' and school_id is not null and inviter is not null and role in ('admin','office','instructor','student','parent') and role is not null) or (kind in ('verify','reset') and user_id is not null and school_id is null)"""
        ),
    )


class Audit(Base):
    __tablename__ = "audit_log"
    school_id: Mapped[UUID | None] = col(ForeignKey("schools.id"))
    actor: Mapped[UUID | None] = col(ForeignKey("users.id"))
    event: Mapped[str]
    target_type: Mapped[str]
    target_id: Mapped[UUID]
    request_id: Mapped[UUID | None]
    details: Mapped[dict] = col(JSON, default=dict)


class Preference(Base):
    __tablename__ = "preferences"
    user_id: Mapped[UUID] = col(ForeignKey("users.id"), unique=True)
    theme: Mapped[str | None]
    school_id: Mapped[UUID | None]
    density: Mapped[str] = col(default="comfortable", server_default="comfortable")
    reduced_motion: Mapped[str] = col(default="system", server_default="system")
    __table_args__ = (
        ForeignKeyConstraint(
            ["school_id", "user_id"], ["memberships.school_id", "memberships.user_id"]
        ),
        CheckConstraint("theme in ('light','dark','system')"),
        CheckConstraint("density in ('comfortable','compact')"),
        CheckConstraint("reduced_motion in ('system','reduce','no-preference')"),
    )


class WorkspacePreference(Tenant, Base):
    __tablename__ = "workspace_preferences"
    member_id: Mapped[UUID]
    pinned_actions: Mapped[list | None] = col(JSON, default=None)
    widget_order: Mapped[list | None] = col(JSON, default=None)
    hidden_widgets: Mapped[list] = col(JSON, default=list)
    sidebar_collapsed: Mapped[bool] = col(default=False, server_default="false")
    default_destination: Mapped[str | None]
    recent_destinations: Mapped[list] = col(JSON, default=list)
    users_view_prefs: Mapped[dict | None] = col(JSON, default=None)
    updated: Mapped[datetime] = col(server_default=func.now(), onupdate=func.now())
    __table_args__ = (
        member_fk("member_id"),
        UniqueConstraint("school_id", "member_id"),
    )


class SchoolExtension(Tenant, Base):
    __tablename__ = "school_extensions"
    extension_id: Mapped[str]
    enabled: Mapped[bool] = col(default=False, server_default="false")
    config: Mapped[dict] = col(JSON, default=dict)
    config_version: Mapped[int] = col(default=1, server_default="1")
    updated: Mapped[datetime] = col(server_default=func.now(), onupdate=func.now())
    __table_args__ = (UniqueConstraint("school_id", "extension_id"),)


class Notification(Base):
    __tablename__ = "notifications"
    user_id: Mapped[UUID] = col(ForeignKey("users.id"), index=True)
    school_id: Mapped[UUID | None] = col(ForeignKey("schools.id"), index=True)
    kind: Mapped[str]
    title: Mapped[str]
    body: Mapped[str]
    route: Mapped[str | None]
    entity_type: Mapped[str | None]
    entity_id: Mapped[UUID | None]
    read_at: Mapped[datetime | None]


class ReferralCode(Tenant, Base):
    __tablename__ = "referral_codes"
    owner_member_id: Mapped[UUID]
    code: Mapped[str]
    source_type: Mapped[str]
    label: Mapped[str]
    active: Mapped[bool] = col(default=True, server_default="true")
    __table_args__ = (
        member_fk("owner_member_id"),
        UniqueConstraint("school_id", "code"),
        UniqueConstraint("school_id", "id"),
    )


class Course(Tenant, Base):
    __tablename__ = "courses"
    code: Mapped[str]
    name: Mapped[str]
    description: Mapped[str]
    vehicle_category: Mapped[str]
    pricing_model: Mapped[str] = col(default="package", server_default="package")
    base_price_paise: Mapped[int]
    practical_lesson_count: Mapped[int]
    lesson_duration_minutes: Mapped[int]
    additional_sessions: Mapped[dict] = col(JSON, default=dict)
    included_services: Mapped[list] = col(JSON, default=list)
    active: Mapped[bool] = col(default=True, server_default="true")
    version: Mapped[int] = col(default=1, server_default="1")
    updated: Mapped[datetime] = col(server_default=func.now(), onupdate=func.now())
    __table_args__ = (
        UniqueConstraint("school_id", "code"),
        UniqueConstraint("school_id", "id"),
        CheckConstraint("base_price_paise >= 0"),
        CheckConstraint("pricing_model in ('package','per_lesson')"),
    )


class Enquiry(Tenant, Base):
    __tablename__ = "enquiries"
    enquiry_code: Mapped[str]
    name: Mapped[str]
    phone: Mapped[str | None]
    phone_normalized: Mapped[str | None] = col(index=True)
    email: Mapped[str | None]
    preferred_contact: Mapped[str] = col(default="phone", server_default="phone")
    source: Mapped[str] = col(default="office", server_default="office")
    vehicle_interest: Mapped[str | None]
    course_id: Mapped[UUID | None]
    learner_licence_status: Mapped[str] = col(default="none", server_default="none")
    preferred_timings: Mapped[str | None]
    pickup_required: Mapped[bool] = col(default=False, server_default="false")
    pickup_address: Mapped[str | None]
    preferred_instructor_id: Mapped[UUID | None]
    assigned_member_id: Mapped[UUID | None]
    referral_code_id: Mapped[UUID | None]
    linked_learner_id: Mapped[UUID | None]
    status: Mapped[str] = col(default="NEW", server_default="NEW")
    last_contact_at: Mapped[datetime | None]
    next_followup_at: Mapped[datetime | None]
    notes: Mapped[str | None]
    updated: Mapped[datetime] = col(server_default=func.now(), onupdate=func.now())
    __table_args__ = (
        UniqueConstraint("school_id", "id"),
        UniqueConstraint("school_id", "enquiry_code"),
        ForeignKeyConstraint(
            ["school_id", "course_id"], ["courses.school_id", "courses.id"]
        ),
        ForeignKeyConstraint(
            ["school_id", "preferred_instructor_id"],
            ["instructors.school_id", "instructors.member_id"],
        ),
        member_fk("assigned_member_id"),
        ForeignKeyConstraint(
            ["school_id", "referral_code_id"],
            ["referral_codes.school_id", "referral_codes.id"],
        ),
        ForeignKeyConstraint(
            ["school_id", "linked_learner_id"],
            ["learners.school_id", "learners.member_id"],
        ),
    )


class EnquiryStatusHistory(Tenant, Base):
    __tablename__ = "enquiry_status_history"
    enquiry_id: Mapped[UUID]
    from_status: Mapped[str | None]
    to_status: Mapped[str]
    changed_by_member_id: Mapped[UUID]
    note: Mapped[str | None]
    __table_args__ = (
        ForeignKeyConstraint(
            ["school_id", "enquiry_id"], ["enquiries.school_id", "enquiries.id"]
        ),
        member_fk("changed_by_member_id"),
    )


class FollowUp(Tenant, Base):
    __tablename__ = "follow_ups"
    enquiry_id: Mapped[UUID]
    assigned_member_id: Mapped[UUID]
    due_at: Mapped[datetime]
    contact_method: Mapped[str] = col(default="phone", server_default="phone")
    outcome: Mapped[str | None]
    notes: Mapped[str | None]
    completed: Mapped[bool] = col(default=False, server_default="false")
    completed_at: Mapped[datetime | None]
    __table_args__ = (
        ForeignKeyConstraint(
            ["school_id", "enquiry_id"], ["enquiries.school_id", "enquiries.id"]
        ),
        member_fk("assigned_member_id"),
    )


class TrialRequest(Tenant, Base):
    __tablename__ = "trial_requests"
    enquiry_id: Mapped[UUID]
    lesson_type: Mapped[str]
    preferred_date: Mapped[date | None] = col(Date, default=None)
    preferred_time_range: Mapped[str | None]
    pickup_location: Mapped[str | None]
    coordinator_member_id: Mapped[UUID | None]
    status: Mapped[str] = col(default="REQUESTED", server_default="REQUESTED")
    notes: Mapped[str | None]
    outcome: Mapped[str | None]
    __table_args__ = (
        ForeignKeyConstraint(
            ["school_id", "enquiry_id"], ["enquiries.school_id", "enquiries.id"]
        ),
        member_fk("coordinator_member_id"),
    )


class Enrollment(Tenant, Base):
    __tablename__ = "enrollments"
    enrollment_code: Mapped[str]
    learner_id: Mapped[UUID]
    enquiry_id: Mapped[UUID | None]
    course_id: Mapped[UUID]
    referral_code_id: Mapped[UUID | None]
    course_snapshot: Mapped[dict] = col(JSON, default=dict)
    agreed_price_paise: Mapped[int]
    status: Mapped[str] = col(default="DRAFT", server_default="DRAFT")
    pickup_required: Mapped[bool] = col(default=False, server_default="false")
    pickup_address: Mapped[str | None]
    preferred_instructor_id: Mapped[UUID | None]
    created_by_member_id: Mapped[UUID]
    approved_by_member_id: Mapped[UUID | None]
    approved_at: Mapped[datetime | None]
    notes: Mapped[str | None]
    updated: Mapped[datetime] = col(server_default=func.now(), onupdate=func.now())
    __table_args__ = (
        UniqueConstraint("school_id", "id"),
        UniqueConstraint("school_id", "enrollment_code"),
        UniqueConstraint("school_id", "enquiry_id"),
        ForeignKeyConstraint(
            ["school_id", "learner_id"], ["learners.school_id", "learners.member_id"]
        ),
        ForeignKeyConstraint(
            ["school_id", "enquiry_id"], ["enquiries.school_id", "enquiries.id"]
        ),
        ForeignKeyConstraint(
            ["school_id", "course_id"], ["courses.school_id", "courses.id"]
        ),
        ForeignKeyConstraint(
            ["school_id", "referral_code_id"],
            ["referral_codes.school_id", "referral_codes.id"],
        ),
        ForeignKeyConstraint(
            ["school_id", "preferred_instructor_id"],
            ["instructors.school_id", "instructors.member_id"],
        ),
        member_fk("created_by_member_id"),
        member_fk("approved_by_member_id"),
        CheckConstraint("agreed_price_paise >= 0"),
    )


class EnrollmentStatusHistory(Tenant, Base):
    __tablename__ = "enrollment_status_history"
    enrollment_id: Mapped[UUID]
    from_status: Mapped[str | None]
    to_status: Mapped[str]
    changed_by_member_id: Mapped[UUID]
    note: Mapped[str | None]
    __table_args__ = (
        ForeignKeyConstraint(
            ["school_id", "enrollment_id"],
            ["enrollments.school_id", "enrollments.id"],
        ),
        member_fk("changed_by_member_id"),
    )


class EnrollmentAgreement(Tenant, Base):
    __tablename__ = "enrollment_agreements"
    enrollment_id: Mapped[UUID]
    agreement_version: Mapped[str]
    terms_snapshot: Mapped[dict] = col(JSON, default=dict)
    accepted_by_user_id: Mapped[UUID] = col(ForeignKey("users.id"))
    accepted_at: Mapped[datetime] = col(server_default=func.now())
    signature_name: Mapped[str]
    __table_args__ = (
        ForeignKeyConstraint(
            ["school_id", "enrollment_id"],
            ["enrollments.school_id", "enrollments.id"],
        ),
        UniqueConstraint("school_id", "enrollment_id"),
    )


class LearnerDocument(Tenant, Base):
    __tablename__ = "learner_documents"
    learner_id: Mapped[UUID]
    enrollment_id: Mapped[UUID | None]
    category: Mapped[str]
    original_filename: Mapped[str]
    storage_key: Mapped[str] = col(unique=True)
    mime_type: Mapped[str]
    size_bytes: Mapped[int]
    uploaded_by_user_id: Mapped[UUID] = col(ForeignKey("users.id"))
    review_status: Mapped[str] = col(default="PENDING", server_default="PENDING")
    reviewed_by_member_id: Mapped[UUID | None]
    reviewed_at: Mapped[datetime | None]
    review_remarks: Mapped[str | None]
    __table_args__ = (
        UniqueConstraint("school_id", "id"),
        ForeignKeyConstraint(
            ["school_id", "learner_id"], ["learners.school_id", "learners.member_id"]
        ),
        ForeignKeyConstraint(
            ["school_id", "enrollment_id"],
            ["enrollments.school_id", "enrollments.id"],
        ),
        member_fk("reviewed_by_member_id"),
    )


class DocumentReview(Tenant, Base):
    __tablename__ = "document_reviews"
    document_id: Mapped[UUID]
    reviewer_member_id: Mapped[UUID]
    status: Mapped[str]
    remarks: Mapped[str | None]
    __table_args__ = (
        ForeignKeyConstraint(
            ["school_id", "document_id"],
            ["learner_documents.school_id", "learner_documents.id"],
        ),
        member_fk("reviewer_member_id"),
    )


class DocumentProcessingJob(Tenant, Base):
    __tablename__ = "document_processing_jobs"
    document_id: Mapped[UUID]
    status: Mapped[str] = col(default="PENDING", server_default="PENDING")
    engine: Mapped[str | None]
    attempts: Mapped[int] = col(default=0, server_default="0")
    error_message: Mapped[str | None]
    started_at: Mapped[datetime | None]
    completed_at: Mapped[datetime | None]
    updated: Mapped[datetime] = col(server_default=func.now(), onupdate=func.now())
    __table_args__ = (
        ForeignKeyConstraint(
            ["school_id", "document_id"],
            ["learner_documents.school_id", "learner_documents.id"],
        ),
        UniqueConstraint("school_id", "document_id"),
    )


class DocumentExtraction(Tenant, Base):
    __tablename__ = "document_extractions"
    document_id: Mapped[UUID]
    job_id: Mapped[UUID] = col(ForeignKey("document_processing_jobs.id"))
    document_type: Mapped[str] = col(default="unknown", server_default="unknown")
    source_type: Mapped[str]
    raw_text: Mapped[str | None]
    page_count: Mapped[int] = col(default=1, server_default="1")
    extraction_metadata: Mapped[dict] = col(JSON, default=dict)
    extracted_fields: Mapped[list] = col(JSON, default=list)
    review_status: Mapped[str] = col(
        default="PENDING_REVIEW", server_default="PENDING_REVIEW"
    )
    reviewed_by_member_id: Mapped[UUID | None]
    reviewed_at: Mapped[datetime | None]
    __table_args__ = (
        UniqueConstraint("school_id", "id"),
        ForeignKeyConstraint(
            ["school_id", "document_id"],
            ["learner_documents.school_id", "learner_documents.id"],
        ),
        member_fk("reviewed_by_member_id"),
    )


class TransportRecord(Tenant, Base):
    __tablename__ = "transport_records"
    record_type: Mapped[str]
    external_key: Mapped[str]
    learner_id: Mapped[UUID | None]
    source_type: Mapped[str]
    source_provider: Mapped[str]
    synthetic: Mapped[bool] = col(default=True, server_default="true")
    normalized_data: Mapped[dict] = col(JSON, default=dict)
    response_hash: Mapped[str]
    last_synced_at: Mapped[datetime] = col(server_default=func.now())
    review_status: Mapped[str] = col(
        default="PENDING_REVIEW", server_default="PENDING_REVIEW"
    )
    reviewed_by_member_id: Mapped[UUID | None]
    reviewed_at: Mapped[datetime | None]
    updated: Mapped[datetime] = col(server_default=func.now(), onupdate=func.now())
    __table_args__ = (
        UniqueConstraint("school_id", "record_type", "external_key"),
        ForeignKeyConstraint(
            ["school_id", "learner_id"],
            ["learners.school_id", "learners.member_id"],
        ),
        member_fk("reviewed_by_member_id"),
    )


class TransportSyncEvent(Tenant, Base):
    __tablename__ = "transport_sync_events"
    transport_record_id: Mapped[UUID] = col(ForeignKey("transport_records.id"))
    actor_member_id: Mapped[UUID | None]
    source_type: Mapped[str]
    outcome: Mapped[str]
    changed_fields: Mapped[list] = col(JSON, default=list)
    previous_snapshot: Mapped[dict | None] = col(JSON, default=None)
    error_message: Mapped[str | None]
    __table_args__ = (member_fk("actor_member_id"),)
