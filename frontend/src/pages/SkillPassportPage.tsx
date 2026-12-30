import { useCallback, useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import {
  AlertCircle,
  Award,
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  FileText,
  Filter,
  History,
  Loader2,
  RefreshCw,
  Search,
  ShieldAlert,
  ShieldCheck,
  X,
} from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Progress } from "@/components/ui/progress";
import { fetchMyAssessmentAttempts } from "@/lib/phase2Api";
import { fetchMyProjects } from "@/lib/projectsApi";
import {
  fetchSkillEvidenceHistory,
  fetchSkillPassport,
  rejectSkillEvidence,
  verifySkillEvidence,
} from "@/lib/skillPassportApi";
import type { AssessmentAttemptSummary } from "@/types/phase2";
import type { StudentProjectSummary } from "@/types/phase2";
import type {
  EvidenceRejectRequest,
  EvidenceVerifyRequest,
  SkillEvidenceHistoryResponse,
  SkillEvidenceRecord,
  SkillPassportSummary,
} from "@/types/skillPassport";
import { ApiError } from "@/lib/api";

const PAGE_SIZE = 20;

type StatusFilter = "all" | "verified" | "candidate" | "self_reported" | "unverified";

function statusBadgeVariant(status: string): "success" | "warning" | "secondary" | "destructive" | "default" | "outline" {
  switch (status) {
    case "verified":
      return "success";
    case "candidate":
      return "warning";
    case "self_reported":
      return "secondary";
    case "unverified":
      return "destructive";
    default:
      return "outline";
  }
}

function sourceLabel(source: string): string {
  switch (source) {
    case "assessment_verified":
      return "Assessment";
    case "project_verified":
      return "Project";
    case "self_reported":
      return "Self-Reported";
    case "github_candidate":
      return "GitHub (Candidate)";
    case "unverified":
      return "Unverified";
    default:
      return source || "Unknown";
  }
}

function formatDate(value: string | null): string {
  if (!value) return "—";
  try {
    return new Date(value).toLocaleString();
  } catch {
    return value;
  }
}

function confidencePct(value: number): string {
  return `${Math.round(value * 100)}%`;
}

