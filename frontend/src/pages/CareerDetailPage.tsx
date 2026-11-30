import { useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import {
  ArrowLeft,
  ArrowRight,
  Briefcase,
  CheckCircle2,
  FolderKanban,
  GraduationCap,
  Layers,
  Sparkles,
  Wrench,
} from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { SkillComparisonBar } from "@/components/skills/SkillComparisonBar";
import { fetchCareerDetail, fetchCareerSkillGaps, fetchMyCareerMatches } from "@/lib/phase2Api";
import type { CareerMatchItem, CareerRoleDetail, SkillGapAnalysisResponse } from "@/types/phase2";

export function CareerDetailPage() {
  const { careerId } = useParams<{ careerId: string }>();
  const navigate = useNavigate();

  const [career, setCareer] = useState<CareerRoleDetail | null>(null);
  const [skillGaps, setSkillGaps] = useState<SkillGapAnalysisResponse | null>(null);
  const [careerMatch, setCareerMatch] = useState<CareerMatchItem | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!careerId) return;

    let isMounted = true;
    setLoading(true);

    setSkillGaps(null);
    setCareerMatch(null);
    fetchCareerDetail(careerId)
      .then((data) => {
        if (isMounted) {
          setCareer(data);
          setError(null);
        }
      })
      .catch((err) => {
        if (isMounted) {
          setError(err instanceof Error ? err.message : "Failed to load career details");
        }
      })
      .finally(() => {
        if (isMounted) setLoading(false);
      });

    fetchCareerSkillGaps(careerId)
      .then((data) => {
        if (isMounted) setSkillGaps(data);
      })
      .catch(() => {
        if (isMounted) setSkillGaps(null);
      });

    fetchMyCareerMatches()
      .then((data) => {
        if (isMounted) {
          setCareerMatch(data.matches.find((match) => match.career_role_id === careerId) ?? null);
        }
      })
      .catch(() => {
        if (isMounted) setCareerMatch(null);
      });

    return () => {
      isMounted = false;
    };
  }, [careerId]);

  if (loading) {
    return (
      <div className="space-y-6 animate-pulse">
        <div className="h-8 w-48 rounded bg-white/10" />
        <div className="h-40 rounded-xl bg-navy-900/40" />
        <div className="grid gap-6 md:grid-cols-2">
          <div className="h-64 rounded-xl bg-navy-900/40" />
          <div className="h-64 rounded-xl bg-navy-900/40" />
        </div>
      </div>
    );
  }

  if (error || !career) {
    return (
      <div className="rounded-xl border border-destructive/20 bg-destructive/10 p-8 text-center text-destructive">
        <p className="font-semibold text-lg">Career role not found</p>
        <p className="mt-1 text-sm">{error || "The requested career does not exist."}</p>
        <Button variant="outline" size="sm" onClick={() => navigate("/careers")} className="mt-4 gap-1.5">
          <ArrowLeft className="h-4 w-4" />
          Back to Careers
        </Button>
      </div>
    );
  }

  return (
    <div className="space-y-8">
      {/* Back button */}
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

      {/* Hero Header */}
      <section className="relative overflow-hidden rounded-3xl border border-indigo-100 bg-gradient-to-br from-indigo-50 via-white to-sky-50 p-6 sm:p-8">
        <div className="flex flex-col gap-4 sm:flex-row sm:items-start sm:justify-between">
          <div className="space-y-2">
            <div className="flex items-center gap-2">
              <Badge variant="outline">{career.category}</Badge>
              {career.question_count > 0 && (
                <Badge variant="success" className="gap-1">
                  <CheckCircle2 className="h-3 w-3" />
                  {career.question_count} question assessment
                </Badge>
              )}
              {skillGaps && <Badge variant="secondary" className="bg-white text-indigo-700">{typeof skillGaps.readiness_alignment_pct === "number" ? `${skillGaps.readiness_alignment_pct.toFixed(0)}% readiness alignment` : "Readiness alignment unavailable"}</Badge>}
            </div>
            <h1 className="font-display text-2xl font-bold tracking-tight sm:text-3xl text-foreground">
              {career.title}
            </h1>
            <p className="max-w-3xl text-sm leading-relaxed text-muted-foreground sm:text-base">
              {career.description}
            </p>
          </div>

          <div className="flex flex-wrap gap-2.5 sm:flex-col">
            <Link to={`/careers/${career.id}/skill-gaps`}>
              <Button variant="outline" size="sm" className="w-full gap-1.5 text-xs">
                <Sparkles className="h-3.5 w-3.5 text-primary" />
                Compare My Skill Gaps
              </Button>
            </Link>

            {career.assessment_id && career.question_count > 0 ? (
              <Link to={`/careers/${career.id}/assessment`}>
                <Button size="sm" className="w-full gap-1.5 text-xs shadow-glow">
                  Start Assessment
                  <ArrowRight className="h-3.5 w-3.5" />
                </Button>
              </Link>
            ) : (
              <Button size="sm" disabled variant="outline" className="w-full text-xs">Assessment unavailable</Button>
            )}
          </div>
        </div>
      </section>

      {careerMatch && (
        <Card className="border-indigo-100 bg-indigo-50/60">
          <CardHeader className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
            <div>
              <CardTitle className="flex items-center gap-2 text-base"><Sparkles className="size-4 text-primary" aria-hidden="true" /> Your career match context</CardTitle>
              <CardDescription className="mt-1">A skills-and-interests alignment signal, not an employment probability.</CardDescription>
            </div>
            <div className="flex items-center gap-2">
              <Badge variant="outline">{careerMatch.confidence_level} confidence</Badge>
              <Badge variant="secondary" className="bg-white text-indigo-700">{careerMatch.match_score.toFixed(1)}% match</Badge>
            </div>
          </CardHeader>
          <CardContent className="space-y-3">
            <p className="text-sm leading-6 text-slate-700">{careerMatch.explanation}</p>
            {careerMatch.ai_insight && careerMatch.ai_insight !== careerMatch.explanation && <p className="text-sm leading-6 text-muted-foreground">{careerMatch.ai_insight}</p>}
            <p className="text-xs text-muted-foreground">Evidence coverage: {careerMatch.evidence_coverage_pct.toFixed(0)}%</p>
          </CardContent>
        </Card>
      )}

      {/* Main Grid: Required Skills & Responsibilities */}
      <div className="grid gap-6 lg:grid-cols-3">
        {/* Required Skills Column (2 cols) */}
        <div className="space-y-6 lg:col-span-2">
          <Card className="border-white/5 bg-navy-900/60">
            <CardHeader>
              <div className="flex items-center justify-between">
                <CardTitle className="flex items-center gap-2 text-base font-semibold">
                  <Layers className="h-4 w-4 text-primary" />
                  Required Technical Skills & Proficiency
                </CardTitle>
                <Badge variant="outline" className="text-xs">
                  {career.required_skills.length} Skills
                </Badge>
              </div>
              <CardDescription>
                Proficiency scale: 1 (Beginner) to 5 (Expert) with importance weighting.
              </CardDescription>
            </CardHeader>
            <CardContent>
              <div className="mb-4 flex flex-wrap items-center gap-x-5 gap-y-2 text-[11px] text-muted-foreground">
                <span className="inline-flex items-center gap-1.5"><span className="size-2 rounded-full bg-primary" aria-hidden="true" /> Current proficiency</span>
                <span className="inline-flex items-center gap-1.5"><span className="h-3 w-0.5 rounded bg-amber-500" aria-hidden="true" /> Role target</span>
                <span>Self-reported evidence is not treated as verified.</span>
              </div>
              <div className="divide-y divide-white/5">
                {career.required_skills.map((skill) => {
                  const gap = skillGaps?.skills?.find((item) => item.skill_id === skill.skill_id);
                  const status = gap?.status === "met" ? "met" : gap?.status === "needs_improvement" ? "gap" : "unknown";
                  return (
                    <div key={skill.skill_id} className="grid gap-3 py-4 sm:grid-cols-[minmax(0,1fr)_minmax(12rem,0.9fr)_auto] sm:items-center">
                      <div className="min-w-0">
                        <div className="flex flex-wrap items-center gap-2">
                          <span className="font-medium text-sm text-foreground">{skill.skill_name}</span>
                          <Badge variant="secondary" className="text-[10px] py-0 px-1.5">{skill.skill_category}</Badge>
                        </div>
                        <p className="mt-1 text-xs text-muted-foreground">Target: <span className="font-medium text-foreground">{skill.required_proficiency}/5</span> · {skill.required_proficiency_label}</p>
                      </div>
                      <SkillComparisonBar
                        label={skill.skill_name}
                        current={gap?.current_proficiency ?? null}
                        target={skill.required_proficiency}
                        currentLabel={gap?.current_proficiency_label ?? "No evidence"}
                        targetLabel={skill.required_proficiency_label}
                        status={status}
                      />
                      <div className="flex items-center gap-2 sm:justify-end">
                        {gap && <Badge variant={gap.is_verified ? "success" : "warning"} className="text-[10px]">{gap.is_verified ? "Verified" : gap.evidence_source === "self_reported" ? "Self-reported" : "Unverified"}</Badge>}
                        <Badge variant={skill.importance_label === "Critical" ? "default" : "outline"} className="text-[11px]">{skill.importance_label}</Badge>
                      </div>
                    </div>
                  );
                })}
              </div>
              {!skillGaps && <p className="mt-4 rounded-xl bg-secondary/60 px-4 py-3 text-xs leading-5 text-muted-foreground">Current skill coverage is unavailable. Complete an assessment to compare your evidence with this role&apos;s requirements.</p>}
            </CardContent>
          </Card>

          {/* Example Projects */}
          {career.example_projects.length > 0 && (
            <Card className="border-white/5 bg-navy-900/60">
              <CardHeader>
                <CardTitle className="flex items-center gap-2 text-base font-semibold">
                  <FolderKanban className="h-4 w-4 text-primary" />
                  Real-World Portfolio Projects
                </CardTitle>
                <CardDescription>
                  Demonstrates applied competency for interviews and hiring benchmarks.
                </CardDescription>
              </CardHeader>
              <CardContent className="space-y-4">
                {career.example_projects.map((proj, idx) => (
                  <div key={idx} className="rounded-lg border border-white/5 bg-secondary/30 p-4 space-y-2">
                    <h4 className="font-semibold text-sm text-foreground">{proj.title}</h4>
                    <p className="text-xs text-muted-foreground leading-relaxed">{proj.description}</p>
                    <div className="flex flex-wrap gap-1.5 pt-1">
                      {proj.skills.map((s, sIdx) => (
                        <span
                          key={sIdx}
                          className="rounded bg-primary/10 px-2 py-0.5 text-[10px] font-medium text-primary"
                        >
                          {s}
                        </span>
                      ))}
                    </div>
                  </div>
                ))}
              </CardContent>
            </Card>
          )}
        </div>

        {/* Sidebar info: Responsibilities & Tools */}
        <div className="space-y-6">
          {/* Key Responsibilities */}
          <Card className="border-white/5 bg-navy-900/60">
            <CardHeader>
              <CardTitle className="flex items-center gap-2 text-base font-semibold">
                <Briefcase className="h-4 w-4 text-primary" />
                Key Responsibilities
              </CardTitle>
            </CardHeader>
            <CardContent>
              <ul className="space-y-2.5 text-xs text-muted-foreground leading-relaxed">
                {career.responsibilities.map((resp, idx) => (
                  <li key={idx} className="flex items-start gap-2">
                    <span className="mt-1 h-1.5 w-1.5 rounded-full bg-primary shrink-0" />
                    <span>{resp}</span>
                  </li>
                ))}
              </ul>
            </CardContent>
          </Card>

          {/* Recommended Beginner Knowledge */}
          {career.recommended_beginner_knowledge.length > 0 && (
            <Card className="border-white/5 bg-navy-900/60">
              <CardHeader>
                <CardTitle className="flex items-center gap-2 text-base font-semibold">
                  <GraduationCap className="h-4 w-4 text-primary" />
                  Foundational Prerequisites
                </CardTitle>
              </CardHeader>
              <CardContent>
                <ul className="space-y-2 text-xs text-muted-foreground">
                  {career.recommended_beginner_knowledge.map((item, idx) => (
                    <li key={idx} className="flex items-start gap-2">
                      <span className="mt-1 h-1.5 w-1.5 rounded-full bg-secondary-foreground/60 shrink-0" />
                      <span>{item}</span>
                    </li>
                  ))}
                </ul>
              </CardContent>
            </Card>
          )}

          {/* Typical Tools */}
          {career.typical_tools.length > 0 && (
            <Card className="border-white/5 bg-navy-900/60">
              <CardHeader>
                <CardTitle className="flex items-center gap-2 text-base font-semibold">
                  <Wrench className="h-4 w-4 text-primary" />
                  Industry Tools & Stack
                </CardTitle>
              </CardHeader>
              <CardContent>
                <div className="flex flex-wrap gap-2">
                  {career.typical_tools.map((tool, idx) => (
                    <Badge key={idx} variant="secondary" className="text-xs font-mono">
                      {tool}
                    </Badge>
                  ))}
                </div>
              </CardContent>
            </Card>
          )}
        </div>
      </div>
    </div>
  );
}
