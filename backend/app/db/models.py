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
    text,
)
from sqlalchemy.dialects.postgresql import ExcludeConstraint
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
    active: Mapped[bool] = col(default=True, server_default="true")
    registration: Mapped[bool] = col(default=False)
    contact_email: Mapped[str | None]
    contact_phone: Mapped[str | None]
    address: Mapped[str | None]
    city: Mapped[str | None]
    state: Mapped[str | None]
    country: Mapped[str | None]
    registration_reference: Mapped[str | None]
    terms_accepted_at: Mapped[datetime | None]
    onboarding_dismissed: Mapped[bool] = col(default=False, server_default="false")
    operating_hours_configured: Mapped[bool] = col(default=False, server_default="false")
    location_label: Mapped[str | None]
    latitude: Mapped[float | None]
    longitude: Mapped[float | None]
    location_source: Mapped[str | None]
    location_updated_at: Mapped[datetime | None]
    operating_start_time: Mapped[str] = col(default="06:00", server_default="06:00")
    operating_end_time: Mapped[str] = col(default="20:00", server_default="20:00")
    slot_increment_minutes: Mapped[int] = col(default=15, server_default="15")
    default_turnaround_minutes: Mapped[int] = col(default=5, server_default="5")
    booking_freeze_hours: Mapped[int] = col(default=1, server_default="1")
    schedule_version: Mapped[int] = col(default=1, server_default="1")


class Tenant:
    school_id: Mapped[UUID] = col(ForeignKey("schools.id"), index=True)


class Membership(Tenant, Base):
    __tablename__ = "memberships"
    user_id: Mapped[UUID] = col(ForeignKey("users.id"))
    active: Mapped[bool] = col(default=True)
    status: Mapped[str] = col(default="active", server_default="active")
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
    branch_id: Mapped[UUID | None]
    phone: Mapped[str | None]
    engagement_status: Mapped[str] = col(default="active", server_default="active")
    status_reason: Mapped[str | None]
    status_effective_at: Mapped[datetime | None]
    status_notes: Mapped[str | None]
    vehicle_categories: Mapped[list] = col(JSON, default=list)
    licence_number: Mapped[str | None]
    licence_expiry: Mapped[date | None] = col(Date, default=None)
    licence_review_status: Mapped[str] = col(
        default="UNREVIEWED", server_default="UNREVIEWED"
    )
    licence_source_type: Mapped[str | None]
    gender: Mapped[str] = col(default="not_specified", server_default="not_specified")
    accommodation_participating: Mapped[bool] = col(
        default=True, server_default="true"
    )
    working_days: Mapped[list] = col(JSON, default=list)
    preferred_shifts: Mapped[list] = col(JSON, default=list)
    service_areas: Mapped[list] = col(JSON, default=list)
    location_label: Mapped[str | None]
    latitude: Mapped[float | None]
    longitude: Mapped[float | None]
    location_source: Mapped[str | None]
    location_updated_at: Mapped[datetime | None]
    operating_start_time: Mapped[str] = col(default="06:00", server_default="06:00")
    operating_end_time: Mapped[str] = col(default="20:00", server_default="20:00")
    slot_increment_minutes: Mapped[int] = col(default=15, server_default="15")
    default_turnaround_minutes: Mapped[int] = col(default=5, server_default="5")
    booking_freeze_hours: Mapped[int] = col(default=1, server_default="1")
    schedule_version: Mapped[int] = col(default=1, server_default="1")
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
    gender: Mapped[str] = col(default="not_specified", server_default="not_specified")
    instructor_preference: Mapped[str] = col(
        default="no_preference", server_default="no_preference"
    )
    preference_review_required: Mapped[bool] = col(
        default=False, server_default="false"
    )
    location_label: Mapped[str | None]
    latitude: Mapped[float | None]
    longitude: Mapped[float | None]
    location_source: Mapped[str | None]
    location_updated_at: Mapped[datetime | None]
    operating_start_time: Mapped[str] = col(default="06:00", server_default="06:00")
    operating_end_time: Mapped[str] = col(default="20:00", server_default="20:00")
    slot_increment_minutes: Mapped[int] = col(default=15, server_default="15")
    default_turnaround_minutes: Mapped[int] = col(default=5, server_default="5")
    booking_freeze_hours: Mapped[int] = col(default=1, server_default="1")
    schedule_version: Mapped[int] = col(default=1, server_default="1")
    lifecycle_status: Mapped[str] = col(default="active", server_default="active")
    status_reason: Mapped[str | None]
    status_effective_at: Mapped[datetime | None]
    status_notes: Mapped[str | None]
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
            "role in ('owner','admin','office','instructor','student','parent','mechanic','garage_manager')",
            name="ck_roles_role",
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
    selected_branch_id: Mapped[UUID | None]
    pinned_actions: Mapped[list | None] = col(JSON, default=None)
    widget_order: Mapped[list | None] = col(JSON, default=None)
    hidden_widgets: Mapped[list] = col(JSON, default=list)
    widget_sizes: Mapped[dict] = col(JSON, default=dict)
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
    extra_lesson_price_paise: Mapped[int] = col(default=45000, server_default="45000")
    cancellation_hours: Mapped[int] = col(default=3, server_default="3")
    practical_lesson_count: Mapped[int]
    lesson_duration_minutes: Mapped[int]
    additional_sessions: Mapped[dict] = col(JSON, default=dict)
    included_services: Mapped[list] = col(JSON, default=list)
    active: Mapped[bool] = col(default=True, server_default="true")
    lifecycle_status: Mapped[str] = col(default="active", server_default="active")
    version: Mapped[int] = col(default=1, server_default="1")
    updated: Mapped[datetime] = col(server_default=func.now(), onupdate=func.now())
    __table_args__ = (
        UniqueConstraint("school_id", "code"),
        UniqueConstraint("school_id", "id"),
        CheckConstraint("base_price_paise >= 0"),
        CheckConstraint("extra_lesson_price_paise >= 0"),
        CheckConstraint("cancellation_hours >= 0"),
        CheckConstraint("pricing_model in ('package','per_lesson')"),
    )


class Enquiry(Tenant, Base):
    __tablename__ = "enquiries"
    branch_id: Mapped[UUID | None]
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
    gender: Mapped[str] = col(default="not_specified", server_default="not_specified")
    instructor_preference: Mapped[str] = col(
        default="no_preference", server_default="no_preference"
    )
    assigned_member_id: Mapped[UUID | None]
    referral_code_id: Mapped[UUID | None]
    interest_form_id: Mapped[UUID | None]
    campaign_name: Mapped[str | None]
    preferred_start_date: Mapped[date | None] = col(Date)
    previous_experience: Mapped[str | None]
    guardian_contact: Mapped[str | None]
    linked_learner_id: Mapped[UUID | None]
    duplicate_of_enquiry_id: Mapped[UUID | None]
    distinct_person_confirmed: Mapped[bool] = col(
        default=False, server_default="false"
    )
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
    scheduled_lesson_id: Mapped[UUID | None]
    __table_args__ = (
        ForeignKeyConstraint(
            ["school_id", "enquiry_id"], ["enquiries.school_id", "enquiries.id"]
        ),
        member_fk("coordinator_member_id"),
    )


class Enrollment(Tenant, Base):
    __tablename__ = "enrollments"
    branch_id: Mapped[UUID | None]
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
    instructor_preference: Mapped[str | None]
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


class CourseActivityRequirement(Tenant, Base):
    __tablename__ = "course_activity_requirements"
    course_id: Mapped[UUID]
    activity_type: Mapped[str]
    session_count: Mapped[int]
    duration_minutes: Mapped[int]
    vehicle_category: Mapped[str] = col(default="any", server_default="any")
    required_qualification: Mapped[str | None]
    resource_type: Mapped[str] = col(
        default="vehicle_and_instructor", server_default="vehicle_and_instructor"
    )
    pickup_supported: Mapped[bool] = col(default=False, server_default="false")
    consumes_entitlement: Mapped[bool] = col(default=True, server_default="true")
    __table_args__ = (
        ForeignKeyConstraint(
            ["school_id", "course_id"], ["courses.school_id", "courses.id"]
        ),
        CheckConstraint("session_count >= 1"),
        CheckConstraint("duration_minutes >= 10"),
    )


class EnrollmentEntitlement(Tenant, Base):
    __tablename__ = "enrollment_entitlements"
    enrollment_id: Mapped[UUID]
    activity_type: Mapped[str]
    purchased_count: Mapped[int]
    reserved_count: Mapped[int] = col(default=0, server_default="0")
    consumed_count: Mapped[int] = col(default=0, server_default="0")
    adjusted_count: Mapped[int] = col(default=0, server_default="0")
    __table_args__ = (
        ForeignKeyConstraint(
            ["school_id", "enrollment_id"], ["enrollments.school_id", "enrollments.id"]
        ),
        UniqueConstraint("school_id", "enrollment_id", "activity_type"),
        CheckConstraint("reserved_count >= 0 and consumed_count >= 0"),
        CheckConstraint(
            "purchased_count + adjusted_count - reserved_count - consumed_count >= 0"
        ),
    )


class EntitlementAdjustment(Tenant, Base):
    __tablename__ = "entitlement_adjustments"
    entitlement_id: Mapped[UUID] = col(ForeignKey("enrollment_entitlements.id"))
    delta: Mapped[int]
    reason: Mapped[str]
    actor_member_id: Mapped[UUID]
    __table_args__ = (member_fk("actor_member_id"),)


