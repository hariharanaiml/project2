import { useCallback, useEffect, useState } from "react";
import {
  AlertCircle,
  CheckCircle2,
  Loader2,
  MessagesSquare,
  Play,
  RefreshCw,
  Send,
} from "lucide-react";

import { PageHeader } from "@/components/layout/PageHeader";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Progress } from "@/components/ui/progress";
import {
  createInterviewSession,
  fetchInterviewSessionDetail,
  fetchInterviewSessions,
  submitInterviewSession,
} from "@/lib/interviewsApi";
import { fetchCareers } from "@/lib/phase2Api";
import type {
  MockInterviewSessionDetail,
  MockInterviewSessionSummary,
} from "@/types/interviews";
import type { CareerRoleSummary } from "@/types/phase2";

export function MockInterviewsPage() {
  const [careers, setCareers] = useState<CareerRoleSummary[]>([]);
  const [sessions, setSessions] = useState<MockInterviewSessionSummary[]>([]);
  const [activeSession, setActiveSession] = useState<MockInterviewSessionDetail | null>(null);
  const [answers, setAnswers] = useState<Record<string, string>>({});

  const [selectedCareerId, setSelectedCareerId] = useState("");
  const [difficulty, setDifficulty] = useState<"foundational" | "standard" | "advanced">("standard");
  const [questionCount, setQuestionCount] = useState(5);

  const [loading, setLoading] = useState(true);
  const [creating, setCreating] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const loadData = useCallback(async () => {
    setLoading(true);
    setError(null);
    const [careersRes, sessionsRes] = await Promise.allSettled([
      fetchCareers(),
      fetchInterviewSessions(),
    ]);
    if (careersRes.status === "fulfilled" && careersRes.value.length > 0) {
      setCareers(careersRes.value);
      if (!selectedCareerId) setSelectedCareerId(careersRes.value[0].id);
    }
    if (sessionsRes.status === "fulfilled") {
      setSessions(sessionsRes.value);
    } else if (sessionsRes.reason instanceof Error) {
      setError(sessionsRes.reason.message);
    }
    setLoading(false);
  }, [selectedCareerId]);

  useEffect(() => {
    void loadData();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const handleOpenSession = async (sessionId: string) => {
    setError(null);
    try {
      const detail = await fetchInterviewSessionDetail(sessionId);
      setActiveSession(detail);
      setAnswers({});
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load interview session");
    }
  };

  const handleCreateSession = async () => {
    if (!selectedCareerId) return;
    setCreating(true);
    setError(null);
    try {
      const detail = await createInterviewSession({
        career_role_id: selectedCareerId,
        difficulty,
        question_count: questionCount,
      });
      setActiveSession(detail);
      setAnswers({});
      const refreshed = await fetchInterviewSessions();
      setSessions(refreshed);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to create interview session");
    } finally {
      setCreating(false);
    }
  };

  const handleSubmit = async () => {
    if (!activeSession) return;
    const payloadAnswers = activeSession.questions
      .map((q) => ({ question_id: q.id, answer_text: (answers[q.id] ?? "").trim() }))
      .filter((a) => a.answer_text.length >= 15);

    if (payloadAnswers.length === 0) {
      setError("Please provide at least one answer (minimum 15 characters) before submitting.");
      return;
    }

    setSubmitting(true);
    setError(null);
    try {
      const evaluated = await submitInterviewSession(activeSession.id, {
        answers: payloadAnswers,
      });
      setActiveSession(evaluated);
      const refreshed = await fetchInterviewSessions();
      setSessions(refreshed);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to submit interview answers");
    } finally {
      setSubmitting(false);
    }
  };

  const isEvaluated = activeSession?.status === "evaluated";

  return (
    <div className="flex flex-col gap-6">
      <PageHeader
        eyebrow={
          <Badge variant="default" className="gap-1.5">
            <MessagesSquare className="size-3.5" aria-hidden="true" />
            Adaptive Mock Interview
          </Badge>
        }
        title="Adaptive Mock Interview Engine"
        description="Practice role-specific text-based technical interviews tailored to your skill gaps. Submit responses for structured rubric scoring and feedback (uses deterministic fallback when an LLM provider is unavailable)."
        actions={
          <Button variant="outline" size="sm" className="gap-1.5" onClick={() => void loadData()} disabled={loading}>
            <RefreshCw className={`size-4 ${loading ? "animate-spin" : ""}`} aria-hidden="true" />
            Refresh
          </Button>
        }
      />

      {error && (
        <div role="alert" className="flex items-start gap-2 rounded-xl border border-destructive/20 bg-destructive/10 p-4 text-sm text-destructive">
          <AlertCircle className="mt-0.5 size-4 shrink-0" aria-hidden="true" />
          <span>{error}</span>
        </div>
      )}

      <div className="grid gap-5 lg:grid-cols-[minmax(0,0.85fr)_minmax(0,1.4fr)]">
        {/* Setup + History */}
        <div className="space-y-5">
          <Card>
            <CardHeader>
              <CardTitle className="text-base">Start New Interview</CardTitle>
              <CardDescription>Choose target career, difficulty, and number of questions (3–10).</CardDescription>
            </CardHeader>
            <CardContent className="space-y-3">
              <div className="space-y-1">
                <label htmlFor="int-career" className="text-xs font-medium text-foreground">
                  Target career
                </label>
                <select
                  id="int-career"
                  value={selectedCareerId}
                  onChange={(e) => setSelectedCareerId(e.target.value)}
                  className="h-10 w-full rounded-md border border-input bg-background px-3 text-sm text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                >
                  {careers.map((c) => (
                    <option key={c.id} value={c.id}>
                      {c.title}
                    </option>
                  ))}
                </select>
              </div>
              <div className="grid grid-cols-2 gap-3">
                <div className="space-y-1">
                  <label htmlFor="int-diff" className="text-xs font-medium text-foreground">
                    Difficulty
                  </label>
                  <select
                    id="int-diff"
                    value={difficulty}
                    onChange={(e) => setDifficulty(e.target.value as "foundational" | "standard" | "advanced")}
                    className="h-10 w-full rounded-md border border-input bg-background px-3 text-sm text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                  >
                    <option value="foundational">Foundational</option>
                    <option value="standard">Standard</option>
                    <option value="advanced">Advanced</option>
                  </select>
                </div>
                <div className="space-y-1">
                  <label htmlFor="int-count" className="text-xs font-medium text-foreground">
                    Questions
                  </label>
                  <select
                    id="int-count"
                    value={questionCount}
                    onChange={(e) => setQuestionCount(Number(e.target.value))}
                    className="h-10 w-full rounded-md border border-input bg-background px-3 text-sm text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                  >
                    {[3, 5, 7, 10].map((n) => (
                      <option key={n} value={n}>
                        {n} questions
                      </option>
                    ))}
                  </select>
                </div>
              </div>
              <Button className="w-full gap-1.5" onClick={() => void handleCreateSession()} disabled={creating || !selectedCareerId}>
                {creating ? <Loader2 className="size-4 animate-spin" /> : <Play className="size-4" />}
                {creating ? "Generating Questions..." : "Create Interview Session"}
              </Button>
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <CardTitle className="text-base">Previous Sessions ({sessions.length})</CardTitle>
            </CardHeader>
            <CardContent className="space-y-2">
              {loading ? (
                <div className="h-24 animate-pulse rounded-xl bg-secondary" />
              ) : sessions.length === 0 ? (
                <p className="text-xs text-muted-foreground">No interview sessions yet.</p>
              ) : (
                sessions.map((s) => (
                  <button
                    key={s.id}
                    type="button"
                    onClick={() => void handleOpenSession(s.id)}
                    className={`w-full rounded-xl border p-3 text-left text-xs transition-colors ${
                      activeSession?.id === s.id
                        ? "border-primary bg-primary/5"
                        : "border-border bg-card hover:bg-secondary/40"
                    }`}
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-semibold text-foreground">{s.career_title}</span>
                      <Badge variant={s.status === "evaluated" ? "success" : "outline"} className="text-[10px] capitalize">
                        {s.status}
                      </Badge>
                    </div>
                    <p className="mt-1 text-[11px] text-muted-foreground">
                      {s.difficulty} · {s.question_count} questions
                      {s.overall_score !== null ? ` · Score ${s.overall_score.toFixed(1)}/5` : ""}
                    </p>
                  </button>
                ))
              )}
            </CardContent>
          </Card>
        </div>

        {/* Active Session / Evaluations */}
        <Card>
          <CardHeader>
            <CardTitle className="text-base">
              {activeSession ? `${activeSession.career_title} — Mock Interview` : "Interview Workspace"}
            </CardTitle>
            <CardDescription>
              {activeSession
                ? isEvaluated
                  ? "Rubric-based evaluation results and recommended focus areas."
                  : "Answer each question thoroughly (at least 15 characters per submitted answer)."
                : "Create a new session or select a previous one from the list."}
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-4">
            {!activeSession ? (
              <div className="py-16 text-center">
                <MessagesSquare className="mx-auto size-10 text-muted-foreground" aria-hidden="true" />
                <p className="mt-3 font-semibold text-foreground">No active session selected</p>
                <p className="mt-1 text-sm text-muted-foreground">
                  Launch a text-based technical interview tailored to your target role.
                </p>
              </div>
            ) : isEvaluated ? (
              <div className="space-y-4">
                <div className="rounded-xl border border-emerald-200 bg-emerald-50/70 p-4">
                  <div className="flex items-center justify-between gap-2">
                    <span className="inline-flex items-center gap-1.5 text-sm font-semibold text-emerald-900">
                      <CheckCircle2 className="size-4 text-emerald-700" aria-hidden="true" />
                      Evaluation Complete
                    </span>
                    <span className="text-xl font-bold text-emerald-800">
                      {activeSession.overall_score !== null ? `${activeSession.overall_score.toFixed(1)} / 5.0` : "—"}
                    </span>
                  </div>
                  {activeSession.overall_feedback && (
                    <p className="mt-2 text-xs leading-relaxed text-emerald-900/90">
                      {activeSession.overall_feedback}
                    </p>
                  )}
                </div>

                {activeSession.weak_competencies.length > 0 && (
                  <div className="flex flex-wrap items-center gap-1.5 text-xs">
                    <span className="font-semibold text-foreground">Focus areas:</span>
                    {activeSession.weak_competencies.map((comp) => (
                      <Badge key={comp} variant="warning">
                        {comp}
                      </Badge>
                    ))}
                  </div>
                )}

                <div className="space-y-3">
                  {activeSession.evaluations.map((ev) => (
                    <div key={ev.question_id} className="space-y-2 rounded-xl border border-border bg-secondary/20 p-4 text-xs">
                      <div className="flex items-center justify-between gap-2">
                        <span className="font-semibold text-foreground">
                          Q{ev.sequence_number}: {ev.prompt}
                        </span>
                        <Badge variant="default" className="shrink-0">
                          {ev.question_score.toFixed(1)} / 5
                        </Badge>
                      </div>
                      <p className="text-muted-foreground">
                        <strong className="text-foreground">Your answer:</strong> {ev.answer_text}
                      </p>
                      <Progress value={(ev.question_score / 5) * 100} className="h-1.5" />
                      <p className="leading-relaxed text-foreground/90">{ev.feedback}</p>
                      {ev.improvement_suggestions.length > 0 && (
                        <ul className="list-disc space-y-0.5 pl-4 text-muted-foreground">
                          {ev.improvement_suggestions.map((s, idx) => (
                            <li key={idx}>{s}</li>
                          ))}
                        </ul>
                      )}
                    </div>
                  ))}
                </div>
              </div>
            ) : (
              <div className="space-y-4">
                {activeSession.questions.map((q) => (
                  <div key={q.id} className="space-y-2 rounded-xl border border-border bg-secondary/20 p-4 text-xs">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className="font-semibold text-foreground">
                        Q{q.sequence_number}. {q.prompt}
                      </span>
                      <div className="flex gap-1.5">
                        {q.target_skill_name && <Badge variant="secondary">{q.target_skill_name}</Badge>}
                        <Badge variant="outline">Diff {q.difficulty}/5</Badge>
                      </div>
                    </div>
                    <textarea
                      aria-label={`Answer for question ${q.sequence_number}`}
                      rows={4}
                      placeholder="Write your technical response (minimum 15 characters)..."
                      value={answers[q.id] ?? ""}
                      onChange={(e) =>
                        setAnswers((prev) => ({
                          ...prev,
                          [q.id]: e.target.value,
                        }))
                      }
                      className="w-full rounded-md border border-input bg-background px-3 py-2 text-sm text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                    />
                  </div>
                ))}

                <Button onClick={() => void handleSubmit()} disabled={submitting} className="gap-1.5">
                  {submitting ? <Loader2 className="size-4 animate-spin" /> : <Send className="size-4" />}
                  {submitting ? "Evaluating Responses..." : "Submit Answers for Evaluation"}
                </Button>
              </div>
            )}
          </CardContent>
        </Card>
      </div>
    </div>
  );
}

export default MockInterviewsPage;
