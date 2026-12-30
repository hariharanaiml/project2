import { BarChart3, PieChart, Target } from "lucide-react";

import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import type { SkillGapItem, StudentSkill } from "@/types/phase2";

interface SkillIntelligenceChartsProps {
  skills: StudentSkill[];
  unassessedCatalogueCount: number;
  targetCareerTitle?: string;
  gapSkills?: SkillGapItem[];
}

interface CategoryStat {
  category: string;
  total: number;
  verified: number;
  selfReported: number;
  avgProficiency: number | null;
}

export function SkillIntelligenceCharts({
  skills,
  unassessedCatalogueCount,
  targetCareerTitle,
  gapSkills,
}: SkillIntelligenceChartsProps) {
  const verifiedCount = skills.filter((s) => s.is_verified).length;
  const selfReportedCount = skills.filter(
    (s) => !s.is_verified && s.evidence_source !== "unknown" && s.proficiency_level !== null,
  ).length;
  const trackedUnknownCount = skills.filter(
    (s) => s.evidence_source === "unknown" || s.proficiency_level === null,
  ).length;
  const insufficientCount = trackedUnknownCount + unassessedCatalogueCount;
  const totalPool = verifiedCount + selfReportedCount + insufficientCount;

  const verifiedPct = totalPool > 0 ? Math.round((verifiedCount / totalPool) * 100) : 0;
  const selfPct = totalPool > 0 ? Math.round((selfReportedCount / totalPool) * 100) : 0;

  // SVG Donut ring metrics (r = 38, circumference = 238.76)
  const radius = 38;
  const circumference = 2 * Math.PI * radius;
  const verifiedDash = totalPool > 0 ? (verifiedCount / totalPool) * circumference : 0;
  const selfDash = totalPool > 0 ? (selfReportedCount / totalPool) * circumference : 0;

  // Group category stats from actual tracked skills
  const categoryMap: Record<string, StudentSkill[]> = {};
  for (const skill of skills) {
    const cat = skill.skill_category || "Other";
    if (!categoryMap[cat]) categoryMap[cat] = [];
    categoryMap[cat].push(skill);
  }

  const categoryStats: CategoryStat[] = Object.entries(categoryMap)
    .map(([category, items]) => {
      const numericLevels = items
        .map((i) => i.proficiency_level)
        .filter((v): v is number => v !== null);
      const avgProficiency =
        numericLevels.length > 0
          ? numericLevels.reduce((sum, n) => sum + n, 0) / numericLevels.length
          : null;

      return {
        category,
        total: items.length,
        verified: items.filter((i) => i.is_verified).length,
        selfReported: items.filter((i) => !i.is_verified && i.proficiency_level !== null).length,
        avgProficiency,
      };
    })
    .sort((a, b) => b.total - a.total);

  // Proficiency distribution buckets (1-5) for skills with numeric proficiency
  const levelsWithValues = skills.filter((s) => s.proficiency_level !== null);
  const tierBuckets = [
    { label: "Expert (4.5–5)", count: levelsWithValues.filter((s) => (s.proficiency_level ?? 0) >= 4.5).length, color: "bg-violet-500" },
    { label: "Advanced (3.5–4.4)", count: levelsWithValues.filter((s) => (s.proficiency_level ?? 0) >= 3.5 && (s.proficiency_level ?? 0) < 4.5).length, color: "bg-emerald-500" },
    { label: "Intermediate (2.5–3.4)", count: levelsWithValues.filter((s) => (s.proficiency_level ?? 0) >= 2.5 && (s.proficiency_level ?? 0) < 3.5).length, color: "bg-sky-500" },
    { label: "Foundational (<2.5)", count: levelsWithValues.filter((s) => (s.proficiency_level ?? 0) < 2.5).length, color: "bg-amber-400" },
  ];

  return (
    <div className="grid gap-6 lg:grid-cols-3">
      {/* Chart 1: Evidence Verification Split + Proficiency Distribution */}
      <Card className="border-white/5 bg-navy-900/60">
        <CardHeader className="pb-3">
          <CardTitle className="flex items-center gap-2 text-sm font-semibold">
            <PieChart className="h-4 w-4 text-primary" />
            Evidence & Proficiency Distribution
          </CardTitle>
          <CardDescription className="text-xs">
            Verified assessments vs. self-reported baseline & unassessed skills
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-5">
          <div className="flex items-center gap-5">
            <div className="relative flex h-24 w-24 shrink-0 items-center justify-center">
              <svg viewBox="0 0 100 100" className="h-24 w-24 -rotate-90" role="img" aria-label="Evidence verification distribution">
                <circle
                  cx="50"
                  cy="50"
                  r={radius}
                  fill="none"
                  stroke="hsl(var(--border))"
                  strokeWidth="12"
                />
                {verifiedDash > 0 && (
                  <circle
                    cx="50"
                    cy="50"
                    r={radius}
                    fill="none"
                    stroke="#10b981"
                    strokeWidth="12"
                    strokeDasharray={`${verifiedDash} ${circumference}`}
                    strokeDashoffset={0}
                  />
                )}
                {selfDash > 0 && (
                  <circle
                    cx="50"
                    cy="50"
                    r={radius}
                    fill="none"
                    stroke="#f59e0b"
                    strokeWidth="12"
                    strokeDasharray={`${selfDash} ${circumference}`}
                    strokeDashoffset={-verifiedDash}
                  />
                )}
              </svg>
              <div className="absolute inset-0 flex flex-col items-center justify-center text-center">
                <span className="font-display text-lg font-bold text-foreground">{verifiedPct}%</span>
                <span className="text-[10px] text-muted-foreground">Verified</span>
              </div>
            </div>

            <div className="flex-1 space-y-2 text-xs">
              <div className="flex items-center justify-between">
                <span className="inline-flex items-center gap-2 text-muted-foreground">
                  <span className="h-2.5 w-2.5 rounded-full bg-emerald-500" />
                  Verified
                </span>
                <span className="font-semibold text-foreground">{verifiedCount}</span>
              </div>
              <div className="flex items-center justify-between">
                <span className="inline-flex items-center gap-2 text-muted-foreground">
                  <span className="h-2.5 w-2.5 rounded-full bg-amber-500" />
                  Self-Reported ({selfPct}%)
                </span>
                <span className="font-semibold text-foreground">{selfReportedCount}</span>
              </div>
              <div className="flex items-center justify-between">
                <span className="inline-flex items-center gap-2 text-muted-foreground">
                  <span className="h-2.5 w-2.5 rounded-full bg-slate-300" />
                  Insufficient Evidence
                </span>
                <span className="font-semibold text-foreground">{insufficientCount}</span>
              </div>
            </div>
          </div>

          <div className="space-y-2 border-t border-border pt-4">
            <p className="text-[11px] font-semibold uppercase tracking-wider text-muted-foreground">
              Tracked Proficiency Tiers
            </p>
            {levelsWithValues.length > 0 ? (
              <div className="space-y-2">
                {tierBuckets.map((tier) => (
                  <div key={tier.label} className="space-y-1">
                    <div className="flex justify-between text-[11px]">
                      <span className="text-muted-foreground">{tier.label}</span>
                      <span className="font-mono text-foreground">{tier.count}</span>
                    </div>
                    <div className="h-1.5 w-full overflow-hidden rounded-full bg-secondary">
                      <div
                        className={`h-full rounded-full ${tier.color}`}
                        style={{
                          width: `${Math.round((tier.count / levelsWithValues.length) * 100)}%`,
                        }}
                      />
                    </div>
                  </div>
                ))}
              </div>
            ) : (
              <p className="text-xs text-muted-foreground">
                No numeric proficiency evidence recorded yet.
              </p>
            )}
          </div>
        </CardContent>
      </Card>

      {/* Chart 2: Skill Category Breakdown */}
      <Card className="border-white/5 bg-navy-900/60">
        <CardHeader className="pb-3">
          <CardTitle className="flex items-center gap-2 text-sm font-semibold">
            <BarChart3 className="h-4 w-4 text-primary" />
            Skill Category Breakdown
          </CardTitle>
          <CardDescription className="text-xs">
            Tracked domains with average proficiency and verification mix
          </CardDescription>
        </CardHeader>
        <CardContent>
          {categoryStats.length > 0 ? (
            <div className="space-y-3.5">
              {categoryStats.map((cat) => {
                const avgPct =
                  cat.avgProficiency !== null ? Math.min(100, Math.round((cat.avgProficiency / 5) * 100)) : 0;

                return (
                  <div key={cat.category} className="space-y-1.5">
                    <div className="flex items-center justify-between gap-2 text-xs">
                      <span className="truncate font-medium text-foreground">{cat.category}</span>
                      <span className="shrink-0 font-mono text-[11px] text-muted-foreground">
                        {cat.avgProficiency !== null ? `${cat.avgProficiency.toFixed(1)}/5` : "—"} · {cat.total}{" "}
                        {cat.total === 1 ? "skill" : "skills"}
                      </span>
                    </div>
                    <div className="h-2 w-full overflow-hidden rounded-full bg-secondary">
                      <div
                        className="h-full rounded-full bg-primary transition-all"
                        style={{ width: `${avgPct}%` }}
                      />
                    </div>
                    <div className="flex items-center gap-3 text-[10px] text-muted-foreground">
                      <span className="text-emerald-700">{cat.verified} verified</span>
                      <span className="text-amber-800">{cat.selfReported} self-reported</span>
                    </div>
                  </div>
                );
              })}
            </div>
          ) : (
            <p className="py-10 text-center text-xs text-muted-foreground">
              Category analytics appear once skills are tracked from onboarding or assessments.
            </p>
          )}
        </CardContent>
      </Card>

      {/* Chart 3: Current vs. Target Proficiency */}
      <Card className="border-white/5 bg-navy-900/60">
        <CardHeader className="pb-3">
          <CardTitle className="flex items-center gap-2 text-sm font-semibold">
            <Target className="h-4 w-4 text-primary" />
            Current vs. Target Proficiency
          </CardTitle>
          <CardDescription className="text-xs">
            {targetCareerTitle
              ? `Benchmarked against ${targetCareerTitle} requirements`
              : "Select a career comparison below to plot target gaps"}
          </CardDescription>
        </CardHeader>
        <CardContent>
          {gapSkills && gapSkills.length > 0 ? (
            <div className="space-y-3">
              {gapSkills.slice(0, 6).map((skill) => {
                const reqPct = Math.min(100, (skill.required_proficiency / 5) * 100);
                const curPct =
                  skill.current_proficiency !== null
                    ? Math.min(100, (skill.current_proficiency / 5) * 100)
                    : 0;

                return (
                  <div key={skill.skill_id} className="space-y-1">
                    <div className="flex items-center justify-between gap-2 text-xs">
                      <span className="truncate font-medium text-foreground">{skill.skill_name}</span>
                      <span className="shrink-0 font-mono text-[11px] text-muted-foreground">
                        {skill.current_proficiency !== null
                          ? `${skill.current_proficiency.toFixed(1)} / ${skill.required_proficiency}`
                          : `Insufficient / ${skill.required_proficiency}`}
                      </span>
                    </div>
                    <div className="relative h-2.5 w-full overflow-hidden rounded-md bg-secondary">
                      <div
                        className="absolute inset-y-0 left-0 border-r-2 border-primary bg-primary/20"
                        style={{ width: `${reqPct}%` }}
                      />
                      {skill.current_proficiency !== null && (
                        <div
                          className={`absolute inset-y-0.5 left-0 rounded-sm ${
                            skill.status === "met" ? "bg-emerald-500" : "bg-amber-400"
                          }`}
                          style={{ width: `${curPct}%` }}
                        />
                      )}
                    </div>
                  </div>
                );
              })}
            </div>
          ) : (
            <p className="py-10 text-center text-xs text-muted-foreground">
              Career benchmark data will display here once a target role is selected and loaded.
            </p>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