class InstructorQualification(Tenant, Base):
    __tablename__ = "instructor_qualifications"
    instructor_id: Mapped[UUID]
    qualification_code: Mapped[str]
    vehicle_category: Mapped[str]
    valid_upto: Mapped[date | None] = col(Date, default=None)
    review_status: Mapped[str] = col(default="APPROVED", server_default="APPROVED")
    __table_args__ = (
        ForeignKeyConstraint(
            ["school_id", "instructor_id"],
            ["instructors.school_id", "instructors.member_id"],
        ),
        UniqueConstraint(
            "school_id", "instructor_id", "qualification_code", "vehicle_category"
        ),
    )


class InstructorShift(Tenant, Base):
    __tablename__ = "instructor_shifts"
    instructor_id: Mapped[UUID]
    day_of_week: Mapped[int]
    start_time: Mapped[str]
    end_time: Mapped[str]
    shift_label: Mapped[str | None]
    active: Mapped[bool] = col(default=True, server_default="true")
    __table_args__ = (
        ForeignKeyConstraint(
            ["school_id", "instructor_id"],
            ["instructors.school_id", "instructors.member_id"],
        ),
        CheckConstraint("day_of_week >= 0 and day_of_week <= 6"),
    )


class InstructorAvailabilityException(Tenant, Base):
    __tablename__ = "instructor_availability_exceptions"
    instructor_id: Mapped[UUID]
    kind: Mapped[str]
    start_at: Mapped[datetime]
    end_at: Mapped[datetime]
    reason: Mapped[str | None]
    approval_status: Mapped[str] = col(default="PENDING", server_default="PENDING")
    reported_by_member_id: Mapped[UUID]
    approved_by_member_id: Mapped[UUID | None]
    __table_args__ = (
        ForeignKeyConstraint(
            ["school_id", "instructor_id"],
            ["instructors.school_id", "instructors.member_id"],
        ),
        member_fk("reported_by_member_id"),
        member_fk("approved_by_member_id"),
        CheckConstraint("end_at > start_at"),
    )


class Vehicle(Tenant, Base):
    __tablename__ = "vehicles"
    branch_id: Mapped[UUID | None]
    fleet_code: Mapped[str]
    registration_number: Mapped[str]
    manufacturer: Mapped[str]
    model: Mapped[str]
    vehicle_category: Mapped[str]
    fuel_type: Mapped[str] = col(default="petrol", server_default="petrol")
    transmission: Mapped[str] = col(default="manual", server_default="manual")
    dual_control: Mapped[bool] = col(default=False, server_default="false")
    odometer_km: Mapped[int] = col(default=0, server_default="0")
    registration_date: Mapped[date | None] = col(Date, default=None)
    registration_valid_upto: Mapped[date | None] = col(Date, default=None)
    insurance_valid_upto: Mapped[date | None] = col(Date, default=None)
    puc_valid_upto: Mapped[date | None] = col(Date, default=None)
    fitness_valid_upto: Mapped[date | None] = col(Date, default=None)
    operational_status: Mapped[str] = col(default="available", server_default="available")
    status_reason: Mapped[str | None]
    status_effective_at: Mapped[datetime | None]
    status_notes: Mapped[str | None]
    disposal_date: Mapped[date | None] = col(Date, default=None)
    disposal_notes: Mapped[str | None]
    source_type: Mapped[str] = col(
        default="MANUAL_ENTRY", server_default="MANUAL_ENTRY"
    )
    synthetic: Mapped[bool] = col(default=False, server_default="false")
    location_label: Mapped[str | None]
    latitude: Mapped[float | None]
    longitude: Mapped[float | None]
    location_source: Mapped[str | None]
    location_updated_at: Mapped[datetime | None]
    operating_start_time: Mapped[str] = col(default="06:00", server_default="06:00")
    operating_end_time: Mapped[str] = col(default="20:00", server_default="20:00")
    slot_increment_minutes: Mapped[int] = col(default=15, server_default="15")
    default_turnaround_minutes: Mapped[int] = col(default=5, server_default="5")
    booking_freeze_hours: Mapped[int] = col(default=1, server_default="1")
    schedule_version: Mapped[int] = col(default=1, server_default="1")
    notes: Mapped[str | None]
    updated: Mapped[datetime] = col(server_default=func.now(), onupdate=func.now())
    __table_args__ = (
        UniqueConstraint("school_id", "id"),
        UniqueConstraint("school_id", "registration_number"),
        UniqueConstraint("school_id", "fleet_code"),
        CheckConstraint("odometer_km >= 0"),
    )


class VehicleCustodianAssignment(Tenant, Base):
    __tablename__ = "vehicle_custodian_assignments"
    vehicle_id: Mapped[UUID]
    member_id: Mapped[UUID]
    role_type: Mapped[str] = col(
        default="primary_custodian", server_default="primary_custodian"
    )
    starts_at: Mapped[datetime] = col(server_default=func.now())
    ends_at: Mapped[datetime | None]
    active: Mapped[bool] = col(default=True, server_default="true")
    notes: Mapped[str | None]
    __table_args__ = (
        ForeignKeyConstraint(
            ["school_id", "vehicle_id"], ["vehicles.school_id", "vehicles.id"]
        ),
        member_fk("member_id"),
    )


class VehicleInspection(Tenant, Base):
    __tablename__ = "vehicle_inspections"
    vehicle_id: Mapped[UUID]
    inspector_member_id: Mapped[UUID]
    odometer_km: Mapped[int]
    checklist: Mapped[list] = col(JSON, default=list)
    overall_outcome: Mapped[str]
    serious_defect: Mapped[bool] = col(default=False, server_default="false")
    notes: Mapped[str | None]
    __table_args__ = (
        ForeignKeyConstraint(
            ["school_id", "vehicle_id"], ["vehicles.school_id", "vehicles.id"]
        ),
        member_fk("inspector_member_id"),
    )


class VehicleIncident(Tenant, Base):
    __tablename__ = "vehicle_incidents"
    vehicle_id: Mapped[UUID]
    reported_by_member_id: Mapped[UUID]
    responsible_member_id: Mapped[UUID | None]
    assignment_reason: Mapped[str | None]
    severity: Mapped[str]
    vehicle_operational: Mapped[bool] = col(default=False, server_default="false")
    description: Mapped[str]
    status: Mapped[str] = col(default="OPEN", server_default="OPEN")
    resolved_at: Mapped[datetime | None]
    __table_args__ = (
        UniqueConstraint("school_id", "id"),
        ForeignKeyConstraint(
            ["school_id", "vehicle_id"], ["vehicles.school_id", "vehicles.id"]
        ),
        member_fk("reported_by_member_id"),
        member_fk("responsible_member_id"),
    )


class ResourceAvailabilityRestriction(Tenant, Base):
    __tablename__ = "resource_availability_restrictions"
    resource_type: Mapped[str]
    vehicle_id: Mapped[UUID | None]
    instructor_id: Mapped[UUID | None]
    reason_code: Mapped[str]
    reason: Mapped[str]
    start_at: Mapped[datetime] = col(server_default=func.now())
    end_at: Mapped[datetime | None]
    active: Mapped[bool] = col(default=True, server_default="true")
    created_by_member_id: Mapped[UUID]
    resolved_by_member_id: Mapped[UUID | None]
    resolved_at: Mapped[datetime | None]
    __table_args__ = (
        ForeignKeyConstraint(
            ["school_id", "vehicle_id"], ["vehicles.school_id", "vehicles.id"]
        ),
        ForeignKeyConstraint(
            ["school_id", "instructor_id"],
            ["instructors.school_id", "instructors.member_id"],
        ),
        member_fk("created_by_member_id"),
        member_fk("resolved_by_member_id"),
    )


class MaintenanceRecord(Tenant, Base):
    __tablename__ = "maintenance_records"
    vehicle_id: Mapped[UUID]
    incident_id: Mapped[UUID | None]
    title: Mapped[str]
    service_provider: Mapped[str | None]
    status: Mapped[str] = col(default="PLANNED", server_default="PLANNED")
    planned_date: Mapped[date | None] = col(Date, default=None)
    completed_at: Mapped[datetime | None]
    odometer_km: Mapped[int | None]
    next_service_date: Mapped[date | None] = col(Date, default=None)
    next_service_odometer_km: Mapped[int | None]
    estimated_cost_paise: Mapped[int] = col(default=0, server_default="0")
    actual_cost_paise: Mapped[int] = col(default=0, server_default="0")
    requires_inspection: Mapped[bool] = col(default=True, server_default="true")
    notes: Mapped[str | None]
    __table_args__ = (
        ForeignKeyConstraint(
            ["school_id", "vehicle_id"], ["vehicles.school_id", "vehicles.id"]
        ),
        ForeignKeyConstraint(
            ["school_id", "incident_id"],
            ["vehicle_incidents.school_id", "vehicle_incidents.id"],
        ),
        CheckConstraint("estimated_cost_paise >= 0 and actual_cost_paise >= 0"),
    )


class WorkOrder(Tenant, Base):
    __tablename__ = "work_orders"
    work_order_code: Mapped[str]
    vehicle_id: Mapped[UUID]
    incident_id: Mapped[UUID | None]
    maintenance_record_id: Mapped[UUID | None] = col(
        ForeignKey("maintenance_records.id")
    )
    assigned_mechanic_id: Mapped[UUID | None]
    priority: Mapped[str] = col(default="medium", server_default="medium")
    status: Mapped[str] = col(default="OPEN", server_default="OPEN")
    reported_problem: Mapped[str]
    diagnosis: Mapped[str | None]
    planned_work: Mapped[str | None]
    completed_work: Mapped[str | None]
    estimated_cost_paise: Mapped[int] = col(default=0, server_default="0")
    actual_cost_paise: Mapped[int] = col(default=0, server_default="0")
    requires_inspection: Mapped[bool] = col(default=True, server_default="true")
    started_at: Mapped[datetime | None]
    completed_at: Mapped[datetime | None]
    updated: Mapped[datetime] = col(server_default=func.now(), onupdate=func.now())
    __table_args__ = (
        UniqueConstraint("school_id", "id"),
        UniqueConstraint("school_id", "work_order_code"),
        ForeignKeyConstraint(
            ["school_id", "vehicle_id"], ["vehicles.school_id", "vehicles.id"]
        ),
        ForeignKeyConstraint(
            ["school_id", "incident_id"],
            ["vehicle_incidents.school_id", "vehicle_incidents.id"],
        ),
        member_fk("assigned_mechanic_id"),
    )


