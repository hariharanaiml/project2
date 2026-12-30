import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import {
  AlertCircle,
  Bot,
  CheckCircle2,
  FolderKanban,
  Loader2,
  MessageSquare,
  Plus,
  RefreshCw,
  Send,
  Sparkles,
} from "lucide-react";

import { PageHeader } from "@/components/layout/PageHeader";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Progress } from "@/components/ui/progress";
import {
  askProjectMentor,
  createProject,
  fetchMyProjects,
  fetchProjectDetail,
  fetchProjectMentorHistory,
  fetchProjectRecommendations,
  updateProjectMilestone,
} from "@/lib/projectsApi";
import type { StudentProjectSummary } from "@/types/phase2";
import type {
  MentorTopic,
  ProjectMentorLog,
  ProjectRecommendationItem,
  StudentProjectDetail,
} from "@/types/projects";

const MENTOR_TOPICS: Array<{ value: MentorTopic; label: string }> = [
  { value: "architecture", label: "Architecture" },
  { value: "database_design", label: "Database Design" },
  { value: "api_design", label: "API Design" },
  { value: "implementation_plan", label: "Implementation Plan" },
  { value: "milestone_breakdown", label: "Milestone Breakdown" },
  { value: "testing_strategy", label: "Testing Strategy" },
  { value: "debugging", label: "Debugging" },
  { value: "deployment", label: "Deployment" },
  { value: "technology_selection", label: "Tech Selection" },
  { value: "project_review", label: "Project Review" },
];

