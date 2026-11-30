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
import { fetchCareerDetail } from "@/lib/phase2Api";
import type { CareerRoleDetail } from "@/types/phase2";

export function CareerDetailPage() {
  const { careerId } = useParams<{ careerId: string }>();
  const navigate = useNavigate();

  const [career, setCareer] = useState<CareerRoleDetail | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!careerId) return;

    let isMounted = true;
    setLoading(true);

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
      <section className="relative overflow-hidden rounded-2xl border border-white/5 bg-gradient-to-br from-primary/15 via-navy-800/40 to-transparent p-6 sm:p-8">
        <div className="flex flex-col gap-4 sm:flex-row sm:items-start sm:justify-between">
          <div className="space-y-2">
            <div className="flex items-center gap-2">
              <Badge variant="outline">{career.category}</Badge>
              {career.question_count > 0 && (
                <Badge variant="success" className="gap-1">
                  <CheckCircle2 className="h-3 w-3" />
                  {career.question_count} Question Assessment
                </Badge>
              )}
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

            <Link to={`/careers/${career.id}/assessment`}>
              <Button size="sm" className="w-full gap-1.5 text-xs shadow-glow">
                Start Assessment
                <ArrowRight className="h-3.5 w-3.5" />
              </Button>
            </Link>
          </div>
        </div>
      </section>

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
              <div className="divide-y divide-white/5">
                {career.required_skills.map((skill) => (
                  <div key={skill.skill_id} className="py-3 flex items-center justify-between gap-4">
                    <div className="space-y-0.5">
                      <div className="flex items-center gap-2">
                        <span className="font-medium text-sm text-foreground">{skill.skill_name}</span>
                        <Badge variant="secondary" className="text-[10px] py-0 px-1.5">
                          {skill.skill_category}
                        </Badge>
                      </div>
                      <p className="text-xs text-muted-foreground">
                        Target Level: <span className="text-foreground font-medium">{skill.required_proficiency}/5</span> ({skill.required_proficiency_label})
                      </p>
                    </div>

                    <div className="text-right">
                      <Badge
                        variant={skill.importance_label === "Critical" ? "default" : "outline"}
                        className="text-[11px]"
                      >
                        {skill.importance_label}
                      </Badge>
                      <p className="text-[10px] text-muted-foreground mt-0.5">
                        Weight: {(skill.importance_weight * 100).toFixed(0)}%
                      </p>
                    </div>
                  </div>
                ))}
              </div>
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