class InventoryPart(Tenant, Base):
    __tablename__ = "inventory_parts"
    part_code: Mapped[str]
    name: Mapped[str]
    vehicle_category: Mapped[str | None]
    quantity: Mapped[int] = col(default=0, server_default="0")
    unit: Mapped[str] = col(default="pcs", server_default="pcs")
    min_quantity: Mapped[int] = col(default=2, server_default="2")
    unit_cost_paise: Mapped[int] = col(default=0, server_default="0")
    __table_args__ = (
        UniqueConstraint("school_id", "id"),
        UniqueConstraint("school_id", "part_code"),
        CheckConstraint("quantity >= 0"),
    )


class InventoryMovement(Tenant, Base):
    __tablename__ = "inventory_movements"
    part_id: Mapped[UUID]
    work_order_id: Mapped[UUID | None]
    movement_type: Mapped[str]
    quantity_delta: Mapped[int]
    actor_member_id: Mapped[UUID]
    note: Mapped[str | None]
    __table_args__ = (
        ForeignKeyConstraint(
            ["school_id", "part_id"], ["inventory_parts.school_id", "inventory_parts.id"]
        ),
        ForeignKeyConstraint(
            ["school_id", "work_order_id"], ["work_orders.school_id", "work_orders.id"]
        ),
        member_fk("actor_member_id"),
    )


class VehicleExpense(Tenant, Base):
    __tablename__ = "vehicle_expenses"
    branch_id: Mapped[UUID | None]
    vehicle_id: Mapped[UUID]
    category: Mapped[str]
    amount_paise: Mapped[int]
    fuel_type: Mapped[str | None]
    fuel_quantity_ml: Mapped[int | None]
    odometer_km: Mapped[int | None]
    maintenance_record_id: Mapped[UUID | None] = col(
        ForeignKey("maintenance_records.id")
    )
    work_order_id: Mapped[UUID | None] = col(ForeignKey("work_orders.id"))
    recorded_by_member_id: Mapped[UUID]
    occurred_at: Mapped[datetime] = col(server_default=func.now())
    notes: Mapped[str | None]
    __table_args__ = (
        ForeignKeyConstraint(
            ["school_id", "vehicle_id"], ["vehicles.school_id", "vehicles.id"]
        ),
        member_fk("recorded_by_member_id"),
        CheckConstraint("amount_paise >= 0"),
    )


class ChallanRecord(Tenant, Base):
    __tablename__ = "challan_records"
    vehicle_id: Mapped[UUID | None]
    registration_number: Mapped[str]
    challan_number: Mapped[str]
    violation_timestamp: Mapped[datetime | None]
    violation_location: Mapped[str | None]
    offence_description: Mapped[str]
    amount_paise: Mapped[int] = col(default=0, server_default="0")
    external_status: Mapped[str] = col(default="PENDING", server_default="PENDING")
    investigation_status: Mapped[str] = col(
        default="PENDING_REVIEW", server_default="PENDING_REVIEW"
    )
    assigned_member_id: Mapped[UUID | None]
    source_type: Mapped[str] = col(
        default="MANUAL_ENTRY", server_default="MANUAL_ENTRY"
    )
    synthetic: Mapped[bool] = col(default=False, server_default="false")
    location_label: Mapped[str | None]
    latitude: Mapped[float | None]
    longitude: Mapped[float | None]
    location_source: Mapped[str | None]
    location_updated_at: Mapped[datetime | None]
    operating_start_time: Mapped[str] = col(default="06:00", server_default="06:00")
    operating_end_time: Mapped[str] = col(default="20:00", server_default="20:00")
    slot_increment_minutes: Mapped[int] = col(default=15, server_default="15")
    default_turnaround_minutes: Mapped[int] = col(default=5, server_default="5")
    booking_freeze_hours: Mapped[int] = col(default=1, server_default="1")
    schedule_version: Mapped[int] = col(default=1, server_default="1")
    notes: Mapped[str | None]
    __table_args__ = (
        UniqueConstraint("school_id", "challan_number"),
        ForeignKeyConstraint(
            ["school_id", "vehicle_id"], ["vehicles.school_id", "vehicles.id"]
        ),
        member_fk("assigned_member_id"),
        CheckConstraint("amount_paise >= 0"),
    )


class ResourceDomainEvent(Tenant, Base):
    __tablename__ = "resource_domain_events"
    event_type: Mapped[str]
    resource_type: Mapped[str]
    resource_id: Mapped[UUID]
    payload: Mapped[dict] = col(JSON, default=dict)


class TravelMatrixCache(Base):
    __tablename__ = "travel_matrix_cache"
    origin_key: Mapped[str]
    dest_key: Mapped[str]
    origin_lat: Mapped[float]
    origin_lon: Mapped[float]
    dest_lat: Mapped[float]
    dest_lon: Mapped[float]
    profile: Mapped[str]
    provider: Mapped[str]
    distance_m: Mapped[int | None]
    duration_s: Mapped[int | None]
    is_approximate: Mapped[bool] = col(default=False, server_default="false")
    unreachable: Mapped[bool] = col(default=False, server_default="false")
    retrieved_at: Mapped[datetime] = col(server_default=func.now())
    __table_args__ = (
        UniqueConstraint("origin_key", "dest_key", "profile", "provider"),
    )


class ScheduledLesson(Tenant, Base):
    __tablename__ = "scheduled_lessons"
    branch_id: Mapped[UUID | None]
    lesson_code: Mapped[str]
    activity_type: Mapped[str]
    booking_source: Mapped[str] = col(default="office", server_default="office")
    status: Mapped[str] = col(default="CONFIRMED", server_default="CONFIRMED")
    planned_start_at: Mapped[datetime]
    planned_end_at: Mapped[datetime]
    actual_start_at: Mapped[datetime | None]
    actual_end_at: Mapped[datetime | None]
    learner_id: Mapped[UUID]
    enrollment_id: Mapped[UUID | None]
    trial_request_id: Mapped[UUID | None]
    instructor_id: Mapped[UUID | None]
    vehicle_id: Mapped[UUID | None]
    group_session_id: Mapped[UUID | None]
    max_participants: Mapped[int] = col(default=1, server_default="1")
    pickup_label: Mapped[str | None]
    pickup_lat: Mapped[float | None]
    pickup_lon: Mapped[float | None]
    dropoff_label: Mapped[str | None]
    dropoff_lat: Mapped[float | None]
    dropoff_lon: Mapped[float | None]
    dropoff_estimated: Mapped[bool] = col(default=True, server_default="true")
    cancellation_hours_snapshot: Mapped[int] = col(default=3, server_default="3")
    entitlement_reserved: Mapped[bool] = col(default=False, server_default="false")
    entitlement_consumed: Mapped[bool] = col(default=False, server_default="false")
    locked: Mapped[bool] = col(default=False, server_default="false")
    schedule_version: Mapped[int] = col(default=1, server_default="1")
    rescheduled_from_lesson_id: Mapped[UUID | None]
    cancellation_reason: Mapped[str | None]
    cancelled_by_category: Mapped[str | None]
    execution_notes: Mapped[str | None]
    instructor_preference_snapshot: Mapped[str] = col(
        default="no_preference", server_default="no_preference"
    )
    preference_exception_accepted: Mapped[bool] = col(
        default=False, server_default="false"
    )
    preference_exception_note: Mapped[str | None]
    created_by_member_id: Mapped[UUID]
    idempotency_key: Mapped[str | None]
    updated: Mapped[datetime] = col(server_default=func.now(), onupdate=func.now())
    __table_args__ = (
        UniqueConstraint("school_id", "id"),
        UniqueConstraint("school_id", "lesson_code"),
        UniqueConstraint("school_id", "idempotency_key"),
        ForeignKeyConstraint(
            ["school_id", "learner_id"], ["learners.school_id", "learners.member_id"]
        ),
        ForeignKeyConstraint(
            ["school_id", "enrollment_id"], ["enrollments.school_id", "enrollments.id"]
        ),
        ForeignKeyConstraint(
            ["school_id", "instructor_id"],
            ["instructors.school_id", "instructors.member_id"],
        ),
        ForeignKeyConstraint(
            ["school_id", "vehicle_id"], ["vehicles.school_id", "vehicles.id"]
        ),
        member_fk("created_by_member_id"),
        CheckConstraint("planned_end_at > planned_start_at"),
        CheckConstraint("max_participants >= 1"),
    )


class ResourceReservation(Tenant, Base):
    __tablename__ = "resource_reservations"
    lesson_id: Mapped[UUID]
    resource_type: Mapped[str]  # learner | instructor | vehicle | simulator | room
    resource_id: Mapped[UUID]
    start_at: Mapped[datetime]
    end_at: Mapped[datetime]
    reservation_kind: Mapped[str] = col(default="teaching", server_default="teaching")
    capacity_group_id: Mapped[UUID | None]
    active: Mapped[bool] = col(default=True, server_default="true")
    __table_args__ = (
        ForeignKeyConstraint(
            ["school_id", "lesson_id"],
            ["scheduled_lessons.school_id", "scheduled_lessons.id"],
            ondelete="CASCADE",
        ),
        CheckConstraint("end_at > start_at"),
        ExcludeConstraint(
            (text("school_id"), "="),
            (text("resource_type"), "="),
            (text("resource_id"), "="),
            (text("tstzrange(start_at, end_at, '[)')"), "&&"),
            name="uq_resource_reservation_no_overlap",
            using="gist",
            where=text("active = true AND capacity_group_id IS NULL"),
        ),
    )