export function ProjectMentorPage() {
  const [projects, setProjects] = useState<StudentProjectSummary[]>([]);
  const [recommendations, setRecommendations] = useState<ProjectRecommendationItem[]>([]);
  const [selectedProjectId, setSelectedProjectId] = useState<string | null>(null);
  const [projectDetail, setProjectDetail] = useState<StudentProjectDetail | null>(null);
  const [mentorLogs, setMentorLogs] = useState<ProjectMentorLog[]>([]);

  const [topic, setTopic] = useState<MentorTopic>("architecture");
  const [question, setQuestion] = useState("");
  const [loading, setLoading] = useState(true);
  const [detailLoading, setDetailLoading] = useState(false);
  const [asking, setAsking] = useState(false);
  const [startingTemplateId, setStartingTemplateId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const loadWorkspace = useCallback(async () => {
    setLoading(true);
    setError(null);
    const [projRes, recRes] = await Promise.allSettled([
      fetchMyProjects({ limit: 30, offset: 0 }),
      fetchProjectRecommendations(),
    ]);

    if (projRes.status === "fulfilled") {
      setProjects(projRes.value);
      if (projRes.value.length > 0 && !selectedProjectId) {
        setSelectedProjectId(projRes.value[0].id);
      }
    } else if (projRes.reason instanceof Error) {
      setError(projRes.reason.message);
    }

    if (recRes.status === "fulfilled") {
      setRecommendations(recRes.value.recommendations);
    }
    setLoading(false);
  }, [selectedProjectId]);

  useEffect(() => {
    void loadWorkspace();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const loadProjectContext = useCallback(async (projectId: string) => {
    setDetailLoading(true);
    setError(null);
    const [detRes, logRes] = await Promise.allSettled([
      fetchProjectDetail(projectId),
      fetchProjectMentorHistory(projectId, 20, 0),
    ]);
    if (detRes.status === "fulfilled") setProjectDetail(detRes.value);
    else if (detRes.reason instanceof Error) setError(detRes.reason.message);
    if (logRes.status === "fulfilled") setMentorLogs(logRes.value);
    setDetailLoading(false);
  }, []);

  useEffect(() => {
    if (!selectedProjectId) {
      setProjectDetail(null);
      setMentorLogs([]);
      return;
    }
    void loadProjectContext(selectedProjectId);
  }, [selectedProjectId, loadProjectContext]);

  const handleStartRecommended = async (rec: ProjectRecommendationItem) => {
    setStartingTemplateId(rec.template_id);
    setError(null);
    try {
      const created = await createProject({
        project_template_id: rec.template_id,
        start_immediately: true,
      });
      await loadWorkspace();
      setSelectedProjectId(created.id);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to start project");
    } finally {
      setStartingTemplateId(null);
    }
  };

  const handleToggleMilestone = async (milestoneId: string, currentStatus: string) => {
    if (!selectedProjectId) return;
    const nextStatus = currentStatus === "completed" ? "pending" : "completed";
    setError(null);
    try {
      await updateProjectMilestone(milestoneId, { status: nextStatus });
      await loadProjectContext(selectedProjectId);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to update milestone");
    }
  };

  const handleAskMentor = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedProjectId || question.trim().length < 8) return;
    setAsking(true);
    setError(null);
    try {
      const log = await askProjectMentor(selectedProjectId, {
        topic,
        question: question.trim(),
      });
      setMentorLogs((prev) => [log, ...prev]);
      setQuestion("");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to get AI mentor guidance");
    } finally {
      setAsking(false);
    }
  };

  return (
    <div className="flex flex-col gap-6">
      <PageHeader
        eyebrow={
          <Badge variant="default" className="gap-1.5">
            <Bot className="size-3.5" aria-hidden="true" />
            AI Project Mentor
          </Badge>
        }
        title="Projects & AI Project Mentor"
        description="Start career-aligned projects, track milestones, and ask context-aware architecture, testing, debugging, and deployment questions grounded in your project state."
        actions={
          <div className="flex flex-wrap gap-2">
            <Link to="/projects">
              <Button variant="outline" size="sm" className="gap-1.5">
                <FolderKanban className="size-4" aria-hidden="true" />
                Project Ideas
              </Button>
            </Link>
            <Button variant="outline" size="sm" className="gap-1.5" onClick={() => void loadWorkspace()} disabled={loading}>
              <RefreshCw className={`size-4 ${loading ? "animate-spin" : ""}`} aria-hidden="true" />
              Refresh
            </Button>
          </div>
        }
      />

      {error && (
        <div role="alert" className="flex items-start gap-2 rounded-xl border border-destructive/20 bg-destructive/10 p-4 text-sm text-destructive">
          <AlertCircle className="mt-0.5 size-4 shrink-0" aria-hidden="true" />
          <span>{error}</span>
        </div>
      )}

      <div className="grid gap-5 lg:grid-cols-[minmax(0,0.85fr)_minmax(0,1.4fr)]">
        {/* Left: My Projects + Recommendations */}
        <div className="space-y-5">
          <Card>
            <CardHeader>
              <CardTitle className="text-base">My Active Projects ({projects.length})</CardTitle>
              <CardDescription>Select a project to track milestones or consult the mentor.</CardDescription>
            </CardHeader>
            <CardContent className="space-y-2">
              {loading ? (
                <div className="h-24 animate-pulse rounded-xl bg-secondary" />
              ) : projects.length === 0 ? (
                <p className="rounded-xl border border-dashed border-border bg-secondary/30 p-4 text-xs text-muted-foreground">
                  You have not started a tracked project yet. Pick a recommendation below to begin.
                </p>
              ) : (
                projects.map((p) => (
                  <button
                    key={p.id}
                    type="button"
                    onClick={() => setSelectedProjectId(p.id)}
                    className={`w-full rounded-xl border p-3.5 text-left transition-colors ${
                      selectedProjectId === p.id
                        ? "border-primary bg-primary/5"
                        : "border-border bg-card hover:bg-secondary/40"
                    }`}
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="truncate text-sm font-semibold text-foreground">{p.title}</span>
                      <Badge variant="outline" className="text-[10px] capitalize">
                        {p.status}
                      </Badge>
                    </div>
                    <p className="mt-1 text-xs text-muted-foreground">
                      {p.career_title} · {p.completed_milestone_count}/{p.milestone_count} milestones
                    </p>
                    <Progress value={p.progress_pct} className="mt-2 h-1.5" />
                  </button>
                ))
              )}
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <CardTitle className="flex items-center gap-2 text-base">
                <Sparkles className="size-4 text-primary" aria-hidden="true" />
                Recommended for Your Gaps
              </CardTitle>
              <CardDescription>Grounded in your target career and skill-gap profile.</CardDescription>
            </CardHeader>
            <CardContent className="space-y-3">
              {recommendations.length === 0 ? (
                <p className="text-xs text-muted-foreground">No recommendations returned yet.</p>
              ) : (
                recommendations.slice(0, 4).map((rec) => (
                  <div key={rec.template_id} className="rounded-xl border border-border bg-secondary/30 p-3.5 text-xs">
                    <div className="flex items-start justify-between gap-2">
                      <div>
                        <p className="font-semibold text-foreground">{rec.title}</p>
                        <p className="mt-0.5 text-[11px] text-muted-foreground">
                          {rec.difficulty_label} · ~{rec.estimated_hours}h
                        </p>
                      </div>
                      <Button
                        size="sm"
                        variant={rec.already_selected ? "secondary" : "outline"}
                        disabled={rec.already_selected || startingTemplateId === rec.template_id}
                        onClick={() => void handleStartRecommended(rec)}
                        className="shrink-0 gap-1 text-[11px]"
                      >
                        <Plus className="size-3" aria-hidden="true" />
                        {rec.already_selected
                          ? "Started"
                          : startingTemplateId === rec.template_id
                            ? "Starting..."
                            : "Start"}
                      </Button>
                    </div>
                    <p className="mt-1.5 text-[11px] text-muted-foreground">{rec.why_recommended}</p>
                  </div>
                ))
              )}
            </CardContent>
          </Card>
        </div>

        {/* Right: Milestones & AI Mentor */}
        <div className="space-y-5">
          {!selectedProjectId ? (
            <Card>
              <CardContent className="py-16 text-center">
                <Bot className="mx-auto size-10 text-muted-foreground" aria-hidden="true" />
                <p className="mt-3 font-semibold text-foreground">Select or start a project</p>
                <p className="mt-1 text-sm text-muted-foreground">
                  The AI Project Mentor provides tailored guidance using your selected project&apos;s milestones, stack, and skill gaps.
                </p>
              </CardContent>
            </Card>
          ) : detailLoading || !projectDetail ? (
            <Card>
              <CardContent className="space-y-3 py-10">
                <div className="h-6 w-1/2 animate-pulse rounded bg-secondary" />
                <div className="h-24 animate-pulse rounded-xl bg-secondary" />
              </CardContent>
            </Card>
          ) : (
            <>
              <Card>
                <CardHeader>
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <CardTitle className="text-lg">{projectDetail.title}</CardTitle>
                    <Badge variant="default" className="capitalize">
                      {projectDetail.status} · {Math.round(projectDetail.progress_pct)}%
                    </Badge>
                  </div>
                  <CardDescription>{projectDetail.description}</CardDescription>
                </CardHeader>
                <CardContent className="space-y-4">
                  <div className="flex flex-wrap gap-1.5">
                    {projectDetail.tech_stack.map((tech) => (
                      <Badge key={tech} variant="secondary">
                        {tech}
                      </Badge>
                    ))}
                  </div>
                  <div className="space-y-2">
                    <p className="text-xs font-semibold uppercase tracking-wider text-muted-foreground">
                      Milestones ({projectDetail.milestones.length})
                    </p>
                    {projectDetail.milestones.map((m) => (
                      <div
                        key={m.id}
                        className="flex items-start justify-between gap-3 rounded-lg border border-border bg-secondary/20 p-3 text-xs"
                      >
                        <div>
                          <p className="font-semibold text-foreground">
                            {m.sequence_number}. {m.title}
                          </p>
                          <p className="mt-0.5 text-[11px] text-muted-foreground">{m.description}</p>
                        </div>
                        <Button
                          size="sm"
                          variant={m.status === "completed" ? "secondary" : "outline"}
                          onClick={() => void handleToggleMilestone(m.id, m.status)}
                          className="shrink-0 gap-1 text-[11px]"
                        >
                          <CheckCircle2 className="size-3" aria-hidden="true" />
                          {m.status === "completed" ? "Done" : "Mark done"}
                        </Button>
                      </div>
                    ))}
                  </div>
                </CardContent>
              </Card>

              <Card>
                <CardHeader>
                  <CardTitle className="flex items-center gap-2 text-base">
                    <MessageSquare className="size-4 text-primary" aria-hidden="true" />
                    Ask AI Project Mentor
                  </CardTitle>
                  <CardDescription>
                    Structured guidance grounded in this project. Uses deterministic fallback when an LLM provider is unavailable.
                  </CardDescription>
                </CardHeader>
                <CardContent className="space-y-4">
                  <form className="space-y-3" onSubmit={(e) => void handleAskMentor(e)}>
                    <div className="flex flex-col gap-2 sm:flex-row">
                      <select
                        aria-label="Mentor topic"
                        value={topic}
                        onChange={(e) => setTopic(e.target.value as MentorTopic)}
                        className="h-10 rounded-md border border-input bg-background px-3 text-sm text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                      >
                        {MENTOR_TOPICS.map((t) => (
                          <option key={t.value} value={t.value}>
                            {t.label}
                          </option>
                        ))}
                      </select>
                      <Input
                        aria-label="Question for AI Project Mentor"
                        placeholder="Ask about architecture, database schema, tests, or debugging (min 8 chars)..."
                        value={question}
                        onChange={(e) => setQuestion(e.target.value)}
                        disabled={asking}
                      />
                      <Button type="submit" disabled={asking || question.trim().length < 8} className="shrink-0 gap-1.5">
                        {asking ? <Loader2 className="size-4 animate-spin" /> : <Send className="size-4" />}
                        {asking ? "Asking..." : "Ask"}
                      </Button>
                    </div>
                  </form>

                  <div className="space-y-3">
                    {mentorLogs.length === 0 ? (
                      <p className="text-xs text-muted-foreground">No mentor conversations yet for this project.</p>
                    ) : (
                      mentorLogs.map((log) => (
                        <div key={log.id} className="space-y-2 rounded-xl border border-border bg-secondary/20 p-4 text-xs">
                          <div className="flex flex-wrap items-center justify-between gap-2">
                            <Badge variant="outline" className="capitalize">
                              {(log.mentor_topic ?? "guidance").replace(/_/g, " ")}
                            </Badge>
                            <span className="text-[11px] text-muted-foreground">
                              {new Date(log.created_at).toLocaleString()}
                            </span>
                          </div>
                          <p className="font-semibold text-foreground">Q: {log.question}</p>
                          <p className="leading-relaxed text-foreground/90">{log.guidance.summary}</p>
                          {log.guidance.recommendations.length > 0 && (
                            <ul className="list-disc space-y-1 pl-4 text-muted-foreground">
                              {log.guidance.recommendations.map((rec, i) => (
                                <li key={i}>{rec}</li>
                              ))}
                            </ul>
                          )}
                          {log.guidance.testing_checklist.length > 0 && (
                            <p className="text-[11px] text-muted-foreground">
                              <strong className="text-foreground">Testing checklist:</strong>{" "}
                              {log.guidance.testing_checklist.join(" · ")}
                            </p>
                          )}
                        </div>
                      ))
                    )}
                  </div>
                </CardContent>
              </Card>
            </>
          )}
        </div>
      </div>
    </div>
  );
}

export default ProjectMentorPage;
