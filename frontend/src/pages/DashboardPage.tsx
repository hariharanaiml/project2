import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import {
  ArrowRight,
  Award,
  BookOpenCheck,
  BriefcaseBusiness,
  CheckCircle2,
  Clock3,
  Compass,
  GraduationCap,
  Map,
  Sparkles,
  Target,
} from "lucide-react";

import { MetricCard } from "@/components/dashboard/MetricCard";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Progress } from "@/components/ui/progress";
import { useAuth } from "@/context/AuthContext";
import {
  fetchCareerSkillGaps,
  fetchMyAssessmentAttempts,
  fetchMyCareerMatches,
  fetchMySkills,
} from "@/lib/phase2Api";
import { fetchActiveRoadmap } from "@/lib/roadmapApi";
import type { AssessmentAttemptSummary, CareerMatchesResponse, SkillGapAnalysisResponse, StudentSkill } from "@/types/phase2";
import type { RoadmapDetail, RoadmapItem } from "@/types/roadmap";

interface DashboardData {
  skills: StudentSkill[] | null;
  matches: CareerMatchesResponse | null;
  readiness: SkillGapAnalysisResponse | null;
  roadmap: RoadmapDetail | null;
  attempts: AssessmentAttemptSummary[] | null;
  errors: { skills: boolean; matches: boolean; readiness: boolean; roadmap: boolean; attempts: boolean };
}

const emptyDashboard: DashboardData = {
  skills: null,
  matches: null,
  readiness: null,
  roadmap: null,
  attempts: null,
  errors: { skills: false, matches: false, readiness: false, roadmap: false, attempts: false },
};

