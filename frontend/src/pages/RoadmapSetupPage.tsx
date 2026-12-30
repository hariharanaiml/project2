import { useEffect, useMemo, useRef, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import {
  AlertCircle,
  ArrowLeft,
  ArrowRight,
  CheckCircle2,
  Clock,
  Compass,
  Layers,
  Sparkles,
} from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardFooter, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { useAuth } from "@/context/AuthContext";
import { fetchCareers, fetchCareerSkillGaps } from "@/lib/phase2Api";
import { generateRoadmap } from "@/lib/roadmapApi";
import type { CareerRoleSummary, SkillGapAnalysisResponse } from "@/types/phase2";

export function RoadmapSetupPage() {
  const navigate = useNavigate();
  const [searchParams] = useSearchParams();
  const preselectedCareerId = searchParams.get("careerId");

  const { profile } = useAuth();

  const [careers, setCareers] = useState<CareerRoleSummary[]>([]);
  const [selectedCareerId, setSelectedCareerId] = useState<string>(preselectedCareerId || "");
  const [skillGaps, setSkillGaps] = useState<SkillGapAnalysisResponse | null>(null);

  const [weeklyHours, setWeeklyHours] = useState<number>(profile?.weekly_learning_hours || 10);
  const [timelineWeeks, setTimelineWeeks] = useState<number>(12);

  const [loadingCareers, setLoadingCareers] = useState(true);
  const [loadingSkillGaps, setLoadingSkillGaps] = useState(false);
  const [generating, setGenerating] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const generateLockRef = useRef(false);

  const idempotencyKey = useMemo(() => {
    const suffix =
      typeof crypto !== "undefined" && typeof crypto.randomUUID === "function"
        ? crypto.randomUUID()
        : `${Date.now()}-${Math.random().toString(36).slice(2, 10)}`;
    return `roadmap-gen-${selectedCareerId || "none"}-${weeklyHours}-${timelineWeeks}-${suffix}`;
  }, [selectedCareerId, weeklyHours, timelineWeeks]);

  // Load career catalogue
  useEffect(() => {
    let isMounted = true;
    setLoadingCareers(true);

    fetchCareers()
      .then((data) => {
        if (!isMounted) return;
        setCareers(data);
        const selectedExists = data.some((career) => career.id === selectedCareerId);
        if ((!selectedCareerId || !selectedExists) && data.length > 0) {
          const matched = data.find(
            (career) => career.title.toLowerCase() === (profile?.preferred_career || "").toLowerCase()
          );
          setSelectedCareerId(matched ? matched.id : data[0].id);
        }
      })
      .catch((err) => {
        if (isMounted) setError(err instanceof Error ? err.message : "Failed to load careers");
      })
      .finally(() => {
        if (isMounted) setLoadingCareers(false);
      });

    return () => {
      isMounted = false;
    };
  }, [profile?.preferred_career]);

  // Load the current evidence-to-role gap only when the target career changes.
  useEffect(() => {
    setSkillGaps(null);
    setError(null);
    if (!selectedCareerId) {
      setLoadingSkillGaps(false);
      return;
    }

    let isMounted = true;
    setLoadingSkillGaps(true);
    fetchCareerSkillGaps(selectedCareerId)
      .then((gapsData) => {
        if (isMounted) setSkillGaps(gapsData);
      })
      .catch((err) => {
        if (isMounted) {
          setError(err instanceof Error ? err.message : "Failed to load career skill gap analysis");
        }
      })
      .finally(() => {
        if (isMounted) setLoadingSkillGaps(false);
      });

    return () => {
      isMounted = false;
    };
  }, [selectedCareerId]);

  const handleGenerate = async () => {
    if (!selectedCareerId || generateLockRef.current || generating) return;
    generateLockRef.current = true;
    setGenerating(true);
    setError(null);

    try {
      const roadmap = await generateRoadmap({
        career_role_id: selectedCareerId,
        weekly_learning_hours: weeklyHours,
        target_timeline_weeks: timelineWeeks,
        idempotency_key: idempotencyKey,
      });
      navigate(`/roadmaps/${roadmap.id}`, { replace: true });
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to generate roadmap");
      setGenerating(false);
    } finally {
      generateLockRef.current = false;
    }
  };

  return (
    <div className="max-w-4xl mx-auto space-y-8 py-4">
      {/* Top breadcrumb */}
      <div>
        <Link to="/roadmaps">
          <Button variant="ghost" size="sm" className="gap-1.5 text-xs text-muted-foreground hover:text-foreground">
            <ArrowLeft className="h-3.5 w-3.5" />
            Back to Roadmaps
          </Button>
        </Link>
      </div>

      {/* Header */}
      <div className="space-y-2">
        <div className="flex items-center gap-2">
          <Badge variant="default" className="gap-1">
            <Sparkles className="h-3 w-3" />
            Intelligent Roadmap Engine
          </Badge>
          <Badge variant="outline">Deterministic + AI Personalisation</Badge>
        </div>
        <h1 className="font-display text-2xl font-bold tracking-tight sm:text-3xl text-foreground">
          Design Your Personalised Learning Roadmap
        </h1>
        <p className="text-xs sm:text-sm text-muted-foreground max-w-2xl">
          Convert your verified skills and target career gaps into a structured, achievable study plan
          tailored to your exact weekly availability.
        </p>
      </div>

      {error && (
        <div role="alert" className="rounded-xl border border-destructive/20 bg-destructive/10 p-4 text-xs text-destructive flex items-center gap-2">
          <AlertCircle className="h-4 w-4 shrink-0" />
          <span>{error}</span>
        </div>
      )}

      {/* Step 1: Target Career Selection */}
      <Card className="border-white/5 bg-navy-900/60">
        <CardHeader>
          <CardTitle className="text-base font-semibold flex items-center gap-2">
            <Compass className="h-4 w-4 text-primary" />
            Step 1: Select Target Career Role
          </CardTitle>
          <CardDescription>
            Choose the career track you want to prepare for.
          </CardDescription>
        </CardHeader>
        <CardContent>
              {loadingCareers ? (
                <p role="status" className="text-sm text-muted-foreground">Loading career roles…</p>
              ) : careers.length === 0 ? (
                <p className="text-sm text-muted-foreground">No career roles are available yet.</p>
              ) : (
                <div className="grid gap-3 sm:grid-cols-2 md:grid-cols-3">
            {careers.map((career) => {
              const isSelected = career.id === selectedCareerId;
              return (
                <button
                  key={career.id}
                  type="button"
                  aria-pressed={isSelected}
                  onClick={() => setSelectedCareerId(career.id)}
                  className={`w-full cursor-pointer rounded-xl border p-4 transition-all text-left focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring ${
                    isSelected
                      ? "border-primary bg-primary/10 shadow-glow-sm"
                      : "border-white/5 bg-secondary/30 hover:border-white/10 hover:bg-secondary/50"
                  }`}
                >
                  <div className="flex items-center justify-between mb-1.5">
                    <Badge variant="outline" className="text-[10px]">
                      {career.category}
                    </Badge>
                    {isSelected && <CheckCircle2 className="h-4 w-4 text-primary" />}
                  </div>
                  <p className="font-semibold text-sm text-foreground">{career.title}</p>
                  <p className="text-[11px] text-muted-foreground mt-1 line-clamp-2">
                    {career.description}
                  </p>
                </button>
              );
            })}
                </div>
              )}
        </CardContent>
      </Card>

      {/* Step 2: Time Budget and Timeline Settings */}
      <Card className="border-white/5 bg-navy-900/60">
        <CardHeader>
          <CardTitle className="text-base font-semibold flex items-center gap-2">
            <Clock className="h-4 w-4 text-primary" />
            Step 2: Realistic Time Commitment & Target Timeline
          </CardTitle>
          <CardDescription>
            The planning engine will allocate tasks so your weekly workload never exceeds your budget.
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-6">
          <div className="grid gap-6 sm:grid-cols-2">
            {/* Weekly Hours Input */}
            <div className="space-y-2">
              <label htmlFor="weekly-study-hours" className="text-xs font-semibold text-foreground flex items-center justify-between">
                <span>Available Study Hours / Week</span>
                <span className="text-primary font-mono font-bold text-sm">{weeklyHours} hrs</span>
              </label>
              <div className="flex items-center gap-3">
                <Input
                  id="weekly-study-hours"
                  type="number"
                  min={2}
                  max={40}
                  value={weeklyHours}
                  onChange={(e) => setWeeklyHours(Math.max(2, Math.min(40, parseInt(e.target.value) || 2)))}
                  className="bg-navy-950/50 text-center font-mono"
                />
              </div>
              <p className="text-[11px] text-muted-foreground">
                Recommended: 8–15 hrs/week for steady progress alongside academics.
              </p>
            </div>

            {/* Target Timeline Weeks */}
            <div className="space-y-2">
              <fieldset className="space-y-2">
                <legend className="w-full text-xs font-semibold text-foreground flex items-center justify-between">
                  <span>Target Timeline</span>
                  <span className="text-primary font-mono font-bold text-sm">{timelineWeeks} Weeks</span>
                </legend>
              <div className="grid grid-cols-4 gap-1.5">
                {[6, 8, 12, 24].map((w) => (
                  <Button
                    key={w}
                    type="button"
                    variant={timelineWeeks === w ? "default" : "outline"}
                    size="sm"
                    onClick={() => setTimelineWeeks(w)}
                    aria-pressed={timelineWeeks === w}
                    className="text-xs"
                  >
                    {w} wks
                  </Button>
                ))}
              </div>
              <p className="text-[11px] text-muted-foreground">
                Total hours budget:{" "}
                <strong className="text-foreground">{weeklyHours * timelineWeeks} learning hours</strong>.
              </p>
              </fieldset>
            </div>
          </div>
        </CardContent>
      </Card>

      {loadingSkillGaps && (
        <Card aria-busy="true">
          <CardContent className="py-5 text-sm text-muted-foreground">Refreshing skill coverage for this career…</CardContent>
        </Card>
      )}

      {/* Step 3: Verified Skill Gap Confirmation */}
      {skillGaps && (
        <Card className="border-white/5 bg-navy-900/60">
          <CardHeader>
            <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
              <CardTitle className="text-base font-semibold flex items-center gap-2">
                <Layers className="h-4 w-4 text-primary" />
                Skill Coverage and Gaps for {skillGaps.career_title}
              </CardTitle>
              <Badge variant="outline" className="text-xs">
                Readiness: {typeof skillGaps.readiness_alignment_pct === "number" ? `${skillGaps.readiness_alignment_pct.toFixed(0)}%` : "Unavailable"}
              </Badge>
            </div>
            <CardDescription>
              Gap priorities come from your saved proficiency evidence. Self-reported and unverified skills remain labeled as such.
            </CardDescription>
          </CardHeader>
          <CardContent>
            <div className="grid gap-2 sm:grid-cols-2">
              {skillGaps.skills.map((s) => (
                <div
                  key={s.skill_id}
                  className="rounded-lg border border-white/5 bg-secondary/30 p-2.5 flex items-center justify-between text-xs"
                >
                  <div>
                    <span className="font-semibold text-foreground">{s.skill_name}</span>
                    <p className="text-[10px] text-muted-foreground">
                      Target: {s.required_proficiency}/5 • Current: {s.current_proficiency !== null ? `${s.current_proficiency}/5` : "Unknown"}
                    </p>
                    <Badge variant={s.is_verified ? "success" : "warning"} className="mt-1 text-[10px]">
                      {s.is_verified ? "Verified" : s.evidence_source === "self_reported" ? "Self-reported" : "Unverified"}
                    </Badge>
                  </div>
                  <Badge
                    variant={s.status === "met" ? "success" : s.status === "unknown" ? "warning" : "default"}
                    className="text-[10px]"
                  >
                    {s.status === "met" ? "Target met" : s.status === "unknown" ? "Needs assessment" : typeof s.gap === "number" ? `Gap: ${s.gap.toFixed(1)}` : "Gap unavailable"}
                  </Badge>
                </div>
              ))}
            </div>
          </CardContent>
          <CardFooter className="flex items-center justify-between border-t border-white/5 pt-4">
            <p className="text-xs text-muted-foreground">
              Ready to generate your personalized plan.
            </p>
            <Button
              size="sm"
              onClick={handleGenerate}
              disabled={generating || loadingSkillGaps || !selectedCareerId || !skillGaps}
              className="gap-1.5 text-xs shadow-glow"
            >
                  {generating ? "Generating roadmap…" : "Generate roadmap"}
              <ArrowRight className="h-3.5 w-3.5" />
            </Button>
          </CardFooter>
        </Card>
      )}
    </div>
  );
}
