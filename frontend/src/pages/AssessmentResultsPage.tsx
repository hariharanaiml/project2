import { useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import {
  AlertCircle,
  ArrowRight,
  Bot,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Compass,
  Layers,
  Sparkles,
  TrendingUp,
  XCircle,
} from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Progress } from "@/components/ui/progress";
import { fetchAssessmentAttemptResult } from "@/lib/phase2Api";
import type { AssessmentAttemptResult } from "@/types/phase2";

export function AssessmentResultsPage() {
  const { attemptId } = useParams<{ attemptId: string }>();
  const navigate = useNavigate();

  const [result, setResult] = useState<AssessmentAttemptResult | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [expandedQuestions, setExpandedQuestions] = useState<Record<string, boolean>>({});

  useEffect(() => {
    if (!attemptId) return;

    let isMounted = true;
    setLoading(true);

    fetchAssessmentAttemptResult(attemptId)
      .then((data) => {
        if (isMounted) {
          setResult(data);
          setError(null);
        }
      })
      .catch((err) => {
        if (isMounted) {
          setError(err instanceof Error ? err.message : "Failed to load assessment results");
        }
      })
      .finally(() => {
        if (isMounted) setLoading(false);
      });

    return () => {
      isMounted = false;
    };
  }, [attemptId]);

  const toggleQuestionExpand = (id: string) => {
    setExpandedQuestions((prev) => ({
      ...prev,
      [id]: !prev[id],
    }));
  };

  if (loading) {
    return (
      <div className="max-w-4xl mx-auto space-y-6 animate-pulse py-8">
        <div className="h-40 rounded-2xl bg-navy-900/40" />
        <div className="grid gap-6 md:grid-cols-2">
          <div className="h-64 rounded-xl bg-navy-900/40" />
          <div className="h-64 rounded-xl bg-navy-900/40" />
        </div>
      </div>
    );
  }

  if (error || !result) {
    return (
      <div className="max-w-2xl mx-auto py-12 text-center">
        <div className="rounded-xl border border-destructive/20 bg-destructive/10 p-8 text-destructive space-y-3">
          <AlertCircle className="mx-auto h-10 w-10" />
          <h2 className="text-lg font-bold">Results Unavailable</h2>
          <p className="text-sm">{error || "Could not retrieve assessment attempt."}</p>
          <Button variant="outline" size="sm" onClick={() => navigate("/careers")} className="mt-4">
            Back to Careers
          </Button>
        </div>
      </div>
    );
  }

  const scorePct = result.score_percentage;
  const isPassing = scorePct !== null && scorePct >= 65;

  return (
    <div className="max-w-4xl mx-auto space-y-8 py-4">
      {/* Hero Score Banner */}
      <section className="relative overflow-hidden rounded-2xl border border-white/5 bg-gradient-to-br from-primary/15 via-navy-800/40 to-transparent p-6 sm:p-8">
        <div className="flex flex-col gap-6 sm:flex-row sm:items-center sm:justify-between">
          <div className="space-y-2">
            <div className="flex items-center gap-2">
              <Badge variant="outline">{result.career_title}</Badge>
              <Badge variant={scorePct === null ? "secondary" : isPassing ? "success" : "warning"}>
                {scorePct === null ? "Score pending" : isPassing ? "Benchmark Achieved" : "Development Recommended"}
              </Badge>
            </div>
            <h1 className="font-display text-2xl font-bold tracking-tight sm:text-3xl text-foreground">
              Assessment Results
            </h1>
            <p className="text-xs sm:text-sm text-muted-foreground">
              {result.submitted_at ? `Completed on ${new Date(result.submitted_at).toLocaleDateString()}.` : "Completion date unavailable."}
              {" "}Your assessment evidence is reflected in your skill profile.
            </p>
          </div>

          <div className="flex flex-col items-center justify-center rounded-2xl border border-white/10 bg-navy-950/60 p-6 min-w-[160px] text-center shadow-glow-sm">
              <span className="text-3xl sm:text-4xl font-extrabold text-foreground">
              {scorePct === null ? "—" : `${scorePct.toFixed(0)}%`}
            </span>
            <span className="text-xs text-muted-foreground mt-1">
              {result.correct_count === null ? `${result.total_questions} questions assessed` : `${result.correct_count} of ${result.total_questions} correct`}
            </span>
          </div>
        </div>

        {/* Quick action buttons */}
        <div className="flex flex-wrap gap-3 mt-6 pt-4 border-t border-white/5">
          <Link to={`/careers/${result.career_role_id}/skill-gaps`}>
            <Button size="sm" className="gap-1.5 text-xs shadow-glow">
              <Sparkles className="h-3.5 w-3.5" />
              View Updated Skill Gaps
              <ArrowRight className="h-3.5 w-3.5" />
            </Button>
          </Link>
          <Link to="/skills">
            <Button variant="secondary" size="sm" className="gap-1.5 text-xs">
              <Layers className="h-3.5 w-3.5" />
              My Skills Profile
            </Button>
          </Link>
          <Link to="/careers">
            <Button variant="outline" size="sm" className="gap-1.5 text-xs">
              <Compass className="h-3.5 w-3.5" />
              Explore More Careers
            </Button>
          </Link>
        </div>
      </section>

      {/* AI Insights Card */}
      {result.insights && (
        <Card className="border-primary/20 bg-primary/5">
          <CardHeader>
            <div className="flex items-center justify-between">
              <CardTitle className="flex items-center gap-2 text-base font-semibold text-foreground">
                <Bot className="h-4 w-4 text-primary" />
                Intelligent Assessment Summary
              </CardTitle>
              <Badge variant="outline" className="text-[10px]">
                {result.insights.source === "llm" ? "AI Generated" : "Deterministic Engine"}
              </Badge>
            </div>
            <CardDescription className="text-xs text-muted-foreground">
              Synthesized from your individual question answers and difficulty weights.
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-4">
            <p className="text-xs sm:text-sm text-foreground/90 leading-relaxed">
              {result.insights.summary}
            </p>

            <div className="grid gap-3 sm:grid-cols-2 pt-2">
              <div className="rounded-lg border border-white/5 bg-secondary/30 p-3 space-y-1">
                <p className="text-[11px] font-semibold text-emerald-400 flex items-center gap-1.5">
                  <CheckCircle2 className="h-3.5 w-3.5" />
                  Demonstrated Strengths
                </p>
                <p className="text-xs text-muted-foreground">
                  {result.insights.strongest_areas.length > 0
                    ? result.insights.strongest_areas.join(", ")
                    : "Baseline demonstrated across tested competencies."}
                </p>
              </div>

              <div className="rounded-lg border border-white/5 bg-secondary/30 p-3 space-y-1">
                <p className="text-[11px] font-semibold text-amber-400 flex items-center gap-1.5">
                  <TrendingUp className="h-3.5 w-3.5" />
                  Priority Improvement Areas
                </p>
                <p className="text-xs text-muted-foreground">
                  {result.insights.weakest_areas.length > 0
                    ? result.insights.weakest_areas.join(", ")
                    : "No critical weaknesses identified in this assessment."}
                </p>
              </div>
            </div>

            <div className="rounded-lg border border-primary/20 bg-primary/10 p-3 text-xs text-foreground">
              <span className="font-semibold text-primary mr-1">Recommended Next Step:</span>
              {result.insights.recommended_next_step}
            </div>
          </CardContent>
        </Card>
      )}

      {/* Assessed Skills Breakdown Grid */}
      <Card className="border-white/5 bg-navy-900/60">
        <CardHeader>
          <div className="flex items-center justify-between">
            <CardTitle className="flex items-center gap-2 text-base font-semibold">
              <Layers className="h-4 w-4 text-primary" />
              Skill Proficiency Breakdown
            </CardTitle>
            <Badge variant="outline" className="text-xs">
              Verified Evidence
            </Badge>
          </div>
          <CardDescription>
            Proficiency calculated deterministically on a 1.0 - 5.0 scale based on difficulty-weighted accuracy.
          </CardDescription>
        </CardHeader>
        <CardContent>
          <div className="grid gap-4 sm:grid-cols-2">
            {result.skill_breakdown.map((b) => (
              <div
                key={b.skill_id}
                className="rounded-xl border border-white/5 bg-secondary/30 p-4 space-y-3"
              >
                <div className="flex items-center justify-between">
                  <span className="font-medium text-sm text-foreground">{b.skill_name}</span>
                  <Badge
                    variant={b.calculated_proficiency >= 3.0 ? "default" : "secondary"}
                    className="text-xs"
                  >
                    Level {b.calculated_proficiency.toFixed(1)} ({b.proficiency_label})
                  </Badge>
                </div>

                <div className="space-y-1.5">
                  <div className="flex justify-between text-xs text-muted-foreground">
                    <span>
                      {b.correct_count} of {b.total_count} questions correct
                    </span>
                    <span className="font-mono">{b.accuracy_pct.toFixed(0)}% accuracy</span>
                  </div>
                  <Progress value={(b.calculated_proficiency / 5.0) * 100} className="h-1.5" />
                </div>
              </div>
            ))}
          </div>
        </CardContent>
      </Card>

      {/* Detailed Question Review Accordion */}
      <Card className="border-white/5 bg-navy-900/60">
        <CardHeader>
          <CardTitle className="text-base font-semibold">Question-by-Question Review</CardTitle>
          <CardDescription>
            Inspect your answers against verified explanations and industry best practices.
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-3">
          {result.answers.map((ans, idx) => {
            const isExpanded = expandedQuestions[ans.question_id] ?? false;

            return (
              <div
                key={ans.question_id}
                className={`rounded-xl border transition-colors ${
                  ans.is_correct
                    ? "border-emerald-500/20 bg-emerald-950/10"
                    : "border-rose-500/20 bg-rose-950/10"
                }`}
              >
                <div
                  role="button"
                  tabIndex={0}
                  aria-expanded={isExpanded}
                  aria-controls={`assessment-answer-${ans.question_id}`}
                  aria-label={`Question ${idx + 1}, ${ans.is_correct ? "correct" : "incorrect"}`}
                  onClick={() => toggleQuestionExpand(ans.question_id)}
                  onKeyDown={(event) => {
                    if (event.key === "Enter" || event.key === " ") {
                      event.preventDefault();
                      toggleQuestionExpand(ans.question_id);
                    }
                  }}
                  className="p-4 cursor-pointer flex items-center justify-between gap-4 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                >
                  <div className="flex items-center gap-3">
                    {ans.is_correct ? (
                      <CheckCircle2 className="h-5 w-5 text-emerald-400 shrink-0" />
                    ) : (
                      <XCircle className="h-5 w-5 text-rose-400 shrink-0" />
                    )}
                    <div>
                      <p className="text-xs sm:text-sm font-medium text-foreground">
                        Q{idx + 1}: {ans.prompt}
                      </p>
                      <p className="text-[11px] text-muted-foreground mt-0.5">
                        Competency: {ans.skill_name} • Difficulty: {ans.difficulty}/4
                      </p>
                    </div>
                  </div>

                  <div className="flex items-center gap-2 shrink-0">
                    <Badge variant={ans.is_correct ? "success" : "destructive"} className="text-[10px]">
                      {ans.is_correct ? "Correct" : "Incorrect"}
                    </Badge>
                    {isExpanded ? (
                      <ChevronUp className="h-4 w-4 text-muted-foreground" />
                    ) : (
                      <ChevronDown className="h-4 w-4 text-muted-foreground" />
                    )}
                  </div>
                </div>

                {isExpanded && (
                  <div id={`assessment-answer-${ans.question_id}`} className="p-4 pt-0 border-t border-white/5 space-y-3 mt-2">
                    <div className="space-y-1.5 pt-2">
                      {ans.options.map((opt, optIdx) => {
                        const isUserChoice = ans.selected_option_index === optIdx;
                        const isCorrectChoice = ans.correct_option_index === optIdx;

                        return (
                          <div
                            key={optIdx}
                            className={`p-2.5 rounded-lg text-xs flex items-center justify-between gap-2 ${
                              isCorrectChoice
                                ? "bg-emerald-500/15 border border-emerald-500/30 text-emerald-200"
                                : isUserChoice
                                ? "bg-rose-500/15 border border-rose-500/30 text-rose-200"
                                : "bg-secondary/20 text-muted-foreground"
                            }`}
                          >
                            <span>
                              {String.fromCharCode(65 + optIdx)}. {opt}
                            </span>
                            {isCorrectChoice && (
                              <span className="text-[10px] font-semibold uppercase text-emerald-400">
                                Correct Answer
                              </span>
                            )}
                            {isUserChoice && !isCorrectChoice && (
                              <span className="text-[10px] font-semibold uppercase text-rose-400">
                                Your Selection
                              </span>
                            )}
                          </div>
                        );
                      })}
                    </div>

                    <div className="rounded-lg bg-secondary/40 p-3 text-xs space-y-1">
                      <p className="font-semibold text-foreground">Explanation:</p>
                      <p className="text-muted-foreground leading-relaxed">{ans.explanation}</p>
                    </div>
                  </div>
                )}
              </div>
            );
          })}
        </CardContent>
      </Card>
    </div>
  );
}
