import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import {
  ArrowRight,
  Award,
  CheckCircle2,
  Compass,
  Layers,
  Search,
  ShieldAlert,
  Sparkles,
} from "lucide-react";

import { PageHeader } from "@/components/layout/PageHeader";
import { SkillDetailPanel } from "@/components/skills/SkillDetailPanel";
import { SkillIntelligenceCharts } from "@/components/skills/SkillIntelligenceCharts";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Progress } from "@/components/ui/progress";
import { useOptionalAuth } from "@/context/AuthContext";
import {
  fetchAllSkills,
  fetchCareerDetail,
  fetchCareers,
  fetchCareerSkillGaps,
  fetchMyAssessmentAttempts,
  fetchMySkills,
} from "@/lib/phase2Api";
import type {
  AssessmentAttemptSummary,
  CareerRoleSummary,
  RoleSkill,
  SkillGapAnalysisResponse,
  SkillPublic,
  StudentSkill,
} from "@/types/phase2";

export function MySkillsPage() {
  const auth = useOptionalAuth();
  const profile = auth?.profile;
  const [skills, setSkills] = useState<StudentSkill[]>([]);
  const [catalogueSkills, setCatalogueSkills] = useState<SkillPublic[]>([]);
  const [careers, setCareers] = useState<CareerRoleSummary[]>([]);
  const [careerRequirements, setCareerRequirements] = useState<
    Record<string, Array<{ career: CareerRoleSummary; req: RoleSkill }>>
  >({});
  const [careerGapData, setCareerGapData] = useState<SkillGapAnalysisResponse | null>(null);
  const [recentAttempts, setRecentAttempts] = useState<AssessmentAttemptSummary[]>([]);
  const [selectedSkillId, setSelectedSkillId] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [searchTerm, setSearchTerm] = useState("");
  const [selectedFilter, setSelectedFilter] = useState<"all" | "verified" | "self_reported" | "other_unverified">("all");

  useEffect(() => {
    let isMounted = true;
    setLoading(true);

    Promise.allSettled([
      fetchMySkills(),
      fetchAllSkills(),
      fetchCareers(),
      fetchMyAssessmentAttempts(),
    ])
      .then(async ([skillsRes, catalogueRes, careersRes, attemptsRes]) => {
        if (!isMounted) return;

        if (skillsRes.status === "rejected" || !Array.isArray(skillsRes.value)) {
          setError(
            skillsRes.status === "rejected" && skillsRes.reason instanceof Error
              ? skillsRes.reason.message
              : "Failed to load skills",
          );
          setLoading(false);
          return;
        }

        setSkills(skillsRes.value);
        setError(null);

        if (catalogueRes.status === "fulfilled" && Array.isArray(catalogueRes.value)) {
          setCatalogueSkills(catalogueRes.value);
        }
        if (attemptsRes.status === "fulfilled" && Array.isArray(attemptsRes.value)) {
          setRecentAttempts(attemptsRes.value);
        }

        if (careersRes.status === "fulfilled" && Array.isArray(careersRes.value)) {
          setCareers(careersRes.value);
          const preferredTitle = profile?.preferred_career?.trim().toLowerCase();
          const preferredCareer = preferredTitle
            ? careersRes.value.find((c) => c.title.toLowerCase() === preferredTitle) ?? careersRes.value[0]
            : careersRes.value[0];

          const [gapRes, detailResults] = await Promise.all([
            preferredCareer
              ? fetchCareerSkillGaps(preferredCareer.id).catch(() => null)
              : Promise.resolve(null),
            Promise.allSettled(careersRes.value.map((career) => fetchCareerDetail(career.id))),
          ]);

          if (!isMounted) return;
          if (gapRes) {
            setCareerGapData(gapRes);
          }

          const reqMap: Record<string, Array<{ career: CareerRoleSummary; req: RoleSkill }>> = {};
          detailResults.forEach((res) => {
            if (res.status !== "fulfilled") return;
            const detail = res.value;
            const summary = careersRes.value.find((c) => c.id === detail.id);
            if (!summary) return;
            for (const req of detail.required_skills) {
              if (!reqMap[req.skill_id]) reqMap[req.skill_id] = [];
              reqMap[req.skill_id].push({ career: summary, req });
            }
          });
          setCareerRequirements(reqMap);
        }
      })
      .finally(() => {
        if (isMounted) setLoading(false);
      });

    return () => {
      isMounted = false;
    };
  }, [profile?.preferred_career]);

  const trackedIds = new Set(skills.map((s) => s.skill_id));
  const unassessedCatalogueCount = catalogueSkills.filter((c) => !trackedIds.has(c.id)).length;
  const selectedSkill = skills.find((s) => s.skill_id === selectedSkillId) ?? null;
  const selectedCatalogue = catalogueSkills.find((c) => c.id === selectedSkillId);
  const selectedGapItem = careerGapData?.skills.find((g) => g.skill_id === selectedSkillId);
  const relatedRoles =
    selectedSkillId && careerRequirements[selectedSkillId]
      ? careerRequirements[selectedSkillId]
      : careers
          .filter((c) => c.top_skills.some((ts) => ts.skill_id === selectedSkillId))
          .map((career) => ({
            career,
            req: career.top_skills.find((ts) => ts.skill_id === selectedSkillId)!,
          }));

  const filteredSkills = skills.filter((s) => {
    const matchesSearch =
      s.skill_name.toLowerCase().includes(searchTerm.toLowerCase()) ||
      s.skill_category.toLowerCase().includes(searchTerm.toLowerCase());

    if (!matchesSearch) return false;
    if (selectedFilter === "verified") return s.is_verified;
    if (selectedFilter === "self_reported") return !s.is_verified && s.evidence_source === "self_reported";
    if (selectedFilter === "other_unverified") return !s.is_verified && s.evidence_source !== "self_reported";
    return true;
  });

  const verifiedCount = skills.filter((s) => s.is_verified).length;
  const unverifiedCount = skills.filter((s) => !s.is_verified).length;
  const selfReportedCount = skills.filter((s) => !s.is_verified && s.evidence_source === "self_reported").length;
  const otherUnverifiedCount = skills.filter((s) => !s.is_verified && s.evidence_source !== "self_reported").length;
  const categorySummaries = Array.from(
    skills.reduce((groups, skill) => {
      const group = groups.get(skill.skill_category) ?? [];
      group.push(skill);
      groups.set(skill.skill_category, group);
      return groups;
    }, new Map<string, StudentSkill[]>()),
  ).map(([category, items]) => {
    const scoredSkills = items.filter((skill) => typeof skill.proficiency_level === "number");
    const average = scoredSkills.length
      ? scoredSkills.reduce((sum, skill) => sum + (skill.proficiency_level ?? 0), 0) / scoredSkills.length
      : null;
    return { category, count: items.length, average };
  });

  return (
    <div className="flex flex-col gap-6">
      <PageHeader
        eyebrow={
          <>
            <Badge variant="default" className="gap-1.5"><Layers className="size-3.5" aria-hidden="true" /> Evidence-based skill intelligence</Badge>
            <Badge variant="outline">{loading ? "Loading skills" : error ? "Skill data unavailable" : `${skills.length} tracked skills`}</Badge>
          </>
        }
        title="My Skills & Competencies"
        description="See what you can do, how your proficiency is evidenced, and where assessment can strengthen your profile. Verified and self-reported skills stay distinct."
        actions={
          <>
            <Link to="/career-matches"><Button variant="outline" size="sm" className="gap-1.5"><Sparkles className="size-4 text-primary" aria-hidden="true" /> Career matches</Button></Link>
            <Link to="/assessments"><Button size="sm" className="gap-1.5 shadow-glow"><Compass className="size-4" aria-hidden="true" /> Take an assessment</Button></Link>
          </>
        }
      />

      {/* Summary Cards */}
      <div className="grid gap-4 sm:grid-cols-3">
        <Card className="border-white/5 bg-navy-900/60">
            <CardContent className="pt-6">
            <div className="flex items-center justify-between">
              <div>
                <p className="text-xs text-muted-foreground">Verified Skills</p>
                <p className="text-2xl font-bold text-foreground mt-1">{loading || error ? "—" : verifiedCount}</p>
                <p className="text-[11px] text-emerald-700 mt-1 flex items-center gap-1">
                  <CheckCircle2 className="h-3 w-3" />
                  Validated by assessments
                </p>
              </div>
              <div className="rounded-xl bg-emerald-50 p-3 text-emerald-700">
                <Award className="h-5 w-5" />
              </div>
            </div>
          </CardContent>
        </Card>

        <Card className="border-white/5 bg-navy-900/60">
          <CardContent className="pt-6">
            <div className="flex items-center justify-between">
              <div>
                <p className="text-xs text-muted-foreground">Unverified Skills</p>
                <p className="text-2xl font-bold text-foreground mt-1">{loading || error ? "—" : unverifiedCount}</p>
                <p className="text-[11px] text-amber-800 mt-1 flex items-center gap-1">
                  <ShieldAlert className="h-3 w-3" />
                  {loading || error ? "Evidence breakdown unavailable" : `${selfReportedCount} self-reported · ${otherUnverifiedCount} other unverified`}
                </p>
              </div>
              <div className="rounded-xl bg-amber-50 p-3 text-amber-800">
                <Layers className="h-5 w-5" />
              </div>
            </div>
          </CardContent>
        </Card>

        <Card className="border-white/5 bg-navy-900/60">
          <CardContent className="pt-6">
            <div className="flex items-center justify-between">
              <div>
                <p className="text-xs text-muted-foreground">Proficiency Scale</p>
                <p className="text-sm font-semibold text-foreground mt-1">1 (Beginner) to 5 (Expert)</p>
                <p className="text-[11px] text-muted-foreground mt-1">Shown only when an API score is available</p>
              </div>
              <div className="rounded-xl bg-primary/10 p-3 text-primary">
                <Sparkles className="h-5 w-5" />
              </div>
            </div>
          </CardContent>
        </Card>
      </div>

      {!loading && !error && skills.length > 0 && (
        <SkillIntelligenceCharts
          skills={skills}
          unassessedCatalogueCount={unassessedCatalogueCount}
          targetCareerTitle={careerGapData?.career_title}
          gapSkills={careerGapData?.skills}
        />
      )}

      {selectedSkill && (
        <SkillDetailPanel
          skill={selectedSkill}
          description={selectedCatalogue?.description}
          relatedRoles={relatedRoles}
          gapItem={selectedGapItem}
          recentAttempts={recentAttempts}
          onClose={() => setSelectedSkillId(null)}
        />
      )}

      {!loading && !error && categorySummaries.length > 0 && (
        <Card>
          <CardHeader>
            <CardTitle className="text-base">Skill coverage by category</CardTitle>
            <p className="text-sm text-muted-foreground">Average proficiency uses scored skills only; unassessed skills are not counted as zero.</p>
          </CardHeader>
          <CardContent>
            <div className="grid gap-x-8 gap-y-5 sm:grid-cols-2">
              {categorySummaries.map(({ category, count, average }) => (
                <div key={category}>
                  <div className="mb-2 flex items-center justify-between gap-3">
                    <span className="truncate text-sm font-medium text-foreground">{category}</span>
                    <span className="shrink-0 text-xs text-muted-foreground">{average === null ? `${count} skills · not scored` : `${average.toFixed(1)} / 5 · ${count} skills`}</span>
                  </div>
                  {average !== null ? <Progress value={(average / 5) * 100} aria-label={`${category} average proficiency ${average.toFixed(1)} out of 5`} className="h-2" /> : <div className="h-2 rounded-full bg-secondary" aria-hidden="true" />}
                </div>
              ))}
            </div>
          </CardContent>
        </Card>
      )}

      {/* Filter and Search */}
      <div className="flex flex-col gap-4 rounded-xl border border-white/5 bg-navy-900/60 p-4 sm:flex-row sm:items-center sm:justify-between">
        <div className="relative flex-1">
          <Search className="absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-muted-foreground" />
          <Input
            aria-label="Search skills and categories"
            placeholder="Search my skills or categories..."
            value={searchTerm}
            onChange={(e) => setSearchTerm(e.target.value)}
            className="pl-9 bg-navy-950/50"
          />
        </div>

        <div className="flex flex-wrap items-center gap-2" role="group" aria-label="Filter skills by evidence">
          <Button disabled={loading || !!error} aria-pressed={selectedFilter === "all"} variant={selectedFilter === "all" ? "default" : "outline"} size="sm" onClick={() => setSelectedFilter("all")} className="text-xs">
            All ({skills.length})
          </Button>
          <Button disabled={loading || !!error} aria-pressed={selectedFilter === "verified"} variant={selectedFilter === "verified" ? "default" : "outline"} size="sm" onClick={() => setSelectedFilter("verified")} className="text-xs">
            Verified ({verifiedCount})
          </Button>
          <Button disabled={loading || !!error} aria-pressed={selectedFilter === "self_reported"} variant={selectedFilter === "self_reported" ? "default" : "outline"} size="sm" onClick={() => setSelectedFilter("self_reported")} className="text-xs">
            Self-Reported ({selfReportedCount})
          </Button>
          <Button disabled={loading || !!error} aria-pressed={selectedFilter === "other_unverified"} variant={selectedFilter === "other_unverified" ? "default" : "outline"} size="sm" onClick={() => setSelectedFilter("other_unverified")} className="text-xs">
            Other unverified ({otherUnverifiedCount})
          </Button>
        </div>
      </div>

      {/* Loading state */}
      {loading && (
        <div className="grid gap-4 md:grid-cols-2 lg:grid-cols-3">
          {[1, 2, 3, 4, 5, 6].map((i) => (
            <Card key={i} className="animate-pulse border-white/5 bg-navy-900/40 h-32" />
          ))}
        </div>
      )}

      {/* Error state */}
      {!loading && error && (
        <div className="rounded-xl border border-destructive/20 bg-destructive/10 p-6 text-center text-destructive">
          <p className="font-semibold">Unable to load skill profile</p>
          <p className="mt-1 text-sm">{error}</p>
        </div>
      )}

      {/* Empty state */}
      {!loading && !error && filteredSkills.length === 0 && (
        <div className="rounded-xl border border-white/5 bg-navy-900/40 p-12 text-center">
          <Layers className="mx-auto h-12 w-12 text-muted-foreground/50" />
          <h3 className="mt-4 text-base font-semibold text-foreground">No matching skills found</h3>
          <p className="mt-1 text-sm text-muted-foreground">
            {skills.length === 0
              ? "Complete onboarding or take a career assessment to establish verified skill evidence."
              : "Try adjusting your search or filter options."}
          </p>
          <Link to="/careers" className="inline-block mt-4">
            <Button size="sm" className="gap-1.5 text-xs">
              Explore Careers & Take Assessment
              <ArrowRight className="h-3.5 w-3.5" />
            </Button>
          </Link>
        </div>
      )}

      {/* Skills Grid */}
      {!loading && !error && filteredSkills.length > 0 && (
        <div className="grid gap-4 md:grid-cols-2 lg:grid-cols-3">
          {filteredSkills.map((s) => {
            const level = s.proficiency_level;
            const progressVal = level === null ? 0 : (level / 5.0) * 100;
            const evidenceLabel = s.is_verified
              ? "Verified"
              : s.evidence_source === "self_reported"
                ? "Self-Reported"
                : s.evidence_source === "mixed"
                  ? "Mixed Evidence"
                  : s.evidence_source === "project"
                    ? "Project Evidence"
                    : "Unverified";

            return (
              <Card
                key={s.skill_id}
                className="border-white/5 bg-navy-900/60 transition-all hover:border-primary/20"
              >
                <CardHeader className="p-4 pb-2">
                  <div className="flex items-center justify-between">
                    <Badge variant="outline" className="text-[10px]">
                      {s.skill_category}
                    </Badge>
                    <Badge
                      variant={s.is_verified ? "success" : "warning"}
                      className="text-[10px] gap-1"
                    >
                      {s.is_verified ? <CheckCircle2 className="h-3 w-3" /> : <ShieldAlert className="h-3 w-3" />}
                      {evidenceLabel}
                    </Badge>
                  </div>
                  <CardTitle className="text-base font-semibold text-foreground mt-2">
                    {s.skill_name}
                  </CardTitle>
                </CardHeader>

                <CardContent className="p-4 pt-2 space-y-3">
                  <div className="space-y-1.5">
                    <div className="flex justify-between text-xs">
                      <span className="text-muted-foreground">Proficiency</span>
                      <span className="font-semibold text-foreground">
                        {level === null ? "Not assessed" : `${level.toFixed(1)} / 5.0 (${s.proficiency_label})`}
                      </span>
                    </div>
                    {level === null ? (
                      <p className="text-[11px] leading-5 text-muted-foreground">No proficiency score is available for this skill yet.</p>
                    ) : (
                      <Progress value={progressVal} className="h-1.5" aria-label={`${s.skill_name} proficiency ${level.toFixed(1)} out of 5`} />
                    )}
                  </div>

                  <div className="pt-2 border-t border-white/5 text-[11px] text-muted-foreground flex items-center justify-between gap-2">
                    <span>Source: {s.evidence_source}</span>
                    <div className="flex items-center gap-2">
                      {s.last_assessed_at && (
                        <span>Assessed: {new Date(s.last_assessed_at).toLocaleDateString()}</span>
                      )}
                      <Button
                        type="button"
                        variant="ghost"
                        size="sm"
                        onClick={() =>
                          setSelectedSkillId(selectedSkillId === s.skill_id ? null : s.skill_id)
                        }
                        aria-expanded={selectedSkillId === s.skill_id}
                        className="h-6 px-2 text-[11px] text-primary"
                      >
                        {selectedSkillId === s.skill_id ? "Hide details" : "Inspect"}
                      </Button>
                    </div>
                  </div>
                </CardContent>
              </Card>
            );
          })}
        </div>
      )}
    </div>
  );
}
