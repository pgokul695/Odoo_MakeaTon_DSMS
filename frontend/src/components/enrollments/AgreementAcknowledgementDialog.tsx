"use client";

import { useState } from "react";
import { ChevronDown, ChevronUp, FileText } from "lucide-react";
import { Dialog } from "../ui/Dialog";
import { FormField } from "../ui/FormLayout";
import { api } from "../../lib/api";

export type ApplicableAgreement = {
  agreement_version: string;
  terms_text: string;
};

function fmtInr(paise: number) {
  return new Intl.NumberFormat("en-IN", {
    style: "currency",
    currency: "INR",
    maximumFractionDigits: 0,
  }).format(paise / 100);
}

export function AgreementAcknowledgementDialog({
  open,
  onClose,
  schoolId,
  enrollmentId,
  learnerName,
  courseName,
  agreedPricePaise,
  applicableAgreement,
  userRoles,
  canApprove = false,
  onSuccess,
}: {
  open: boolean;
  onClose: () => void;
  schoolId: string;
  enrollmentId: string;
  learnerName?: string | null;
  courseName: string;
  agreedPricePaise: number;
  applicableAgreement: ApplicableAgreement;
  userRoles: string[];
  canApprove?: boolean;
  onSuccess: () => Promise<void> | void;
}) {
  const roleSet = new Set(userRoles);
  const isStaff = roleSet.has("owner") || roleSet.has("admin") || roleSet.has("office");
  const isParent = roleSet.has("parent") && !isStaff;

  const defaultMethod = isStaff
    ? "in_person_recorded"
    : isParent
      ? "parent_electronic"
      : "learner_electronic";
  const defaultRel = isParent ? "parent" : "self";

  const [method, setMethod] = useState<
    "learner_electronic" | "parent_electronic" | "in_person_recorded"
  >(defaultMethod);
  const [relationship, setRelationship] = useState<
    "self" | "parent" | "guardian" | "sponsor"
  >(defaultRel);
  const [signerName, setSignerName] = useState("");
  const [acceptedTerms, setAcceptedTerms] = useState(false);
  const [notes, setNotes] = useState("");
  const [showTerms, setShowTerms] = useState(false);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");

  async function submitWithMode(approve: boolean) {
    setErr("");
    if (!signerName.trim()) {
      setErr("Enter the signer's name.");
      return;
    }
    if (!acceptedTerms) {
      setErr("Please confirm that the enrollment terms have been accepted.");
      return;
    }
    setBusy(true);
    try {
      await api(`/schools/${schoolId}/enrollments/${enrollmentId}/agreement`, {
        signature_name: signerName.trim(),
        accepted_terms: true,
        agreement_version: applicableAgreement.agreement_version,
        signer_relationship: relationship,
        acknowledgement_method: method,
        notes: notes.trim() || null,
        approve_enrollment: approve,
      });
      setSignerName("");
      setAcceptedTerms(false);
      setNotes("");
      onClose();
      await onSuccess();
    } catch (error) {
      setErr((error as Error).message);
    } finally {
      setBusy(false);
    }
  }

  function handleSubmit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    void submitWithMode(false);
  }

  return (
    <Dialog
      open={open}
      onClose={onClose}
      title="Acknowledge enrollment agreement"
      description="Review the enrollment terms and record the signer's acknowledgement."
    >
      <form onSubmit={handleSubmit} className="grid gap-4">
        {err && <p role="alert">{err}</p>}

        <div className="rounded-xl border border-border bg-[var(--card-elevated)] p-3 text-xs grid gap-1.5">
          {learnerName && (
            <div className="flex justify-between">
              <span className="text-muted">Learner</span>
              <strong>{learnerName}</strong>
            </div>
          )}
          <div className="flex justify-between">
            <span className="text-muted">Course</span>
            <strong>{courseName}</strong>
          </div>
          <div className="flex justify-between">
            <span className="text-muted">Agreed fee</span>
            <strong>{fmtInr(agreedPricePaise)}</strong>
          </div>
          <div className="flex justify-between">
            <span className="text-muted">Agreement version</span>
            <span className="font-mono">{applicableAgreement.agreement_version}</span>
          </div>
        </div>

        <div>
          <button
            type="button"
            className="btn-secondary text-xs inline-flex items-center gap-1.5"
            onClick={() => setShowTerms((v) => !v)}
          >
            <FileText size={13} />
            {showTerms ? "Hide full agreement" : "View full agreement"}
            {showTerms ? <ChevronUp size={13} /> : <ChevronDown size={13} />}
          </button>
          {showTerms && (
            <div className="mt-2 rounded-xl border border-border bg-[var(--card)] p-3 text-xs whitespace-pre-line leading-relaxed max-h-48 overflow-y-auto">
              {applicableAgreement.terms_text}
            </div>
          )}
        </div>

        <FormField label="Acknowledgement method" required>
          <select
            value={method}
            onChange={(e) =>
              setMethod(
                e.target.value as
                  | "learner_electronic"
                  | "parent_electronic"
                  | "in_person_recorded",
              )
            }
          >
            {isStaff && (
              <option value="in_person_recorded">
                In-person acceptance (recorded by staff)
              </option>
            )}
            {(isParent || isStaff) && (
              <option value="parent_electronic">
                Parent / guardian electronic acknowledgement
              </option>
            )}
            {!isStaff && !isParent && (
              <option value="learner_electronic">
                Learner electronic acknowledgement
              </option>
            )}
          </select>
        </FormField>

        <FormField label="Signer full name" required>
          <input
            required
            value={signerName}
            onChange={(e) => {
              setSignerName(e.target.value);
              setErr("");
            }}
            placeholder="Full name of person accepting terms"
          />
        </FormField>

        <FormField label="Signer relationship to learner" required>
          <select
            value={relationship}
            onChange={(e) =>
              setRelationship(
                e.target.value as "self" | "parent" | "guardian" | "sponsor",
              )
            }
          >
            <option value="self">Learner (self)</option>
            <option value="parent">Parent</option>
            <option value="guardian">Guardian</option>
            <option value="sponsor">Sponsor</option>
          </select>
        </FormField>

        <FormField label="Supporting notes / reference (optional)">
          <input
            value={notes}
            onChange={(e) => setNotes(e.target.value)}
            placeholder="e.g. Signed physical form filed at reception"
          />
        </FormField>

        <label className="inline-flex items-start gap-2 text-xs font-normal cursor-pointer">
          <input
            type="checkbox"
            checked={acceptedTerms}
            onChange={(e) => {
              setAcceptedTerms(e.target.checked);
              setErr("");
            }}
            className="mt-0.5"
          />
          <span>
            I confirm that the signer has reviewed and accepted the enrollment terms
            (version {applicableAgreement.agreement_version}).
          </span>
        </label>

        <div className="flex flex-wrap justify-end gap-2 pt-1">
          <button
            type="button"
            className="btn-secondary text-xs"
            onClick={onClose}
          >
            Cancel
          </button>
          <button
            type="submit"
            className={canApprove && method === "in_person_recorded" ? "btn-secondary text-xs" : "btn-primary text-xs"}
            disabled={busy || !signerName.trim() || !acceptedTerms}
          >
            {busy ? "Saving…" : "Save acknowledgement"}
          </button>
          {canApprove && method === "in_person_recorded" ? (
            <button
              type="button"
              className="btn-primary text-xs"
              disabled={busy || !signerName.trim() || !acceptedTerms}
              onClick={() => void submitWithMode(true)}
            >
              {busy ? "Saving…" : "Save & approve enrollment"}
            </button>
          ) : null}
        </div>
      </form>
    </Dialog>
  );
}
