"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useEffect, useMemo, useState } from "react";
import { ArrowLeft, CheckCircle2 } from "lucide-react";
import { useWorkspace } from "../../../../components/WorkspaceContext";
import {
  FormActions,
  FormField,
  FormSection,
  useUnsavedChanges,
} from "../../../../components/ui/FormLayout";
import { SearchableSelect } from "../../../../components/ui/SearchableSelect";
import { PhoneInput } from "../../../../components/ui/PhoneInput";
import { LearnerSummary, api } from "../../../../lib/api";
import {
  INSTRUCTOR_GENDER_OPTIONS,
  INSTRUCTOR_PREFERENCE_OPTIONS,
} from "../../../../lib/preferences";
import {
  parseStructuredError,
  validateEmail,
  validatePhone,
} from "../../../../lib/validation";

type CourseOpt = {
  id: string;
  name: string;
  vehicle_category: string;
  base_price_paise: number;
  practical_lesson_count?: number;
  lesson_duration_minutes?: number;
};

type EnquiryPrefill = {
  id: string;
  enquiry_code: string;
  name: string;
  phone: string | null;
  email: string | null;
  course_id: string | null;
  vehicle_interest: string | null;
  pickup_required: boolean;
  pickup_address: string | null;
  gender?: string | null;
  instructor_preference?: string | null;
  referral_code_id: string | null;
  campaign_name?: string | null;
};

function fmtInr(paise: number) {
  return new Intl.NumberFormat("en-IN", {
    style: "currency",
    currency: "INR",
    maximumFractionDigits: 0,
  }).format(paise / 100);
}