class LessonStatusHistory(Tenant, Base):
    __tablename__ = "lesson_status_history"
    lesson_id: Mapped[UUID]
    from_status: Mapped[str | None]
    to_status: Mapped[str]
    changed_by_member_id: Mapped[UUID]
    note: Mapped[str | None]
    __table_args__ = (
        ForeignKeyConstraint(
            ["school_id", "lesson_id"],
            ["scheduled_lessons.school_id", "scheduled_lessons.id"],
            ondelete="CASCADE",
        ),
        member_fk("changed_by_member_id"),
    )


class ScheduleRecoveryCase(Tenant, Base):
    __tablename__ = "schedule_recovery_cases"
    trigger_type: Mapped[str]
    trigger_resource_type: Mapped[str]
    trigger_resource_id: Mapped[UUID]
    affected_lesson_id: Mapped[UUID]
    status: Mapped[str] = col(default="PENDING", server_default="PENDING")
    attempts: Mapped[int] = col(default=0, server_default="0")
    proposed_instructor_id: Mapped[UUID | None]
    proposed_vehicle_id: Mapped[UUID | None]
    proposed_start_at: Mapped[datetime | None]
    proposed_end_at: Mapped[datetime | None]
    resolution_note: Mapped[str | None]
    requires_preference_confirmation: Mapped[bool] = col(
        default=False, server_default="false"
    )
    preference_exception_note: Mapped[str | None]
    last_error: Mapped[str | None]
    idempotency_key: Mapped[str | None]
    resolved_at: Mapped[datetime | None]
    __table_args__ = (
        UniqueConstraint("school_id", "idempotency_key"),
        ForeignKeyConstraint(
            ["school_id", "affected_lesson_id"],
            ["scheduled_lessons.school_id", "scheduled_lessons.id"],
            ondelete="CASCADE",
        ),
    )


class ScheduleOptimizationProposal(Tenant, Base):
    __tablename__ = "schedule_optimization_proposals"
    target_date: Mapped[date] = col(Date)
    horizon_end: Mapped[date] = col(Date)
    status: Mapped[str] = col(default="DRAFT", server_default="DRAFT")
    baseline_summary: Mapped[dict] = col(JSON, default=dict)
    proposed_summary: Mapped[dict] = col(JSON, default=dict)
    changes: Mapped[list] = col(JSON, default=list)
    base_schedule_version: Mapped[int]
    created_by_member_id: Mapped[UUID]
    applied_by_member_id: Mapped[UUID | None]
    applied_at: Mapped[datetime | None]
    __table_args__ = (
        member_fk("created_by_member_id"),
        member_fk("applied_by_member_id"),
    )


class ScheduledReminder(Tenant, Base):
    __tablename__ = "scheduled_reminders"
    lesson_id: Mapped[UUID]
    schedule_version: Mapped[int]
    recipient_user_id: Mapped[UUID] = col(ForeignKey("users.id"))
    remind_at: Mapped[datetime]
    status: Mapped[str] = col(default="PENDING", server_default="PENDING")
    sent_at: Mapped[datetime | None]
    __table_args__ = (
        ForeignKeyConstraint(
            ["school_id", "lesson_id"],
            ["scheduled_lessons.school_id", "scheduled_lessons.id"],
            ondelete="CASCADE",
        ),
    )


class SchoolBillingConfig(Tenant, Base):
    __tablename__ = "school_billing_configs"
    legal_name: Mapped[str | None]
    trading_name: Mapped[str | None]
    registered_address: Mapped[str | None]
    contact_email: Mapped[str | None]
    contact_phone: Mapped[str | None]
    gstin: Mapped[str | None]
    gst_enabled: Mapped[bool] = col(default=False, server_default="false")
    default_tax_rate_bps: Mapped[int] = col(default=0, server_default="0")
    invoice_prefix: Mapped[str] = col(default="INV", server_default="INV")
    receipt_prefix: Mapped[str] = col(default="RCPT", server_default="RCPT")
    invoice_seq: Mapped[int] = col(default=0, server_default="0")
    receipt_seq: Mapped[int] = col(default=0, server_default="0")
    payment_terms_days: Mapped[int] = col(default=7, server_default="7")
    allow_partial_payments: Mapped[bool] = col(default=True, server_default="true")
    min_installment_paise: Mapped[int] = col(default=100, server_default="100")
    require_full_payment_before_training: Mapped[bool] = col(
        default=False, server_default="false"
    )
    enrollment_approval_policy: Mapped[str] = col(
        default="manual", server_default="manual"
    )
    min_activation_payment_paise: Mapped[int] = col(
        default=0, server_default="0"
    )
    installment_policy: Mapped[list] = col(JSON, default=list)
    online_payments_enabled: Mapped[bool] = col(default=False, server_default="false")
    supported_offline_methods: Mapped[list] = col(
        JSON, default=lambda: ["cash", "external_upi", "bank_transfer"]
    )
    financial_timezone: Mapped[str] = col(
        default="Asia/Kolkata", server_default="Asia/Kolkata"
    )
    __table_args__ = (UniqueConstraint("school_id"),)


class Invoice(Tenant, Base):
    __tablename__ = "invoices"
    branch_id: Mapped[UUID | None]
    invoice_number: Mapped[str]
    learner_id: Mapped[UUID]
    enrollment_id: Mapped[UUID | None]
    billing_category: Mapped[str] = col(
        default="course_enrollment", server_default="course_enrollment"
    )
    document_status: Mapped[str] = col(default="ISSUED", server_default="ISSUED")
    currency: Mapped[str] = col(default="INR", server_default="INR")
    issue_date: Mapped[date] = col(Date)
    due_date: Mapped[date] = col(Date)
    subtotal_paise: Mapped[int] = col(default=0, server_default="0")
    discount_paise: Mapped[int] = col(default=0, server_default="0")
    tax_paise: Mapped[int] = col(default=0, server_default="0")
    govt_fee_paise: Mapped[int] = col(default=0, server_default="0")
    total_paise: Mapped[int] = col(default=0, server_default="0")
    paid_paise: Mapped[int] = col(default=0, server_default="0")
    refunded_paise: Mapped[int] = col(default=0, server_default="0")
    installment_plan: Mapped[list] = col(JSON, default=list)
    referral_code_id: Mapped[UUID | None]
    notes: Mapped[str | None]
    idempotency_key: Mapped[str | None]
    created_by_member_id: Mapped[UUID]
    updated: Mapped[datetime] = col(server_default=func.now(), onupdate=func.now())
    __table_args__ = (
        UniqueConstraint("school_id", "id"),
        UniqueConstraint("school_id", "invoice_number"),
        UniqueConstraint("school_id", "idempotency_key"),
        ForeignKeyConstraint(
            ["school_id", "learner_id"], ["learners.school_id", "learners.member_id"]
        ),
        ForeignKeyConstraint(
            ["school_id", "enrollment_id"], ["enrollments.school_id", "enrollments.id"]
        ),
        member_fk("created_by_member_id"),
        CheckConstraint("total_paise >= 0 and paid_paise >= 0 and refunded_paise >= 0"),
    )


class InvoiceLineItem(Tenant, Base):
    __tablename__ = "invoice_line_items"
    invoice_id: Mapped[UUID]
    category: Mapped[str]
    description: Mapped[str]
    quantity: Mapped[int] = col(default=1, server_default="1")
    unit_amount_paise: Mapped[int]
    tax_rate_bps: Mapped[int] = col(default=0, server_default="0")
    tax_paise: Mapped[int] = col(default=0, server_default="0")
    total_paise: Mapped[int]
    is_government_fee: Mapped[bool] = col(default=False, server_default="false")
    activity_type: Mapped[str | None]
    entitlement_delta: Mapped[int] = col(default=0, server_default="0")
    __table_args__ = (
        ForeignKeyConstraint(
            ["school_id", "invoice_id"],
            ["invoices.school_id", "invoices.id"],
            ondelete="CASCADE",
        ),
        CheckConstraint("quantity >= 1"),
    )


class PaymentAttempt(Tenant, Base):
    __tablename__ = "payment_attempts"
    invoice_id: Mapped[UUID]
    learner_id: Mapped[UUID]
    amount_paise: Mapped[int]
    currency: Mapped[str] = col(default="INR", server_default="INR")
    provider: Mapped[str] = col(default="razorpay", server_default="razorpay")
    gateway_order_id: Mapped[str | None]
    status: Mapped[str] = col(default="CREATED", server_default="CREATED")
    idempotency_key: Mapped[str | None]
    created_by_user_id: Mapped[UUID] = col(ForeignKey("users.id"))
    metadata_json: Mapped[dict] = col(JSON, default=dict)
    __table_args__ = (
        UniqueConstraint("school_id", "id"),
        UniqueConstraint("gateway_order_id"),
        UniqueConstraint("school_id", "idempotency_key"),
        ForeignKeyConstraint(
            ["school_id", "invoice_id"], ["invoices.school_id", "invoices.id"]
        ),
        CheckConstraint("amount_paise > 0"),
    )


