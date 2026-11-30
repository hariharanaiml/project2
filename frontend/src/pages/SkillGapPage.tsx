import { useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import {
  AlertCircle,
  ArrowLeft,
  ArrowRight,
  Bot,
  CheckCircle2,
  Layers,
  ShieldAlert,
  TrendingUp,
} from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Progress } from "@/components/ui/progress";
import { fetchCareerSkillGaps } from "@/lib/phase2Api";
import type { SkillGapAnalysisResponse } from "@/types/phase2";

export function SkillGapPage() {
  const { careerId } = useParams<{ careerId: string }>();
  const navigate = useNavigate();

  const [data, setData] = useState<SkillGapAnalysisResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!careerId) return;

    let isMounted = true;
    setLoading(true);

    fetchCareerSkillGaps(careerId)
      .then((res) => {
        if (isMounted) {
          setData(res);
          setError(null);
        }
      })
      .catch((err) => {
        if (isMounted) {
          setError(err instanceof Error ? err.message : "Failed to load skill gap analysis");
        }
      })
      .finally(() => {
        if (isMounted) setLoading(false);
      });

    return () => {
      isMounted = false;
    };
  }, [careerId]);

  if (loading) {
    return (
      <div className="space-y-6 animate-pulse py-8">
        <div className="h-40 rounded-2xl bg-navy-900/40" />
        <div className="h-64 rounded-xl bg-navy-900/40" />
        <div className="h-64 rounded-xl bg-navy-900/40" />
      </div>
    );
  }

  if (error || !data) {
    return (
      <div className="max-w-2xl mx-auto py-12 text-center">
        <div className="rounded-xl border border-destructive/20 bg-destructive/10 p-8 text-destructive space-y-3">
          <AlertCircle className="mx-auto h-10 w-10" />
          <h2 className="text-lg font-bold">Skill Gap Analysis Unavailable</h2>
          <p className="text-sm">{error || "Could not retrieve skill gap data."}</p>
          <Button variant="outline" size="sm" onClick={() => navigate("/careers")} className="mt-4">
            Back to Careers
          </Button>
        </div>
      </div>
    );
  }

  return (
    <div className="space-y-8">
      {/* Top Navigation */}
      <div>
        <Button
          variant="ghost"
          size="sm"
          onClick={() => navigate("/careers")}
          className="gap-1.5 text-xs text-muted-foreground hover:text-foreground"
        >
          <ArrowLeft className="h-3.5 w-3.5" />
          Back to Career Catalogue
        </Button>
      </div>

      {/* Hero Overview */}
      <section className="relative overflow-hidden rounded-2xl border border-white/5 bg-gradient-to-br from-primary/15 via-navy-800/40 to-transparent p-6 sm:p-8">
        <div className="flex flex-col gap-6 sm:flex-row sm:items-start sm:justify-between">
          <div className="space-y-2">
            <div className="flex items-center gap-2">
              <Badge variant="outline">{data.career_category}</Badge>
              <Badge variant="secondary">
                {data.evidence_coverage_pct.toFixed(0)}% Evidence Coverage
              </Badge>
            </div>
            <h1 className="font-display text-2xl font-bold tracking-tight sm:text-3xl text-foreground">
              {data.career_title} — Skill Gap Analysis
            </h1>
            <p className="max-w-3xl text-xs sm:text-sm text-muted-foreground leading-relaxed">
              Comparison between your current demonstrated proficiency and target hiring benchmarks.
              Gaps are weighted by skill importance.
            </p>
          </div>

          <div className="flex flex-wrap gap-2.5 sm:flex-col">
            <Link to={`/careers/${data.career_role_id}/assessment`}>
              <Button size="sm" className="w-full gap-1.5 text-xs shadow-glow">
                Take Career Assessment
                <ArrowRight className="h-3.5 w-3.5" />
              </Button>
            </Link>
            <Link to={`/careers/${data.career_role_id}`}>
              <Button variant="outline" size="sm" className="w-full text-xs">
                Role Details
              </Button>
            </Link>
          </div>
        </div>

        {/* Metric Badges */}
        <div className="grid gap-4 sm:grid-cols-3 mt-6 pt-6 border-t border-white/5">
          <div className="rounded-xl border border-white/5 bg-navy-950/60 p-4">
            <p className="text-xs text-muted-foreground">Readiness Alignment</p>
            <p className="text-2xl font-bold text-foreground mt-1">
              {data.readiness_alignment_pct.toFixed(1)}%
            </p>
            <Progress value={data.readiness_alignment_pct} className="h-1.5 mt-2" />
          </div>

          <div className="rounded-xl border border-white/5 bg-navy-950/60 p-4">
            <p className="text-xs text-muted-foreground">Weighted Skill Gap</p>
            <p className="text-2xl font-bold text-foreground mt-1">
              {data.overall_gap_score.toFixed(1)}%
            </p>
            <p className="text-[11px] text-muted-foreground mt-2">
              Distance to full target competency
            </p>
          </div>

          <div className="rounded-xl border border-white/5 bg-navy-950/60 p-4">
            <p className="text-xs text-muted-foreground">Priority Focus Areas</p>
            <p className="text-2xl font-bold text-amber-400 mt-1">
              {data.priority_skills.length}
            </p>
            <p className="text-[11px] text-muted-foreground mt-2">
              Critical & high-weight skills with gaps
            </p>
          </div>
        </div>
      </section>

      {/* AI / Intelligence Insights */}
      {data.insights && (
        <Card className="border-primary/20 bg-primary/5">
          <CardHeader>
            <div className="flex items-center justify-between">
              <CardTitle className="flex items-center gap-2 text-base font-semibold text-foreground">
                <Bot className="h-4 w-4 text-primary" />
                Strategic Gap Insights
              </CardTitle>
              <Badge variant="outline" className="text-[10px]">
                {data.insights.source === "llm" ? "AI Mentor" : "Deterministic Engine"}
              </Badge>
            </div>
            <CardDescription className="text-xs text-muted-foreground">
              Actionable guidance for prioritizing your study and portfolio work.
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-3 text-xs sm:text-sm">
            <p className="text-foreground/90 leading-relaxed">{data.insights.summary}</p>

            <div className="rounded-lg border border-primary/20 bg-primary/10 p-3 text-xs text-foreground">
              <span className="font-semibold text-primary mr-1">Beginner-Friendly Guidance:</span>
              {data.insights.beginner_explanation}
            </div>

            {data.insights.priority_focus_areas.length > 0 && (
              <div className="flex flex-wrap items-center gap-2 pt-1 text-xs text-muted-foreground">
                <span className="font-semibold text-foreground">Top Focus Skills:</span>
                {data.insights.priority_focus_areas.map((p, idx) => (
                  <Badge key={idx} variant="secondary" className="text-xs">
                    {p}
                  </Badge>
                ))}
              </div>
            )}
          </CardContent>
        </Card>
      )}

      {/* Comprehensive Skill Comparison Table / List */}
      <Card className="border-white/5 bg-navy-900/60">
        <CardHeader>
          <div className="flex items-center justify-between">
            <CardTitle className="flex items-center gap-2 text-base font-semibold">
              <Layers className="h-4 w-4 text-primary" />
              Detailed Skill Comparison Matrix
            </CardTitle>
            <Badge variant="outline" className="text-xs">
              {data.skills.length} Evaluated Skills
            </Badge>
          </div>
          <CardDescription>
            Formula: Gap = max(0, Required Proficiency - Current Proficiency). Missing evidence is
            marked Unknown rather than assumed zero.
          </CardDescription>
        </CardHeader>

        <CardContent>
          <div className="divide-y divide-white/5">
            {data.skills.map((skill) => {
              const currentProf = skill.current_proficiency;
              const reqProf = skill.required_proficiency;
              const hasCurrent = currentProf !== null;
              const isMet = skill.status === "met";
              const isUnknown = skill.status === "unknown";

              return (
                <div key={skill.skill_id} className="py-4 space-y-2">
                  <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-2">
                    <div className="space-y-0.5">
                      <div className="flex items-center gap-2">
                        <span className="font-semibold text-sm text-foreground">
                          {skill.skill_name}
                        </span>
                        <Badge variant="outline" className="text-[10px]">
                          {skill.skill_category}
                        </Badge>
                        <Badge
                          variant={skill.importance_label === "Critical" ? "default" : "secondary"}
                          className="text-[10px]"
                        >
                          {skill.importance_label}
                        </Badge>
                      </div>

                      <div className="flex items-center gap-3 text-xs text-muted-foreground">
                        <span>
                          Target: <strong className="text-foreground">{reqProf}/5</strong> ({skill.required_proficiency_label})
                        </span>
                        <span>•</span>
                        <span>
                          Current:{" "}
                          {hasCurrent ? (
                            <strong className="text-foreground">
                              {currentProf?.toFixed(1)}/5 ({skill.current_proficiency_label})
                            </strong>
                          ) : (
                            <span className="italic text-amber-400">Unknown (No Evidence)</span>
                          )}
                        </span>
                      </div>
                    </div>

                    <div className="flex items-center gap-2 self-start sm:self-center">
                      {isMet ? (
                        <Badge variant="success" className="text-xs gap-1">
                          <CheckCircle2 className="h-3 w-3" />
                          Target Met
                        </Badge>
                      ) : isUnknown ? (
                        <Badge variant="warning" className="text-xs gap-1">
                          <ShieldAlert className="h-3 w-3" />
                          Unassessed
                        </Badge>
                      ) : (
                        <Badge variant="destructive" className="text-xs gap-1">
                          <TrendingUp className="h-3 w-3" />
                          Gap: {skill.gap.toFixed(1)}
                        </Badge>
                      )}

                      <Badge variant="outline" className="text-[10px]">
                        {skill.evidence_source}
                      </Badge>
                    </div>
                  </div>

                  {/* Comparative Proficiency Bar */}
                  <div className="space-y-1 pt-1">
                    <div className="relative h-2 w-full overflow-hidden rounded-full bg-secondary/80">
                      {/* Required marker */}
                      <div
                        className="absolute top-0 bottom-0 bg-primary/40"
                        style={{ width: `${(reqProf / 5.0) * 100}%` }}
                      />
                      {/* Current level */}
                      {hasCurrent && (
                        <div
                          className={`absolute top-0 bottom-0 ${
                            isMet ? "bg-emerald-500" : "bg-primary"
                          }`}
                          style={{ width: `${((currentProf ?? 0) / 5.0) * 100}%` }}
                        />
                      )}
                    </div>
                    <div className="flex justify-between text-[10px] text-muted-foreground font-mono">
                      <span>1 (Beginner)</span>
                      <span>3 (Intermediate)</span>
                      <span>5 (Expert)</span>
                    </div>
                  </div>
                </div>
              );
            })}
          </div>
        </CardContent>
      </Card>
    </div>
  );
}