export default function NewEnrollmentPage() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const enquiryId = searchParams.get("enquiry_id");
  const { workspace } = useWorkspace();
  const school = workspace?.active_school;

  const [enquiry, setEnquiry] = useState<EnquiryPrefill | null>(null);
  const [courses, setCourses] = useState<CourseOpt[]>([]);
  const [learners, setLearners] = useState<LearnerSummary[]>([]);
  const [learnerMode, setLearnerMode] = useState<"existing" | "new">(
    enquiryId ? "new" : "existing",
  );
  const [selectedLearnerId, setSelectedLearnerId] = useState("");
  const [newName, setNewName] = useState("");
  const [newEmail, setNewEmail] = useState("");
  const [newPhone, setNewPhone] = useState("");
  const [newGender, setNewGender] = useState("not_specified");
  const [courseId, setCourseId] = useState("");
  const [instructorPreference, setInstructorPreference] = useState("no_preference");
  const [pickupRequired, setPickupRequired] = useState(false);
  const [pickupAddress, setPickupAddress] = useState("");
  const [signatureName, setSignatureName] = useState("");
  const [agreeTerms, setAgreeTerms] = useState(false);

  const [loading, setLoading] = useState(true);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState("");
  const [fieldErrors, setFieldErrors] = useState<Record<string, string>>({});

  useUnsavedChanges(Boolean(newName || selectedLearnerId || courseId));

  useEffect(() => {
    if (!school) return;
    let alive = true;
    Promise.all([
      api<{ items: CourseOpt[] }>(`/schools/${school.id}/courses/paged?page_size=100`).then(
        (r) => r.items,
      ),
      api<{ items: LearnerSummary[] }>(`/schools/${school.id}/learners/paged?page_size=50`).then(
        (r) => r.items,
      ),
      enquiryId
        ? api<EnquiryPrefill>(`/schools/${school.id}/enquiries/${enquiryId}`)
        : Promise.resolve(null),
    ])
      .then(([crs, lrs, enq]) => {
        if (!alive) return;
        setCourses(crs);
        setLearners(lrs);
        if (enq) {
          setEnquiry(enq);
          setNewName(enq.name);
          setNewEmail(enq.email || "");
          setNewPhone(enq.phone || "");
          setPickupRequired(enq.pickup_required);
          setPickupAddress(enq.pickup_address || "");
          if (enq.gender) setNewGender(enq.gender);
          if (enq.instructor_preference) setInstructorPreference(enq.instructor_preference);
          setSignatureName(enq.name);
          if (enq.course_id) setCourseId(enq.course_id);
        }
      })
      .catch((e) => alive && setError((e as Error).message))
      .finally(() => alive && setLoading(false));
    return () => {
      alive = false;
    };
  }, [school, enquiryId]);

  const selectedCourse = useMemo(
    () => courses.find((c) => c.id === courseId) || null,
    [courses, courseId],
  );

  const selectedLearner = useMemo(
    () => learners.find((l) => l.id === selectedLearnerId) || null,
    [learners, selectedLearnerId],
  );
  const preferenceEligible =
    learnerMode === "new"
      ? newGender === "woman"
      : selectedLearner?.gender === "woman";

  if (!school) return null;

  async function handleSubmit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (!school || submitting) return;
    setError("");
    setFieldErrors({});
    if (!courseId) {
      setError("Please select a course before creating the enrollment.");
      return;
    }
    if (learnerMode === "existing" && !selectedLearnerId) {
      setError("Please search and select a learner, or switch to New learner.");
      return;
    }
    if (learnerMode === "new") {
      const nextErrs: Record<string, string> = {};
      if (!newName.trim()) nextErrs.name = "Learner full name is required.";
      const pErr = validatePhone(newPhone, !newEmail.trim());
      if (pErr) nextErrs.phone = pErr;
      const eErr = validateEmail(newEmail, false);
      if (eErr) nextErrs.email = eErr;
      if (Object.keys(nextErrs).length > 0) {
        setFieldErrors(nextErrs);
        setError(Object.values(nextErrs)[0]);
        return;
      }
    }
    if (agreeTerms && !signatureName.trim()) {
      setError("Enter a signature name to acknowledge the enrollment agreement.");
      return;
    }

    setSubmitting(true);
    try {
      const enrollment = await api<{ id: string }>(
        `/schools/${school.id}/enrollments`,
        {
          ...(learnerMode === "existing"
            ? { learner_id: selectedLearnerId }
            : {
                new_learner: {
                  name: newName.trim(),
                  email: newEmail.trim() || null,
                  phone: newPhone.trim() || null,
                  gender: newGender,
                  pickup_required: pickupRequired,
                  pickup_address: pickupAddress.trim() || null,
                  instructor_preference: preferenceEligible
                    ? instructorPreference
                    : "no_preference",
                },
              }),
          course_id: courseId,
          enquiry_id: enquiry?.id || null,
          pickup_required: pickupRequired,
          pickup_address: pickupAddress.trim() || null,
          instructor_preference: preferenceEligible
            ? instructorPreference
            : "no_preference",
        },
      );

      if (agreeTerms && signatureName.trim()) {
        const tpl = await api<{ agreement_version: string }>(
          `/schools/${school.id}/enrollments/agreement-template`,
        );
        await api(`/schools/${school.id}/enrollments/${enrollment.id}/agreement`, {
          signature_name: signatureName.trim(),
          accepted_terms: true,
          agreement_version: tpl.agreement_version,
          signer_relationship: "self",
          acknowledgement_method: school.roles.some((r) =>
            ["owner", "admin", "office"].includes(r),
          )
            ? "in_person_recorded"
            : "learner_electronic",
        });
      }

      router.push(`/enrollments/${enrollment.id}`);
    } catch (err) {
      const parsed = parseStructuredError(err);
      if (parsed.field) {
        setFieldErrors((prev) => ({ ...prev, [parsed.field!]: parsed.message }));
      }
      setError(parsed.message);
      setSubmitting(false);
    }
  }

  return (
    <div className="grid gap-5 max-w-4xl">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <Link
            href={enquiry ? `/enquiries/${enquiry.id}` : "/enrollments"}
            className="text-xs text-muted hover:text-fg inline-flex items-center gap-1.5 mb-2"
          >
            <ArrowLeft size={14} />{" "}
            {enquiry ? `Back to ${enquiry.enquiry_code}` : "All enrollments"}
          </Link>
          <h1 className="text-2xl font-bold tracking-tight">
            {enquiry ? `Convert enquiry ${enquiry.enquiry_code}` : "New enrollment"}
          </h1>
          <p className="text-sm text-muted mt-0.5">
            Create an enrollment, preserve referral attribution, and generate lesson entitlements.
          </p>
        </div>
      </div>

      {error && (
        <div className="panel border-danger/40 text-danger text-sm" role="alert">
          {error}
        </div>
      )}

      {loading ? (
        <div className="panel py-8 text-center text-sm text-muted">
          Loading courses and learners…
        </div>
      ) : (
        <form onSubmit={handleSubmit} className="grid gap-5">
          <FormSection
            title="1. Learner details"
            description="Select an existing learner or create a new learner profile."
          >
            <div className="md:col-span-2 flex flex-wrap gap-2">
              <button
                type="button"
                className={learnerMode === "existing" ? "btn-primary text-xs" : "btn-secondary text-xs"}
                onClick={() => setLearnerMode("existing")}
              >
                Existing learner
              </button>
              <button
                type="button"
                className={learnerMode === "new" ? "btn-primary text-xs" : "btn-secondary text-xs"}
                onClick={() => setLearnerMode("new")}
              >
                Create new learner
              </button>
            </div>

            {learnerMode === "existing" ? (
              <FormField label="Search learner" required spanFull>
                <SearchableSelect
                  value={selectedLearnerId}
                  onChange={setSelectedLearnerId}
                  placeholder="Select learner..."
                  options={learners.map((l) => ({
                    id: l.id,
                    label: l.name,
                  }))}
                />
              </FormField>
            ) : (
              <>
                <FormField label="Full name" required error={fieldErrors.name}>
                  <input
                    required
                    value={newName}
                    onChange={(e) => {
                      setNewName(e.target.value);
                      setFieldErrors((prev) => ({ ...prev, name: "" }));
                    }}
                    placeholder="Learner full name"
                  />
                </FormField>
                <FormField label="Phone">
                  <PhoneInput
                    value={newPhone}
                    onChange={(val) => {
                      setNewPhone(val);
                      setFieldErrors((prev) => ({ ...prev, phone: "" }));
                    }}
                    error={fieldErrors.phone}
                    placeholder="98765 43210"
                  />
                </FormField>
                <FormField label="Email (for account invitation)" error={fieldErrors.email}>
                  <input
                    type="email"
                    value={newEmail}
                    onChange={(e) => {
                      setNewEmail(e.target.value);
                      setFieldErrors((prev) => ({ ...prev, email: "" }));
                    }}
                    onBlur={() => {
                      const msg = validateEmail(newEmail, false);
                      if (msg) setFieldErrors((prev) => ({ ...prev, email: msg }));
                    }}
                    placeholder="learner@example.com"
                  />
                </FormField>
                <FormField label="Learner gender (optional)">
                  <select
                    value={newGender}
                    onChange={(e) => {
                      const g = e.target.value;
                      setNewGender(g);
                      if (g !== "woman") setInstructorPreference("no_preference");
                    }}
                  >
                    {INSTRUCTOR_GENDER_OPTIONS.map((opt) => (
                      <option key={opt.value} value={opt.value}>
                        {opt.label}
                      </option>
                    ))}
                  </select>
                </FormField>
              </>
            )}
          </FormSection>

          <FormSection
            title="2. Course & pickup preferences"
            description="Fees are calculated authoritatively from the active school course catalogue."
          >
            <FormField label="Course" required>
              <select
                required
                value={courseId}
                onChange={(e) => setCourseId(e.target.value)}
              >
                <option value="">Select a course…</option>
                {courses.map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.name} ({c.vehicle_category.replaceAll("_", " ")}) —{" "}
                    {fmtInr(c.base_price_paise)}
                  </option>
                ))}
              </select>
            </FormField>
            {preferenceEligible && (
              <FormField
                label="Instructor preference"
                hint="Available for comfort and safety accommodation."
              >
                <select
                  value={instructorPreference}
                  onChange={(e) => setInstructorPreference(e.target.value)}
                >
                  {INSTRUCTOR_PREFERENCE_OPTIONS.map((opt) => (
                    <option key={opt.value} value={opt.value}>
                      {opt.label}
                    </option>
                  ))}
                </select>
              </FormField>
            )}
            <FormField label="Home pickup">
              <label className="inline-flex items-center gap-2 text-sm pt-2">
                <input
                  type="checkbox"
                  checked={pickupRequired}
                  onChange={(e) => setPickupRequired(e.target.checked)}
                />
                <span>Pickup required</span>
              </label>
            </FormField>
            {pickupRequired && (
              <FormField label="Pickup address" spanFull>
                <input
                  value={pickupAddress}
                  onChange={(e) => setPickupAddress(e.target.value)}
                  placeholder="House / street / landmark"
                />
              </FormField>
            )}
          </FormSection>

          <FormSection
            title="3. Fee summary & agreement"
            description="Creating an enrollment generates an invoice obligation; payment is recorded separately."
          >
            <div className="md:col-span-2 grid sm:grid-cols-3 gap-3 p-3 rounded-lg bg-[var(--surface-hover)] text-sm">
              <div>
                <div className="text-xs text-muted">Selected course</div>
                <div className="font-semibold">{selectedCourse?.name || "None selected"}</div>
              </div>
              <div>
                <div className="text-xs text-muted">Course fee</div>
                <div className="font-semibold">
                  {selectedCourse ? fmtInr(selectedCourse.base_price_paise) : "—"}
                </div>
              </div>
              <div>
                <div className="text-xs text-muted">Attribution</div>
                <div className="font-medium">
                  {enquiry
                    ? `Enquiry ${enquiry.enquiry_code}${enquiry.campaign_name ? ` (${enquiry.campaign_name})` : ""}`
                    : "Direct office enrollment"}
                </div>
              </div>
            </div>

            <div className="md:col-span-2 grid gap-2">
              <label className="inline-flex items-center gap-2 text-sm">
                <input
                  type="checkbox"
                  checked={agreeTerms}
                  onChange={(e) => setAgreeTerms(e.target.checked)}
                />
                <span>Record enrollment agreement acknowledgement now</span>
              </label>
              {agreeTerms && (
                <FormField label="Signer full name" required>
                  <input
                    value={signatureName}
                    onChange={(e) => setSignatureName(e.target.value)}
                    placeholder="Full name of learner or guardian"
                  />
                </FormField>
              )}
            </div>
          </FormSection>

          <FormActions
            submitting={submitting}
            submitLabel="Confirm enrollment"
            onCancel={() => router.push(enquiry ? `/enquiries/${enquiry.id}` : "/enrollments")}
            dirty={Boolean(courseId)}
            extra={
              <span className="inline-flex items-center gap-1 text-xs">
                <CheckCircle2 size={12} /> Payment is recorded separately after enrollment
              </span>
            }
          />
        </form>
      )}
    </div>
  );
}