class Payment(Tenant, Base):
    __tablename__ = "payments"
    branch_id: Mapped[UUID | None]
    receipt_number: Mapped[str]
    learner_id: Mapped[UUID]
    invoice_id: Mapped[UUID | None]
    attempt_id: Mapped[UUID | None]
    amount_paise: Mapped[int]
    allocated_paise: Mapped[int] = col(default=0, server_default="0")
    unapplied_paise: Mapped[int] = col(default=0, server_default="0")
    currency: Mapped[str] = col(default="INR", server_default="INR")
    method: Mapped[str]
    source: Mapped[str]
    gateway_payment_id: Mapped[str | None]
    gateway_order_id: Mapped[str | None]
    external_reference: Mapped[str | None]
    confirmation_status: Mapped[str] = col(
        default="CONFIRMED", server_default="CONFIRMED"
    )
    received_at: Mapped[datetime] = col(server_default=func.now())
    recorded_by_member_id: Mapped[UUID | None]
    collector_member_id: Mapped[UUID | None]
    notes: Mapped[str | None]
    idempotency_key: Mapped[str | None]
    __table_args__ = (
        UniqueConstraint("school_id", "id"),
        UniqueConstraint("school_id", "receipt_number"),
        UniqueConstraint("gateway_payment_id"),
        UniqueConstraint("school_id", "idempotency_key"),
        ForeignKeyConstraint(
            ["school_id", "learner_id"], ["learners.school_id", "learners.member_id"]
        ),
        ForeignKeyConstraint(
            ["school_id", "invoice_id"], ["invoices.school_id", "invoices.id"]
        ),
        member_fk("recorded_by_member_id"),
        member_fk("collector_member_id"),
        CheckConstraint("amount_paise > 0 and allocated_paise >= 0 and unapplied_paise >= 0"),
    )


class PaymentAllocation(Tenant, Base):
    __tablename__ = "payment_allocations"
    payment_id: Mapped[UUID]
    invoice_id: Mapped[UUID]
    amount_paise: Mapped[int]
    __table_args__ = (
        ForeignKeyConstraint(
            ["school_id", "payment_id"], ["payments.school_id", "payments.id"]
        ),
        ForeignKeyConstraint(
            ["school_id", "invoice_id"], ["invoices.school_id", "invoices.id"]
        ),
        CheckConstraint("amount_paise > 0"),
    )


class PaymentWebhookEvent(Base):
    __tablename__ = "payment_webhook_events"
    provider: Mapped[str] = col(default="razorpay", server_default="razorpay")
    event_id: Mapped[str] = col(unique=True)
    event_type: Mapped[str]
    gateway_payment_id: Mapped[str | None]
    gateway_order_id: Mapped[str | None]
    status: Mapped[str] = col(default="PROCESSED", server_default="PROCESSED")
    payload: Mapped[dict] = col(JSON, default=dict)
    error_message: Mapped[str | None]
    processed_at: Mapped[datetime] = col(server_default=func.now())


class Refund(Tenant, Base):
    __tablename__ = "refunds"
    payment_id: Mapped[UUID]
    invoice_id: Mapped[UUID | None]
    amount_paise: Mapped[int]
    reason: Mapped[str]
    method: Mapped[str]
    status: Mapped[str] = col(default="PROCESSED", server_default="PROCESSED")
    gateway_refund_id: Mapped[str | None]
    requested_by_member_id: Mapped[UUID]
    approved_by_member_id: Mapped[UUID | None]
    processed_at: Mapped[datetime | None]
    __table_args__ = (
        ForeignKeyConstraint(
            ["school_id", "payment_id"], ["payments.school_id", "payments.id"]
        ),
        ForeignKeyConstraint(
            ["school_id", "invoice_id"], ["invoices.school_id", "invoices.id"]
        ),
        member_fk("requested_by_member_id"),
        member_fk("approved_by_member_id"),
        CheckConstraint("amount_paise > 0"),
    )


class FinancialAdjustment(Tenant, Base):
    __tablename__ = "financial_adjustments"
    invoice_id: Mapped[UUID]
    payment_id: Mapped[UUID | None]
    adjustment_type: Mapped[str]
    amount_paise: Mapped[int]
    reason: Mapped[str]
    created_by_member_id: Mapped[UUID]
    __table_args__ = (
        ForeignKeyConstraint(
            ["school_id", "invoice_id"], ["invoices.school_id", "invoices.id"]
        ),
        member_fk("created_by_member_id"),
        CheckConstraint("amount_paise > 0"),
    )


class FinancialJournalEntry(Tenant, Base):
    __tablename__ = "financial_journal_entries"
    reference_type: Mapped[str]
    reference_id: Mapped[UUID]
    description: Mapped[str]
    posted_at: Mapped[datetime] = col(server_default=func.now())
    __table_args__ = (UniqueConstraint("school_id", "id"),)


class FinancialJournalLine(Tenant, Base):
    __tablename__ = "financial_journal_lines"
    entry_id: Mapped[UUID]
    account_code: Mapped[str]
    debit_paise: Mapped[int] = col(default=0, server_default="0")
    credit_paise: Mapped[int] = col(default=0, server_default="0")
    __table_args__ = (
        ForeignKeyConstraint(
            ["school_id", "entry_id"],
            ["financial_journal_entries.school_id", "financial_journal_entries.id"],
            ondelete="CASCADE",
        ),
        CheckConstraint("debit_paise >= 0 and credit_paise >= 0"),
    )


class CashHandover(Tenant, Base):
    __tablename__ = "cash_handovers"
    collector_member_id: Mapped[UUID]
    receiver_member_id: Mapped[UUID | None]
    expected_paise: Mapped[int]
    actual_paise: Mapped[int | None]
    difference_paise: Mapped[int | None]
    status: Mapped[str] = col(default="SUBMITTED", server_default="SUBMITTED")
    remarks: Mapped[str | None]
    submitted_at: Mapped[datetime] = col(server_default=func.now())
    reconciled_at: Mapped[datetime | None]
    __table_args__ = (
        UniqueConstraint("school_id", "id"),
        member_fk("collector_member_id"),
        member_fk("receiver_member_id"),
        CheckConstraint("expected_paise >= 0"),
    )


class CashHandoverItem(Tenant, Base):
    __tablename__ = "cash_handover_items"
    handover_id: Mapped[UUID]
    payment_id: Mapped[UUID]
    amount_paise: Mapped[int]
    __table_args__ = (
        UniqueConstraint("school_id", "payment_id"),
        ForeignKeyConstraint(
            ["school_id", "handover_id"],
            ["cash_handovers.school_id", "cash_handovers.id"],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["school_id", "payment_id"], ["payments.school_id", "payments.id"]
        ),
    )


class GatewaySettlement(Tenant, Base):
    __tablename__ = "gateway_settlements"
    settlement_ref: Mapped[str]
    settlement_date: Mapped[date] = col(Date)
    gross_paise: Mapped[int]
    fee_paise: Mapped[int] = col(default=0, server_default="0")
    tax_paise: Mapped[int] = col(default=0, server_default="0")
    refund_deduction_paise: Mapped[int] = col(default=0, server_default="0")
    net_paise: Mapped[int]
    source: Mapped[str] = col(default="manual_import", server_default="manual_import")
    status: Mapped[str] = col(default="RECONCILED", server_default="RECONCILED")
    __table_args__ = (
        UniqueConstraint("school_id", "id"),
        UniqueConstraint("school_id", "settlement_ref"),
    )


class GatewaySettlementItem(Tenant, Base):
    __tablename__ = "gateway_settlement_items"
    settlement_id: Mapped[UUID]
    payment_id: Mapped[UUID | None]
    gateway_payment_id: Mapped[str]
    amount_paise: Mapped[int]
    __table_args__ = (
        ForeignKeyConstraint(
            ["school_id", "settlement_id"],
            ["gateway_settlements.school_id", "gateway_settlements.id"],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["school_id", "payment_id"], ["payments.school_id", "payments.id"]
        ),
    )


class CompensationRate(Tenant, Base):
    __tablename__ = "compensation_rates"
    instructor_id: Mapped[UUID | None]
    activity_type: Mapped[str]
    rate_type: Mapped[str] = col(default="per_lesson", server_default="per_lesson")
    rate_paise: Mapped[int]
    active: Mapped[bool] = col(default=True, server_default="true")
    __table_args__ = (
        UniqueConstraint("school_id", "id"),
        ForeignKeyConstraint(
            ["school_id", "instructor_id"],
            ["instructors.school_id", "instructors.member_id"],
        ),
        CheckConstraint("rate_paise >= 0"),
    )


class CompensationStatement(Tenant, Base):
    __tablename__ = "compensation_statements"
    instructor_id: Mapped[UUID]
    period_start: Mapped[date] = col(Date)
    period_end: Mapped[date] = col(Date)
    total_paise: Mapped[int] = col(default=0, server_default="0")
    status: Mapped[str] = col(default="DRAFT", server_default="DRAFT")
    paid_reference: Mapped[str | None]
    paid_at: Mapped[datetime | None]
    __table_args__ = (
        UniqueConstraint("school_id", "id"),
        ForeignKeyConstraint(
            ["school_id", "instructor_id"],
            ["instructors.school_id", "instructors.member_id"],
        ),
    )


