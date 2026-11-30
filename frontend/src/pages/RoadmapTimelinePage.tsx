import { useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import {
  ArrowLeft,
  Calendar,
  CheckCircle2,
  Layers,
} from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Progress } from "@/components/ui/progress";
import { fetchActiveRoadmap, fetchRoadmapDetail } from "@/lib/roadmapApi";
import type { RoadmapDetail } from "@/types/roadmap";

export function RoadmapTimelinePage() {
  const { roadmapId } = useParams<{ roadmapId: string }>();
  const navigate = useNavigate();

  const [roadmap, setRoadmap] = useState<RoadmapDetail | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let isMounted = true;
    setLoading(true);

    const loader = roadmapId ? fetchRoadmapDetail(roadmapId) : fetchActiveRoadmap();
    loader
      .then((data) => {
        if (isMounted) {
          setRoadmap(data);
          setError(null);
        }
      })
      .catch((err) => {
        if (isMounted) setError(err instanceof Error ? err.message : "Failed to load timeline");
      })
      .finally(() => {
        if (isMounted) setLoading(false);
      });

    return () => {
      isMounted = false;
    };
  }, [roadmapId]);

  if (loading) {
    return (
      <div className="max-w-4xl mx-auto space-y-6 animate-pulse py-8">
        <div className="h-8 w-48 rounded bg-white/10" />
        <div className="h-40 rounded-2xl bg-navy-900/40" />
        <div className="h-96 rounded-2xl bg-navy-900/40" />
      </div>
    );
  }

  if (error || !roadmap) {
    return (
      <div className="max-w-2xl mx-auto py-12 text-center">
        <div className="rounded-xl border border-destructive/20 bg-destructive/10 p-8 text-destructive">
          <p className="font-semibold text-base">Unable to load roadmap timeline</p>
          <p className="text-xs mt-1">{error || "No roadmap found."}</p>
          <Button variant="outline" size="sm" onClick={() => navigate("/roadmaps")} className="mt-4">
            Back to Roadmap
          </Button>
        </div>
      </div>
    );
  }

  return (
    <div className="max-w-4xl mx-auto space-y-8 py-4">
      {/* Top Bar */}
      <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
        <Link to={`/roadmaps/${roadmap.id}`}>
          <Button variant="ghost" size="sm" className="gap-1.5 text-xs text-muted-foreground hover:text-foreground">
            <ArrowLeft className="h-3.5 w-3.5" />
            Back to Roadmap Dashboard
          </Button>
        </Link>
        <span className="max-w-full text-xs text-muted-foreground sm:text-right">
          {roadmap.duration_weeks} weeks · {roadmap.weekly_learning_hours} hrs/week
        </span>
      </div>

      {/* Header */}
      <div className="space-y-1">
        <div className="flex items-center gap-2">
          <Badge variant="outline">{roadmap.career_title}</Badge>
          <Badge variant="default" className="gap-1">
            <Calendar className="h-3 w-3" />
            Chronological Timeline
          </Badge>
        </div>
        <h1 className="font-display text-2xl font-bold tracking-tight text-foreground">
          {roadmap.title} — Visual Timeline
        </h1>
        <p className="text-xs text-muted-foreground">
          Follow the phases in sequence and track your progress as you complete each learning task.
        </p>
      </div>

      {/* Visual Timeline Stepper */}
      <div className="relative border-l-2 border-primary/30 ml-4 pl-6 space-y-8">
        {roadmap.phases.map((phase) => {
          const isPhaseCompleted = phase.status === "completed";
          const isPhaseInProgress = phase.status === "in_progress";
          const phasePct =
            phase.total_items_count > 0
              ? (phase.completed_items_count / phase.total_items_count) * 100
              : 0;

          return (
            <div key={phase.id} className="relative space-y-4">
              {/* Stepper Node Marker */}
              <div
                className={`absolute -left-[35px] top-1 flex h-6 w-6 items-center justify-center rounded-full border-2 bg-white text-xs font-bold ${
                  isPhaseCompleted
                    ? "border-emerald-600 text-emerald-700"
                    : isPhaseInProgress
                    ? "border-primary text-primary shadow-glow-sm"
                    : "border-slate-300 text-muted-foreground"
                }`}
              >
                {isPhaseCompleted ? (
                  <CheckCircle2 className="h-4 w-4" />
                ) : (
                  <span>{phase.sequence_number}</span>
                )}
              </div>

              {/* Phase Card */}
              <Card
                className={`border transition-all ${
                  isPhaseInProgress
                    ? "border-primary/40 bg-navy-900/80 shadow-glow-sm"
                    : "border-white/5 bg-navy-900/60"
                }`}
              >
                <CardHeader>
                  <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-2">
                    <div className="space-y-1">
                      <div className="flex items-center gap-2">
                        <Badge
                          variant={
                            isPhaseCompleted
                              ? "success"
                              : isPhaseInProgress
                              ? "default"
                              : "secondary"
                          }
                          className="text-[10px]"
                        >
                          Weeks {phase.start_week} - {phase.end_week} ({phase.status.toUpperCase()})
                        </Badge>
                        <span className="text-xs text-muted-foreground font-mono">
                          {phase.completed_hours.toFixed(0)} / {phase.total_hours.toFixed(0)} hrs
                        </span>
                      </div>
                      <CardTitle className="text-lg font-bold text-foreground">
                        {phase.phase_title}
                      </CardTitle>
                    </div>

                    <div className="text-right">
                      <span className="text-sm font-bold text-foreground">{phasePct.toFixed(0)}%</span>
                      <Progress value={phasePct} className="w-24 h-1.5 mt-1" />
                    </div>
                  </div>

                  <CardDescription className="text-xs leading-relaxed pt-1">
                    {phase.description}
                  </CardDescription>
                </CardHeader>

                <CardContent className="space-y-2">
                  <p className="text-[11px] font-semibold uppercase tracking-wider text-muted-foreground flex items-center gap-1.5 mb-2">
                    <Layers className="h-3.5 w-3.5 text-primary" />
                    Phase Milestones & Tasks ({phase.items.length})
                  </p>

                  <div className="grid gap-2 sm:grid-cols-2">
                    {phase.items.map((item) => (
                      <div
                        key={item.id}
                        className={`rounded-lg border p-3 text-xs flex items-center justify-between gap-2 ${
                          item.status === "completed"
                            ? "border-emerald-200 bg-emerald-50"
                            : item.status === "in_progress"
                            ? "border-primary/30 bg-primary/5"
                            : "border-white/5 bg-secondary/30"
                        }`}
                      >
                        <div className="space-y-0.5 truncate">
                          <div className="flex items-center gap-1.5">
                            <Badge
                              variant={item.task_type === "project" ? "default" : "secondary"}
                              className="text-[9px] py-0 px-1 uppercase"
                            >
                              {item.task_type}
                            </Badge>
                            <span className="font-semibold text-foreground truncate">
                              {item.title}
                            </span>
                          </div>
                          <p className="text-[11px] text-muted-foreground font-mono">
                            {item.estimated_hours} hrs • Diff {item.difficulty}/5
                          </p>
                        </div>

                        {item.status === "completed" ? (
                          <CheckCircle2 className="h-4 w-4 text-emerald-400 shrink-0" />
                        ) : (
                          <Badge variant="outline" className="text-[9px] shrink-0">
                            {item.status}
                          </Badge>
                        )}
                      </div>
                    ))}
                  </div>
                </CardContent>
              </Card>
            </div>
          );
        })}
      </div>
    </div>
  );
}
