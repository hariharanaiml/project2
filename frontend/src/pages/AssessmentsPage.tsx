import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { ArrowRight, BookOpenCheck, CalendarDays, CheckCircle2, Clock3, Search } from "lucide-react";

import { PageHeader } from "@/components/layout/PageHeader";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { fetchCareers, fetchMyAssessmentAttempts } from "@/lib/phase2Api";
import type { AssessmentAttemptSummary, CareerRoleSummary } from "@/types/phase2";

export function AssessmentsPage() {
  const [careers, setCareers] = useState<CareerRoleSummary[]>([]);
  const [attempts, setAttempts] = useState<AssessmentAttemptSummary[]>([]);
  const [loadingCareers, setLoadingCareers] = useState(true);
  const [loadingAttempts, setLoadingAttempts] = useState(true);
  const [careerError, setCareerError] = useState<string | null>(null);
  const [attemptError, setAttemptError] = useState<string | null>(null);
  const [searchTerm, setSearchTerm] = useState("");

  useEffect(() => {
    let isMounted = true;
    fetchCareers()
      .then((data) => {
        if (isMounted) {
          setCareers(data);
          setCareerError(null);
        }
      })
      .catch((error: unknown) => {
        if (isMounted) setCareerError(error instanceof Error ? error.message : "Unable to load career assessments.");
      })
      .finally(() => {
        if (isMounted) setLoadingCareers(false);
      });
    fetchMyAssessmentAttempts()
      .then((data) => {
        if (isMounted) {
          setAttempts(data);
          setAttemptError(null);
        }
      })
      .catch((error: unknown) => {
        if (isMounted) setAttemptError(error instanceof Error ? error.message : "Unable to load completed assessments.");
      })
      .finally(() => {
        if (isMounted) setLoadingAttempts(false);
      });
    return () => {
      isMounted = false;
    };
  }, []);

  const assessmentCareers = useMemo(() => careers.filter((career) => career.has_assessment), [careers]);
  const filteredCareers = useMemo(() => {
    const query = searchTerm.trim().toLowerCase();
    if (!query) return assessmentCareers;
    return assessmentCareers.filter((career) =>
      [career.title, career.category, ...career.typical_tools, ...career.top_skills.map((skill) => skill.skill_name)]
        .some((value) => value.toLowerCase().includes(query)),
    );
  }, [assessmentCareers, searchTerm]);
  const completedAttempts = useMemo(() => attempts
    .filter((attempt) => attempt.status.toLowerCase() === "submitted")
    .sort((a, b) => new Date(b.submitted_at ?? b.started_at).getTime() - new Date(a.submitted_at ?? a.started_at).getTime()), [attempts]);

  return (
    <div className="flex flex-col gap-6">
      <PageHeader
        eyebrow={<Badge variant="secondary" className="gap-1.5"><BookOpenCheck className="size-3.5" aria-hidden="true" /> Skill assessments</Badge>}
        title="Assessments"
        description="Check your skills against real career requirements. Completed assessments add verified evidence to your profile and help refine your recommendations."
        actions={<Link to="/skills" className="inline-flex min-h-10 items-center gap-2 rounded-xl border border-border bg-white px-4 text-sm font-semibold text-foreground transition-colors hover:bg-secondary"><CheckCircle2 className="size-4 text-primary" aria-hidden="true" /> View skill profile</Link>}
      />

      <section aria-labelledby="available-assessments-heading" className="flex flex-col gap-4">
        <div className="flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
          <div>
            <h2 id="available-assessments-heading" className="text-lg font-semibold tracking-tight text-foreground">Available assessments</h2>
            <p className="mt-1 text-sm text-muted-foreground">Choose a career path to start a focused skills check.</p>
          </div>
          <div className="relative w-full sm:max-w-sm">
            <Search className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-muted-foreground" aria-hidden="true" />
            <Input aria-label="Search assessments" placeholder="Search roles, skills, or tools" value={searchTerm} onChange={(event) => setSearchTerm(event.target.value)} className="pl-9" />
          </div>
        </div>

        {loadingCareers ? (
          <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3" aria-label="Loading assessments" aria-busy="true">
            {[1, 2, 3].map((index) => <div key={index} className="h-56 animate-pulse rounded-2xl border border-border bg-white" />)}
          </div>
        ) : careerError ? (
          <div role="alert" className="rounded-2xl border border-destructive/20 bg-destructive/5 p-5 text-sm text-destructive">
            <p className="font-semibold">Assessment catalogue unavailable</p>
            <p className="mt-1">{careerError}</p>
          </div>
        ) : filteredCareers.length ? (
          <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
            {filteredCareers.map((career) => (
              <Card key={career.id} className="flex h-full flex-col transition-shadow hover:shadow-md">
                <CardHeader className="pb-3">
                  <div className="flex items-start justify-between gap-3">
                    <Badge variant="outline" className="max-w-[75%] truncate">{career.category}</Badge>
                    <Badge variant="success" className="shrink-0 gap-1"><CheckCircle2 className="size-3" aria-hidden="true" /> Ready</Badge>
                  </div>
                  <CardTitle className="pt-1 text-lg">{career.title}</CardTitle>
                  <CardDescription className="line-clamp-2 leading-5">{career.description}</CardDescription>
                </CardHeader>
                <CardContent className="flex flex-1 flex-col">
                  {career.top_skills.length > 0 && (
                    <div>
                      <p className="text-xs font-medium text-muted-foreground">Skills covered</p>
                      <div className="mt-2 flex flex-wrap gap-1.5">
                        {career.top_skills.slice(0, 4).map((skill) => <Badge key={skill.skill_id} variant="secondary" className="font-normal">{skill.skill_name}</Badge>)}
                        {career.top_skills.length > 4 && <span className="self-center text-xs text-muted-foreground">+{career.top_skills.length - 4}</span>}
                      </div>
                    </div>
                  )}
                  {career.typical_tools.length > 0 && <p className="mt-4 line-clamp-1 text-xs text-muted-foreground">Tools: {career.typical_tools.join(" · ")}</p>}
                  <Link to={`/careers/${career.id}/assessment`} className="mt-auto inline-flex min-h-10 items-center justify-center gap-2 rounded-xl bg-primary px-4 text-sm font-semibold text-primary-foreground transition-colors hover:bg-primary/90 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2">
                    Start assessment <ArrowRight className="size-4" aria-hidden="true" />
                  </Link>
                </CardContent>
              </Card>
            ))}
          </div>
        ) : (
          <div className="rounded-2xl border border-dashed border-border bg-white px-6 py-12 text-center">
            <BookOpenCheck className="mx-auto size-8 text-muted-foreground" aria-hidden="true" />
            <h3 className="mt-3 font-semibold text-foreground">No matching assessments</h3>
            <p className="mt-1 text-sm text-muted-foreground">Try another search or explore the full career catalogue.</p>
            <Link to="/careers" className="mt-4 inline-flex items-center gap-1 text-sm font-semibold text-primary hover:underline">Explore careers <ArrowRight className="size-4" aria-hidden="true" /></Link>
          </div>
        )}
      </section>

      <section aria-labelledby="completed-assessments-heading">
        <Card>
          <CardHeader>
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div>
                <CardTitle id="completed-assessments-heading" className="text-base">Completed assessments</CardTitle>
                <CardDescription className="mt-1">Your saved results and skill evidence.</CardDescription>
              </div>
              <Badge variant="secondary">{completedAttempts.length} completed</Badge>
            </div>
          </CardHeader>
          <CardContent>
            {attemptError ? (
              <p role="alert" className="rounded-xl bg-destructive/5 px-4 py-3 text-sm text-destructive">{attemptError}</p>
            ) : loadingAttempts ? (
              <div aria-label="Loading assessment results" aria-busy="true" className="h-16 animate-pulse rounded-xl bg-secondary" />
            ) : completedAttempts.length ? (
              <div className="divide-y divide-border">
                {completedAttempts.map((attempt) => (
                  <div key={attempt.attempt_id} className="flex flex-col gap-3 py-4 first:pt-0 sm:flex-row sm:items-center sm:justify-between">
                    <div className="flex min-w-0 items-start gap-3">
                      <div className="flex size-10 shrink-0 items-center justify-center rounded-xl bg-emerald-50 text-emerald-700"><CheckCircle2 className="size-5" aria-hidden="true" /></div>
                      <div className="min-w-0">
                        <p className="truncate font-semibold text-foreground">{attempt.career_title}</p>
                        <p className="mt-1 flex items-center gap-1.5 text-xs text-muted-foreground"><CalendarDays className="size-3.5" aria-hidden="true" />{attempt.submitted_at ? new Date(attempt.submitted_at).toLocaleDateString() : "Submitted"}</p>
                      </div>
                    </div>
                    <div className="flex items-center justify-between gap-3 sm:justify-end">
                      <Badge variant="secondary" className="min-w-16 justify-center">{attempt.score_percentage === null ? "Score pending" : `${attempt.score_percentage.toFixed(0)}%`}</Badge>
                      <Link to={`/assessments/attempts/${attempt.attempt_id}`} className="inline-flex min-h-9 items-center gap-1.5 rounded-lg border border-border px-3 text-sm font-semibold text-foreground transition-colors hover:bg-secondary">
                        View results <ArrowRight className="size-4" aria-hidden="true" />
                      </Link>
                    </div>
                  </div>
                ))}
              </div>
            ) : (
              <div className="flex flex-col items-start gap-3 rounded-xl bg-secondary/50 p-4 sm:flex-row sm:items-center">
                <div className="flex size-10 shrink-0 items-center justify-center rounded-xl bg-white text-primary"><Clock3 className="size-5" aria-hidden="true" /></div>
                <div>
                  <p className="text-sm font-semibold text-foreground">Your results will appear here</p>
                  <p className="mt-1 text-xs leading-5 text-muted-foreground">After you submit an assessment, its score and skill breakdown will be saved in this list.</p>
                </div>
                <span className="sr-only">No completed assessments.</span>
              </div>
            )}
          </CardContent>
        </Card>
      </section>
    </div>
  );
}