class InstructorEarning(Tenant, Base):
    __tablename__ = "instructor_earnings"
    instructor_id: Mapped[UUID]
    lesson_id: Mapped[UUID]
    compensation_rate_id: Mapped[UUID | None]
    activity_type: Mapped[str]
    planned_minutes: Mapped[int]
    actual_minutes: Mapped[int]
    amount_paise: Mapped[int]
    status: Mapped[str] = col(default="CALCULATED", server_default="CALCULATED")
    statement_id: Mapped[UUID | None]
    approved_by_member_id: Mapped[UUID | None]
    __table_args__ = (
        UniqueConstraint("school_id", "lesson_id"),
        ForeignKeyConstraint(
            ["school_id", "instructor_id"],
            ["instructors.school_id", "instructors.member_id"],
        ),
        ForeignKeyConstraint(
            ["school_id", "lesson_id"],
            ["scheduled_lessons.school_id", "scheduled_lessons.id"],
        ),
        ForeignKeyConstraint(
            ["school_id", "compensation_rate_id"],
            ["compensation_rates.school_id", "compensation_rates.id"],
        ),
        ForeignKeyConstraint(
            ["school_id", "statement_id"],
            ["compensation_statements.school_id", "compensation_statements.id"],
        ),
        member_fk("approved_by_member_id"),
        CheckConstraint("amount_paise >= 0"),
    )


class Competency(Tenant, Base):
    __tablename__ = "competencies"
    code: Mapped[str]
    name: Mapped[str]
    description: Mapped[str | None]
    category: Mapped[str]
    vehicle_category: Mapped[str] = col(default="car", server_default="car")
    critical: Mapped[bool] = col(default=False, server_default="false")
    active: Mapped[bool] = col(default=True, server_default="true")
    __table_args__ = (
        UniqueConstraint("school_id", "id"),
        UniqueConstraint("school_id", "code"),
    )


class CurriculumTemplate(Tenant, Base):
    __tablename__ = "curriculum_templates"
    code: Mapped[str]
    name: Mapped[str]
    course_id: Mapped[UUID | None]
    vehicle_category: Mapped[str] = col(default="car", server_default="car")
    current_version: Mapped[int] = col(default=1, server_default="1")
    active: Mapped[bool] = col(default=True, server_default="true")
    __table_args__ = (
        UniqueConstraint("school_id", "id"),
        UniqueConstraint("school_id", "code"),
        ForeignKeyConstraint(
            ["school_id", "course_id"], ["courses.school_id", "courses.id"]
        ),
    )


class CurriculumVersion(Tenant, Base):
    __tablename__ = "curriculum_versions"
    curriculum_id: Mapped[UUID]
    version_number: Mapped[int]
    requirements_snapshot: Mapped[list] = col(JSON, default=list)
    __table_args__ = (
        UniqueConstraint("school_id", "id"),
        UniqueConstraint("school_id", "curriculum_id", "version_number"),
        ForeignKeyConstraint(
            ["school_id", "curriculum_id"],
            ["curriculum_templates.school_id", "curriculum_templates.id"],
            ondelete="CASCADE",
        ),
    )


class LessonAssessment(Tenant, Base):
    __tablename__ = "lesson_assessments"
    lesson_id: Mapped[UUID]
    learner_id: Mapped[UUID]
    enrollment_id: Mapped[UUID | None]
    instructor_id: Mapped[UUID]
    competency_id: Mapped[UUID]
    curriculum_version_id: Mapped[UUID | None]
    proficiency_level: Mapped[str]
    difficulties: Mapped[str | None]
    feedback: Mapped[str | None]
    recommended_focus: Mapped[str | None]
    follow_up_required: Mapped[bool] = col(default=False, server_default="false")
    assessed_at: Mapped[datetime] = col(server_default=func.now())
    __table_args__ = (
        UniqueConstraint("school_id", "lesson_id", "competency_id"),
        ForeignKeyConstraint(
            ["school_id", "lesson_id"],
            ["scheduled_lessons.school_id", "scheduled_lessons.id"],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["school_id", "learner_id"], ["learners.school_id", "learners.member_id"]
        ),
        ForeignKeyConstraint(
            ["school_id", "instructor_id"],
            ["instructors.school_id", "instructors.member_id"],
        ),
        ForeignKeyConstraint(
            ["school_id", "competency_id"],
            ["competencies.school_id", "competencies.id"],
        ),
    )


class LessonRecommendation(Tenant, Base):
    __tablename__ = "lesson_recommendations"
    learner_id: Mapped[UUID]
    enrollment_id: Mapped[UUID | None]
    recommended_activity_type: Mapped[str]
    focus_competency_codes: Mapped[list] = col(JSON, default=list)
    reason: Mapped[str]
    priority: Mapped[int] = col(default=1, server_default="1")
    status: Mapped[str] = col(default="SUGGESTED", server_default="SUGGESTED")
    override_reason: Mapped[str | None]
    instructor_id: Mapped[UUID | None]
    __table_args__ = (
        ForeignKeyConstraint(
            ["school_id", "learner_id"], ["learners.school_id", "learners.member_id"]
        ),
    )


class Question(Tenant, Base):
    __tablename__ = "questions"
    category: Mapped[str]
    difficulty: Mapped[str] = col(default="medium", server_default="medium")
    vehicle_category: Mapped[str] = col(default="all", server_default="all")
    jurisdiction: Mapped[str] = col(default="IN-GEN", server_default="IN-GEN")
    source_reference: Mapped[str] = col(
        default="Original Practice Question", server_default="Original Practice Question"
    )
    is_official_sample: Mapped[bool] = col(default=False, server_default="false")
    review_status: Mapped[str] = col(default="PUBLISHED", server_default="PUBLISHED")
    current_version: Mapped[int] = col(default=1, server_default="1")
    active: Mapped[bool] = col(default=True, server_default="true")
    __table_args__ = (UniqueConstraint("school_id", "id"),)


class QuestionVersion(Tenant, Base):
    __tablename__ = "question_versions"
    question_id: Mapped[UUID]
    version_number: Mapped[int]
    prompt: Mapped[str]
    options: Mapped[list] = col(JSON, default=list)
    correct_index: Mapped[int]
    explanation: Mapped[str]
    __table_args__ = (
        UniqueConstraint("school_id", "id"),
        UniqueConstraint("school_id", "question_id", "version_number"),
        ForeignKeyConstraint(
            ["school_id", "question_id"],
            ["questions.school_id", "questions.id"],
            ondelete="CASCADE",
        ),
    )


class TestConfiguration(Tenant, Base):
    __tablename__ = "test_configurations"
    name: Mapped[str]
    mode: Mapped[str]  # practice | mock
    question_count: Mapped[int] = col(default=10, server_default="10")
    duration_minutes: Mapped[int] = col(default=15, server_default="15")
    pass_percentage: Mapped[int] = col(default=60, server_default="60")
    category: Mapped[str | None]
    active: Mapped[bool] = col(default=True, server_default="true")
    __table_args__ = (UniqueConstraint("school_id", "id"),)


class TestAttempt(Tenant, Base):
    __tablename__ = "test_attempts"
    learner_id: Mapped[UUID]
    config_id: Mapped[UUID | None]
    mode: Mapped[str]
    status: Mapped[str] = col(default="IN_PROGRESS", server_default="IN_PROGRESS")
    question_version_ids: Mapped[list] = col(JSON, default=list)
    answers: Mapped[dict] = col(JSON, default=dict)
    score_count: Mapped[int] = col(default=0, server_default="0")
    total_count: Mapped[int] = col(default=0, server_default="0")
    passed: Mapped[bool | None]
    started_at: Mapped[datetime] = col(server_default=func.now())
    expires_at: Mapped[datetime | None]
    submitted_at: Mapped[datetime | None]
    __table_args__ = (
        ForeignKeyConstraint(
            ["school_id", "learner_id"], ["learners.school_id", "learners.member_id"]
        ),
    )


class PracticalMockTest(Tenant, Base):
    __tablename__ = "practical_mock_tests"
    learner_id: Mapped[UUID]
    enrollment_id: Mapped[UUID | None]
    instructor_id: Mapped[UUID]
    lesson_id: Mapped[UUID | None]
    vehicle_category: Mapped[str] = col(default="car", server_default="car")
    test_date: Mapped[date] = col(Date)
    criteria_results: Mapped[list] = col(JSON, default=list)
    overall_result: Mapped[str]  # PASS | NEEDS_PRACTICE | FAIL
    feedback: Mapped[str | None]
    recommended_extra_lessons: Mapped[int] = col(default=0, server_default="0")
    __table_args__ = (
        ForeignKeyConstraint(
            ["school_id", "learner_id"], ["learners.school_id", "learners.member_id"]
        ),
        ForeignKeyConstraint(
            ["school_id", "instructor_id"],
            ["instructors.school_id", "instructors.member_id"],
        ),
    )


class ReadinessAssessment(Tenant, Base):
    __tablename__ = "readiness_assessments"
    learner_id: Mapped[UUID]
    enrollment_id: Mapped[UUID | None]
    status: Mapped[str]
    theory_ready: Mapped[bool] = col(default=False, server_default="false")
    practical_ready: Mapped[bool] = col(default=False, server_default="false")
    rationale: Mapped[str]
    reviewed_by_member_id: Mapped[UUID | None]
    override_reason: Mapped[str | None]
    assessed_at: Mapped[datetime] = col(server_default=func.now())
    __table_args__ = (
        ForeignKeyConstraint(
            ["school_id", "learner_id"], ["learners.school_id", "learners.member_id"]
        ),
        member_fk("reviewed_by_member_id"),
    )


