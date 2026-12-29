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
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Progress } from "@/components/ui/progress";
import { fetchMySkills } from "@/lib/phase2Api";
import type { StudentSkill } from "@/types/phase2";

export function MySkillsPage() {
  const [skills, setSkills] = useState<StudentSkill[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [searchTerm, setSearchTerm] = useState("");
  const [selectedFilter, setSelectedFilter] = useState<"all" | "verified" | "self_reported" | "other_unverified">("all");

  useEffect(() => {
    let isMounted = true;
    setLoading(true);

    fetchMySkills()
      .then((data) => {
        if (isMounted) {
          setSkills(data);
          setError(null);
        }
      })
      .catch((err) => {
        if (isMounted) {
          setError(err instanceof Error ? err.message : "Failed to load skills");
        }
      })
      .finally(() => {
        if (isMounted) setLoading(false);
      });

    return () => {
      isMounted = false;
    };
  }, []);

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

                  <div className="pt-2 border-t border-white/5 text-[11px] text-muted-foreground flex items-center justify-between">
                    <span>Source: {s.evidence_source}</span>
                    {s.last_assessed_at && (
                      <span>Assessed: {new Date(s.last_assessed_at).toLocaleDateString()}</span>
                    )}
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
