import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import {
  Archive,
  ArrowRight,
  BookOpen,
  Calendar,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Clock,
  ExternalLink,
  History,
  Map,
  Play,
  RotateCcw,
  RotateCw,
  SkipForward,
  Sparkles,
} from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Progress } from "@/components/ui/progress";
import {
  adaptRoadmap,
  archiveRoadmap,
  completeTask,
  fetchActiveRoadmap,
  fetchRoadmapDetail,
  updateTaskStatus,
} from "@/lib/roadmapApi";
import type { RoadmapDetail, RoadmapItem } from "@/types/roadmap";

export function RoadmapDashboardPage() {
  const { roadmapId } = useParams<{ roadmapId: string }>();

  const [roadmap, setRoadmap] = useState<RoadmapDetail | null>(null);
  const [loading, setLoading] = useState(true);
  const [adapting, setAdapting] = useState(false);
  const [pendingItemId, setPendingItemId] = useState<string | null>(null);
  const [archiving, setArchiving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const [selectedStatusTab, setSelectedStatusTab] = useState<"all" | "in_progress" | "pending" | "completed">("all");
  const [expandedItems, setExpandedItems] = useState<Record<string, boolean>>({});
  const [showHistory, setShowHistory] = useState(false);
  const [confirmArchive, setConfirmArchive] = useState(false);

  const loadRoadmap = async (showLoading = true) => {
    if (showLoading) setLoading(true);
    try {
      const data = roadmapId ? await fetchRoadmapDetail(roadmapId) : await fetchActiveRoadmap();
      setRoadmap(data);
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load roadmap");
    } finally {
      if (showLoading) setLoading(false);
    }
  };

  useEffect(() => {
    void loadRoadmap();
  }, [roadmapId]);

  const toggleExpand = (itemId: string) => {
    setExpandedItems((prev) => ({
      ...prev,
      [itemId]: !prev[itemId],
    }));
  };

  const runTaskUpdate = async (
    item: RoadmapItem,
    update: () => Promise<unknown>,
    fallbackMessage: string
  ) => {
    if (pendingItemId) return;
    setPendingItemId(item.id);
    setError(null);
    try {
      await update();
      await loadRoadmap(false);
    } catch (err) {
      setError(err instanceof Error ? err.message : fallbackMessage);
    } finally {
      setPendingItemId(null);
    }
  };

  const handleCompleteTask = (item: RoadmapItem) =>
    runTaskUpdate(item, () => completeTask(item.id), "Failed to complete task");

  const handleStartTask = (item: RoadmapItem) =>
    runTaskUpdate(item, () => updateTaskStatus(item.id, { status: "in_progress" }), "Failed to start task");

  const handleSkipTask = (item: RoadmapItem) =>
    runTaskUpdate(
      item,
      () => updateTaskStatus(item.id, { status: "skipped", skipped_reason: "Student decided to skip this task" }),
      "Failed to skip task"
    );

  const handleReopenTask = (item: RoadmapItem) =>
    runTaskUpdate(item, () => updateTaskStatus(item.id, { status: "pending" }), "Failed to reopen task");

  const handleArchiveRoadmap = async () => {
    if (!roadmap || archiving) return;
    setArchiving(true);
    setError(null);
    try {
      const updated = await archiveRoadmap(roadmap.id);
      setRoadmap(updated);
      setConfirmArchive(false);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to archive roadmap");
    } finally {
      setArchiving(false);
    }
  };

  const handleAdaptRoadmap = async () => {
    if (!roadmap) return;
    setAdapting(true);
    try {
      const updated = await adaptRoadmap(
        roadmap.id,
        "Recalculate tasks against latest assessment results and skill evidence"
      );
      setRoadmap(updated);
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to adapt roadmap");
    } finally {
      setAdapting(false);
    }
  };

  if (loading) {
    return (
      <div className="space-y-6 animate-pulse py-8">
        <div className="h-40 rounded-2xl bg-navy-900/40" />
        <div className="grid gap-4 sm:grid-cols-4">
          <div className="h-24 rounded-xl bg-navy-900/40" />
          <div className="h-24 rounded-xl bg-navy-900/40" />
          <div className="h-24 rounded-xl bg-navy-900/40" />
          <div className="h-24 rounded-xl bg-navy-900/40" />
        </div>
      </div>
    );
  }

  if (!loading && !roadmap && error && !error.toLowerCase().includes("no active")) {
    return (
      <Card className="mx-auto max-w-2xl" role="alert">
        <div className="p-6 text-center">
          <h2 className="text-lg font-semibold text-foreground">Roadmap unavailable</h2>
          <p className="mt-2 text-sm text-muted-foreground">{error}</p>
          <Button variant="outline" size="sm" className="mt-4" onClick={() => void loadRoadmap()}>
            Try again
          </Button>
        </div>
      </Card>
    );
  }

  // Empty state: no active roadmap
  if (!loading && (!roadmap || error?.toLowerCase().includes("no active"))) {
    return (
      <div className="max-w-2xl mx-auto py-12 text-center">
        <div className="rounded-2xl border border-white/5 bg-navy-900/60 p-10 space-y-4">
          <div className="mx-auto flex h-14 w-14 items-center justify-center rounded-2xl bg-primary/20 text-primary shadow-glow">
            <Map className="h-7 w-7" />
          </div>
          <h2 className="text-xl font-bold font-display text-foreground">No Active Roadmap Found</h2>
          <p className="text-xs sm:text-sm text-muted-foreground max-w-md mx-auto leading-relaxed">
            Generate an intelligent, time-budgeted study roadmap tailored to your target career role,
            verified skill gaps, and weekly availability.
          </p>
          <Link to="/roadmaps/setup">
            <Button size="sm" className="gap-1.5 text-xs shadow-glow mt-2">
              <Sparkles className="h-3.5 w-3.5" />
              Generate My Learning Roadmap
              <ArrowRight className="h-3.5 w-3.5" />
            </Button>
          </Link>
        </div>
      </div>
    );
  }

  if (!roadmap) return null;

  const allItems = roadmap.phases.flatMap((p) => p.items);
  const filteredItems = allItems.filter((item) => {
    if (selectedStatusTab === "all") return true;
    return item.status === selectedStatusTab;
  });

  return (
      <div className="space-y-8 py-2">
      {error && (
        <div role="alert" className="rounded-xl border border-destructive/20 bg-destructive/5 px-4 py-3 text-sm text-destructive">
          {error}
        </div>
      )}
      {/* Header Banner */}
      <section className="relative overflow-hidden rounded-2xl border border-white/5 bg-gradient-to-br from-primary/15 via-navy-800/40 to-transparent p-6 sm:p-8">
        <div className="flex flex-col gap-6 sm:flex-row sm:items-start sm:justify-between">
          <div className="space-y-2">
            <div className="flex items-center gap-2">
              <Badge variant="outline">{roadmap.career_category}</Badge>
              <Badge variant="default" className="gap-1">
                <Sparkles className="h-3 w-3" />
                Target: {roadmap.career_title}
              </Badge>
              <Badge variant={roadmap.status === "active" ? "success" : "secondary"}>
                {roadmap.status.toUpperCase()}
              </Badge>
            </div>
            <h1 className="font-display text-2xl font-bold tracking-tight sm:text-3xl text-foreground">
              {roadmap.title}
            </h1>
            <p className="max-w-3xl text-xs sm:text-sm text-muted-foreground leading-relaxed">
              {roadmap.description}
            </p>
          </div>

          <div className="flex flex-wrap gap-2.5 sm:flex-col shrink-0">
            <Link to={`/roadmaps/${roadmap.id}/timeline`}>
              <Button size="sm" className="w-full gap-1.5 text-xs shadow-glow">
                <Calendar className="h-3.5 w-3.5" />
                Timeline View
              </Button>
            </Link>

            <Button
              variant="outline"
              size="sm"
              onClick={handleAdaptRoadmap}
              disabled={adapting || pendingItemId !== null || archiving}
              className="w-full gap-1.5 text-xs"
            >
              <RotateCw className={`h-3.5 w-3.5 ${adapting ? "animate-spin" : ""}`} />
              {adapting ? "Adapting..." : "Adapt to Evidence"}
            </Button>

            <Link to="/roadmaps/setup">
              <Button variant="ghost" size="sm" className="w-full text-xs text-muted-foreground">
                Regenerate / Setup
              </Button>
            </Link>

            {roadmap.status !== "archived" && (
              !confirmArchive ? (
                <Button
                  variant="ghost"
                  size="sm"
                  onClick={() => setConfirmArchive(true)}
                  className="w-full gap-1.5 text-xs text-muted-foreground hover:text-destructive"
                >
                  <Archive className="h-3.5 w-3.5" />
                  Archive Roadmap
                </Button>
              ) : (
                <div className="flex gap-1.5">
                  <Button
                    variant="outline"
                    size="sm"
                    onClick={() => void handleArchiveRoadmap()}
                    disabled={archiving}
                    className="flex-1 text-xs border-destructive/40 text-destructive hover:bg-destructive/10"
                  >
                    {archiving ? "Archiving…" : "Confirm Archive"}
                  </Button>
                  <Button
                    variant="ghost"
                    size="sm"
                    onClick={() => setConfirmArchive(false)}
                    className="text-xs"
                  >
                    Cancel
                  </Button>
                </div>
              )
            )}
          </div>
        </div>

        {/* Holistic Progress Metrics Grid */}
        <div className="grid gap-4 sm:grid-cols-4 mt-6 pt-6 border-t border-white/5">
          <div className="rounded-xl border border-white/5 bg-navy-950/60 p-4">
            <p className="text-xs text-muted-foreground">Task Completion</p>
            <p className="text-2xl font-bold text-foreground mt-1">
              {roadmap.stats.completion_percentage.toFixed(0)}%
            </p>
            <Progress value={roadmap.stats.completion_percentage} className="h-1.5 mt-2" />
            <p className="text-[11px] text-muted-foreground mt-1.5">
              {roadmap.stats.completed_items} of {roadmap.stats.total_items} tasks completed
            </p>
          </div>

          <div className="rounded-xl border border-white/5 bg-navy-950/60 p-4">
            <p className="text-xs text-muted-foreground">Learning Hours</p>
            <p className="text-2xl font-bold text-foreground mt-1">
              {roadmap.stats.completed_hours.toFixed(0)} / {roadmap.stats.total_estimated_hours.toFixed(0)} hrs
            </p>
            <p className="text-[11px] text-muted-foreground mt-2">
              {roadmap.stats.remaining_hours.toFixed(0)} hours remaining
            </p>
          </div>

          <div className="rounded-xl border border-white/5 bg-navy-950/60 p-4">
            <p className="text-xs text-muted-foreground">Current Phase</p>
            <p className="text-sm font-semibold text-foreground mt-1 truncate">
              {roadmap.phases[roadmap.stats.active_phase_index]?.phase_title || "All Completed"}
            </p>
            <p className="text-[11px] text-muted-foreground mt-2">
              Weeks {roadmap.phases[roadmap.stats.active_phase_index]?.start_week || 1} -{" "}
              {roadmap.phases[roadmap.stats.active_phase_index]?.end_week || roadmap.duration_weeks}
            </p>
          </div>

          <div className="rounded-xl border border-white/5 bg-navy-950/60 p-4">
            <p className="text-xs text-muted-foreground">Target Weekly Budget</p>
            <p className="text-2xl font-bold text-primary mt-1">
              {roadmap.weekly_learning_hours} hrs/wk
            </p>
            <p className="text-[11px] text-muted-foreground mt-2">
              Timeline: {roadmap.duration_weeks} Weeks
            </p>
          </div>
        </div>
      </section>

      {/* Latest Adaptation Notice + Revision History */}
      {roadmap.latest_adaptation && (
        <div className="rounded-xl border border-primary/20 bg-primary/5 p-4 text-xs space-y-2">
          <div className="flex items-center justify-between gap-2">
            <span className="font-semibold text-primary flex items-center gap-1.5">
              <RotateCw className="h-3.5 w-3.5" />
              Adaptive Update (v{roadmap.generation_version ?? 1}): {roadmap.latest_adaptation.reason}
            </span>
            <div className="flex items-center gap-2">
              <span className="text-[10px] text-muted-foreground">
                {new Date(roadmap.latest_adaptation.created_at).toLocaleDateString()}
              </span>
              <Button
                variant="ghost"
                size="sm"
                onClick={() => setShowHistory((v) => !v)}
                className="h-6 px-2 text-[11px] gap-1 text-primary"
              >
                <History className="h-3 w-3" />
                {showHistory ? "Hide History" : "Revision History"}
              </Button>
            </div>
          </div>
          <p className="text-muted-foreground leading-relaxed">
            {roadmap.latest_adaptation.changes_summary}
          </p>

          {showHistory && (
            <div className="mt-3 pt-3 border-t border-primary/15 space-y-2">
              <p className="font-semibold text-foreground text-[11px] uppercase tracking-wider">
                Roadmap Revisions ({roadmap.revisions?.length ?? 0})
              </p>
              {(roadmap.revisions ?? []).map((rev) => (
                <div
                  key={rev.id}
                  className="rounded-lg border border-white/5 bg-navy-950/60 p-2.5 space-y-1"
                >
                  <div className="flex items-center justify-between">
                    <span className="font-semibold text-foreground">
                      Revision #{rev.revision_number} — {rev.change_reason}
                    </span>
                    <span className="text-[10px] text-muted-foreground">
                      {new Date(rev.created_at).toLocaleString()}
                    </span>
                  </div>
                  {Object.keys(rev.updated_snapshot || {}).length > 0 && (
                    <p className="text-[11px] text-muted-foreground font-mono">
                      Snapshot: {JSON.stringify(rev.updated_snapshot)}
                    </p>
                  )}
                </div>
              ))}
            </div>
          )}
        </div>
      )}

      {/* Task Filters & Tabs */}
      <div className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h2 className="text-lg font-bold font-display text-foreground">Actionable Learning Tasks</h2>
          <p className="text-xs text-muted-foreground">
            Complete tasks in sequence to steadily build real-world competency.
          </p>
        </div>

        <div role="group" aria-label="Filter roadmap tasks" className="flex flex-wrap items-center gap-1.5">
          <Button
            variant={selectedStatusTab === "all" ? "default" : "outline"}
            size="sm"
            aria-pressed={selectedStatusTab === "all"}
            onClick={() => setSelectedStatusTab("all")}
            className="text-xs"
          >
            All ({allItems.length})
          </Button>
          <Button
            variant={selectedStatusTab === "in_progress" ? "default" : "outline"}
            size="sm"
            onClick={() => setSelectedStatusTab("in_progress")}
            aria-pressed={selectedStatusTab === "in_progress"}
            className="text-xs"
          >
            In Progress ({roadmap.stats.in_progress_items})
          </Button>
          <Button
            variant={selectedStatusTab === "pending" ? "default" : "outline"}
            size="sm"
            onClick={() => setSelectedStatusTab("pending")}
            aria-pressed={selectedStatusTab === "pending"}
            className="text-xs"
          >
            Pending ({roadmap.stats.pending_items})
          </Button>
          <Button
            variant={selectedStatusTab === "completed" ? "default" : "outline"}
            size="sm"
            onClick={() => setSelectedStatusTab("completed")}
            aria-pressed={selectedStatusTab === "completed"}
            className="text-xs"
          >
            Completed ({roadmap.stats.completed_items})
          </Button>
        </div>
      </div>

      {/* Tasks List */}
      <div className="space-y-4">
        {filteredItems.map((item) => {
          const isExpanded = expandedItems[item.id] ?? false;
          const isCompleted = item.status === "completed";
          const isInProgress = item.status === "in_progress";

          return (
            <Card
              key={item.id}
              aria-busy={pendingItemId === item.id}
              className={`border transition-all ${
                isCompleted
                  ? "border-emerald-200 bg-emerald-50"
                  : isInProgress
                  ? "border-primary/30 bg-primary/5 shadow-glow-sm"
                  : "border-border bg-card"
              }`}
            >
              <div className="p-4 sm:p-5 flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
                <div className="space-y-1.5 flex-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <Badge
                      variant={
                        item.task_type === "project"
                          ? "default"
                          : item.task_type === "assessment"
                          ? "warning"
                          : "secondary"
                      }
                      className="text-[10px] uppercase tracking-wide"
                    >
                      {item.task_type}
                    </Badge>

                    {item.related_skill_name && (
                      <Badge variant="outline" className="text-[10px]">
                        {item.related_skill_name}
                      </Badge>
                    )}

                    <span className="text-xs text-muted-foreground flex items-center gap-1 font-mono">
                      <Clock className="h-3 w-3" />
                      {item.estimated_hours} hrs
                    </span>

                    <span className="text-xs text-muted-foreground">
                      Difficulty: {item.difficulty}/5
                    </span>

                    {item.due_date && (
                      <span className="text-xs text-muted-foreground flex items-center gap-1">
                        <Calendar className="h-3 w-3" />
                        Due: {new Date(item.due_date).toLocaleDateString()}
                      </span>
                    )}
                  </div>

                  <h3 className="font-semibold text-sm sm:text-base text-foreground">
                    {item.title}
                  </h3>
                  <p className="text-xs text-muted-foreground line-clamp-2">
                    {item.learning_objective}
                  </p>
                </div>

                {/* Task actions */}
                <div className="flex flex-wrap items-center justify-end gap-2 shrink-0 self-end sm:self-center">
                  {!isCompleted && !isInProgress && (
                    <Button
                      variant="outline"
                      size="sm"
                      onClick={() => void handleStartTask(item)}
                      disabled={pendingItemId !== null}
                      className="text-xs gap-1"
                    >
                      <Play className="h-3 w-3" />
                      {pendingItemId === item.id ? "Saving…" : "Start"}
                    </Button>
                  )}

                  {!isCompleted && (
                    <Button
                      size="sm"
                      onClick={() => void handleCompleteTask(item)}
                      disabled={pendingItemId !== null}
                      className="text-xs gap-1 shadow-glow"
                    >
                      <CheckCircle2 className="h-3.5 w-3.5" />
                      {pendingItemId === item.id ? "Saving…" : "Complete"}
                    </Button>
                  )}

                  {(isCompleted || item.status === "skipped") && (
                    <div className="flex items-center gap-1.5">
                      <Badge variant={isCompleted ? "success" : "warning"} className="gap-1 text-xs py-1">
                        <CheckCircle2 className="h-3.5 w-3.5" />
                        {isCompleted ? "Completed" : "Skipped"}
                      </Badge>
                      <Button
                        variant="ghost"
                        size="sm"
                        onClick={() => void handleReopenTask(item)}
                        disabled={pendingItemId !== null}
                        className="text-xs gap-1 text-muted-foreground hover:text-foreground"
                      >
                        <RotateCcw className="h-3 w-3" />
                        Reopen
                      </Button>
                    </div>
                  )}

                  <Button
                    variant="ghost"
                    size="sm"
                    onClick={() => toggleExpand(item.id)}
                    aria-label={`${isExpanded ? "Collapse" : "Expand"} task details for ${item.title}`}
                    aria-expanded={isExpanded}
                    aria-controls={`task-details-${item.id}`}
                    className="text-xs p-2 text-muted-foreground hover:text-foreground"
                  >
                    {isExpanded ? <ChevronUp className="h-4 w-4" /> : <ChevronDown className="h-4 w-4" />}
                  </Button>
                </div>
              </div>

              {/* Expanded details & Verified Resources */}
              {isExpanded && (
                <div id={`task-details-${item.id}`} className="p-4 sm:p-5 pt-0 border-t border-border space-y-4 mt-2">
                  <div className="space-y-1.5 pt-3">
                    <h4 className="text-xs font-semibold text-foreground uppercase tracking-wider">
                      Detailed Task Context
                    </h4>
                    <p className="text-xs text-muted-foreground leading-relaxed">
                      {item.description}
                    </p>
                  </div>

                  {item.resources.length > 0 && (
                    <div className="space-y-2">
                      <h4 className="text-xs font-semibold text-foreground uppercase tracking-wider flex items-center gap-1.5">
                        <BookOpen className="h-3.5 w-3.5 text-primary" />
                        Learning Materials & References
                      </h4>

                      <div className="grid gap-2 sm:grid-cols-2">
                        {item.resources.map((res) => (
                          <div
                            key={res.id}
                            className="rounded-lg border border-white/5 bg-secondary/30 p-3 space-y-1 text-xs"
                          >
                            <div className="flex items-center justify-between gap-2">
                              <span className="font-semibold text-foreground truncate">{res.title}</span>
                              <div className="flex items-center gap-1 shrink-0">
                                <Badge variant={res.is_verified ? "success" : "warning"} className="text-[10px]">
                                  {res.verification_status || (res.is_verified ? "verified" : "unverified")}
                                </Badge>
                                <Badge variant="secondary" className="text-[10px]">
                                  {res.resource_type}
                                </Badge>
                              </div>
                            </div>
                            <p className="text-[11px] text-muted-foreground line-clamp-2">
                              {res.description}
                            </p>
                            {res.url ? (
                              <a
                                href={res.url}
                                target="_blank"
                                rel="noopener noreferrer"
                                className="inline-flex items-center gap-1 text-[11px] text-primary hover:underline font-medium pt-1"
                              >
                                View Documentation
                                <ExternalLink className="h-3 w-3" />
                              </a>
                            ) : (
                              <span className="text-[10px] text-muted-foreground italic">
                                Suggested exercise without external URL
                              </span>
                            )}
                          </div>
                        ))}
                      </div>
                    </div>
                  )}

                  {!isCompleted && item.status !== "skipped" && (
                    <div className="pt-2 flex justify-end">
                          <Button
                            variant="ghost"
                            size="sm"
                            onClick={() => void handleSkipTask(item)}
                            disabled={pendingItemId !== null}
                            className="text-xs text-muted-foreground hover:text-amber-700 gap-1"
                      >
                        <SkipForward className="h-3 w-3" />
                        Skip Task
                      </Button>
                    </div>
                  )}
                </div>
              )}
            </Card>
          );
        })}
      </div>
    </div>
  );
}