class LicenceJourney(Tenant, Base):
    __tablename__ = "licence_journeys"
    learner_id: Mapped[UUID]
    enrollment_id: Mapped[UUID | None]
    vehicle_category: Mapped[str] = col(default="car", server_default="car")
    journey_type: Mapped[str] = col(
        default="new_ll_and_dl", server_default="new_ll_and_dl"
    )
    stage: Mapped[str] = col(
        default="DOCUMENTS_PENDING", server_default="DOCUMENTS_PENDING"
    )
    ll_number: Mapped[str | None]
    ll_issue_date: Mapped[date | None] = col(Date, default=None)
    ll_expiry_date: Mapped[date | None] = col(Date, default=None)
    dl_earliest_eligible_date: Mapped[date | None] = col(Date, default=None)
    ll_waiting_days_rule: Mapped[int] = col(default=30, server_default="30")
    ll_validity_months_rule: Mapped[int] = col(default=6, server_default="6")
    application_number: Mapped[str | None]
    source_type: Mapped[str] = col(
        default="MANUAL_ENTRY", server_default="MANUAL_ENTRY"
    )
    synthetic: Mapped[bool] = col(default=False, server_default="false")
    coordinator_member_id: Mapped[UUID | None]
    notes: Mapped[str | None]
    updated: Mapped[datetime] = col(server_default=func.now(), onupdate=func.now())
    __table_args__ = (
        UniqueConstraint("school_id", "id"),
        ForeignKeyConstraint(
            ["school_id", "learner_id"], ["learners.school_id", "learners.member_id"]
        ),
        member_fk("coordinator_member_id"),
    )


class LicenceStatusHistory(Tenant, Base):
    __tablename__ = "licence_status_history"
    journey_id: Mapped[UUID]
    from_stage: Mapped[str | None]
    to_stage: Mapped[str]
    changed_by_member_id: Mapped[UUID]
    note: Mapped[str | None]
    __table_args__ = (
        ForeignKeyConstraint(
            ["school_id", "journey_id"],
            ["licence_journeys.school_id", "licence_journeys.id"],
            ondelete="CASCADE",
        ),
        member_fk("changed_by_member_id"),
    )


class RTOAppointment(Tenant, Base):
    __tablename__ = "rto_appointments"
    journey_id: Mapped[UUID]
    learner_id: Mapped[UUID]
    appointment_ref: Mapped[str | None]
    appointment_at: Mapped[datetime]
    rto_location: Mapped[str]
    test_category: Mapped[str] = col(default="DL", server_default="DL")
    scheduled_lesson_id: Mapped[UUID | None]
    vehicle_id: Mapped[UUID | None]
    instructor_id: Mapped[UUID | None]
    status: Mapped[str] = col(default="SCHEDULED", server_default="SCHEDULED")
    source_type: Mapped[str] = col(
        default="MANUAL_ENTRY", server_default="MANUAL_ENTRY"
    )
    synthetic: Mapped[bool] = col(default=False, server_default="false")
    __table_args__ = (
        UniqueConstraint("school_id", "id"),
        ForeignKeyConstraint(
            ["school_id", "journey_id"],
            ["licence_journeys.school_id", "licence_journeys.id"],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["school_id", "learner_id"], ["learners.school_id", "learners.member_id"]
        ),
    )


class DrivingTestAttempt(Tenant, Base):
    __tablename__ = "driving_test_attempts"
    journey_id: Mapped[UUID]
    appointment_id: Mapped[UUID | None]
    learner_id: Mapped[UUID]
    attempt_number: Mapped[int] = col(default=1, server_default="1")
    test_date: Mapped[date] = col(Date)
    outcome: Mapped[str] = col(
        default="AWAITING_RESULT", server_default="AWAITING_RESULT"
    )
    is_first_valid_attempt: Mapped[bool] = col(default=True, server_default="true")
    observations: Mapped[str | None]
    recommended_extra_lessons: Mapped[int] = col(default=0, server_default="0")
    source_type: Mapped[str] = col(
        default="MANUAL_ENTRY", server_default="MANUAL_ENTRY"
    )
    synthetic: Mapped[bool] = col(default=False, server_default="false")
    recorded_by_member_id: Mapped[UUID]
    __table_args__ = (
        ForeignKeyConstraint(
            ["school_id", "journey_id"],
            ["licence_journeys.school_id", "licence_journeys.id"],
            ondelete="CASCADE",
        ),
        member_fk("recorded_by_member_id"),
    )


class TrainingCertificate(Tenant, Base):
    __tablename__ = "training_certificates"
    certificate_number: Mapped[str]
    learner_id: Mapped[UUID]
    enrollment_id: Mapped[UUID | None]
    certificate_type: Mapped[str] = col(
        default="school_completion", server_default="school_completion"
    )
    issued_date: Mapped[date] = col(Date)
    issued_by_member_id: Mapped[UUID]
    snapshot_json: Mapped[dict] = col(JSON, default=dict)
    __table_args__ = (
        UniqueConstraint("school_id", "certificate_number"),
        ForeignKeyConstraint(
            ["school_id", "learner_id"], ["learners.school_id", "learners.member_id"]
        ),
        member_fk("issued_by_member_id"),
    )


class LearnerFeedback(Tenant, Base):
    __tablename__ = "learner_feedback"
    learner_id: Mapped[UUID]
    enrollment_id: Mapped[UUID | None]
    rating: Mapped[int | None]
    categories: Mapped[list] = col(JSON, default=list)
    comments: Mapped[str | None]
    reviewed_by_member_id: Mapped[UUID | None]
    __table_args__ = (
        ForeignKeyConstraint(
            ["school_id", "learner_id"], ["learners.school_id", "learners.member_id"]
        ),
        CheckConstraint("rating is null or (rating >= 1 and rating <= 5)"),
    )


class InterestForm(Tenant, Base):
    __tablename__ = "interest_forms"
    branch_id: Mapped[UUID | None]
    slug: Mapped[str]
    title: Mapped[str]
    introduction: Mapped[str | None]
    success_message: Mapped[str] = col(
        default="Thank you! Our admissions team will contact you shortly.",
        server_default="Thank you! Our admissions team will contact you shortly.",
    )
    status: Mapped[str] = col(default="draft", server_default="draft")
    campaign_name: Mapped[str | None]
    source_tag: Mapped[str] = col(
        default="public_interest_form", server_default="public_interest_form"
    )
    default_assignee_member_id: Mapped[UUID | None]
    default_referral_code_id: Mapped[UUID | None]
    eligible_course_ids: Mapped[list] = col(JSON, default=list)
    fields_config: Mapped[list] = col(JSON, default=list)
    closing_at: Mapped[datetime | None]
    require_consent: Mapped[bool] = col(default=True, server_default="true")
    consent_text: Mapped[str] = col(
        default="I consent to the driving school contacting me regarding driving courses and admissions.",
        server_default="I consent to the driving school contacting me regarding driving courses and admissions.",
    )
    published_version: Mapped[int] = col(default=0, server_default="0")
    created_by_member_id: Mapped[UUID | None]
    updated: Mapped[datetime] = col(server_default=func.now(), onupdate=func.now())
    __table_args__ = (
        UniqueConstraint("school_id", "id"),
        UniqueConstraint("school_id", "slug"),
        CheckConstraint("status in ('draft','published','archived')"),
        member_fk("default_assignee_member_id"),
        member_fk("created_by_member_id"),
        ForeignKeyConstraint(
            ["school_id", "default_referral_code_id"],
            ["referral_codes.school_id", "referral_codes.id"],
        ),
    )


class InterestFormSubmission(Tenant, Base):
    __tablename__ = "interest_form_submissions"
    form_id: Mapped[UUID]
    form_version: Mapped[int] = col(default=1, server_default="1")
    enquiry_id: Mapped[UUID | None]
    referral_code_id: Mapped[UUID | None]
    idempotency_key: Mapped[str | None]
    client_ip_hash: Mapped[str | None]
    submitted_payload: Mapped[dict] = col(JSON, default=dict)
    duplicate_of_enquiry_id: Mapped[UUID | None]
    acknowledgement_sent: Mapped[bool] = col(default=False, server_default="false")
    acknowledgement_error: Mapped[str | None]
    __table_args__ = (
        UniqueConstraint("school_id", "form_id", "idempotency_key"),
        ForeignKeyConstraint(
            ["school_id", "form_id"], ["interest_forms.school_id", "interest_forms.id"]
        ),
        ForeignKeyConstraint(
            ["school_id", "enquiry_id"], ["enquiries.school_id", "enquiries.id"]
        ),
        ForeignKeyConstraint(
            ["school_id", "duplicate_of_enquiry_id"],
            ["enquiries.school_id", "enquiries.id"],
        ),
        ForeignKeyConstraint(
            ["school_id", "referral_code_id"],
            ["referral_codes.school_id", "referral_codes.id"],
        ),
    )


class EmailDelivery(Base):
    __tablename__ = "email_deliveries"
    school_id: Mapped[UUID | None] = col(ForeignKey("schools.id"))
    user_id: Mapped[UUID | None] = col(ForeignKey("users.id"))
    event_type: Mapped[str]
    template_id: Mapped[str]
    target_type: Mapped[str | None]
    target_id: Mapped[UUID | None]
    recipient_email: Mapped[str]
    subject: Mapped[str]
    provider: Mapped[str]
    provider_message_id: Mapped[str | None]
    status: Mapped[str] = col(default="QUEUED", server_default="QUEUED")
    error_message: Mapped[str | None]
    retry_count: Mapped[int] = col(default=0, server_default="0")
    attempted_at: Mapped[datetime | None]
    delivered_at: Mapped[datetime | None]
    __table_args__ = (
        CheckConstraint(
            "status in ('QUEUED','SUBMITTED','SENT','DELIVERED','FAILED','BOUNCED','DELAYED','SKIPPED')"
        ),
    )


class SimulatorBay(Tenant, Base):
    __tablename__ = "simulator_bays"
    branch_id: Mapped[UUID | None]
    code: Mapped[str]
    name: Mapped[str]
    vehicle_category: Mapped[str] = col(default="car", server_default="car")
    status: Mapped[str] = col(default="ACTIVE", server_default="ACTIVE")
    notes: Mapped[str | None]
    __table_args__ = (
        UniqueConstraint("school_id", "id"),
        UniqueConstraint("school_id", "code"),
        CheckConstraint("status in ('ACTIVE','MAINTENANCE','INACTIVE')"),
    )


