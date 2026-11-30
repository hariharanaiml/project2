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
  const [selectedFilter, setSelectedFilter] = useState<"all" | "verified" | "self_reported">("all");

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
    if (selectedFilter === "self_reported") return !s.is_verified;
    return true;
  });

  const verifiedCount = skills.filter((s) => s.is_verified).length;
  const unverifiedCount = skills.filter((s) => !s.is_verified).length;

  return (
    <div className="space-y-8">
      {/* Header */}
      <div className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <div className="flex items-center gap-2">
            <Badge variant="default" className="gap-1">
              <Layers className="h-3 w-3" />
              Evidence-Based Skill Intelligence
            </Badge>
            <Badge variant="outline">{skills.length} Tracked Skills</Badge>
          </div>
          <h1 className="mt-2 font-display text-2xl font-bold tracking-tight sm:text-3xl text-foreground">
            My Skills & Competencies
          </h1>
          <p className="mt-1 text-sm text-muted-foreground sm:text-base">
            Verified technical evidence from completed assessments alongside self-reported onboarding skills.
          </p>
        </div>

        <div className="flex gap-2">
          <Link to="/career-matches">
            <Button variant="outline" size="sm" className="gap-1.5 text-xs">
              <Sparkles className="h-4 w-4 text-primary" />
              Career Matches
            </Button>
          </Link>
          <Link to="/careers">
            <Button size="sm" className="gap-1.5 text-xs shadow-glow">
              <Compass className="h-4 w-4" />
              Take New Assessment
            </Button>
          </Link>
        </div>
      </div>

      {/* Summary Cards */}
      <div className="grid gap-4 sm:grid-cols-3">
        <Card className="border-white/5 bg-navy-900/60">
          <CardContent className="pt-6">
            <div className="flex items-center justify-between">
              <div>
                <p className="text-xs text-muted-foreground">Verified Skills</p>
                <p className="text-2xl font-bold text-foreground mt-1">{verifiedCount}</p>
                <p className="text-[11px] text-emerald-400 mt-1 flex items-center gap-1">
                  <CheckCircle2 className="h-3 w-3" />
                  Validated by assessments
                </p>
              </div>
              <div className="rounded-xl bg-emerald-500/10 p-3 text-emerald-400">
                <Award className="h-5 w-5" />
              </div>
            </div>
          </CardContent>
        </Card>

        <Card className="border-white/5 bg-navy-900/60">
          <CardContent className="pt-6">
            <div className="flex items-center justify-between">
              <div>
                <p className="text-xs text-muted-foreground">Self-Reported</p>
                <p className="text-2xl font-bold text-foreground mt-1">{unverifiedCount}</p>
                <p className="text-[11px] text-amber-400 mt-1 flex items-center gap-1">
                  <ShieldAlert className="h-3 w-3" />
                  Unverified baseline
                </p>
              </div>
              <div className="rounded-xl bg-amber-500/10 p-3 text-amber-400">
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
                <p className="text-[11px] text-muted-foreground mt-1">Deterministic evidence calculation</p>
              </div>
              <div className="rounded-xl bg-primary/10 p-3 text-primary">
                <Sparkles className="h-5 w-5" />
              </div>
            </div>
          </CardContent>
        </Card>
      </div>

      {/* Filter and Search */}
      <div className="flex flex-col gap-4 rounded-xl border border-white/5 bg-navy-900/60 p-4 sm:flex-row sm:items-center sm:justify-between">
        <div className="relative flex-1">
          <Search className="absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-muted-foreground" />
          <Input
            placeholder="Search my skills or categories..."
            value={searchTerm}
            onChange={(e) => setSearchTerm(e.target.value)}
            className="pl-9 bg-navy-950/50"
          />
        </div>

        <div className="flex items-center gap-2">
          <Button
            variant={selectedFilter === "all" ? "default" : "outline"}
            size="sm"
            onClick={() => setSelectedFilter("all")}
            className="text-xs"
          >
            All ({skills.length})
          </Button>
          <Button
            variant={selectedFilter === "verified" ? "default" : "outline"}
            size="sm"
            onClick={() => setSelectedFilter("verified")}
            className="text-xs"
          >
            Verified ({verifiedCount})
          </Button>
          <Button
            variant={selectedFilter === "self_reported" ? "default" : "outline"}
            size="sm"
            onClick={() => setSelectedFilter("self_reported")}
            className="text-xs"
          >
            Self-Reported ({unverifiedCount})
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
            const level = s.proficiency_level ?? 0;
            const progressVal = (level / 5.0) * 100;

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
                      {s.is_verified ? (
                        <>
                          <CheckCircle2 className="h-3 w-3" />
                          Verified
                        </>
                      ) : (
                        <>
                          <ShieldAlert className="h-3 w-3" />
                          Self-Reported
                        </>
                      )}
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
                        {level.toFixed(1)} / 5.0 ({s.proficiency_label})
                      </span>
                    </div>
                    <Progress value={progressVal} className="h-1.5" />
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