export function DashboardPage() {
  const { user, profile } = useAuth();
  const [data, setData] = useState(emptyDashboard);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let isMounted = true;

    async function loadDashboard() {
      setLoading(true);
      const [skillsResult, matchesResult, roadmapResult, attemptsResult] = await Promise.allSettled([
        fetchMySkills(),
        fetchMyCareerMatches(),
        fetchActiveRoadmap(),
        fetchMyAssessmentAttempts(),
      ]);
      const skills = skillsResult.status === "fulfilled" ? skillsResult.value : null;
      const matches = matchesResult.status === "fulfilled" ? matchesResult.value : null;
      const roadmap = roadmapResult.status === "fulfilled" ? roadmapResult.value : null;
      const attempts = attemptsResult.status === "fulfilled" ? attemptsResult.value : null;
      const errors = {
        skills: skillsResult.status === "rejected",
        matches: matchesResult.status === "rejected",
        readiness: false,
        roadmap: roadmapResult.status === "rejected",
        attempts: attemptsResult.status === "rejected",
      };
      const preferredTitle = profile?.preferred_career?.trim().toLowerCase();
      const focusMatch = matches?.matches.find((match) => match.title.trim().toLowerCase() === preferredTitle)
        ?? matches?.matches[0];
      let readiness: SkillGapAnalysisResponse | null = null;

      if (focusMatch) {
        try {
          readiness = await fetchCareerSkillGaps(focusMatch.career_role_id);
        } catch {
          readiness = null;
          errors.readiness = true;
        }
      }

      if (isMounted) {
        setData({ skills, matches, readiness, roadmap, attempts, errors });
        setLoading(false);
      }
    }

    void loadDashboard();
    return () => {
      isMounted = false;
    };
  }, [profile?.preferred_career]);

  const focusMatch = useMemo(() => {
    const preferredTitle = profile?.preferred_career?.trim().toLowerCase();
    return data.matches?.matches.find((match) => match.title.trim().toLowerCase() === preferredTitle)
      ?? data.matches?.matches[0]
      ?? null;
  }, [data.matches, profile?.preferred_career]);

  const displayName = profile?.full_name || user?.full_name || "there";
  const firstName = displayName.split(/\s+/)[0];
  const verifiedCount = data.skills?.filter((skill) => skill.is_verified).length ?? 0;
  const unverifiedCount = data.skills?.filter((skill) => !skill.is_verified).length ?? 0;
  const selfReportedCount = data.skills?.filter((skill) => !skill.is_verified && skill.evidence_source === "self_reported").length ?? 0;
  const otherUnverifiedCount = data.skills?.filter((skill) => !skill.is_verified && skill.evidence_source !== "self_reported").length ?? 0;
  const roadmap = data.roadmap;
  const activePhase = roadmap?.phases.find((phase) => phase.status === "in_progress")
    ?? roadmap?.phases[roadmap.stats.active_phase_index]
    ?? null;
  const progress = roadmap ? Math.max(0, Math.min(100, roadmap.stats.completion_percentage)) : 0;
  const roadmapItems = roadmap?.phases.flatMap((phase) => phase.items) ?? [];
  const nextTask: RoadmapItem | null = roadmapItems.find((item) => item.status === "in_progress")
    ?? roadmapItems.find((item) => item.status === "pending")
    ?? null;
  const recentAttempts = [...(data.attempts ?? [])]
    .filter((attempt) => attempt.status.toLowerCase() === "submitted")
    .sort((a, b) => new Date(b.submitted_at ?? b.started_at).getTime() - new Date(a.submitted_at ?? a.started_at).getTime())
    .slice(0, 3);

  return (
    <div className="flex flex-col gap-6">
      <section className="relative isolate overflow-hidden rounded-3xl border border-indigo-100 bg-gradient-to-br from-indigo-50 via-white to-sky-50 p-5 sm:p-7 lg:p-8">
        <div aria-hidden="true" className="pointer-events-none absolute -right-20 -top-24 -z-10 size-72 rounded-full bg-indigo-100/60 blur-3xl" />
        <div className="grid gap-7 lg:grid-cols-[minmax(0,1.6fr)_minmax(15rem,0.7fr)] lg:items-center">
          <div>
            <Badge variant="secondary" className="gap-1.5 border border-indigo-100 bg-white/80 text-indigo-700">
              <Sparkles className="size-3.5" aria-hidden="true" />
              Your career workspace
            </Badge>
            <h1 className="mt-4 font-display text-3xl font-semibold tracking-tight text-slate-950 sm:text-4xl">
              Welcome back, {firstName}
            </h1>
            <p className="mt-3 max-w-2xl text-sm leading-6 text-slate-600 sm:text-base">
              A clearer view of your skills, career direction, and next learning milestone—all in one place.
            </p>
            <div className="mt-5 flex flex-wrap gap-2.5">
              <Link to="/careers" className="inline-flex min-h-10 items-center gap-2 rounded-xl bg-primary px-4 text-sm font-semibold text-primary-foreground shadow-glow transition-colors hover:bg-primary/90">
                <Compass className="size-4" aria-hidden="true" /> Explore careers
              </Link>
              <Link to="/assessments" className="inline-flex min-h-10 items-center gap-2 rounded-xl border border-border bg-white px-4 text-sm font-semibold text-foreground transition-colors hover:bg-secondary">
                <BookOpenCheck className="size-4 text-primary" aria-hidden="true" /> Assessments
              </Link>
            </div>
          </div>

          <Card className="border-white/80 bg-white/90 shadow-sm">
            <CardContent className="p-5">
              <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-[0.12em] text-muted-foreground">
                <Target className="size-4 text-primary" aria-hidden="true" /> Current focus
              </div>
              {profile?.preferred_career || focusMatch ? (
                <>
                  <p className="mt-3 text-xl font-semibold leading-snug text-foreground">
                    {profile?.preferred_career || focusMatch?.title}
                  </p>
                  <p className="mt-1 text-xs text-muted-foreground">
                    {profile?.preferred_career ? "Your selected career direction" : "Your strongest current career match"}
                  </p>
                  {focusMatch && (
                    <div className="mt-4 flex flex-wrap items-center gap-2">
                      <Badge variant="outline">{focusMatch.category}</Badge>
                      <Badge variant="secondary" className="bg-indigo-50 text-indigo-700">{focusMatch.match_score.toFixed(1)}% match</Badge>
                    </div>
                  )}
                  {focusMatch && (
                    <Link to={`/career-matches/${focusMatch.career_role_id}/skill-gaps`} className="mt-4 inline-flex items-center gap-1 text-sm font-semibold text-primary hover:underline">
                      Review skill alignment <ArrowRight className="size-4" aria-hidden="true" />
                    </Link>
                  )}
                </>
              ) : (
                <>
                  <p className="mt-3 text-lg font-semibold text-foreground">Choose a direction to get started</p>
                  <p className="mt-1 text-xs leading-5 text-muted-foreground">Explore roles to see how your skills align with your next career step.</p>
                  <Link to="/careers" className="mt-4 inline-flex items-center gap-1 text-sm font-semibold text-primary hover:underline">
                    Browse career paths <ArrowRight className="size-4" aria-hidden="true" />
                  </Link>
                </>
              )}
            </CardContent>
          </Card>
        </div>
      </section>

      <section aria-label="Career progress metrics" aria-busy={loading} className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <MetricCard
          label="Readiness alignment"
          value={typeof data.readiness?.readiness_alignment_pct === "number" ? `${data.readiness.readiness_alignment_pct.toFixed(1)}%` : "—"}
          detail={typeof data.readiness?.readiness_alignment_pct === "number" ? `For ${data.readiness.career_title}; based on current skill evidence.` : data.errors.matches ? "Career matching could not be loaded." : focusMatch ? "Role-specific readiness analysis is unavailable." : "Explore careers to see role-specific alignment."}
          icon={Target}
          tone="indigo"
          loading={loading}
        />
        <MetricCard
          label="Verified skills"
          value={data.skills ? String(verifiedCount) : "—"}
          detail={data.skills ? `${verifiedCount} verified · ${unverifiedCount} unverified · ${selfReportedCount} self-reported · ${otherUnverifiedCount} other` : "Your skill profile is unavailable right now."}
          icon={Award}
          tone="blue"
          loading={loading}
        />
        <MetricCard
          label="Learning progress"
          value={roadmap ? `${progress.toFixed(0)}%` : "—"}
          detail={roadmap ? `${roadmap.stats.completed_items} of ${roadmap.stats.total_items} roadmap tasks completed` : data.errors.roadmap ? "Your active roadmap could not be loaded." : "Create a roadmap to track your progress."}
          icon={Map}
          tone="emerald"
          loading={loading}
        />
        <MetricCard
          label="Learning hours"
          value={roadmap ? `${roadmap.stats.completed_hours.toFixed(1)}h` : "—"}
          detail={roadmap ? `${roadmap.stats.remaining_hours.toFixed(1)} hours remaining in your plan` : data.errors.roadmap ? "Roadmap hours could not be loaded." : "Completed hours appear with an active roadmap."}
          icon={Clock3}
          tone="amber"
          loading={loading}
        />
      </section>

      <section className="grid gap-5 xl:grid-cols-[minmax(0,1.2fr)_minmax(18rem,0.8fr)]">
        <Card>
          <CardHeader className="flex flex-row items-start justify-between gap-4 space-y-0">
            <div>
              <CardTitle className="flex items-center gap-2 text-base">
                <Map className="size-4 text-primary" aria-hidden="true" /> Your learning roadmap
              </CardTitle>
              <CardDescription className="mt-1">A plan that moves at your pace.</CardDescription>
            </div>
            {roadmap && <Badge variant={roadmap.status === "active" ? "success" : "secondary"}>{roadmap.status}</Badge>}
          </CardHeader>
          <CardContent>
            {roadmap ? (
              <>
                <div className="flex flex-wrap items-baseline justify-between gap-2">
                  <p className="font-semibold text-foreground">{roadmap.career_title}</p>
                  <p className="text-xs text-muted-foreground">{roadmap.duration_weeks} weeks · {roadmap.weekly_learning_hours} hrs/week</p>
                </div>
                {activePhase && (
                  <div className="mt-4 flex flex-wrap items-center justify-between gap-2 rounded-xl bg-indigo-50 px-4 py-3">
                    <div>
                      <p className="text-[11px] font-semibold uppercase tracking-[0.12em] text-indigo-700">Current phase</p>
                      <p className="mt-1 text-sm font-semibold text-foreground">{activePhase.phase_title}</p>
                    </div>
                    <Badge variant="outline" className="border-indigo-200 bg-white text-indigo-700">Weeks {activePhase.start_week}–{activePhase.end_week}</Badge>
                  </div>
                )}
                <Progress value={progress} className="mt-4 h-2" aria-label={`Roadmap ${progress.toFixed(0)}% complete`} />
                <div className="mt-2 flex justify-between text-xs text-muted-foreground">
                  <span>{roadmap.stats.completed_items} completed</span><span>{progress.toFixed(0)}%</span>
                </div>
                {nextTask ? (
                  <div className="mt-5 rounded-2xl border border-border bg-secondary/50 p-4">
                    <div className="flex items-start justify-between gap-4">
                      <div className="min-w-0">
                        <p className="text-[11px] font-semibold uppercase tracking-[0.12em] text-muted-foreground">Next milestone</p>
                        <p className="mt-1 font-semibold text-foreground">{nextTask.title}</p>
                        <p className="mt-1 line-clamp-2 text-xs leading-5 text-muted-foreground">{nextTask.description}</p>
                      </div>
                      <Badge variant="outline" className="shrink-0">{nextTask.estimated_hours}h</Badge>
                    </div>
                  </div>
                ) : (
                  <p className="mt-5 rounded-xl bg-emerald-50 px-4 py-3 text-sm font-medium text-emerald-800">
                    {roadmap.stats.total_items > 0 ? "All roadmap tasks are complete." : "Your roadmap is ready to be filled with learning tasks."}
                  </p>
                )}
                <Link to={`/roadmaps/${roadmap.id}`} className="mt-4 inline-flex items-center gap-1 text-sm font-semibold text-primary hover:underline">
                  Continue learning <ArrowRight className="size-4" aria-hidden="true" />
                </Link>
              </>
            ) : (
              <div className="rounded-2xl border border-dashed border-border bg-secondary/30 px-5 py-6 text-center">
                <div className="mx-auto flex size-10 items-center justify-center rounded-xl bg-white text-primary shadow-sm"><GraduationCap className="size-5" aria-hidden="true" /></div>
                <p className="mt-3 font-semibold text-foreground">{data.errors.roadmap ? "Roadmap unavailable" : "No active roadmap yet"}</p>
                <p className="mx-auto mt-1 max-w-sm text-xs leading-5 text-muted-foreground">{data.errors.roadmap ? "Your roadmap could not be loaded. Open the roadmap module to check again." : "Turn a career goal into a practical learning plan that fits your weekly schedule."}</p>
                <Link to={data.errors.roadmap ? "/roadmaps" : "/roadmaps/setup"} className="mt-4 inline-flex min-h-9 items-center justify-center gap-1.5 rounded-lg bg-primary px-3 text-sm font-semibold text-primary-foreground hover:bg-primary/90">
                  {data.errors.roadmap ? "Open roadmaps" : "Create a roadmap"} <ArrowRight className="size-4" aria-hidden="true" />
                </Link>
              </div>
            )}
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle className="flex items-center gap-2 text-base"><BriefcaseBusiness className="size-4 text-primary" aria-hidden="true" /> Career direction</CardTitle>
            <CardDescription>Transparent recommendations grounded in your profile.</CardDescription>
          </CardHeader>
          <CardContent>
            {focusMatch ? (
              <div className="rounded-2xl border border-border bg-secondary/40 p-4">
                <div className="flex items-start justify-between gap-3">
                  <div className="min-w-0">
                    <p className="truncate font-semibold text-foreground">{focusMatch.title}</p>
                    <p className="mt-1 text-xs text-muted-foreground">{focusMatch.category}</p>
                  </div>
                  <span className="shrink-0 rounded-lg bg-white px-2.5 py-1.5 text-sm font-semibold text-indigo-700 shadow-sm">{focusMatch.match_score.toFixed(1)}%</span>
                </div>
                <p className="mt-3 text-xs leading-5 text-muted-foreground">Match scores reflect current evidence and are not predictions of employment outcomes.</p>
                <div className="mt-4 flex flex-wrap gap-2">
                  {focusMatch.matching_skills.slice(0, 3).map((skill) => <Badge key={skill} variant="secondary" className="bg-white">{skill}</Badge>)}
                  {focusMatch.missing_or_weak_skills.slice(0, 2).map((skill) => <Badge key={skill} variant="outline">Focus: {skill}</Badge>)}
                </div>
                <Link to={`/careers/${focusMatch.career_role_id}`} className="mt-4 inline-flex items-center gap-1 text-sm font-semibold text-primary hover:underline">
                  View role details <ArrowRight className="size-4" aria-hidden="true" />
                </Link>
              </div>
            ) : (
              <div className="rounded-2xl border border-dashed border-border bg-secondary/30 px-5 py-7 text-center">
                <Compass className="mx-auto size-6 text-muted-foreground" aria-hidden="true" />
                <p className="mt-3 font-semibold text-foreground">{data.errors.matches ? "Career matches unavailable" : "No recommendations to show"}</p>
                <p className="mt-1 text-xs leading-5 text-muted-foreground">{data.errors.matches ? "Career matching could not be loaded right now." : "Explore careers and complete an assessment to build a stronger skill profile."}</p>
                <Link to={data.errors.matches ? "/careers" : "/career-matches"} className="mt-4 inline-flex items-center gap-1 text-sm font-semibold text-primary hover:underline">
                  {data.errors.matches ? "Explore careers" : "See career matches"} <ArrowRight className="size-4" aria-hidden="true" />
                </Link>
              </div>
            )}
          </CardContent>
        </Card>
      </section>

      <section className="grid gap-5 xl:grid-cols-[minmax(0,1.2fr)_minmax(18rem,0.8fr)]">
        <Card>
          <CardHeader className="flex flex-row items-start justify-between gap-4 space-y-0">
            <div>
              <CardTitle className="flex items-center gap-2 text-base"><BookOpenCheck className="size-4 text-primary" aria-hidden="true" /> Recent assessments</CardTitle>
              <CardDescription className="mt-1">Your latest completed skill check-ins.</CardDescription>
            </div>
            <Link to="/assessments" className="text-xs font-semibold text-primary hover:underline">View all</Link>
          </CardHeader>
          <CardContent>
            {recentAttempts.length ? (
              <div className="divide-y divide-border">
                {recentAttempts.map((attempt) => (
                  <div key={attempt.attempt_id} className="flex items-center justify-between gap-4 py-3 first:pt-0 last:pb-0">
                    <div className="min-w-0">
                      <p className="truncate text-sm font-semibold text-foreground">{attempt.career_title}</p>
                      <p className="mt-1 text-xs text-muted-foreground">{attempt.submitted_at ? new Date(attempt.submitted_at).toLocaleDateString() : "Completed"}</p>
                    </div>
                    <div className="flex shrink-0 items-center gap-3">
                      {typeof attempt.score_percentage === "number" && <Badge variant="secondary">{attempt.score_percentage.toFixed(0)}%</Badge>}
                      <Link to={`/assessments/attempts/${attempt.attempt_id}`} className="inline-flex items-center gap-1 text-xs font-semibold text-primary hover:underline">Results <ArrowRight className="size-3.5" aria-hidden="true" /></Link>
                    </div>
                  </div>
                ))}
              </div>
            ) : (
              <div className="flex items-start gap-3 rounded-2xl bg-secondary/50 p-4">
                <CheckCircle2 className="mt-0.5 size-4 shrink-0 text-muted-foreground" aria-hidden="true" />
                <div>
                  <p className="text-sm font-medium text-foreground">{data.errors.attempts ? "Assessment history unavailable" : "No completed assessments yet"}</p>
                  <p className="mt-1 text-xs leading-5 text-muted-foreground">{data.errors.attempts ? "Your recent attempts could not be loaded." : "A short assessment adds verified evidence to your skill profile."}</p>
                  <Link to="/assessments" className="mt-3 inline-flex items-center gap-1 text-sm font-semibold text-primary hover:underline">{data.errors.attempts ? "Open assessments" : "Find an assessment"} <ArrowRight className="size-4" aria-hidden="true" /></Link>
                </div>
              </div>
            )}
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle className="flex items-center gap-2 text-base"><Award className="size-4 text-primary" aria-hidden="true" /> Skill evidence</CardTitle>
            <CardDescription>What your skills are based on.</CardDescription>
          </CardHeader>
          <CardContent>
            {data.skills === null ? (
              <div role="status" className="rounded-2xl border border-dashed border-border bg-secondary/30 px-4 py-5">
                <p className="text-sm font-semibold text-foreground">Skill evidence unavailable</p>
                <p className="mt-1 text-xs leading-5 text-muted-foreground">Your skill profile could not be loaded. Open Skill Intelligence to check it again.</p>
                <Link to="/skills" className="mt-3 inline-flex items-center gap-1 text-sm font-semibold text-primary hover:underline">Open skill intelligence <ArrowRight className="size-4" aria-hidden="true" /></Link>
              </div>
            ) : data.skills.length ? (
              <>
                <div className="flex items-center justify-between rounded-xl bg-emerald-50 px-4 py-3">
                  <span className="text-sm font-medium text-emerald-900">Verified by assessment</span>
                  <span className="text-lg font-semibold text-emerald-800">{verifiedCount}</span>
                </div>
                <div className="mt-2 flex items-center justify-between rounded-xl bg-amber-50 px-4 py-3">
                  <span className="text-sm font-medium text-amber-900">Self-reported</span>
                  <span className="text-lg font-semibold text-amber-800">{selfReportedCount}</span>
                </div>
                <div className="mt-2 flex items-center justify-between rounded-xl bg-secondary/60 px-4 py-3">
                  <span className="text-sm font-medium text-foreground">Other unverified evidence</span>
                  <span className="text-lg font-semibold text-foreground">{otherUnverifiedCount}</span>
                </div>
                <Link to="/skills" className="mt-4 inline-flex items-center gap-1 text-sm font-semibold text-primary hover:underline">Review all skills <ArrowRight className="size-4" aria-hidden="true" /></Link>
              </>
            ) : (
              <div className="rounded-2xl border border-dashed border-border bg-secondary/30 px-4 py-5">
                <p className="text-sm font-semibold text-foreground">Build your evidence profile</p>
                <p className="mt-1 text-xs leading-5 text-muted-foreground">Skills from assessments and onboarding appear here, with verified and self-reported evidence kept distinct.</p>
                <Link to="/skills" className="mt-3 inline-flex items-center gap-1 text-sm font-semibold text-primary hover:underline">Open skill intelligence <ArrowRight className="size-4" aria-hidden="true" /></Link>
              </div>
            )}
            {profile?.institution && <p className="mt-4 flex items-center gap-2 text-xs text-muted-foreground"><GraduationCap className="size-4" aria-hidden="true" />{profile.institution}</p>}
          </CardContent>
        </Card>
      </section>
    </div>
  );
}
