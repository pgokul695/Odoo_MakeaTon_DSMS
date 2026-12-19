"use client";
import { useCallback, useEffect, useState } from "react";
import { Award, CheckCircle2, Play, Sparkles } from "lucide-react";
import { useWorkspace } from "../../../components/WorkspaceContext";
import { api } from "../../../lib/api";

type SkillItem = {
  competency_id: string;
  code: string;
  name: string;
  category: string;
  critical: boolean;
  proficiency_level: string;
  feedback: string | null;
};

type ProfileData = {
  completed_lessons_count: number;
  curriculum_coverage_pct: number;
  competent_skills_count: number;
  total_skills_count: number;
  skills: SkillItem[];
  recommendations: Array<{
    id: string;
    focus_competency_codes: string[];
    reason: string;
    status: string;
  }>;
  recent_tests: Array<{
    id: string;
    mode: string;
    score_count: number;
    total_count: number;
    passed: boolean | null;
  }>;
};

type AttemptPayload = {
  attempt_id: string;
  mode: string;
  questions: Array<{
    question_version_id: string;
    prompt: string;
    options: string[];
  }>;
};

export default function LearningPage() {
  const { workspace } = useWorkspace();
  const school = workspace?.active_school;
  const perms = new Set(school?.permissions ?? []);
  const canAssess = perms.has("learning.assess");

  const [tab, setTab] = useState<"profile" | "tests" | "assess" | "readiness">("profile");
  const [learners, setLearners] = useState<Array<{ id: string; name: string }>>([]);
  const [learnerId, setLearnerId] = useState("");
  const [profile, setProfile] = useState<ProfileData | null>(null);
  const [pendingLessons, setPendingLessons] = useState<
    Array<{ lesson_id: string; lesson_code: string; learner_id: string; activity_type: string }>
  >([]);

  const [attempt, setAttempt] = useState<AttemptPayload | null>(null);
  const [answers, setAnswers] = useState<Record<string, number>>({});
  const [testResult, setTestResult] = useState<{
    score_count: number;
    total_count: number;
    percentage: number;
    passed: boolean;
  } | null>(null);

  const [readiness, setReadiness] = useState<{
    status: string;
    theory_ready: boolean;
    practical_ready: boolean;
    rationale: string;
  } | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [feedback, setFeedback] = useState("");

  const loadLearners = useCallback(async () => {
    if (!school) return;
    try {
      const list = await api<Array<{ id: string; name: string }>>(`/schools/${school.id}/learners`);
      setLearners(list);
      if (list.length > 0 && !learnerId) setLearnerId(list[0].id);
    } catch (e) {
      setError((e as Error).message);
    }
  }, [school, learnerId]);

  const loadProfile = useCallback(async () => {
    if (!school || !learnerId) return;
    setError("");
    try {
      const res = await api<ProfileData>(`/schools/${school.id}/learning/learners/${learnerId}/profile`);
      setProfile(res);
      if (canAssess) {
        const pend = await api<{ items: typeof pendingLessons }>(
          `/schools/${school.id}/learning/pending-assessments`,
        );
        setPendingLessons(pend.items);
      }
    } catch (e) {
      setError((e as Error).message);
    }
  }, [school, learnerId, canAssess]);

  useEffect(() => {
    const t = setTimeout(() => {
      void loadLearners();
    }, 0);
    return () => clearTimeout(t);
  }, [loadLearners]);

  useEffect(() => {
    const t = setTimeout(() => {
      void loadProfile();
    }, 0);
    return () => clearTimeout(t);
  }, [loadProfile]);

  if (!school) return null;

  async function generateRec() {
    if (!school || !learnerId) return;
    setBusy(true);
    setError("");
    try {
      await api(`/schools/${school.id}/learning/learners/${learnerId}/recommendations/generate`, {});
      await loadProfile();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function startTest(mode: "practice" | "mock") {
    if (!school || !learnerId) return;
    setBusy(true);
    setError("");
    setTestResult(null);
    setAnswers({});
    try {
      const res = await api<AttemptPayload>(`/schools/${school.id}/test-attempts`, {
        learner_id: learnerId,
        mode,
        question_count: 5,
        duration_minutes: 10,
      });
      setAttempt(res);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function submitTest() {
    if (!school || !attempt) return;
    setBusy(true);
    setError("");
    try {
      const res = await api<{
        score_count: number;
        total_count: number;
        percentage: number;
        passed: boolean;
      }>(`/schools/${school.id}/test-attempts/${attempt.attempt_id}/submit`, {
        answers,
      });
      setTestResult(res);
      setAttempt(null);
      await loadProfile();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function evaluateReadiness() {
    if (!school || !learnerId) return;
    setBusy(true);
    setError("");
    try {
      const res = await api<typeof readiness>(
        `/schools/${school.id}/readiness/evaluate/${learnerId}`,
        {},
      );
      setReadiness(res);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function quickAssess(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (!school || !profile) return;
    setBusy(true);
    setError("");
    setFeedback("");
    const fd = new FormData(e.currentTarget);
    try {
      await api(`/schools/${school.id}/assessments`, {
        lesson_id: String(fd.get("lesson_id") || ""),
        items: [
          {
            competency_id: String(fd.get("competency_id") || ""),
            proficiency_level: String(fd.get("proficiency_level") || "DEVELOPING"),
            feedback: String(fd.get("feedback") || "") || null,
          },
        ],
      });
      setFeedback("Assessment saved to learner profile.");
      await loadProfile();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="grid gap-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold tracking-tight flex items-center gap-2">
            <Award size={22} /> Learning & Competency Progress
          </h1>
          <p className="text-sm text-muted mt-0.5">
            Practical skill history, adaptive focus recommendations, theory practice, and school readiness.
          </p>
        </div>
        {learners.length > 0 && (
          <select value={learnerId} onChange={(e) => setLearnerId(e.target.value)} className="w-auto min-w-[200px]">
            {learners.map((lr) => (
              <option key={lr.id} value={lr.id}>{lr.name}</option>
            ))}
          </select>
        )}
      </div>

      {error && <div className="panel border-danger/40 text-danger text-sm">{error}</div>}
      {feedback && <div className="panel text-sm border-[var(--primary)]/40">{feedback}</div>}

      <div className="flex flex-wrap gap-2 border-b border-[var(--border)] pb-2">
        <button type="button" className={tab === "profile" ? "btn-primary text-xs" : "btn-secondary text-xs"} onClick={() => setTab("profile")}>
          Competency profile
        </button>
        <button type="button" className={tab === "tests" ? "btn-primary text-xs" : "btn-secondary text-xs"} onClick={() => setTab("tests")}>
          Practice & mock tests
        </button>
        {canAssess && (
          <button type="button" className={tab === "assess" ? "btn-primary text-xs" : "btn-secondary text-xs"} onClick={() => setTab("assess")}>
            Record assessment ({pendingLessons.length})
          </button>
        )}
        <button type="button" className={tab === "readiness" ? "btn-primary text-xs" : "btn-secondary text-xs"} onClick={() => setTab("readiness")}>
          Test readiness
        </button>
      </div>

      {tab === "profile" && profile && (
        <div className="grid gap-4">
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
            <div className="panel py-3"><div className="text-xs text-muted">Completed lessons</div><div className="text-xl font-semibold">{profile.completed_lessons_count}</div></div>
            <div className="panel py-3"><div className="text-xs text-muted">Curriculum coverage</div><div className="text-xl font-semibold">{profile.curriculum_coverage_pct}%</div></div>
            <div className="panel py-3"><div className="text-xs text-muted">Competent skills</div><div className="text-xl font-semibold">{profile.competent_skills_count}/{profile.total_skills_count}</div></div>
            <div className="panel py-3"><div className="text-xs text-muted">Tests completed</div><div className="text-xl font-semibold">{profile.recent_tests.length}</div></div>
          </div>

          <div className="panel grid gap-2">
            <div className="flex items-center justify-between">
              <h2 className="text-sm font-semibold">Adaptive Next-Lesson Recommendation</h2>
              <button type="button" className="btn-secondary text-xs inline-flex items-center gap-1" disabled={busy} onClick={() => void generateRec()}>
                <Sparkles size={13} /> Refresh focus
              </button>
            </div>
            {profile.recommendations[0] ? (
              <div className="text-sm">
                <div className="font-medium">Focus: {profile.recommendations[0].focus_competency_codes.join(", ")}</div>
                <p className="text-xs text-muted mt-0.5">{profile.recommendations[0].reason}</p>
              </div>
            ) : (
              <p className="text-xs text-muted">Generate a recommendation based on recent assessments.</p>
            )}
          </div>

          <div className="panel p-0 overflow-x-auto">
            <table className="w-full text-sm border-collapse">
              <thead>
                <tr className="border-b border-[var(--border)] text-left text-xs uppercase text-muted">
                  <th className="p-3">Skill</th>
                  <th className="p-3">Category</th>
                  <th className="p-3">Proficiency</th>
                </tr>
              </thead>
              <tbody>
                {profile.skills.map((s) => (
                  <tr key={s.competency_id} className="border-b border-[var(--border)] last:border-0">
                    <td className="p-3 font-medium">{s.name} {s.critical ? <span className="badge ml-1">Critical</span> : null}</td>
                    <td className="p-3 text-muted">{s.category}</td>
                    <td className="p-3"><span className="badge">{s.proficiency_level.replaceAll("_", " ")}</span></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {tab === "tests" && (
        <div className="grid gap-4">
          <div className="flex gap-2">
            <button type="button" className="btn-secondary text-xs inline-flex items-center gap-1.5" disabled={busy} onClick={() => void startTest("practice")}>
              <Play size={14} /> Start practice test
            </button>
            <button type="button" className="btn-primary text-xs inline-flex items-center gap-1.5" disabled={busy} onClick={() => void startTest("mock")}>
              <Play size={14} /> Start timed mock test
            </button>
          </div>
          {testResult && (
            <div className="panel border-[var(--primary)]/40 text-sm">
              <strong>Result:</strong> {testResult.score_count}/{testResult.total_count} ({testResult.percentage}%) —{" "}
              <span className={`badge ${testResult.passed ? "badge-success" : "badge-warning"}`}>
                {testResult.passed ? "PASSED" : "NEEDS PRACTICE"}
              </span>
            </div>
          )}
          {attempt && (
            <div className="panel grid gap-4">
              {attempt.questions.map((q, idx) => (
                <div key={q.question_version_id} className="grid gap-1.5 border-b border-[var(--border)] pb-3 last:border-0">
                  <div className="font-medium text-sm">{idx + 1}. {q.prompt}</div>
                  {q.options.map((opt, oi) => (
                    <label key={opt} className="flex items-center gap-2 text-xs cursor-pointer">
                      <input
                        type="radio"
                        name={q.question_version_id}
                        checked={answers[q.question_version_id] === oi}
                        onChange={() => setAnswers((prev) => ({ ...prev, [q.question_version_id]: oi }))}
                        className="w-4 min-h-0"
                      />
                      <span>{opt}</span>
                    </label>
                  ))}
                </div>
              ))}
              <button type="button" className="btn-primary w-fit text-xs" disabled={busy} onClick={() => void submitTest()}>
                Submit answers
              </button>
            </div>
          )}
        </div>
      )}

      {tab === "assess" && canAssess && profile && (
        <form onSubmit={quickAssess} className="panel grid gap-3 max-w-xl">
          <h2 className="text-base font-semibold">Record practical lesson assessment</h2>
          <label className="grid gap-1 text-sm">
            <span>Completed lesson</span>
            <select name="lesson_id" required>
              {pendingLessons.map((pl) => (
                <option key={pl.lesson_id} value={pl.lesson_id}>
                  {pl.lesson_code} · {pl.activity_type}
                </option>
              ))}
            </select>
          </label>
          <label className="grid gap-1 text-sm">
            <span>Competency</span>
            <select name="competency_id" required>
              {profile.skills.map((s) => (
                <option key={s.competency_id} value={s.competency_id}>{s.name}</option>
              ))}
            </select>
          </label>
          <label className="grid gap-1 text-sm">
            <span>Proficiency level</span>
            <select name="proficiency_level" defaultValue="DEVELOPING">
              <option value="INTRODUCED">Introduced</option>
              <option value="REQUIRES_ASSISTANCE">Requires assistance</option>
              <option value="DEVELOPING">Developing</option>
              <option value="COMPETENT">Competent</option>
              <option value="CONSISTENT">Consistent</option>
            </select>
          </label>
          <input name="feedback" placeholder="Short instructor note..." />
          <button type="submit" className="btn-primary w-fit text-xs" disabled={busy || pendingLessons.length === 0}>
            Save assessment
          </button>
        </form>
      )}

      {tab === "readiness" && (
        <div className="panel grid gap-3 max-w-xl">
          <div className="flex items-center justify-between">
            <h2 className="text-base font-semibold flex items-center gap-1.5">
              <CheckCircle2 size={18} /> School Test Readiness
            </h2>
            <button type="button" className="btn-primary text-xs" disabled={busy} onClick={() => void evaluateReadiness()}>
              Evaluate readiness
            </button>
          </div>
          {readiness && (
            <div className="grid gap-1.5 text-sm">
              <div>Status: <span className="badge">{readiness.status.replaceAll("_", " ")}</span></div>
              <p className="text-xs text-muted">{readiness.rationale}</p>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
