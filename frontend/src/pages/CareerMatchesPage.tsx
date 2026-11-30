import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import {
  ArrowRight,
  Bot,
  CheckCircle2,
  Compass,
  Info,
  Layers,
  Sparkles,
  TrendingUp,
} from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardFooter, CardHeader, CardTitle } from "@/components/ui/card";
import { Progress } from "@/components/ui/progress";
import { fetchMyCareerMatches } from "@/lib/phase2Api";
import type { CareerMatchesResponse } from "@/types/phase2";

export function CareerMatchesPage() {
  const [data, setData] = useState<CareerMatchesResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let isMounted = true;
    setLoading(true);

    fetchMyCareerMatches()
      .then((res) => {
        if (isMounted) {
          setData(res);
          setError(null);
        }
      })
      .catch((err) => {
        if (isMounted) {
          setError(err instanceof Error ? err.message : "Failed to load career matches");
        }
      })
      .finally(() => {
        if (isMounted) setLoading(false);
      });

    return () => {
      isMounted = false;
    };
  }, []);

  return (
    <div className="space-y-8">
      {/* Header */}
      <div className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <div className="flex items-center gap-2">
            <Badge variant="default" className="gap-1">
              <Sparkles className="h-3 w-3" />
              Adaptive Match Engine
            </Badge>
            <Badge variant="outline">Deterministic Weighted Algorithm</Badge>
          </div>
          <h1 className="mt-2 font-display text-2xl font-bold tracking-tight sm:text-3xl text-foreground">
            Ranked Career Recommendations
          </h1>
          <p className="mt-1 text-sm text-muted-foreground sm:text-base">
            Benchmarked against your verified technical skills, self-reported baseline, and onboarding goals.
          </p>
        </div>

        <div className="flex gap-2">
          <Link to="/skills">
            <Button variant="outline" size="sm" className="gap-1.5 text-xs">
              <Layers className="h-4 w-4" />
              My Skills
            </Button>
          </Link>
          <Link to="/careers">
            <Button size="sm" className="gap-1.5 text-xs shadow-glow">
              <Compass className="h-4 w-4" />
              Explore All Careers
            </Button>
          </Link>
        </div>
      </div>

      {/* Transparent Disclaimer Alert */}
      <div className="rounded-xl border border-primary/20 bg-primary/10 p-4 text-xs text-foreground flex items-start gap-3">
        <Info className="h-4 w-4 text-primary shrink-0 mt-0.5" />
        <div className="space-y-1">
          <span className="font-semibold text-primary">Evidence-Based Matching Notice:</span>
          <p className="text-muted-foreground leading-relaxed">
            {data?.disclaimer ||
              "Match scores reflect your current skill evidence, declared interests, and career preference alignment—not employment probability."}
          </p>
        </div>
      </div>

      {/* Loading state */}
      {loading && (
        <div className="space-y-6">
          {[1, 2, 3].map((i) => (
            <Card key={i} className="animate-pulse border-white/5 bg-navy-900/40 h-56" />
          ))}
        </div>
      )}

      {/* Error state */}
      {!loading && error && (
        <div className="rounded-xl border border-destructive/20 bg-destructive/10 p-6 text-center text-destructive">
          <p className="font-semibold">Unable to calculate career recommendations</p>
          <p className="mt-1 text-sm">{error}</p>
          <Button variant="outline" size="sm" onClick={() => window.location.reload()} className="mt-4">
            Retry
          </Button>
        </div>
      )}

      {/* Matches List */}
      {!loading && !error && data && data.matches.length > 0 && (
        <div className="space-y-6">
          {data.matches.map((match, rank) => {
            const isTopMatch = rank === 0;

            return (
              <Card
                key={match.career_role_id}
                className={`border transition-all ${
                  isTopMatch
                    ? "border-primary/40 bg-gradient-to-r from-primary/10 via-navy-900/80 to-navy-900/60 shadow-glow-sm"
                    : "border-white/5 bg-navy-900/60"
                }`}
              >
                <CardHeader>
                  <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
                    <div>
                      <div className="flex items-center gap-2 mb-1.5">
                        <Badge variant={isTopMatch ? "default" : "outline"} className="text-xs">
                          Rank #{rank + 1}
                        </Badge>
                        <Badge variant="secondary" className="text-xs">
                          {match.category}
                        </Badge>
                        <Badge
                          variant={
                            match.confidence_level === "high"
                              ? "success"
                              : match.confidence_level === "moderate"
                              ? "secondary"
                              : "warning"
                          }
                          className="text-[10px]"
                        >
                          {match.confidence_level.toUpperCase()} Confidence ({match.evidence_coverage_pct.toFixed(0)}% Coverage)
                        </Badge>
                      </div>

                      <CardTitle className="font-display text-xl font-bold text-foreground">
                        {match.title}
                      </CardTitle>
                    </div>

                    <div className="flex items-baseline gap-2 rounded-xl bg-navy-950/60 border border-white/10 px-4 py-2 self-start">
                      <span className="text-2xl font-extrabold text-foreground">
                        {match.match_score.toFixed(1)}%
                      </span>
                      <span className="text-[11px] text-muted-foreground uppercase tracking-wide">
                        Match Score
                      </span>
                    </div>
                  </div>
                </CardHeader>

                <CardContent className="space-y-4">
                  {/* Score Breakdown Bars */}
                  <div className="grid gap-3 sm:grid-cols-3 rounded-lg border border-white/5 bg-secondary/20 p-3">
                    <div className="space-y-1">
                      <div className="flex justify-between text-xs">
                        <span className="text-muted-foreground">Skill Alignment (75%)</span>
                        <span className="font-semibold text-foreground">
                          {match.score_breakdown.skill_alignment_score.toFixed(1)}%
                        </span>
                      </div>
                      <Progress
                        value={match.score_breakdown.skill_alignment_score}
                        className="h-1.5"
                      />
                    </div>

                    <div className="space-y-1">
                      <div className="flex justify-between text-xs">
                        <span className="text-muted-foreground">Interest Match (15%)</span>
                        <span className="font-semibold text-foreground">
                          {match.score_breakdown.interest_alignment_score.toFixed(1)}%
                        </span>
                      </div>
                      <Progress
                        value={match.score_breakdown.interest_alignment_score}
                        className="h-1.5"
                      />
                    </div>

                    <div className="space-y-1">
                      <div className="flex justify-between text-xs">
                        <span className="text-muted-foreground">Career Goal Bonus (10%)</span>
                        <span className="font-semibold text-foreground">
                          {match.score_breakdown.preferred_career_bonus.toFixed(0)}%
                        </span>
                      </div>
                      <Progress
                        value={match.score_breakdown.preferred_career_bonus}
                        className="h-1.5"
                      />
                    </div>
                  </div>

                  {/* Skills Alignment Tags */}
                  <div className="grid gap-3 sm:grid-cols-2 text-xs">
                    {/* Matching Skills */}
                    <div className="space-y-1.5">
                      <p className="font-semibold text-emerald-400 flex items-center gap-1.5 text-[11px] uppercase tracking-wider">
                        <CheckCircle2 className="h-3.5 w-3.5" />
                        Aligned Skills ({match.matching_skills.length})
                      </p>
                      <div className="flex flex-wrap gap-1">
                        {match.matching_skills.length > 0 ? (
                          match.matching_skills.map((s, idx) => (
                            <span
                              key={idx}
                              className="rounded border border-emerald-500/20 bg-emerald-950/20 px-2 py-0.5 text-emerald-300 text-[11px]"
                            >
                              {s}
                            </span>
                          ))
                        ) : (
                          <span className="text-muted-foreground italic text-[11px]">
                            No fully aligned skills yet.
                          </span>
                        )}
                      </div>
                    </div>

                    {/* Missing / Weaker Skills */}
                    <div className="space-y-1.5">
                      <p className="font-semibold text-amber-400 flex items-center gap-1.5 text-[11px] uppercase tracking-wider">
                        <TrendingUp className="h-3.5 w-3.5" />
                        Target Improvement Areas ({match.missing_or_weak_skills.length})
                      </p>
                      <div className="flex flex-wrap gap-1">
                        {match.missing_or_weak_skills.length > 0 ? (
                          match.missing_or_weak_skills.map((s, idx) => (
                            <span
                              key={idx}
                              className="rounded border border-amber-500/20 bg-amber-950/20 px-2 py-0.5 text-amber-300 text-[11px]"
                            >
                              {s}
                            </span>
                          ))
                        ) : (
                          <span className="text-muted-foreground italic text-[11px]">
                            None identified in tested areas.
                          </span>
                        )}
                      </div>
                    </div>
                  </div>

                  {/* Explanation & AI Insight */}
                  <div className="rounded-lg border border-white/5 bg-secondary/30 p-3 space-y-1.5 text-xs">
                    <p className="text-muted-foreground leading-relaxed">
                      <span className="font-semibold text-foreground mr-1">Algorithm Rationale:</span>
                      {match.explanation}
                    </p>
                    {match.ai_insight && match.ai_insight !== match.explanation && (
                      <p className="text-primary/90 flex items-start gap-1.5 pt-1 border-t border-white/5">
                        <Bot className="h-3.5 w-3.5 shrink-0 mt-0.5 text-primary" />
                        <span>{match.ai_insight}</span>
                      </p>
                    )}
                  </div>
                </CardContent>

                <CardFooter className="flex items-center justify-between border-t border-white/5 pt-4">
                  <Link to={`/careers/${match.career_role_id}`}>
                    <Button variant="ghost" size="sm" className="text-xs">
                      Role Overview
                    </Button>
                  </Link>

                  <div className="flex gap-2">
                    <Link to={`/careers/${match.career_role_id}/skill-gaps`}>
                      <Button variant="outline" size="sm" className="text-xs gap-1">
                        Skill Gap Analysis
                        <ArrowRight className="h-3 w-3" />
                      </Button>
                    </Link>
                    <Link to={`/careers/${match.career_role_id}/assessment`}>
                      <Button size="sm" className="text-xs shadow-glow">
                        Take Assessment
                      </Button>
                    </Link>
                  </div>
                </CardFooter>
              </Card>
            );
          })}
        </div>
      )}
    </div>
  );
}