class SimulatorSession(Tenant, Base):
    __tablename__ = "simulator_sessions"
    bay_id: Mapped[UUID]
    learner_id: Mapped[UUID]
    enrollment_id: Mapped[UUID | None]
    instructor_id: Mapped[UUID | None]
    scheduled_start: Mapped[datetime]
    scheduled_end: Mapped[datetime]
    status: Mapped[str] = col(default="SCHEDULED", server_default="SCHEDULED")
    competency_score: Mapped[int | None]
    notes: Mapped[str | None]
    __table_args__ = (
        CheckConstraint("status in ('SCHEDULED','COMPLETED','CANCELLED','NO_SHOW')"),
        CheckConstraint("scheduled_end > scheduled_start"),
        ForeignKeyConstraint(
            ["school_id", "bay_id"], ["simulator_bays.school_id", "simulator_bays.id"]
        ),
        ForeignKeyConstraint(
            ["school_id", "learner_id"], ["learners.school_id", "learners.member_id"]
        ),
        ForeignKeyConstraint(
            ["school_id", "enrollment_id"], ["enrollments.school_id", "enrollments.id"]
        ),
        ForeignKeyConstraint(
            ["school_id", "instructor_id"],
            ["instructors.school_id", "instructors.member_id"],
        ),
    )


class StaffPayrollProfile(Tenant, Base):
    __tablename__ = "staff_payroll_profiles"
    member_id: Mapped[UUID]
    branch_id: Mapped[UUID | None]
    employment_type: Mapped[str] = col(default="full_time", server_default="full_time")
    compensation_mode: Mapped[str] = col(default="fixed", server_default="fixed")
    base_salary_paise: Mapped[int] = col(default=0, server_default="0")
    hourly_rate_paise: Mapped[int] = col(default=0, server_default="0")
    per_lesson_bonus_paise: Mapped[int] = col(default=0, server_default="0")
    effective_from: Mapped[date | None] = col(Date, default=None)
    active: Mapped[bool] = col(default=True, server_default="true")
    __table_args__ = (
        UniqueConstraint("school_id", "member_id"),
        member_fk("member_id"),
        CheckConstraint("base_salary_paise >= 0"),
        CheckConstraint("hourly_rate_paise >= 0"),
        CheckConstraint("compensation_mode in ('fixed','hourly','per_lesson','hybrid')"),
    )


class PayrollRun(Tenant, Base):
    __tablename__ = "payroll_runs"
    period_start: Mapped[date] = col(Date)
    period_end: Mapped[date] = col(Date)
    status: Mapped[str] = col(default="DRAFT", server_default="DRAFT")
    total_gross_paise: Mapped[int] = col(default=0, server_default="0")
    created_by_member_id: Mapped[UUID]
    approved_by_member_id: Mapped[UUID | None]
    approved_at: Mapped[datetime | None]
    payment_reference: Mapped[str | None]
    payment_method: Mapped[str | None]
    paid_by_member_id: Mapped[UUID | None]
    paid_at: Mapped[datetime | None]
    __table_args__ = (
        UniqueConstraint("school_id", "id"),
        UniqueConstraint("school_id", "period_start", "period_end"),
        CheckConstraint("status in ('DRAFT','REVIEW','APPROVED','PAID')"),
        member_fk("created_by_member_id"),
        member_fk("approved_by_member_id"),
        member_fk("paid_by_member_id"),
    )


class PayrollLineItem(Tenant, Base):
    __tablename__ = "payroll_line_items"
    run_id: Mapped[UUID]
    member_id: Mapped[UUID]
    branch_id: Mapped[UUID | None]
    attendance_days: Mapped[int] = col(default=0, server_default="0")
    teaching_hours: Mapped[float] = col(default=0.0, server_default="0")
    completed_lessons_count: Mapped[int] = col(default=0, server_default="0")
    base_paise: Mapped[int] = col(default=0, server_default="0")
    hourly_earnings_paise: Mapped[int] = col(default=0, server_default="0")
    lesson_earnings_paise: Mapped[int] = col(default=0, server_default="0")
    adjustment_paise: Mapped[int] = col(default=0, server_default="0")
    adjustment_reason: Mapped[str | None]
    deductions_paise: Mapped[int] = col(default=0, server_default="0")
    net_paise: Mapped[int] = col(default=0, server_default="0")
    payslip_number: Mapped[str | None]
    status: Mapped[str] = col(default="PENDING", server_default="PENDING")
    __table_args__ = (
        UniqueConstraint("school_id", "run_id", "member_id"),
        ForeignKeyConstraint(
            ["school_id", "run_id"], ["payroll_runs.school_id", "payroll_runs.id"]
        ),
        member_fk("member_id"),
    )


class ChartAccount(Tenant, Base):
    __tablename__ = "chart_accounts"
    code: Mapped[str]
    name: Mapped[str]
    account_type: Mapped[str]
    normal_balance: Mapped[str]
    is_system: Mapped[bool] = col(default=False, server_default="false")
    active: Mapped[bool] = col(default=True, server_default="true")
    description: Mapped[str | None]
    __table_args__ = (
        UniqueConstraint("school_id", "id"),
        UniqueConstraint("school_id", "code"),
        CheckConstraint(
            "account_type in ('ASSET','LIABILITY','EQUITY','REVENUE','EXPENSE')"
        ),
        CheckConstraint("normal_balance in ('DEBIT','CREDIT')"),
    )


class JournalEntry(Tenant, Base):
    __tablename__ = "journal_entries"
    entry_number: Mapped[str]
    entry_date: Mapped[date] = col(Date)
    branch_id: Mapped[UUID | None]
    source_type: Mapped[str] = col(default="MANUAL", server_default="MANUAL")
    source_id: Mapped[UUID | None]
    description: Mapped[str]
    status: Mapped[str] = col(default="POSTED", server_default="POSTED")
    reversed_entry_id: Mapped[UUID | None]
    created_by_member_id: Mapped[UUID]
    __table_args__ = (
        UniqueConstraint("school_id", "id"),
        UniqueConstraint("school_id", "entry_number"),
        CheckConstraint("status in ('POSTED','REVERSED')"),
        member_fk("created_by_member_id"),
    )


class JournalLine(Tenant, Base):
    __tablename__ = "journal_lines"
    entry_id: Mapped[UUID]
    account_id: Mapped[UUID]
    branch_id: Mapped[UUID | None]
    debit_paise: Mapped[int] = col(default=0, server_default="0")
    credit_paise: Mapped[int] = col(default=0, server_default="0")
    memo: Mapped[str | None]
    __table_args__ = (
        CheckConstraint("debit_paise >= 0 and credit_paise >= 0"),
        CheckConstraint("(debit_paise = 0) != (credit_paise = 0)"),
        ForeignKeyConstraint(
            ["school_id", "entry_id"],
            ["journal_entries.school_id", "journal_entries.id"],
        ),
        ForeignKeyConstraint(
            ["school_id", "account_id"],
            ["chart_accounts.school_id", "chart_accounts.id"],
        ),
    )


class Branch(Tenant, Base):
    __tablename__ = "branches"
    code: Mapped[str]
    name: Mapped[str]
    is_primary: Mapped[bool] = col(default=False, server_default="false")
    address: Mapped[str | None]
    lat: Mapped[float | None]
    lon: Mapped[float | None]
    phone: Mapped[str | None]
    email: Mapped[str | None]
    operating_hours: Mapped[dict] = col(JSON, default=dict)
    service_areas: Mapped[list] = col(JSON, default=list)
    available_categories: Mapped[list] = col(
        JSON, default=lambda: ["car", "two_wheeler"]
    )
    manager_member_id: Mapped[UUID | None]
    active: Mapped[bool] = col(default=True, server_default="true")
    __table_args__ = (
        UniqueConstraint("school_id", "id"),
        UniqueConstraint("school_id", "code"),
        member_fk("manager_member_id"),
    )


class BranchMembership(Tenant, Base):
    __tablename__ = "branch_memberships"
    branch_id: Mapped[UUID]
    member_id: Mapped[UUID]
    is_primary: Mapped[bool] = col(default=False, server_default="false")
    branch_role: Mapped[str] = col(default="office", server_default="office")
    active: Mapped[bool] = col(default=True, server_default="true")
    __table_args__ = (
        UniqueConstraint("school_id", "branch_id", "member_id"),
        ForeignKeyConstraint(
            ["school_id", "branch_id"], ["branches.school_id", "branches.id"]
        ),
        member_fk("member_id"),
    )


class VehicleBranchTransfer(Tenant, Base):
    __tablename__ = "vehicle_branch_transfers"
    vehicle_id: Mapped[UUID]
    from_branch_id: Mapped[UUID | None]
    to_branch_id: Mapped[UUID]
    transferred_by_member_id: Mapped[UUID]
    odometer_km: Mapped[int | None]
    status: Mapped[str] = col(default="COMPLETED", server_default="COMPLETED")
    notes: Mapped[str | None]
    __table_args__ = (
        ForeignKeyConstraint(
            ["school_id", "vehicle_id"], ["vehicles.school_id", "vehicles.id"]
        ),
        ForeignKeyConstraint(
            ["school_id", "from_branch_id"], ["branches.school_id", "branches.id"]
        ),
        ForeignKeyConstraint(
            ["school_id", "to_branch_id"], ["branches.school_id", "branches.id"]
        ),
        member_fk("transferred_by_member_id"),
    )
