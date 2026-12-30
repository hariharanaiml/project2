import { useCallback, useEffect, useState } from "react";
import {
  AlertCircle,
  Loader2,
  Play,
  RefreshCw,
  Save,
  Sliders,
  Trash2,
} from "lucide-react";

import { PageHeader } from "@/components/layout/PageHeader";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Progress } from "@/components/ui/progress";
import { fetchCareers, fetchCareerSkillGaps } from "@/lib/phase2Api";
import {
  deleteSavedScenario,
  fetchSavedScenarios,
  runReadinessSimulation,
} from "@/lib/simulatorApi";
import type { CareerRoleSummary, SkillGapItem } from "@/types/phase2";
import type { ReadinessSimulationResponse, SavedSimulationScenario } from "@/types/simulator";

export function ReadinessSimulatorPage() {
  const [careers, setCareers] = useState<CareerRoleSummary[]>([]);
  const [selectedCareerId, setSelectedCareerId] = useState("");
  const [skills, setSkills] = useState<SkillGapItem[]>([]);
  const [adjustments, setAdjustments] = useState<Record<string, number>>({});
  const [scenarioTitle, setScenarioTitle] = useState("What-If Readiness Scenario");
  const [result, setResult] = useState<ReadinessSimulationResponse | null>(null);
  const [savedScenarios, setSavedScenarios] = useState<SavedSimulationScenario[]>([]);

  const [loading, setLoading] = useState(true);
  const [simulating, setSimulating] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const loadInitial = useCallback(async () => {
    setLoading(true);
    setError(null);
    const [careersRes, scenariosRes] = await Promise.allSettled([
      fetchCareers(),
      fetchSavedScenarios(),
    ]);
    if (careersRes.status === "fulfilled" && careersRes.value.length > 0) {
      setCareers(careersRes.value);
      if (!selectedCareerId) setSelectedCareerId(careersRes.value[0].id);
    } else if (careersRes.status === "rejected" && careersRes.reason instanceof Error) {
      setError(careersRes.reason.message);
    }
    if (scenariosRes.status === "fulfilled") {
      setSavedScenarios(scenariosRes.value);
    }
    setLoading(false);
  }, [selectedCareerId]);

  useEffect(() => {
    void loadInitial();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    if (!selectedCareerId) return;
    let active = true;
    fetchCareerSkillGaps(selectedCareerId)
      .then((gapData) => {
        if (!active) return;
        setSkills(gapData.skills);
        const initial: Record<string, number> = {};
        for (const s of gapData.skills) {
          initial[s.skill_id] = s.current_proficiency ?? 1;
        }
        setAdjustments(initial);
        setResult(null);
      })
      .catch((err) => {
        if (active) setError(err instanceof Error ? err.message : "Failed to load career skills");
      });
    return () => {
      active = false;
    };
  }, [selectedCareerId]);

  const handleSimulate = async (saveScenario: boolean) => {
    if (!selectedCareerId) return;
    setSimulating(true);
    setError(null);
    try {
      const payload = {
        career_role_id: selectedCareerId,
        scenario_title: scenarioTitle.trim() || "What-If Readiness Scenario",
        skill_adjustments: skills.map((s) => ({
          skill_id: s.skill_id,
          target_proficiency: adjustments[s.skill_id] ?? s.current_proficiency ?? 1,
          simulated_evidence_source: "assessment" as const,
        })),
        save_scenario: saveScenario,
      };
      const sim = await runReadinessSimulation(payload);
      setResult(sim);
      if (saveScenario) {
        const refreshed = await fetchSavedScenarios();
        setSavedScenarios(refreshed);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to run simulation");
    } finally {
      setSimulating(false);
    }
  };

  const handleDeleteScenario = async (id: string) => {
    try {
      await deleteSavedScenario(id);
      setSavedScenarios((prev) => prev.filter((s) => s.id !== id));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to delete scenario");
    }
  };

  return (
    <div className="flex flex-col gap-6">
      <PageHeader
        eyebrow={
          <Badge variant="default" className="gap-1.5">
            <Sliders className="size-3.5" aria-hidden="true" />
            Career Readiness Simulator
          </Badge>
        }
        title="Transparent Career Readiness Simulator"
        description="Test deterministic what-if skill improvements without altering your real Skill Passport evidence. Readiness alignment is never a guaranteed probability of employment."
        actions={
          <Button variant="outline" size="sm" className="gap-1.5" onClick={() => void loadInitial()} disabled={loading}>
            <RefreshCw className={`size-4 ${loading ? "animate-spin" : ""}`} aria-hidden="true" />
            Refresh
          </Button>
        }
      />

      {error && (
        <div role="alert" className="flex items-start gap-2 rounded-xl border border-destructive/20 bg-destructive/10 p-4 text-sm text-destructive">
          <AlertCircle className="mt-0.5 size-4 shrink-0" aria-hidden="true" />
          <span>{error}</span>
        </div>
      )}

      <div className="grid gap-5 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.1fr)]">
        {/* Controls */}
        <Card>
          <CardHeader>
            <CardTitle className="text-base">Configure What-If Scenario</CardTitle>
            <CardDescription>Adjust target skill levels (1–5) to simulate readiness impact.</CardDescription>
          </CardHeader>
          <CardContent className="space-y-4">
            <div className="grid gap-3 sm:grid-cols-2">
              <div className="space-y-1">
                <label htmlFor="sim-career" className="text-xs font-medium text-foreground">
                  Target career
                </label>
                <select
                  id="sim-career"
                  value={selectedCareerId}
                  onChange={(e) => setSelectedCareerId(e.target.value)}
                  className="h-10 w-full rounded-md border border-input bg-background px-3 text-sm text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                >
                  {careers.map((c) => (
                    <option key={c.id} value={c.id}>
                      {c.title}
                    </option>
                  ))}
                </select>
              </div>
              <div className="space-y-1">
                <label htmlFor="sim-title" className="text-xs font-medium text-foreground">
                  Scenario name
                </label>
                <Input
                  id="sim-title"
                  value={scenarioTitle}
                  onChange={(e) => setScenarioTitle(e.target.value)}
                />
              </div>
            </div>

            <div className="max-h-96 space-y-3 overflow-y-auto pr-1">
              {skills.map((skill) => {
                const value = adjustments[skill.skill_id] ?? skill.current_proficiency ?? 1;
                return (
                  <div key={skill.skill_id} className="rounded-lg border border-border bg-secondary/20 p-3 text-xs">
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-semibold text-foreground">{skill.skill_name}</span>
                      <div className="flex items-center gap-2">
                        <Badge variant={skill.is_verified ? "success" : "warning"} className="text-[10px]">
                          {skill.is_verified ? "Verified" : skill.evidence_source === "unknown" ? "Missing" : "Self-reported"}
                        </Badge>
                        <span className="font-mono font-semibold text-primary">
                          {value.toFixed(1)} / 5
                        </span>
                      </div>
                    </div>
                    <input
                      aria-label={`Simulated proficiency for ${skill.skill_name}`}
                      type="range"
                      min={1}
                      max={5}
                      step={0.5}
                      value={value}
                      onChange={(e) =>
                        setAdjustments((prev) => ({
                          ...prev,
                          [skill.skill_id]: Number(e.target.value),
                        }))
                      }
                      className="mt-2 w-full accent-primary"
                    />
                    <p className="mt-1 text-[11px] text-muted-foreground">
                      Current: {skill.current_proficiency !== null ? skill.current_proficiency.toFixed(1) : "Unknown"} · Required: {skill.required_proficiency}/5
                    </p>
                  </div>
                );
              })}
            </div>

            <div className="flex flex-wrap gap-2 pt-2">
              <Button onClick={() => void handleSimulate(false)} disabled={simulating || !selectedCareerId} className="gap-1.5">
                {simulating ? <Loader2 className="size-4 animate-spin" /> : <Play className="size-4" />}
                Run Simulation
              </Button>
              <Button variant="outline" onClick={() => void handleSimulate(true)} disabled={simulating || !selectedCareerId} className="gap-1.5">
                <Save className="size-4" />
                Save Scenario
              </Button>
            </div>
          </CardContent>
        </Card>

        {/* Results */}
        <div className="space-y-5">
          <Card>
            <CardHeader>
              <CardTitle className="text-base">Simulation Output</CardTitle>
              <CardDescription>
                {result
                  ? `Comparing real baseline vs. "${result.scenario_title}" (does not mutate real evidence).`
                  : "Adjust skills and click Run Simulation to compute projected readiness."}
              </CardDescription>
            </CardHeader>
            <CardContent className="space-y-4">
              {!result ? (
                <p className="py-12 text-center text-sm text-muted-foreground">
                  No simulation run yet.
                </p>
              ) : (
                <>
                  <div className="grid gap-3 sm:grid-cols-3">
                    <div className="rounded-xl border border-border bg-secondary/30 p-3.5 text-center">
                      <p className="text-xs text-muted-foreground">Current Readiness</p>
                      <p className="mt-1 text-2xl font-bold text-foreground">
                        {result.current_readiness_pct.toFixed(1)}%
                      </p>
                    </div>
                    <div className="rounded-xl border border-primary/30 bg-primary/5 p-3.5 text-center">
                      <p className="text-xs text-muted-foreground">Projected Readiness</p>
                      <p className="mt-1 text-2xl font-bold text-primary">
                        {result.projected_readiness_pct.toFixed(1)}%
                      </p>
                    </div>
                    <div className="rounded-xl border border-emerald-200 bg-emerald-50 p-3.5 text-center">
                      <p className="text-xs text-emerald-800">Change</p>
                      <p className="mt-1 text-2xl font-bold text-emerald-700">
                        {result.readiness_delta_pct >= 0 ? "+" : ""}
                        {result.readiness_delta_pct.toFixed(1)}%
                      </p>
                    </div>
                  </div>

                  <div className="space-y-1.5">
                    <div className="flex justify-between text-xs text-muted-foreground">
                      <span>Evidence Coverage</span>
                      <span>
                        {result.current_evidence_coverage_pct.toFixed(0)}% → {result.projected_evidence_coverage_pct.toFixed(0)}%
                      </span>
                    </div>
                    <Progress value={result.projected_evidence_coverage_pct} className="h-2" />
                  </div>

                  <p className="rounded-lg border border-border bg-secondary/20 p-3 text-xs leading-relaxed text-muted-foreground">
                    {result.calculation_explanation}
                  </p>

                  <p className="rounded-lg border border-amber-200 bg-amber-50 p-3 text-xs text-amber-900">
                    {result.disclaimer}
                  </p>

                  {result.remaining_gaps.length > 0 && (
                    <div>
                      <p className="mb-1.5 text-xs font-semibold uppercase tracking-wider text-muted-foreground">
                        Remaining Gaps
                      </p>
                      <div className="flex flex-wrap gap-1.5">
                        {result.remaining_gaps.map((gap) => (
                          <Badge key={gap} variant="warning">
                            {gap}
                          </Badge>
                        ))}
                      </div>
                    </div>
                  )}
                </>
              )}
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <CardTitle className="text-base">Saved Scenarios ({savedScenarios.length})</CardTitle>
            </CardHeader>
            <CardContent className="space-y-2">
              {savedScenarios.length === 0 ? (
                <p className="text-xs text-muted-foreground">No saved scenarios yet.</p>
              ) : (
                savedScenarios.map((sc) => (
                  <div
                    key={sc.id}
                    className="flex items-center justify-between gap-2 rounded-lg border border-border bg-secondary/20 p-3 text-xs"
                  >
                    <div>
                      <p className="font-semibold text-foreground">{sc.title}</p>
                      <p className="text-[11px] text-muted-foreground">
                        {sc.baseline_readiness_pct.toFixed(1)}% → {sc.projected_readiness_pct.toFixed(1)}%
                      </p>
                    </div>
                    <Button
                      variant="ghost"
                      size="icon"
                      aria-label={`Delete scenario ${sc.title}`}
                      onClick={() => void handleDeleteScenario(sc.id)}
                      className="text-destructive hover:bg-destructive/10"
                    >
                      <Trash2 className="size-4" />
                    </Button>
                  </div>
                ))
              )}
            </CardContent>
          </Card>
        </div>
      </div>
    </div>
  );
}

export default ReadinessSimulatorPage;