export function SkillPassportPage() {
  const [passport, setPassport] = useState<SkillPassportSummary | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [limit] = useState(PAGE_SIZE);
  const [offset, setOffset] = useState(0);

  const [statusFilter, setStatusFilter] = useState<StatusFilter>("all");
  const [searchTerm, setSearchTerm] = useState("");

  const [selectedSkillId, setSelectedSkillId] = useState<string | null>(null);
  const [history, setHistory] = useState<SkillEvidenceHistoryResponse | null>(null);
  const [historyLoading, setHistoryLoading] = useState(false);
  const [historyError, setHistoryError] = useState<string | null>(null);

  const [verifyRecord, setVerifyRecord] = useState<SkillEvidenceRecord | null>(null);
  const [rejectRecord, setRejectRecord] = useState<SkillEvidenceRecord | null>(null);

  const [projects, setProjects] = useState<StudentProjectSummary[]>([]);
  const [attempts, setAttempts] = useState<AssessmentAttemptSummary[]>([]);
  const [corroborationLoading, setCorroborationLoading] = useState(false);

  const [actionLoading, setActionLoading] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);

  const [verifyType, setVerifyType] = useState<"project" | "assessment">("assessment");
  const [selectedProjectId, setSelectedProjectId] = useState<string>("");
  const [selectedAttemptId, setSelectedAttemptId] = useState<string>("");
  const [verificationNotes, setVerificationNotes] = useState<string>(
    "Verified against completed project milestones and submitted repository artifacts.",
  );
  const [rejectReason, setRejectReason] = useState<string>("Candidate signal rejected during review.");

  const loadPassport = useCallback(
    async (signal?: { cancelled: boolean }) => {
      setLoading(true);
      setError(null);
      try {
        const data = await fetchSkillPassport({ limit, offset });
        if (signal?.cancelled) return;
        setPassport(data);
      } catch (err) {
        if (signal?.cancelled) return;
        const msg =
          err instanceof ApiError
            ? err.detail
            : err instanceof Error
            ? err.message
            : "Failed to load skill passport";
        setError(msg);
      } finally {
        if (!signal?.cancelled) setLoading(false);
      }
    },
    [limit, offset],
  );

  useEffect(() => {
    const signal = { cancelled: false };
    void loadPassport(signal);
    return () => {
      signal.cancelled = true;
    };
  }, [loadPassport]);

  const loadHistory = useCallback(async (skillId: string) => {
    setHistoryLoading(true);
    setHistoryError(null);
    try {
      const data = await fetchSkillEvidenceHistory(skillId, { limit: 100, offset: 0 });
      setHistory(data);
    } catch (err) {
      const msg =
        err instanceof ApiError
          ? err.detail
          : err instanceof Error
          ? err.message
          : "Failed to load evidence history";
      setHistoryError(msg);
      setHistory(null);
    } finally {
      setHistoryLoading(false);
    }
  }, []);

  useEffect(() => {
    if (!selectedSkillId) {
      setHistory(null);
      return;
    }
    void loadHistory(selectedSkillId);
  }, [selectedSkillId, loadHistory]);

  const openVerifyDialog = useCallback(async (record: SkillEvidenceRecord) => {
    setVerifyRecord(record);
    setActionError(null);
    setCorroborationLoading(true);
    try {
      const [projRes, attRes] = await Promise.allSettled([
        fetchMyProjects({ status: "completed", limit: 50, offset: 0 }),
        fetchMyAssessmentAttempts(),
      ]);
      setProjects(projRes.status === "fulfilled" && Array.isArray(projRes.value) ? projRes.value : []);
      setAttempts(attRes.status === "fulfilled" && Array.isArray(attRes.value) ? attRes.value : []);
    } finally {
      setCorroborationLoading(false);
    }
    // default selection
    setSelectedProjectId("");
    setSelectedAttemptId("");
    setVerifyType("assessment");
  }, []);

  const openRejectDialog = useCallback((record: SkillEvidenceRecord) => {
    setRejectRecord(record);
    setActionError(null);
    setRejectReason("Candidate signal rejected during review.");
  }, []);

  const closeDialogs = useCallback(() => {
    setVerifyRecord(null);
    setRejectRecord(null);
    setActionError(null);
    setActionLoading(false);
  }, []);

  const handleVerify = useCallback(async () => {
    if (!verifyRecord) return;
    setActionLoading(true);
    setActionError(null);
    try {
      const payload: EvidenceVerifyRequest = {
        verification_notes: verificationNotes,
      };
      if (verifyType === "project") {
        if (!selectedProjectId) {
          setActionError("Select a completed project to corroborate this evidence.");
          setActionLoading(false);
          return;
        }
        payload.related_project_id = selectedProjectId;
      } else {
        if (!selectedAttemptId) {
          setActionError("Select a submitted assessment attempt to corroborate this evidence.");
          setActionLoading(false);
          return;
        }
        payload.related_assessment_attempt_id = selectedAttemptId;
      }
      await verifySkillEvidence(verifyRecord.id, payload);
      closeDialogs();
      await loadPassport();
      if (selectedSkillId === verifyRecord.skill_id) {
        await loadHistory(verifyRecord.skill_id);
      }
    } catch (err) {
      const msg =
        err instanceof ApiError
          ? err.detail
          : err instanceof Error
          ? err.message
          : "Verification failed";
      setActionError(msg);
    } finally {
      setActionLoading(false);
    }
  }, [
    verifyRecord,
    verificationNotes,
    verifyType,
    selectedProjectId,
    selectedAttemptId,
    closeDialogs,
    loadPassport,
    selectedSkillId,
    loadHistory,
  ]);

  const handleReject = useCallback(async () => {
    if (!rejectRecord) return;
    setActionLoading(true);
    setActionError(null);
    try {
      const payload: EvidenceRejectRequest = { reason: rejectReason };
      await rejectSkillEvidence(rejectRecord.id, payload);
      closeDialogs();
      await loadPassport();
      if (selectedSkillId === rejectRecord.skill_id) {
        await loadHistory(rejectRecord.skill_id);
      }
    } catch (err) {
      const msg =
        err instanceof ApiError
          ? err.detail
          : err instanceof Error
          ? err.message
          : "Rejection failed";
      setActionError(msg);
    } finally {
      setActionLoading(false);
    }
  }, [rejectRecord, rejectReason, closeDialogs, loadPassport, selectedSkillId, loadHistory]);

  const filteredRecords = useMemo(() => {
    const records = passport?.records ?? [];
    const q = searchTerm.trim().toLowerCase();
    return records.filter((r) => {
      if (statusFilter !== "all" && r.verification_status !== statusFilter) return false;
      if (!q) return true;
      return (
        r.skill_name.toLowerCase().includes(q) ||
        r.skill_slug.toLowerCase().includes(q) ||
        r.skill_category.toLowerCase().includes(q) ||
        r.evidence_source.toLowerCase().includes(q)
      );
    });
  }, [passport, statusFilter, searchTerm]);

  const totalRecords = passport?.total_records ?? 0;
  const canPrev = offset > 0;
  const canNext = offset + limit < totalRecords;

  const completedProjects = useMemo(
    () => projects.filter((p) => p.status === "completed"),
    [projects],
  );

  const submittedAttempts = useMemo(
    () => attempts.filter((a) => a.status === "submitted"),
    [attempts],
  );

  return (
    <div className="space-y-6">
      {/* Header */}
      <section className="rounded-2xl border border-white/5 bg-navy-900/70 p-6 sm:p-7">
        <div className="flex flex-col gap-4 lg:flex-row lg:items-center lg:justify-between">
          <div className="space-y-2">
            <div className="flex flex-wrap items-center gap-2">
              <Badge variant="default" className="gap-1 text-xs">
                <ShieldCheck className="h-3 w-3" />
                Evidence-Based Skill Passport
              </Badge>
              {passport && (
                <Badge variant="outline" className="text-xs">
                  {passport.total_records} Evidence Records
                </Badge>
              )}
            </div>
            <h1 className="font-display text-2xl font-bold tracking-tight text-foreground sm:text-3xl">
              Skill Passport
            </h1>
            <p className="max-w-2xl text-sm text-muted-foreground">
              An auditable ledger of your skill evidence. Verified, self-reported, and
              candidate signals are kept distinct. Missing evidence is never converted
              into zero proficiency.
            </p>
          </div>

          <div className="flex flex-wrap gap-2 shrink-0">
            <Link to="/skills">
              <Button variant="outline" size="sm" className="gap-1.5 text-xs">
                My Skills
              </Button>
            </Link>
            <Button
              variant="outline"
              size="sm"
              className="gap-1.5 text-xs"
              onClick={() => void loadPassport()}
              disabled={loading}
            >
              <RefreshCw className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} />
              Refresh
            </Button>
          </div>
        </div>
      </section>

      {/* Summary cards */}
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <Card className="border-white/5 bg-navy-900/60">
          <CardContent className="p-4">
            <div className="flex items-center justify-between">
              <p className="text-xs text-muted-foreground">Total Evidence Records</p>
              <FileText className="h-4 w-4 text-primary" />
            </div>
            <p className="mt-2 font-display text-2xl font-bold text-foreground">
              {passport?.total_records ?? (loading ? "…" : 0)}
            </p>
            <p className="mt-1 text-[11px] text-muted-foreground">Auditable ledger entries</p>
          </CardContent>
        </Card>

        <Card className="border-border bg-card">
          <CardContent className="p-4">
            <div className="flex items-center justify-between">
              <p className="text-xs text-muted-foreground">Verified Skills</p>
              <CheckCircle2 className="h-4 w-4 text-emerald-700" />
            </div>
            <p className="mt-2 font-display text-2xl font-bold text-emerald-700">
              {passport?.verified_skills_count ?? (loading ? "…" : 0)}
            </p>
            <p className="mt-1 text-[11px] text-muted-foreground">Backed by verified evidence</p>
          </CardContent>
        </Card>

        <Card className="border-border bg-card">
          <CardContent className="p-4">
            <div className="flex items-center justify-between">
              <p className="text-xs text-muted-foreground">Candidate Evidence</p>
              <ShieldAlert className="h-4 w-4 text-amber-800" />
            </div>
            <p className="mt-2 font-display text-2xl font-bold text-amber-800">
              {passport?.candidate_evidence_count ?? (loading ? "…" : 0)}
            </p>
            <p className="mt-1 text-[11px] text-muted-foreground">Unverified, requires corroboration</p>
          </CardContent>
        </Card>

        <Card className="border-border bg-card">
          <CardContent className="p-4">
            <div className="flex items-center justify-between">
              <p className="text-xs text-muted-foreground">Self-Reported</p>
              <Award className="h-4 w-4 text-sky-700" />
            </div>
            <p className="mt-2 font-display text-2xl font-bold text-foreground">
              {passport?.self_reported_count ?? (loading ? "…" : 0)}
            </p>
            <p className="mt-1 text-[11px] text-muted-foreground">Declared, not verified</p>
          </CardContent>
        </Card>
      </div>

      {/* Evidence distinction guide */}
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <div className="flex items-start gap-2.5 rounded-xl border border-emerald-200 bg-emerald-50/70 p-3.5 text-xs">
          <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-emerald-700" />
          <div>
            <p className="font-semibold text-emerald-800">Verified</p>
            <p className="mt-0.5 text-[11px] text-muted-foreground">
              Backed by completed assessments or accepted project evidence.
            </p>
          </div>
        </div>
        <div className="flex items-start gap-2.5 rounded-xl border border-amber-200 bg-amber-50/70 p-3.5 text-xs">
          <ShieldAlert className="mt-0.5 h-4 w-4 shrink-0 text-amber-800" />
          <div>
            <p className="font-semibold text-amber-900">Candidate</p>
            <p className="mt-0.5 text-[11px] text-muted-foreground">
              GitHub-derived signals; never auto-promoted to verified.
            </p>
          </div>
        </div>
        <div className="flex items-start gap-2.5 rounded-xl border border-sky-200 bg-sky-50/70 p-3.5 text-xs">
          <Award className="mt-0.5 h-4 w-4 shrink-0 text-sky-700" />
          <div>
            <p className="font-semibold text-sky-900">Self-Reported</p>
            <p className="mt-0.5 text-[11px] text-muted-foreground">
              Declared by the student; kept separate from verified evidence.
            </p>
          </div>
        </div>
        <div className="flex items-start gap-2.5 rounded-xl border border-border bg-card p-3.5 text-xs">
          <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-slate-600" />
          <div>
            <p className="font-semibold text-foreground">Unverified / Unknown</p>
            <p className="mt-0.5 text-[11px] text-muted-foreground">
              Insufficient evidence; proficiency reported as Unknown, never zero.
            </p>
          </div>
        </div>
      </div>

      {/* Filters */}
      <div className="space-y-3 rounded-2xl border border-white/5 bg-navy-900/60 p-4">
        <div className="flex flex-col gap-3 lg:flex-row lg:items-center lg:justify-between">
          <div className="relative flex-1">
            <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-muted-foreground" />
            <Input
              aria-label="Search passport records"
              placeholder="Search by skill, category, or source..."
              value={searchTerm}
              onChange={(e) => setSearchTerm(e.target.value)}
              className="bg-navy-950/60 pl-9 pr-9"
            />
            {searchTerm && (
              <button
                type="button"
                aria-label="Clear search"
                onClick={() => setSearchTerm("")}
                className="absolute right-2.5 top-1/2 -translate-y-1/2 rounded p-1 text-muted-foreground hover:bg-white/5 hover:text-foreground"
              >
                <X className="h-3.5 w-3.5" />
              </button>
            )}
          </div>

          <div className="flex flex-wrap items-center gap-2">
            {(
              [
                { key: "all", label: "All" },
                { key: "verified", label: "Verified" },
                { key: "candidate", label: "Candidate" },
                { key: "self_reported", label: "Self-Reported" },
                { key: "unverified", label: "Unverified" },
              ] as { key: StatusFilter; label: string }[]
            ).map((f) => (
              <Button
                key={f.key}
                variant={statusFilter === f.key ? "default" : "outline"}
                size="sm"
                onClick={() => setStatusFilter(f.key)}
                className="text-xs"
              >
                {f.label}
              </Button>
            ))}
          </div>
        </div>
        <p className="text-[11px] text-muted-foreground">
          <Filter className="mr-1 inline h-3 w-3" />
          Status filters apply to the current page. Pagination loads additional records from the backend.
        </p>
      </div>

      {/* Loading */}
      {loading && (
        <div className="grid gap-4 md:grid-cols-2" aria-label="Loading skill passport">
          {[1, 2, 3, 4].map((i) => (
            <Card key={i} className="h-40 animate-pulse border-white/5 bg-navy-900/40" />
          ))}
        </div>
      )}

      {/* Error */}
      {!loading && error && (
        <Card className="border-destructive/30 bg-destructive/10 p-8 text-center">
          <AlertCircle className="mx-auto h-9 w-9 text-destructive" />
          <p className="mt-3 font-display text-base font-semibold text-foreground">
            Unable to load skill passport
          </p>
          <p className="mt-1 text-sm text-muted-foreground">{error}</p>
          <Button
            variant="outline"
            size="sm"
            onClick={() => void loadPassport()}
            className="mt-4 gap-1.5"
          >
            <RefreshCw className="h-3.5 w-3.5" />
            Retry
          </Button>
        </Card>
      )}

      {/* Empty */}
      {!loading && !error && (passport?.records.length ?? 0) === 0 && (
        <Card className="border-white/5 bg-navy-900/50 p-12 text-center">
          <ShieldCheck className="mx-auto h-11 w-11 text-muted-foreground/40" />
          <h2 className="mt-4 font-display text-base font-semibold text-foreground">
            No evidence records yet
          </h2>
          <p className="mt-1 text-sm text-muted-foreground">
            Complete onboarding, take a career assessment, or connect a GitHub repository to
            begin building your auditable skill evidence.
          </p>
          <div className="mt-4 flex justify-center gap-2">
            <Link to="/careers">
              <Button size="sm" className="gap-1.5 text-xs">
                Explore Careers
              </Button>
            </Link>
            <Link to="/skills">
              <Button variant="outline" size="sm" className="gap-1.5 text-xs">
                My Skills
              </Button>
            </Link>
          </div>
        </Card>
      )}

      {/* Records */}
      {!loading && !error && (passport?.records.length ?? 0) > 0 && (
        <>
          {filteredRecords.length === 0 ? (
            <Card className="border-white/5 bg-navy-900/50 p-8 text-center">
              <p className="text-sm text-muted-foreground">
                No records match the current filters on this page.
              </p>
            </Card>
          ) : (
            <div className="grid gap-4 md:grid-cols-2">
              {filteredRecords.map((record) => {
                const isSelected = selectedSkillId === record.skill_id;
                const showVerify = record.verification_status === "candidate" || record.verification_status === "unverified";
                const showReject =
                  record.verification_status === "candidate" ||
                  record.verification_status === "self_reported" ||
                  record.verification_status === "unverified";
                return (
                  <Card
                    key={record.id}
                    className={`flex flex-col border transition-all ${
                      isSelected
                        ? "border-primary/50 bg-navy-900/90 shadow-glow"
                        : "border-white/5 bg-navy-900/60 hover:border-primary/25"
                    }`}
                  >
                    <CardHeader className="p-4 pb-2">
                      <div className="flex items-center justify-between gap-2">
                        <Badge variant="outline" className="text-[10px]">
                          {record.skill_category}
                        </Badge>
                        <Badge variant={statusBadgeVariant(record.verification_status)} className="gap-1 text-[10px]">
                          {record.verification_status}
                        </Badge>
                      </div>
                      <CardTitle className="mt-2 font-display text-base font-semibold text-foreground">
                        {record.skill_name}
                      </CardTitle>
                      <CardDescription className="text-[11px]">
                        {record.skill_slug} · {sourceLabel(record.evidence_source)}
                      </CardDescription>
                    </CardHeader>

                    <CardContent className="flex flex-1 flex-col justify-between space-y-3 p-4 pt-2">
                      <div className="space-y-1.5">
                        <div className="flex justify-between text-xs">
                          <span className="text-muted-foreground">Proficiency</span>
                          {record.proficiency_level !== null ? (
                            <span className="font-semibold text-foreground">
                              {record.proficiency_level.toFixed(1)} / 5.0 ({record.proficiency_label})
                            </span>
                          ) : (
                            <span className="italic text-muted-foreground">Unknown / insufficient</span>
                          )}
                        </div>
                        {record.proficiency_level !== null && (
                          <Progress
                            value={Math.min(100, (record.proficiency_level / 5.0) * 100)}
                            className="h-1.5"
                          />
                        )}
                      </div>

                      <div className="space-y-1.5 border-t border-white/5 pt-2.5 text-[11px] text-muted-foreground">
                        <div className="flex items-center justify-between">
                          <span>Confidence</span>
                          <span className="font-medium text-foreground">{confidencePct(record.confidence)}</span>
                        </div>
                        <div className="flex items-center justify-between">
                          <span>Recorded</span>
                          <span className="font-medium text-foreground">{formatDate(record.created_at)}</span>
                        </div>
                        {record.evidence_reference && (
                          <div className="flex items-start justify-between gap-2">
                            <span className="shrink-0">Reference</span>
                            <span className="truncate font-medium text-foreground" title={record.evidence_reference}>
                              {record.evidence_reference}
                            </span>
                          </div>
                        )}
                        {record.notes && (
                          <p className="line-clamp-2 text-[11px] text-muted-foreground/80">{record.notes}</p>
                        )}
                      </div>

                      <div className="flex flex-wrap gap-2 pt-1">
                        <button
                          type="button"
                          aria-expanded={isSelected}
                          onClick={() => setSelectedSkillId(isSelected ? null : record.skill_id)}
                          className="inline-flex flex-1 items-center justify-between rounded-lg border border-white/5 bg-secondary/40 px-2.5 py-1.5 text-[11px] font-medium text-foreground transition-colors hover:border-primary/30 hover:bg-secondary/70"
                        >
                          <span className="flex items-center gap-1.5">
                            <History className="h-3 w-3" />
                            {isSelected ? "Hide history" : "View skill history"}
                          </span>
                          <ChevronRight className={`h-3.5 w-3.5 transition-transform ${isSelected ? "rotate-90 text-primary" : ""}`} />
                        </button>
                        {showVerify && (
                          <Button
                            size="sm"
                            variant="outline"
                            className="text-[11px]"
                            onClick={() => void openVerifyDialog(record)}
                          >
                            Verify
                          </Button>
                        )}
                        {showReject && (
                          <Button
                            size="sm"
                            variant="ghost"
                            className="text-[11px] text-destructive hover:bg-destructive/10"
                            onClick={() => openRejectDialog(record)}
                          >
                            Reject
                          </Button>
                        )}
                      </div>
                    </CardContent>
                  </Card>
                );
              })}
            </div>
          )}

          {/* History panel */}
          {selectedSkillId && (
            <Card className="border-white/5 bg-navy-900/60">
              <CardHeader className="pb-3">
                <div className="flex items-center justify-between">
                  <CardTitle className="flex items-center gap-2 text-base font-semibold">
                    <History className="h-4 w-4 text-primary" />
                    Evidence History
                  </CardTitle>
                  <Button variant="ghost" size="sm" onClick={() => setSelectedSkillId(null)}>
                    <X className="h-4 w-4" />
                  </Button>
                </div>
                {history && (
                  <CardDescription className="text-xs">
                    {history.skill_name} ({history.skill_category}) · Current proficiency:{" "}
                    {history.current_proficiency !== null
                      ? `${history.current_proficiency.toFixed(1)} / 5.0 (${history.proficiency_label})`
                      : "Unknown"}{" "}
                    · {history.is_verified ? "Verified" : "Unverified"} · {sourceLabel(history.evidence_source)}
                  </CardDescription>
                )}
              </CardHeader>
              <CardContent className="space-y-3">
                {historyLoading && (
                  <div className="space-y-2 animate-pulse">
                    {[1, 2, 3].map((i) => (
                      <div key={i} className="h-12 rounded-lg bg-secondary" />
                    ))}
                  </div>
                )}
                {historyError && (
                  <p className="text-sm text-destructive">{historyError}</p>
                )}
                {!historyLoading && !historyError && history && history.records.length === 0 && (
                  <p className="text-sm text-muted-foreground">No evidence history for this skill.</p>
                )}
                {!historyLoading && !historyError && history && history.records.length > 0 && (
                  <div className="divide-y divide-border">
                    {history.records.map((r) => (
                      <div key={r.id} className="flex flex-col gap-1 py-2.5 sm:flex-row sm:items-center sm:justify-between">
                        <div className="min-w-0 space-y-0.5">
                          <div className="flex flex-wrap items-center gap-2">
                            <Badge variant={statusBadgeVariant(r.verification_status)} className="text-[10px]">
                              {r.verification_status}
                            </Badge>
                            <Badge variant="outline" className="text-[10px]">
                              {sourceLabel(r.evidence_source)}
                            </Badge>
                            {r.proficiency_level !== null && (
                              <span className="text-[11px] text-foreground">
                                {r.proficiency_level.toFixed(1)}/5
                              </span>
                            )}
                          </div>
                          <p className="text-[11px] text-muted-foreground">
                            {formatDate(r.created_at)}
                            {r.evidence_reference ? ` · ${r.evidence_reference}` : ""}
                          </p>
                          {r.notes && (
                            <p className="line-clamp-2 text-[11px] text-muted-foreground/80">{r.notes}</p>
                          )}
                        </div>
                        <span className="text-[11px] text-muted-foreground">
                          Confidence {confidencePct(r.confidence)}
                        </span>
                      </div>
                    ))}
                  </div>
                )}
              </CardContent>
            </Card>
          )}

          {/* Pagination */}
          <div className="flex items-center justify-between rounded-2xl border border-white/5 bg-navy-900/60 p-4">
            <p className="text-xs text-muted-foreground">
              Showing {passport?.records.length ?? 0} of {totalRecords} records (page offset {offset})
            </p>
            <div className="flex gap-2">
              <Button
                variant="outline"
                size="sm"
                disabled={!canPrev}
                onClick={() => setOffset((o) => Math.max(0, o - limit))}
              >
                <ChevronLeft className="h-3.5 w-3.5" />
                Prev
              </Button>
              <Button
                variant="outline"
                size="sm"
                disabled={!canNext}
                onClick={() => setOffset((o) => o + limit)}
              >
                Next
                <ChevronRight className="h-3.5 w-3.5" />
              </Button>
            </div>
          </div>
        </>
      )}

      {/* Verify dialog */}
      {verifyRecord && (
        <div
          className="fixed inset-0 z-40 flex items-center justify-center bg-black/60 backdrop-blur-sm p-4"
          role="dialog"
          aria-modal="true"
          aria-labelledby="verify-dialog-title"
        >
          <div className="w-full max-w-lg rounded-2xl border border-white/10 bg-navy-900 p-6 shadow-2xl">
            <div className="mb-4 flex items-center justify-between">
              <h2 id="verify-dialog-title" className="font-display text-lg font-semibold text-foreground">
                Verify Evidence
              </h2>
              <Button variant="ghost" size="icon" onClick={closeDialogs} aria-label="Close dialog">
                <X className="h-4 w-4" />
              </Button>
            </div>
            <p className="mb-4 text-sm text-muted-foreground">
              Promote candidate evidence for <strong className="text-foreground">{verifyRecord.skill_name}</strong> to
              verified. Requires corroboration by a completed project or submitted assessment attempt.
            </p>

            <div className="space-y-4">
              <div className="flex gap-2">
                <Button
                  variant={verifyType === "assessment" ? "default" : "outline"}
                  size="sm"
                  onClick={() => setVerifyType("assessment")}
                >
                  Assessment
                </Button>
                <Button
                  variant={verifyType === "project" ? "default" : "outline"}
                  size="sm"
                  onClick={() => setVerifyType("project")}
                >
                  Project
                </Button>
              </div>

              {corroborationLoading ? (
                <div className="flex items-center gap-2 text-sm text-muted-foreground">
                  <Loader2 className="h-4 w-4 animate-spin" />
                  Loading corroboration options...
                </div>
              ) : verifyType === "assessment" ? (
                <div className="space-y-1.5">
                  <label className="text-xs font-medium text-foreground" htmlFor="attempt-select">
                    Submitted assessment attempt
                  </label>
                  <select
                    id="attempt-select"
                    aria-label="Select assessment attempt"
                    value={selectedAttemptId}
                    onChange={(e) => setSelectedAttemptId(e.target.value)}
                    className="w-full rounded-lg border border-border bg-background px-3 py-2 text-sm text-foreground focus:outline-none focus:ring-2 focus:ring-ring"
                  >
                    <option value="">Select an attempt...</option>
                    {submittedAttempts.map((a) => (
                      <option key={a.attempt_id} value={a.attempt_id}>
                        {a.career_title} · {a.score_percentage ?? "—"}% · {new Date(a.submitted_at ?? a.started_at).toLocaleDateString()}
                      </option>
                    ))}
                  </select>
                  {submittedAttempts.length === 0 && (
                    <p className="text-[11px] text-muted-foreground">
                      No submitted assessment attempts available.
                    </p>
                  )}
                </div>
              ) : (
                <div className="space-y-1.5">
                  <label className="text-xs font-medium text-foreground" htmlFor="project-select">
                    Completed project
                  </label>
                  <select
                    id="project-select"
                    aria-label="Select completed project"
                    value={selectedProjectId}
                    onChange={(e) => setSelectedProjectId(e.target.value)}
                    className="w-full rounded-lg border border-border bg-background px-3 py-2 text-sm text-foreground focus:outline-none focus:ring-2 focus:ring-ring"
                  >
                    <option value="">Select a project...</option>
                    {completedProjects.map((p) => (
                      <option key={p.id} value={p.id}>
                        {p.title} · {p.career_title}
                      </option>
                    ))}
                  </select>
                  {completedProjects.length === 0 && (
                    <p className="text-[11px] text-muted-foreground">
                      No completed projects available.
                    </p>
                  )}
                </div>
              )}

              <div className="space-y-1.5">
                <label className="text-xs font-medium text-foreground" htmlFor="verify-notes">
                  Verification notes
                </label>
                <textarea
                  id="verify-notes"
                  aria-label="Verification notes"
                  value={verificationNotes}
                  onChange={(e) => setVerificationNotes(e.target.value)}
                  rows={3}
                  className="w-full rounded-lg border border-border bg-background px-3 py-2 text-sm text-foreground focus:outline-none focus:ring-2 focus:ring-ring"
                />
              </div>

              {actionError && (
                <p className="text-sm text-destructive">{actionError}</p>
              )}

              <div className="flex justify-end gap-2">
                <Button variant="outline" size="sm" onClick={closeDialogs} disabled={actionLoading}>
                  Cancel
                </Button>
                <Button size="sm" onClick={() => void handleVerify()} disabled={actionLoading}>
                  {actionLoading ? (
                    <>
                      <Loader2 className="mr-1.5 h-3.5 w-3.5 animate-spin" />
                      Verifying...
                    </>
                  ) : (
                    "Verify"
                  )}
                </Button>
              </div>
            </div>
          </div>
        </div>
      )}

      {/* Reject dialog */}
      {rejectRecord && (
        <div
          className="fixed inset-0 z-40 flex items-center justify-center bg-black/60 backdrop-blur-sm p-4"
          role="dialog"
          aria-modal="true"
          aria-labelledby="reject-dialog-title"
        >
          <div className="w-full max-w-lg rounded-2xl border border-white/10 bg-navy-900 p-6 shadow-2xl">
            <div className="mb-4 flex items-center justify-between">
              <h2 id="reject-dialog-title" className="font-display text-lg font-semibold text-foreground">
                Reject Evidence
              </h2>
              <Button variant="ghost" size="icon" onClick={closeDialogs} aria-label="Close dialog">
                <X className="h-4 w-4" />
              </Button>
            </div>
            <p className="mb-4 text-sm text-muted-foreground">
              Dismiss evidence for <strong className="text-foreground">{rejectRecord.skill_name}</strong>. Verified
              evidence cannot be rejected.
            </p>

            <div className="space-y-4">
              <div className="space-y-1.5">
                <label className="text-xs font-medium text-foreground" htmlFor="reject-reason">
                  Reason
                </label>
                <textarea
                  id="reject-reason"
                  aria-label="Rejection reason"
                  value={rejectReason}
                  onChange={(e) => setRejectReason(e.target.value)}
                  rows={3}
                  className="w-full rounded-lg border border-border bg-background px-3 py-2 text-sm text-foreground focus:outline-none focus:ring-2 focus:ring-ring"
                />
              </div>

              {actionError && <p className="text-sm text-destructive">{actionError}</p>}

              <div className="flex justify-end gap-2">
                <Button variant="outline" size="sm" onClick={closeDialogs} disabled={actionLoading}>
                  Cancel
                </Button>
                <Button
                  size="sm"
                  variant="outline"
                  className="border-destructive/40 text-destructive hover:bg-destructive/10"
                  onClick={() => void handleReject()}
                  disabled={actionLoading}
                >
                  {actionLoading ? (
                    <>
                      <Loader2 className="mr-1.5 h-3.5 w-3.5 animate-spin" />
                      Rejecting...
                    </>
                  ) : (
                    "Reject"
                  )}
                </Button>
              </div>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

export default SkillPassportPage;